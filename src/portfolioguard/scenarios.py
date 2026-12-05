"""Validated historical inputs and a reproducible incident scenario."""

import csv
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
import json

from .core import ASSETS, Client, Market, Policy
from .synthetic import WARMUP, clients, market_path


@dataclass(frozen=True)
class Session:
    market: Market
    volume: dict[str, int]
    stale: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Mandate:
    policy: Policy
    model_bp: dict[str, int]
    cash_reserve: int = 0


@dataclass(frozen=True)
class Amendment:
    client_id: str
    day: date
    mandate: Mandate


@dataclass(frozen=True)
class Scenario:
    sessions: tuple[Session, ...]
    clients: tuple[Client, ...]
    initial: dict[str, Mandate]
    amendments: tuple[Amendment, ...]
    name: str


def load_market(path: Path) -> tuple[Session, ...]:
    grouped = {}
    universe = {asset.ticker for asset in ASSETS}
    with path.open(newline="", encoding="utf-8-sig") as source:
        rows = csv.DictReader(source)
        required = {"day", "ticker", "close_cents", "volume"}
        if not required <= set(rows.fieldnames or ()):
            raise ValueError("CSV needs the headers day,ticker,close_cents,volume, plus optional stale")
        for row in rows:
            day, ticker = date.fromisoformat(row["day"]), row["ticker"]
            price, volume = int(row["close_cents"]), int(row["volume"])
            stale = row.get("stale", "0")
            entries = grouped.setdefault(day, {})
            if ticker not in universe or ticker in entries or price <= 0 or volume < 0 or stale not in {"0", "1"}:
                raise ValueError(f"Invalid or duplicate market row for {day} {ticker}")
            entries[ticker] = (price, volume, stale == "1")
    sessions = []
    for day, entries in sorted(grouped.items()):
        if entries.keys() != universe:
            raise ValueError(f"Supply a mark for each supported ticker on {day}; flag stale marks explicitly")
        sessions.append(Session(
            Market(day, {ticker: item[0] for ticker, item in sorted(entries.items())}),
            {ticker: item[1] for ticker, item in entries.items()},
            frozenset(ticker for ticker, item in entries.items() if item[2]),
        ))
    if len(sessions) <= WARMUP:
        raise ValueError("Market data needs 63 warmup sessions and at least one evaluation session")
    return tuple(sessions)


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Expected integer in [{minimum}, {maximum}], received {value!r}")
    return value


def parse_mandate(raw) -> Mandate:
    universe = {asset.ticker for asset in ASSETS}
    allowed = frozenset(raw["allowed"])
    model = raw.get("model_bp", {})
    if not allowed <= universe or not model.keys() <= allowed:
        raise ValueError("A mandate or model contains unsupported or disallowed tickers")
    for value in model.values():
        integer(value, 0, 10_000)
    if sum(model.values()) > 10_000:
        raise ValueError("Model weights exceed 100%")
    policy = Policy(allowed, *(integer(raw[field], 0, 10_000)
                               for field in ("asset_cap_bp", "equity_cap_bp", "min_cash_bp")))
    return Mandate(policy, model, integer(raw.get("cash_reserve_cents", 0), 0, 10**14))


def load_mandates(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    initial, profiles, amendments = {}, [], []
    for raw in data["clients"]:
        client_id = raw["id"]
        if not isinstance(client_id, str) or not client_id or not client_id.isascii() or not client_id.replace("-", "").isalnum() or client_id in initial:
            raise ValueError("Client IDs must be unique ASCII letters, digits or hyphens")
        mandate = parse_mandate(raw)
        initial[client_id] = mandate
        profiles.append(Client(client_id, integer(raw["initial_cash_cents"], 1, 10**14), mandate.policy))
    keys = set()
    for raw in data.get("amendments", []):
        key = raw["client_id"], date.fromisoformat(raw["effective_day"])
        if key in keys or key[0] not in initial:
            raise ValueError("Duplicate amendment or unknown client")
        keys.add(key)
        amendments.append(Amendment(*key, parse_mandate(raw)))
    if not profiles:
        raise ValueError("Supply at least one client")
    return tuple(sorted(profiles, key=lambda profile: profile.id)), initial, tuple(amendments)


def scenario(seed: int, market_file: Path | None = None, mandate_file: Path | None = None) -> Scenario:
    if market_file:
        sessions = load_market(market_file)
    else:
        samples = []
        for index, market in enumerate(market_path(seed)):
            prices = dict(market.prices)
            if index >= WARMUP + 5:
                prices = {asset.ticker: prices[asset.ticker] * (3 if asset.equity else 1) for asset in ASSETS}
            volume = dict.fromkeys(prices, 20_000)
            if index == WARMUP + 6:
                volume = dict.fromkeys(prices, 40)
            stale = frozenset({"GOLD"}) if index == WARMUP + 7 else frozenset()
            if stale:
                prices["GOLD"] = samples[-1].market.prices["GOLD"]
            samples.append(Session(Market(market.day, prices), volume, stale))
        sessions = tuple(samples)
    if mandate_file:
        profiles, initial, amendments = load_mandates(mandate_file)
    else:
        profiles = tuple(clients(seed))
        initial = {client.id: Mandate(client.policy, {}) for client in profiles}
        amendments = ()
        if not market_file:
            profile = profiles[0]
            previous = initial[profile.id]
            revised = replace(previous.policy, equity_cap_bp=1500, min_cash_bp=2500,
                              allowed=previous.policy.allowed - {"GOLD"})
            amendments = (Amendment(profile.id, sessions[WARMUP + 9].market.day,
                                    Mandate(revised, {}, profile.initial_cash // 4)),)
    days = {session.market.day for session in sessions[WARMUP:]}
    if any(amendment.day not in days for amendment in amendments):
        raise ValueError("Amendment dates must be evaluation sessions in the market file")
    return Scenario(sessions, profiles, initial, amendments, "historical prices" if market_file else "synthetic stress")
