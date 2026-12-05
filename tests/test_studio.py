import csv
from datetime import UTC, datetime
from io import StringIO

from fastapi.testclient import TestClient

from portfolioguard.api import create_app
from portfolioguard.live import LiveMarket, SYMBOLS
from portfolioguard.scenarios import scenario
from portfolioguard.synthetic import WARMUP


def test_client_upload_progress_and_run_snapshot(tmp_path):
    api = TestClient(create_app(tmp_path / "startup.sqlite"))
    assert api.get("/run").status_code == 503
    draft = {
        "id": "DEMO-01", "name": "Demo Client", "initial_cash_cents": 5_000_000,
        "allowed": ["US", "GOVT"], "asset_cap_bp": 3500, "equity_cap_bp": 4500,
        "min_cash_bp": 1000,
    }
    assert api.post("/studio/clients", json=draft).status_code == 201
    assert api.post("/studio/clients", json=draft).status_code == 409
    assert api.get("/studio/clients").json()[0]["name"] == "Demo Client"
    assert api.post("/studio/market", content="bad", headers={"content-type": "text/csv"}).status_code == 422
    data = StringIO()
    writer = csv.writer(data)
    writer.writerow(("day", "ticker", "close_cents", "volume", "stale"))
    for session in scenario(42).sessions[:WARMUP + 3]:
        for ticker, price in session.market.prices.items():
            writer.writerow((session.market.day, ticker, price, 100_000, 0))
    uploaded = api.post("/studio/market", content=data.getvalue(), headers={"content-type": "text/csv"})
    assert uploaded.status_code == 201
    assert uploaded.json()["sessions"] == 3
    job = api.post("/studio/runs", json={"market_id": uploaded.json()["id"]})
    assert job.status_code == 202
    run_id = job.json()["id"]
    status = api.get(f"/studio/runs/{run_id}").json()
    assert status == {"status": "complete", "completed": 3, "total": 3, "error": None}
    result = api.get("/run", params={"run_id": run_id}).json()
    assert result["clients"] == 51 and result["sessions"] == 3 and result["committed_breaches"] == 0
    client = api.get("/clients/DEMO-01", params={"run_id": run_id}).json()
    assert client["payload"]["name"] == "Demo Client"
    assert len(api.get("/clients/DEMO-01/history", params={"run_id": run_id}).json()) == 3
    assert api.get("/run").status_code == 503


def test_live_market_cache_and_stale_fallback():
    now = 2000
    calls = []

    def fetch(key):
        calls.append(key)
        if len(calls) == 2:
            raise TimeoutError
        return [{"ticker": ticker, "price_cents": 1200, "as_of": datetime.fromtimestamp(now, UTC).isoformat()}
                for ticker in SYMBOLS]

    assert LiveMarket().response()["status"] == "disabled"
    market = LiveMarket("test", interval=60, fetch=fetch, clock=lambda: now)
    assert market.response()["status"] == "available"
    now += 59
    assert not market.response()["quotes"][0]["stale"]
    assert len(calls) == 1
    now += 1
    result = market.response()
    assert result["status"] == "unavailable" and result["quotes"][0]["stale"]
