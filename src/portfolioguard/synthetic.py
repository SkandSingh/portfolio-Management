"""Reproducible client mandates and synthetic weekday closing prices."""

from datetime import date, timedelta
from math import exp
from random import Random

from .core import ASSETS, Client, Market, Policy

WARMUP = 63
SESSIONS = 504


def clients(seed: int) -> list[Client]:
    rng = Random(seed)
    universe = [asset.ticker for asset in ASSETS]
    return [
        Client(
            f"PG-{index + 1:02}",
            5_000_000 + index * 175_000 + rng.randrange(100_000),
            Policy(
                frozenset(rng.sample(universe, rng.randint(4, 6))),
                2000 + 25 * index,
                rng.randint(2500, 7500),
                rng.randint(500, 1800),
            ),
        )
        for index in range(50)
    ]


def market_path(seed: int) -> list[Market]:
    rng = Random(seed)
    day = date(2023, 10, 2)
    prices = {asset.ticker: 7000 + 1300 * i for i, asset in enumerate(ASSETS)}
    markets = []
    while len(markets) < WARMUP + SESSIONS:
        if day.weekday() < 5:
            common = rng.gauss(0, 1)
            prices = {
                asset.ticker: max(1, round(prices[asset.ticker] * exp(
                    (0.0003 if asset.equity else 0.00012)
                    + (0.009 if asset.equity else 0.001) * common
                    + rng.gauss(0, 0.008 if asset.equity else 0.004)
                )))
                for asset in ASSETS
            }
            markets.append(Market(day, prices))
        day += timedelta(days=1)
    return markets
