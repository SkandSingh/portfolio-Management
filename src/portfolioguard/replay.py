"""Replay a complete simulation into an atomically published SQLite snapshot."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .commentary import from_environment
from .core import Account, worsened, violations
from .metrics import metrics
from .synthetic import WARMUP, SESSIONS, clients, market_path
from .workflow import planning, settlement


SCHEMA = """
CREATE TABLE run (id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE clients (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE daily (
    client_id TEXT, day TEXT, nav INTEGER, cash INTEGER, baseline INTEGER,
    positions TEXT, drift TEXT, PRIMARY KEY (client_id, day)
);
CREATE TABLE journal (
    client_id TEXT, signal_day TEXT, fill_day TEXT, status TEXT, payload TEXT,
    PRIMARY KEY (client_id, signal_day)
);
CREATE TABLE commentary (day TEXT PRIMARY KEY, payload TEXT NOT NULL);
"""


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def generate(connection, seed, commentary=None):
    accounts = [Account(client) for client in clients(seed)]
    path = market_path(seed)
    navs = {account.client.id: [account.client.initial_cash] for account in accounts}
    counts = Counter(dict.fromkeys(("accepted", "rejected", "blocked_policy", "holds", "drift_account_days", "committed_breaches"), 0))
    for index, market in enumerate(path[WARMUP:], start=WARMUP):
        rebalance = (index - WARMUP) % 21 == 0
        if rebalance:
            history = tuple(path[index - 63:index])
            signal = history[-1]
            summary = f"Synthetic market close {signal.day}: " + ", ".join(
                f"{ticker} {price / 100:.2f}" for ticker, price in signal.prices.items()
            )
            note = commentary.describe(summary) if commentary else {"text": summary, "source": "deterministic", "reason": "disabled", "attempts": []}
            connection.execute("INSERT INTO commentary VALUES (?, ?)", (str(signal.day), encode(note)))
        for account in accounts:
            client = account.client
            if rebalance:
                before = account.portfolio
                planned = planning.invoke({"client": client, "portfolio": before, "history": history})
                allocation = planned["allocation"]
                reasons = planned["projected_reasons"]
                payload = {"targets_bp": dict(allocation.targets_bp), "rationale": allocation.rationale,
                           "orders": dict(allocation.batch.orders) if allocation.batch else {},
                           "projected_reasons": reasons}
                status = "holds"
                if reasons:
                    status = "blocked_policy"
                elif allocation.batch:
                    result = settlement.invoke({"account": account, "batch": allocation.batch, "market": market})["result"]
                    status = "accepted" if result.accepted else "rejected"
                    payload["execution"] = asdict(result)
                    after = account.portfolio
                    if after != before:
                        breach = (after.cash < 0 or any(shares < 0 for _, shares in after.positions)
                                  or bool(worsened(before, after, market, client.policy)))
                        counts["committed_breaches"] += int(breach)
                counts[status] += 1
                connection.execute("INSERT INTO journal VALUES (?, ?, ?, ?, ?)",
                                   (client.id, str(signal.day), str(market.day), status, encode(payload)))
            portfolio = account.portfolio
            nav = portfolio.nav(market)
            drift = tuple(violations(portfolio, market, client.policy))
            counts["drift_account_days"] += bool(drift)
            navs[client.id].append(nav)
            connection.execute("INSERT INTO daily VALUES (?, ?, ?, ?, ?, ?, ?)", (
                client.id, str(market.day), nav, portfolio.cash, client.initial_cash,
                encode(dict(portfolio.positions)), encode(drift),
            ))
    for account in accounts:
        client = account.client
        policy = asdict(client.policy) | {"allowed": sorted(client.policy.allowed)}
        payload = {"initial_cash": client.initial_cash, "policy": policy,
                   "metrics": asdict(metrics(navs[client.id]))}
        connection.execute("INSERT INTO clients VALUES (?, ?)", (client.id, encode(payload)))
    aggregate = [sum(day) for day in zip(*navs.values(), strict=True)]
    summary = {"seed": seed, "sessions": SESSIONS, "clients": len(accounts), **counts,
               "metrics": asdict(metrics(aggregate)),
               "baseline_metrics": asdict(metrics([aggregate[0]] * len(aggregate)))}
    connection.execute("INSERT INTO run VALUES (1, ?)", (encode(summary),))
    return summary


def replay(destination: Path, seed: int, commentary=None):
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".replay-", suffix=".sqlite", dir=destination.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        connection = sqlite3.connect(temporary)
        try:
            with connection:
                connection.executescript(SCHEMA)
                summary = generate(connection, seed, commentary)
        finally:
            connection.close()
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("results/replay.sqlite"))
    parser.add_argument("--scenario", choices=("baseline", "stress"), default="baseline")
    parser.add_argument("--market-csv", type=Path)
    parser.add_argument("--mandates-json", type=Path)
    parser.add_argument("--fee-cents", type=int, default=10)
    parser.add_argument("--slippage-bp", type=int, default=8)
    parser.add_argument("--participation-bp", type=int, default=1000)
    args = parser.parse_args()
    commentary = from_environment()
    if args.scenario == "stress" or args.market_csv or args.mandates_json:
        from portfolioguard.agents import Terms
        from portfolioguard.event_replay import event_replay
        from portfolioguard.scenarios import integer, scenario

        try:
            terms = Terms(integer(args.fee_cents, 0, 10**8), integer(args.slippage_bp, 0, 10_000),
                          integer(args.participation_bp, 0, 10_000))
            result = event_replay(args.output, scenario(args.seed, args.market_csv, args.mandates_json),
                                  args.seed, terms, commentary if commentary.enabled else None)
        except (ValueError, OSError, KeyError, TypeError) as error:
            parser.error(str(error))
    else:
        result = replay(args.output, args.seed, commentary)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
