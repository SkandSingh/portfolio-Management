"""Offline LangGraph planning and settlement workflows."""

from dataclasses import dataclass
from fractions import Fraction
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .core import Account, Batch, EQUITIES, Execution, Market, Portfolio, Client, evaluate


@dataclass(frozen=True)
class Allocation:
    targets_bp: tuple[tuple[str, int], ...]
    batch: Batch | None
    rationale: str


class PlanningState(TypedDict, total=False):
    client: Client
    portfolio: Portfolio
    history: tuple[Market, ...]
    scores: dict[str, Fraction]
    allocation: Allocation
    projected_reasons: tuple[str, ...]


def analyze(state: PlanningState) -> dict:
    history = state["history"]
    if len(history) < 63:
        return {"scores": {}}
    start, end = history[-63], history[-1]
    return {"scores": {
        ticker: Fraction(end.prices[ticker], start.prices[ticker]) - 1
        for ticker in sorted(state["client"].policy.allowed)
    }}


def allocate(state: PlanningState) -> dict:
    policy = state["client"].policy
    portfolio = state["portfolio"]
    market = state["history"][-1]
    nav = portfolio.nav(market)
    scores = state["scores"]
    if not scores or nav <= 0:
        return {"allocation": Allocation((), None, "Hold: insufficient history or nonpositive NAV")}
    remaining = max(0, 10_000 - policy.min_cash_bp - 150)
    equity = max(0, policy.equity_cap_bp - 150)
    cap = max(0, policy.asset_cap_bp - 100)
    targets = {}
    for ticker in sorted(scores, key=lambda ticker: (-scores[ticker], ticker)):
        weight = min(cap, remaining, equity if ticker in EQUITIES else remaining)
        targets[ticker] = weight
        remaining -= weight
        if ticker in EQUITIES:
            equity -= weight
    holdings = dict(portfolio.positions)
    orders = []
    for ticker in sorted(targets.keys() | holdings.keys()):
        shares = nav * targets.get(ticker, 0) // (10_000 * market.prices[ticker])
        change = shares - holdings.get(ticker, 0)
        if change:
            orders.append((ticker, change))
    batch = Batch(f'{state["client"].id}:{market.day}', market.day, tuple(orders)) if orders else None
    return {"allocation": Allocation(tuple(sorted(targets.items())), batch, "Ranked 62-session momentum")}


def review(state: PlanningState) -> dict:
    batch = state["allocation"].batch
    if batch is None:
        return {"projected_reasons": ()}
    from datetime import timedelta

    signal = state["history"][-1]
    indicative = Market(signal.day + timedelta(days=1), signal.prices)
    result = evaluate(state["portfolio"], batch, indicative, state["client"].policy)
    return {"projected_reasons": result.reasons}


class SettlementState(TypedDict, total=False):
    account: Account
    batch: Batch
    market: Market
    checks: Execution
    result: Execution
    report: str


def check_compliance(state: SettlementState) -> dict:
    result = evaluate(state["account"].portfolio, state["batch"], state["market"],
                      state["account"].client.policy)
    return {"checks": result}


def execute(state: SettlementState) -> dict:
    return {"result": state["account"].execute(state["batch"], state["market"])}


def report(state: SettlementState) -> dict:
    result = state["result"]
    return {"report": "Filled" if result.accepted else ", ".join(result.reasons)}


def compile_workflow(schema, nodes):
    graph = StateGraph(schema)
    previous = START
    for name, node in nodes:
        graph.add_node(name, node)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()


planning = compile_workflow(PlanningState, (
    ("market_analysis", analyze), ("allocation", allocate), ("risk_review", review),
))
settlement = compile_workflow(SettlementState, (
    ("compliance", check_compliance), ("execution", execute), ("reporting", report),
))
