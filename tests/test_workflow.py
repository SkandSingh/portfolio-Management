from portfolioguard.core import Account, Market
from portfolioguard.synthetic import WARMUP, clients, market_path
from portfolioguard.workflow import planning, settlement


def test_all_clients_and_future_isolation():
    path = market_path(42)
    history = tuple(path[:WARMUP])
    shock = Market(path[WARMUP].day, {ticker: value * 10 for ticker, value in path[WARMUP].prices.items()})
    accepted = 0
    for client in clients(42):
        account = Account(client)
        inputs = {"client": client, "portfolio": account.portfolio, "history": history}
        plan = planning.invoke(inputs)
        changed_path = [*history, shock]
        assert plan["allocation"] == planning.invoke({**inputs, "history": tuple(changed_path[:WARMUP])})["allocation"]
        assert not plan["projected_reasons"]
        batch = plan["allocation"].batch
        bad = settlement.invoke({"account": Account(client), "market": shock, "batch": batch})["result"]
        assert bad.reasons == ("available_cash",)
        assert bad.after == bad.before
        result = settlement.invoke({"account": account, "market": path[WARMUP], "batch": batch})["result"]
        accepted += result.accepted
    assert accepted > 0
