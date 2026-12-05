"""Exact-cent portfolio state and deterministic batch settlement."""

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from threading import Lock


@dataclass(frozen=True)
class Asset:
    ticker: str
    equity: bool


ASSETS = tuple(Asset(ticker, equity) for ticker, equity in (
    ("US", True), ("INTL", True), ("SMALL", True),
    ("GOVT", False), ("CREDIT", False), ("GOLD", False),
))
EQUITIES = frozenset(asset.ticker for asset in ASSETS if asset.equity)


@dataclass(frozen=True)
class Policy:
    allowed: frozenset[str]
    asset_cap_bp: int
    equity_cap_bp: int
    min_cash_bp: int


@dataclass(frozen=True)
class Client:
    id: str
    initial_cash: int
    policy: Policy
    name: str | None = None


@dataclass(frozen=True)
class Market:
    day: date
    prices: dict[str, int]


@dataclass(frozen=True)
class Portfolio:
    cash: int
    positions: tuple[tuple[str, int], ...] = ()

    def nav(self, market: Market) -> int:
        return self.cash + sum(market.prices[ticker] * shares for ticker, shares in self.positions)


@dataclass(frozen=True)
class Batch:
    id: str
    signal_day: date
    orders: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Fill:
    ticker: str
    shares: int
    price: int


@dataclass(frozen=True)
class Execution:
    before: Portfolio
    after: Portfolio
    attempted: tuple[Fill, ...]
    fills: tuple[Fill, ...]
    reasons: tuple[str, ...]
    drift: tuple[str, ...]

    @property
    def accepted(self) -> bool:
        return not self.reasons


def violations(portfolio: Portfolio, market: Market, policy: Policy) -> dict[str, Fraction]:
    """Return positive violation magnitudes using exact marked weights."""
    nav = portfolio.nav(market)
    if nav <= 0:
        raise ValueError("Portfolio NAV must be positive")
    values = {ticker: market.prices[ticker] * shares for ticker, shares in portfolio.positions}
    weights = {ticker: Fraction(value * 10_000, nav) for ticker, value in values.items()}
    gaps = {
        "equity_cap": sum((weights.get(ticker, 0) for ticker in EQUITIES), Fraction()) - policy.equity_cap_bp,
        "minimum_cash": policy.min_cash_bp - Fraction(portfolio.cash * 10_000, nav),
    }
    for ticker, weight in weights.items():
        gaps[f"asset_cap:{ticker}"] = weight - policy.asset_cap_bp
        if ticker not in policy.allowed:
            gaps[f"disallowed:{ticker}"] = weight
    return {key: gap for key, gap in sorted(gaps.items()) if gap > 0}


def worsened(before: Portfolio, after: Portfolio, market: Market, policy: Policy) -> tuple[str, ...]:
    prior = violations(before, market, policy)
    return tuple(key for key, gap in violations(after, market, policy).items() if gap > prior.get(key, 0))


def evaluate(before: Portfolio, batch: Batch, market: Market, policy: Policy) -> Execution:
    drift = tuple(violations(before, market, policy))
    symbols = set()
    attempted = []
    reasons = []
    if market.day <= batch.signal_day:
        reasons.append("fill_not_after_signal")
    if not batch.orders:
        reasons.append("empty_batch")
    for ticker, shares in batch.orders:
        if ticker in symbols or type(shares) is not int or shares == 0:
            reasons.append("invalid_orders")
        elif market.prices.get(ticker, 0) <= 0:
            reasons.append(f"missing_price:{ticker}")
        else:
            attempted.append(Fill(ticker, shares, market.prices[ticker]))
        symbols.add(ticker)
    positions = dict(before.positions)
    cash = before.cash
    for fill in attempted:
        positions[fill.ticker] = positions.get(fill.ticker, 0) + fill.shares
        cash -= fill.shares * fill.price
    reasons.extend(f"inventory:{ticker}" for ticker, shares in positions.items() if shares < 0)
    if cash < 0:
        reasons.append("available_cash")
    if not reasons:
        projected = Portfolio(cash, tuple(sorted((ticker, shares) for ticker, shares in positions.items() if shares)))
        reasons.extend(worsened(before, projected, market, policy))
    if reasons:
        return Execution(before, before, tuple(attempted), (), tuple(dict.fromkeys(reasons)), drift)
    return Execution(before, projected, tuple(attempted), tuple(attempted), (), drift)


class Account:
    def __init__(self, client: Client):
        self.client = client
        self.portfolio = Portfolio(client.initial_cash)
        self._journal: dict[str, tuple[Batch, Execution]] = {}
        self._lock = Lock()

    def execute(self, batch: Batch, market: Market) -> Execution:
        with self._lock:
            if batch.id in self._journal:
                original, result = self._journal[batch.id]
                if batch != original:
                    raise ValueError("Batch ID already associated with different orders")
                return result
            result = evaluate(self.portfolio, batch, market, self.client.policy)
            self._journal[batch.id] = (batch, result)
            self.portfolio = result.after
            return result
