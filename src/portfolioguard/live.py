"""Cached, optional ETF quotes for a read-only market watch."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import os
from threading import Lock
from time import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen


SYMBOLS = {"US": "SPY", "INTL": "EFA", "SMALL": "IWM", "GOVT": "IEF", "CREDIT": "LQD", "GOLD": "GLD"}


def fetch_quotes(key):
    url = "https://api.twelvedata.com/quote?" + urlencode({
        "symbol": ",".join(SYMBOLS.values()), "apikey": key,
    })
    with urlopen(url, timeout=8) as response:
        payload = json.load(response)
    quotes = []
    for ticker, symbol in SYMBOLS.items():
        item = payload.get(symbol, {})
        try:
            price = Decimal(item["close"])
            cents = int((price * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            timestamp = int(item.get("last_quote_at") or item["timestamp"])
            if cents <= 0 or timestamp <= 0:
                continue
            quotes.append({"ticker": ticker, "symbol": symbol, "price_cents": cents,
                           "as_of": datetime.fromtimestamp(timestamp, UTC).isoformat(),
                           "market_open": item.get("is_market_open")})
        except (KeyError, ValueError, TypeError, InvalidOperation, OverflowError):
            continue
    if not quotes:
        raise ValueError("Provider returned no usable quotes")
    return quotes


class LiveMarket:
    def __init__(self, key=None, interval=900, fetch=fetch_quotes, clock=time):
        self.key = key
        self.interval = interval
        self.fetch = fetch
        self.clock = clock
        self.lock = Lock()
        self.last_attempt = None
        self.quotes = []
        self.error = False

    def response(self):
        with self.lock:
            if not self.key:
                return {"status": "disabled", "refresh_seconds": self.interval, "quotes": []}
            now = self.clock()
            if self.last_attempt is None or now - self.last_attempt >= self.interval:
                self.last_attempt = now
                try:
                    self.quotes = self.fetch(self.key)
                    self.error = False
                except (URLError, TimeoutError, ValueError, OSError, TypeError):
                    self.error = True
            quotes = [quote | {"stale": self.error or now - datetime.fromisoformat(quote["as_of"]).timestamp()
                               > self.interval * 2} for quote in self.quotes]
            status = "unavailable" if self.error else "partial" if len(quotes) < len(SYMBOLS) else "available"
            return {"status": status, "refresh_seconds": self.interval, "quotes": quotes}


def live_from_environment():
    return LiveMarket(os.getenv("TWELVE_DATA_API_KEY"), max(60, int(os.getenv("PORTFOLIO_QUOTE_REFRESH", "900"))))
