"""Session checkpoints, event delivery, and atomic publication for agent replays."""

from collections import Counter
from contextlib import closing
from dataclasses import asdict
from datetime import date
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3

from .agents import ExecutionAgent, PortfolioAgent, Proposal, RiskAgent, Terms, gaps, new_violations
from .core import Batch, Portfolio
from .metrics import metrics
from .replay import SCHEMA, encode
from .scenarios import Scenario
from .synthetic import WARMUP


CHECKPOINTS = """
CREATE TABLE progress (id INTEGER PRIMARY KEY, fingerprint TEXT, next_index INTEGER, pending TEXT);
INSERT INTO progress VALUES (1, '', 0, '{}');
"""


def json_value(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, frozenset):
        return sorted(value)
    raise TypeError(f"Cannot encode {type(value).__name__}")


def proposal_from_json(raw):
    batch = raw["batch"]
    return Proposal(Batch(batch["id"], date.fromisoformat(batch["signal_day"]),
                          tuple(tuple(order) for order in batch["orders"])),
                    tuple(raw["trigger"]), raw["targets_bp"], tuple(raw["risk"]))


def proposal_payload(proposal):
    return {
        "batch_id": proposal.batch.id,
        "trigger": proposal.trigger,
        "targets_bp": proposal.targets_bp,
        "orders": dict(proposal.batch.orders),
        "risk": proposal.risk,
        "projected_reasons": proposal.risk[-1]["reasons"],
    }


def write_journal(db, proposal, client, day, status, **extra):
    db.execute("INSERT INTO journal VALUES (?, ?, ?, ?, ?)", (
        client, proposal.batch.signal_day.isoformat(), day, status,
        encode(proposal_payload(proposal) | extra),
    ))


def restore(db, scenario, index):
    portfolios = {client.id: Portfolio(client.initial_cash) for client in scenario.clients}
    if index > WARMUP:
        day = scenario.sessions[index - 1].market.day.isoformat()
        portfolios = {client: Portfolio(cash, tuple(sorted(json.loads(positions).items())))
                      for client, cash, positions in db.execute(
                          "SELECT client_id, cash, positions FROM daily WHERE day=?", (day,))}
    mandates = scenario.initial.copy()
    for amendment in sorted(scenario.amendments, key=lambda item: item.day):
        if amendment.day <= scenario.sessions[index - 1].market.day:
            mandates[amendment.client_id] = amendment.mandate
    return portfolios, mandates


def review_proposal(agent, risk, history, session, trigger, findings):
    proposal = agent.propose(history, tuple(trigger), findings)
    proposal = risk.review(proposal, agent.portfolio, session, agent.mandate)
    if proposal.risk[-1]["decision"] == "revise":
        proposal = risk.review(agent.revise(proposal, session.stale), agent.portfolio, session, agent.mandate, final=True)
    return proposal


def begin(db, scenario, agents, risk):
    history = tuple(item.market for item in scenario.sessions[:WARMUP])
    session = scenario.sessions[WARMUP - 1]
    for key, agent in agents.items():
        findings = gaps(agent.portfolio, session.market, agent.mandate)
        trigger = ("initial allocation", "risk drift") if findings else ("initial allocation",)
        proposal = review_proposal(agent, risk, history, session, trigger, findings)
        decision = proposal.risk[-1]["decision"]
        if decision == "approve":
            agent.pending = proposal
        else:
            write_journal(db, proposal, key, None, "holds" if decision == "hold" else "blocked_policy")


def advance(db, scenario, terms, index, agents, risk, execution, commentary):
    session = scenario.sessions[index]
    market = session.market
    day = market.day.isoformat()
    amendments = {item.client_id: item.mandate for item in scenario.amendments if item.day == market.day}
    remaining = {ticker: volume * terms.participation_bp // 10_000 for ticker, volume in session.volume.items()}
    rotation = (index - WARMUP) % len(scenario.clients)
    ordered = scenario.clients[rotation:] + scenario.clients[:rotation]
    history = tuple(item.market for item in scenario.sessions[index - 62:index + 1])
    for client in ordered:
        key = client.id
        agent = agents[key]
        before = agent.portfolio
        agent.mandate = amendments.get(key, agent.mandate)
        mandate = agent.mandate
        previous = agent.pending
        agent.pending = None
        if previous:
            if key in amendments:
                write_journal(db, previous, key, day, "superseded", cancellation="mandate_changed")
            else:
                agent.portfolio, outcome = execution.execute(previous, before, session, mandate, remaining, terms)
                filled = outcome["fills"]
                order_quantity = sum(abs(shares) for _, shares in previous.batch.orders)
                filled_quantity = sum(abs(fill["shares"]) for fill in filled)
                status = "rejected" if not filled else "partial" if filled_quantity < order_quantity else "accepted"
                after = agent.portfolio
                # Audit actual before/after states independently of the fill status.
                marked = new_violations(before, after, market, mandate)
                write_journal(db, previous, key, day, status, execution=outcome,
                              committed_breaches=marked, resulting_cash=after.cash,
                              resulting_positions=dict(after.positions))
        portfolio = agent.portfolio
        findings = gaps(portfolio, market, mandate)
        trigger = []
        if (index - WARMUP + 1) % 21 == 0:
            trigger.append("scheduled rebalance")
        if key in amendments:
            trigger.append("mandate change")
        if findings:
            trigger.append("risk drift")
        if previous and key not in amendments and findings:
            trigger.append("post-fill review")
        if trigger:
            proposal = review_proposal(agent, risk, history, session, trigger, findings)
            decision = proposal.risk[-1]["decision"]
            if decision == "approve" and index + 1 < len(scenario.sessions):
                agent.pending = proposal
            else:
                status = {"approve": "expired", "hold": "holds", "veto": "blocked_policy"}[decision]
                write_journal(db, proposal, key, None, status, signal_drift=findings)
        db.execute("INSERT INTO daily VALUES (?, ?, ?, ?, ?, ?, ?)", (
            key, day, portfolio.nav(market), portfolio.cash, client.initial_cash,
            encode(dict(portfolio.positions)), encode(findings),
        ))
    if any(agent.pending for agent in agents.values()) and (index - WARMUP + 1) % 21 == 0:
        summary = f"{scenario.name.capitalize()} close {day}: " + ", ".join(
            f"{ticker} {price / 100:.2f}" for ticker, price in sorted(market.prices.items())
        )
        note = commentary.describe(summary) if commentary else {
            "text": summary, "source": "deterministic", "reason": "disabled", "attempts": [],
        }
        db.execute("INSERT INTO commentary VALUES (?, ?)", (day, encode(note)))


def finalize(db, scenario, seed, terms, agents):
    navs = []
    for client in scenario.clients:
        nav = [client.initial_cash] + [row[0] for row in db.execute(
            "SELECT nav FROM daily WHERE client_id=? ORDER BY day", (client.id,))]
        navs.append(nav)
        mandate = agents[client.id].mandate
        policy = asdict(mandate.policy) | {"allowed": sorted(mandate.policy.allowed)}
        payload = {"initial_cash": client.initial_cash, "name": client.name, "policy": policy, "model_bp": mandate.model_bp,
                   "cash_reserve": mandate.cash_reserve, "metrics": asdict(metrics(nav))}
        db.execute("INSERT INTO clients VALUES (?, ?)", (client.id, encode(payload)))
    counts = Counter(dict.fromkeys(("accepted", "partial", "rejected", "blocked_policy", "holds",
                                    "superseded", "expired", "committed_breaches", "filled_orders",
                                    "execution_cost_cents", "repaired", "partially_repaired"), 0))
    for status, raw in db.execute("SELECT status,payload FROM journal"):
        counts[status] += 1
        payload = json.loads(raw)
        counts["committed_breaches"] += bool(payload.get("committed_breaches"))
        result = payload.get("execution")
        if result:
            counts["filled_orders"] += len(result["fills"])
            counts["execution_cost_cents"] += sum(
                fill["fee_cents"] + fill["shares"] * (fill["price"] - fill["mark"]) for fill in result["fills"]
            )
            repair = result.get("repair")
            if repair in {"repaired", "partial"}:
                counts["partially_repaired" if repair == "partial" else "repaired"] += 1
    aggregate = [sum(day) for day in zip(*navs, strict=True)]
    drift_days = db.execute("SELECT COUNT(*) FROM daily WHERE drift != '[]'").fetchone()[0]
    report = {"seed": seed, "scenario": scenario.name, "sessions": len(scenario.sessions) - WARMUP,
              "clients": len(navs), "execution_terms": asdict(terms), "drift_account_days": drift_days, **counts,
              "metrics": asdict(metrics(aggregate)),
              "baseline_metrics": asdict(metrics([aggregate[0]] * len(aggregate)))}
    db.execute("INSERT INTO run VALUES (1, ?)", (encode(report),))
    return report


def event_replay(destination: Path, scenario: Scenario, seed: int, terms: Terms, commentary=None, progress=None) -> dict:
    """Resume an interrupted local run with identical inputs and publish on completion."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = destination.with_name(f".{destination.name}.in-progress")
    lock = destination.with_name(f".{destination.name}.lock")
    serialized = json.dumps(
        {"scenario": asdict(scenario), "terms": asdict(terms), "seed": seed, "version": 2},
        sort_keys=True, default=json_value,
    )
    fingerprint = sha256(serialized.encode()).hexdigest()
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError(f"A replay is already writing {destination}") from error
        with closing(sqlite3.connect(checkpoint)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='progress'").fetchone():
                # SQLite DDL and the initial progress record must survive together.
                db.executescript("BEGIN;\n" + SCHEMA + CHECKPOINTS + "\nCOMMIT;")
            saved, index, raw = db.execute("SELECT fingerprint, next_index, pending FROM progress").fetchone()
            if saved and saved != fingerprint:
                raise ValueError(f"Checkpoint inputs changed. Choose a new output path or resume {checkpoint} with its original inputs")
            index = index or WARMUP
            portfolios, mandates = restore(db, scenario, index)
            pending = {key: proposal_from_json(value) for key, value in json.loads(raw).items()}
            agents = {client.id: PortfolioAgent(client, portfolios[client.id], mandates[client.id], pending.get(client.id))
                      for client in scenario.clients}
            risk, execution = RiskAgent(), ExecutionAgent()
            for cursor in range(index, len(scenario.sessions)):
                with db:
                    if cursor == WARMUP:
                        begin(db, scenario, agents, risk)
                    advance(db, scenario, terms, cursor, agents, risk, execution, commentary)
                    packed = json.dumps({key: asdict(agent.pending) for key, agent in agents.items() if agent.pending},
                                        sort_keys=True, default=json_value)
                    db.execute("UPDATE progress SET fingerprint=?, next_index=?, pending=?",
                               (fingerprint, cursor + 1, packed))
                if progress:
                    progress(cursor - WARMUP + 1, len(scenario.sessions) - WARMUP)
            existing = db.execute("SELECT payload FROM run WHERE id=1").fetchone()
            with db:
                report = json.loads(existing[0]) if existing else finalize(db, scenario, seed, terms, agents)
        os.replace(checkpoint, destination)
    return report
