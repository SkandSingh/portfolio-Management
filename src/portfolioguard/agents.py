"""Deterministic portfolio, risk and execution agents exchanging typed proposals."""

from dataclasses import asdict, dataclass, replace
from datetime import timedelta
from fractions import Fraction

from .core import Batch, Client, EQUITIES, Market, Portfolio, evaluate, violations, worsened
from .scenarios import Mandate, Session
from .workflow import allocate, analyze


@dataclass(frozen=True)
class Proposal:
    batch: Batch
    trigger: tuple[str, ...]
    targets_bp: dict[str, int]
    risk: tuple[dict, ...] = ()


def magnitudes(portfolio: Portfolio, market: Market, mandate: Mandate) -> dict:
    findings = violations(portfolio, market, mandate.policy)
    if portfolio.cash < mandate.cash_reserve:
        findings["cash_reserve"] = mandate.cash_reserve - portfolio.cash
    return findings


def gaps(portfolio: Portfolio, market: Market, mandate: Mandate) -> tuple[str, ...]:
    return tuple(magnitudes(portfolio, market, mandate))


def new_violations(before: Portfolio, after: Portfolio, market: Market, mandate: Mandate) -> tuple[str, ...]:
    if after.cash < 0:
        return ("available_cash",)
    if any(shares < 0 for _, shares in after.positions):
        return ("inventory",)
    if after.nav(market) <= 0:
        return ("nonpositive_nav",)
    findings = list(worsened(before, after, market, mandate.policy))
    if after.cash < min(before.cash, mandate.cash_reserve):
        findings.append("cash_reserve")
    return tuple(findings)


class PortfolioAgent:
    def __init__(self, client: Client, portfolio: Portfolio, mandate: Mandate, pending: Proposal | None = None):
        self.client = client
        self.portfolio = portfolio
        self.mandate = mandate
        self.pending = pending

    def propose(self, history: tuple[Market, ...], trigger: tuple[str, ...], findings: tuple[str, ...]) -> Proposal:
        portfolio, mandate = self.portfolio, self.mandate
        market = history[-1]
        nav = portfolio.nav(market)
        policy = mandate.policy
        reserve_bp = (mandate.cash_reserve * 10_000 + nav - 1) // nav
        effective = replace(policy, min_cash_bp=max(policy.min_cash_bp, reserve_bp))
        state = {"client": replace(self.client, policy=effective), "portfolio": portfolio, "history": history}
        if mandate.model_bp:
            remaining = max(0, 10_000 - effective.min_cash_bp - 150)
            equity = max(0, effective.equity_cap_bp - 150)
            targets = {}
            for ticker, requested in sorted(mandate.model_bp.items(), key=lambda item: (-item[1], item[0])):
                weight = min(requested, remaining, max(0, effective.asset_cap_bp - 100),
                             equity if ticker in EQUITIES else remaining)
                targets[ticker] = weight
                remaining -= weight
                if ticker in EQUITIES:
                    equity -= weight
        else:
            targets = dict(allocate(state | analyze(state))["allocation"].targets_bp)
        inventory = dict(portfolio.positions)
        orders = {}
        for ticker in sorted(targets.keys() | inventory.keys()):
            change = nav * targets.get(ticker, 0) // (market.prices[ticker] * 10_000) - inventory.get(ticker, 0)
            if change and (not findings or change < 0):
                orders[ticker] = change
        if findings and not orders:
            # A cap can be breached even when every holding rounds at or below
            # its target. Offer one share from relevant positions for review.
            for ticker in inventory:
                if ("cash_reserve" in findings or "minimum_cash" in findings
                    or f"asset_cap:{ticker}" in findings or f"disallowed:{ticker}" in findings
                    or (ticker in EQUITIES and "equity_cap" in findings)):
                    orders[ticker] = -1
        batch = Batch(f"{self.client.id}:{market.day}", market.day, tuple(orders.items()))
        return Proposal(batch, trigger, targets)

    def revise(self, proposal: Proposal, stale: frozenset[str]) -> Proposal:
        batch = replace(proposal.batch, orders=tuple(
            (ticker, shares) for ticker, shares in proposal.batch.orders if shares < 0 and ticker not in stale
        ))
        return replace(proposal, batch=batch)


class RiskAgent:
    def review(self, proposal: Proposal, portfolio: Portfolio, session: Session,
               mandate: Mandate, *, final=False) -> Proposal:
        if not proposal.batch.orders:
            decision, reasons = ("veto", ("no_executable_repair",)) if final or "risk drift" in proposal.trigger else ("hold", ())
        else:
            market = session.market
            indicative = Market(market.day + timedelta(days=1), market.prices)
            stale_positions = session.stale.intersection(dict(portfolio.positions))
            stale_orders = session.stale.intersection(dict(proposal.batch.orders))
            result = evaluate(portfolio, proposal.batch, indicative, mandate.policy)
            reasons = result.reasons + tuple(
                f"stale_price:{ticker}" for ticker in sorted(stale_positions | stale_orders)
            )
            if result.accepted:
                reasons += tuple(reason for reason in new_violations(portfolio, result.after, market, mandate)
                                 if reason not in reasons)
            decision = "approve" if not reasons else "veto" if final else "revise"
        message = {"decision": decision, "reasons": reasons, "orders": dict(proposal.batch.orders)}
        return replace(proposal, risk=(*proposal.risk, message))


@dataclass(frozen=True)
class Terms:
    fee_cents: int = 10
    slippage_bp: int = 8
    participation_bp: int = 1000


def quote(ticker, shares, market, terms):
    mark = market.prices[ticker]
    slippage = (mark * terms.slippage_bp + 9999) // 10_000
    price = mark + slippage if shares > 0 else max(1, mark - slippage)
    return {"ticker": ticker, "shares": shares, "price": price, "fee_cents": terms.fee_cents, "mark": mark}


def apply_fills(portfolio, fills):
    positions = dict(portfolio.positions)
    cash = portfolio.cash
    for fill in fills:
        ticker, shares = fill["ticker"], fill["shares"]
        positions[ticker] = positions.get(ticker, 0) + shares
        cash -= shares * fill["price"] + fill["fee_cents"]
    return Portfolio(cash, tuple(sorted((ticker, shares) for ticker, shares in positions.items() if shares)))


def execution_record(before, after, market, mandate, fills, attempts, reasons, mode):
    starting = magnitudes(before, market, mandate)
    ending = magnitudes(after, market, mandate)
    improved = any(ending.get(key, 0) < value for key, value in starting.items())
    repair = "repaired" if starting and not ending else "partial" if improved else "unresolved" if starting else None
    return {"before": asdict(before), "after": asdict(after), "fills": fills, "attempted": attempts,
            "reasons": list(dict.fromkeys(reasons)), "drift": tuple(starting), "remaining_drift": tuple(ending),
            "repair": repair, "mode": mode}


class ExecutionAgent:
    def execute(self, proposal: Proposal, portfolio: Portfolio, session: Session, mandate: Mandate,
                remaining: dict[str, int], terms: Terms) -> tuple[Portfolio, dict]:
        if not proposal.risk or proposal.risk[-1]["decision"] != "approve":
            raise ValueError("Execution requires a risk-approved proposal")
        market = session.market
        if market.day <= proposal.batch.signal_day:
            raise ValueError("Execution must occur after the signal")
        before = portfolio
        orders = proposal.batch.orders
        stale_positions = session.stale.intersection(dict(portfolio.positions))
        findings = gaps(portfolio, market, mandate)
        # Fees on one sale can make another already-overweight holding worse.
        # A simultaneous multi-leg sale is checked and committed as one unit.
        if findings and len(orders) > 1 and all(shares < 0 for _, shares in orders):
            stale = stale_positions | session.stale.intersection(dict(orders))
            if stale:
                return portfolio, execution_record(
                    before, before, market, mandate, [], [],
                    [f"stale_price:{ticker}" for ticker in sorted(stale)], "synchronized sale")
            ratio = min(Fraction(1), *(Fraction(remaining[ticker], -shares) for ticker, shares in orders))
            if any(remaining[ticker] == 0 for ticker, _ in orders):
                reasons = [f"liquidity:{ticker}" for ticker, _ in orders if remaining[ticker] == 0]
                return portfolio, execution_record(before, before, market, mandate, [], [], reasons, "synchronized sale")
            quotes = [quote(ticker, -max(1, int(-requested * ratio)), market, terms)
                      for ticker, requested in orders]
            projected = apply_fills(portfolio, quotes)
            violations = new_violations(portfolio, projected, market, mandate)
            attempts = [fill | {"requested": requested, "reasons": violations}
                        for fill, (_, requested) in zip(quotes, orders, strict=True)]
            if violations:
                return portfolio, execution_record(
                    before, before, market, mandate, [], attempts, violations, "synchronized sale")
            for fill in quotes:
                remaining[fill["ticker"]] -= abs(fill["shares"])
            reasons = [f"liquidity:{ticker}" for fill, (ticker, requested) in zip(quotes, orders, strict=True)
                       if fill["shares"] != requested]
            return projected, execution_record(
                before, projected, market, mandate, quotes, attempts, reasons, "synchronized sale")

        fills, attempts, reasons = [], [], []
        for ticker, requested in sorted(orders, key=lambda order: (order[1] > 0, order[0])):
            shares = min(abs(requested), remaining[ticker])
            stale = session.stale.intersection(dict(portfolio.positions)) or ticker in session.stale
            if not shares or stale:
                reason = "stale_price" if stale else "liquidity"
                reasons.append(f"{reason}:{ticker}")
                attempts.append({"ticker": ticker, "requested": requested, "reasons": [reason]})
                continue
            fill = quote(ticker, shares if requested > 0 else -shares, market, terms)
            projected = apply_fills(portfolio, [fill])
            rejected = new_violations(portfolio, projected, market, mandate)
            attempts.append(fill | {"requested": requested, "reasons": rejected})
            if rejected:
                reasons.extend(rejected)
                continue
            remaining[ticker] -= shares
            portfolio = projected
            fills.append(fill)
            if shares < abs(requested):
                reasons.append(f"liquidity:{ticker}")
        return portfolio, execution_record(before, portfolio, market, mandate, fills, attempts, reasons, "single fills")
