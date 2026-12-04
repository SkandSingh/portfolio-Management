from datetime import date

from portfolioguard.core import Account, Batch, Client, Market, Policy, Portfolio, evaluate
from portfolioguard.metrics import metrics
from portfolioguard.synthetic import clients, market_path

SIGNAL = date(2024, 1, 1)
MARKET = Market(date(2024, 1, 2), {"US": 100, "GOLD": 100})
POLICY = Policy(frozenset({"US", "GOLD"}), 4000, 5000, 1000)


def test_same_price_drift_and_partial_repair():
    before = Portfolio(400, (("US", 6),))
    repair = evaluate(before, Batch("sell", SIGNAL, (("US", -1),)), MARKET, POLICY)
    assert repair.accepted
    assert repair.drift == ("asset_cap:US", "equity_cap")
    assert repair.after == Portfolio(500, (("US", 5),))
    worse = evaluate(before, Batch("buy", SIGNAL, (("US", 1),)), MARKET, POLICY)
    assert worse.reasons == repair.drift
    assert worse.after == before
    assert not worse.fills


def test_atomic_and_idempotent():
    account = Account(Client("test", 1000, POLICY))
    buy = Batch("buy", SIGNAL, (("US", 4),))
    assert account.execute(buy, MARKET) is account.execute(buy, MARKET)
    invalid = Batch("invalid", SIGNAL, (("US", -5), ("GOLD", 2)))
    rejected = account.execute(invalid, MARKET)
    assert rejected.reasons == ("inventory:US",)
    assert not rejected.fills
    assert len(rejected.attempted) == 2
    assert account.portfolio == Portfolio(600, (("US", 4),))


def test_seed_and_metrics():
    assert len({client.policy for client in clients(42)}) == 50
    path = market_path(42)
    assert len(path) == 567
    assert path == market_path(42)
    assert path != market_path(43)
    result = metrics([100, 125, 100])
    assert result.total_return == 0
    assert abs(result.max_drawdown - 0.2) < 1e-9
