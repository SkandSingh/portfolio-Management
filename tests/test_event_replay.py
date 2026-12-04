import csv
from dataclasses import replace
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from portfolioguard.agents import Terms
from portfolioguard.api import create_app
import portfolioguard.event_replay as replay
from portfolioguard.scenarios import scenario
from portfolioguard.synthetic import WARMUP


def test_stress_replay_and_agent_audit(tmp_path):
    output = tmp_path / "stress.sqlite"
    report = replay.event_replay(output, scenario(42), 42, Terms())
    assert report["clients"] == 50 and report["sessions"] == 504
    assert report["committed_breaches"] == 0
    assert report["partial"] and report["partially_repaired"] and report["repaired"]
    api = TestClient(create_app(output))
    rows = api.get("/clients/PG-01/journal").json()
    assert any("mandate change" in row["payload"]["trigger"] for row in rows)
    repairs = api.get("/clients/PG-07/journal", params={"status": "partial"}).json()
    assert any(row["payload"]["execution"]["mode"] == "synchronized sale"
               and row["payload"]["execution"]["repair"] == "partial" for row in repairs)
    assert any("stale_price" in str(row["payload"]) for row in rows)
    for row in rows:
        result = row["payload"].get("execution")
        if result:
            fees_and_notional = sum(fill["shares"] * fill["price"] + fill["fee_cents"] for fill in result["fills"])
            assert result["after"]["cash"] == result["before"]["cash"] - fees_and_notional
            assert row["payload"]["committed_breaches"] == []


def test_checkpoint_survives_interruption_without_duplicate_fills(tmp_path, monkeypatch):
    inputs = scenario(42)
    inputs = replace(inputs, sessions=inputs.sessions[:WARMUP + 12], clients=inputs.clients[:3])
    output = tmp_path / "resumed.sqlite"
    expected = tmp_path / "fresh.sqlite"
    report = replay.event_replay(expected, inputs, 42, Terms())
    original = replay.advance

    def interrupted(db, configuration, terms, index, *args):
        original(db, configuration, terms, index, *args)
        if index == WARMUP + 6:
            raise RuntimeError("interrupt after execution, before checkpoint commit")

    with monkeypatch.context() as patch:
        patch.setattr(replay, "advance", interrupted)
        with pytest.raises(RuntimeError, match="interrupt"):
            replay.event_replay(output, inputs, 42, Terms())
    assert not output.exists()
    with pytest.raises(ValueError, match="inputs changed"):
        replay.event_replay(output, inputs, 42, Terms(fee_cents=11))
    assert replay.event_replay(output, inputs, 42, Terms()) == report
    tables = ("daily", "journal", "clients", "run", "commentary")
    with sqlite3.connect(output) as resumed, sqlite3.connect(expected) as fresh:
        for name in tables:
            assert resumed.execute(f"SELECT * FROM {name}").fetchall() == fresh.execute(f"SELECT * FROM {name}").fetchall()


def test_historical_csv_and_model_mandates(tmp_path):
    market = tmp_path / "market.csv"
    mandates = tmp_path / "mandates.json"
    with market.open("w", newline="") as source:
        writer = csv.writer(source)
        writer.writerow(["day", "ticker", "close_cents", "volume", "stale"])
        for session in scenario(42).sessions[:WARMUP + 3]:
            for ticker, price in session.market.prices.items():
                writer.writerow([session.market.day, ticker, price, 100_000, 0])
    profile = {"id": "A-01", "initial_cash_cents": 1_000_000, "allowed": ["US"],
               "asset_cap_bp": 5000, "equity_cap_bp": 5000, "min_cash_bp": 1000,
               "cash_reserve_cents": 300_000, "model_bp": {"US": 2500}}
    mandates.write_text(json.dumps({"clients": [profile]}))
    custom = scenario(9, market, mandates)
    output = tmp_path / "custom.sqlite"
    report = replay.event_replay(output, custom, 9, Terms())
    api = TestClient(create_app(output))
    assert report["scenario"] == "historical prices" and report["sessions"] == 3
    assert api.get("/clients/A-01/journal").json()[0]["payload"]["targets_bp"] == {"US": 2500}
    assert api.get("/clients/A-01/history").json()[-1]["cash"] >= 300_000
