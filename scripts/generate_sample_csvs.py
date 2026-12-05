"""Regenerate the dashboard's two deterministic synthetic CSV examples."""

import csv
from pathlib import Path

from portfolioguard.scenarios import Session, scenario
from portfolioguard.synthetic import market_path


def write_sample(path, sessions):
    with path.open("w", newline="", encoding="utf-8") as stream:
        rows = csv.writer(stream, lineterminator="\n")
        rows.writerow(("day", "ticker", "close_cents", "volume", "stale"))
        for session in sessions:
            for ticker, price in sorted(session.market.prices.items()):
                rows.writerow((session.market.day, ticker, price, session.volume[ticker],
                               int(ticker in session.stale)))


def main():
    output = Path(__file__).resolve().parents[1] / "dashboard" / "public" / "samples"
    output.mkdir(parents=True, exist_ok=True)
    steady = (Session(market, dict.fromkeys(market.prices, 100_000)) for market in market_path(43))
    write_sample(output / "synthetic-steady.csv", steady)
    write_sample(output / "synthetic-stress.csv", scenario(42).sessions)


if __name__ == "__main__":
    main()
