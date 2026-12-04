"""Optional Gemini commentary with run-local quotas and deterministic fallback."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import json
import os
import time
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


PACIFIC = ZoneInfo("America/Los_Angeles")


@dataclass(frozen=True)
class Limits:
    rpm: int = 5
    rpd: int = 40
    tpm: int = 10_000
    tpd: int = 80_000


class Commentary:
    def __init__(self, provider: Callable | None, limits=Limits(), clock=time.time, enabled=False):
        if min(limits.rpm, limits.rpd, limits.tpm, limits.tpd) <= 0:
            raise ValueError("Commentary quotas must be positive")
        self.provider = provider
        self.enabled = enabled
        self.limits = limits
        self.clock = clock
        self.attempts: list[tuple[float, int]] = []

    def describe(self, summary: str) -> dict:
        record = {"text": summary, "source": "deterministic", "reason": "disabled", "attempts": []}
        if not self.enabled:
            return record
        if self.provider is None:
            return record | {"reason": "unavailable"}
        prompt = "Summarize this synthetic market in one factual sentence. " + summary
        # UTF-8 byte count conservatively estimates input. Reserve additional tokens
        # for the provider's capped generation and message framing.
        estimate = len(prompt.encode()) + 256
        for _ in range(2):
            now = self.clock()
            minute = [tokens for at, tokens in self.attempts if now - at < 60]
            today = datetime.fromtimestamp(now, PACIFIC).date()
            day = [tokens for at, tokens in self.attempts if datetime.fromtimestamp(at, PACIFIC).date() == today]
            if (len(self.attempts) >= 40 or sum(tokens for _, tokens in self.attempts) + estimate > 80_000
                or len(minute) >= self.limits.rpm or sum(minute) + estimate > self.limits.tpm
                or len(day) >= self.limits.rpd or sum(day) + estimate > self.limits.tpd):
                return record | {"reason": "quota"}
            self.attempts.append((now, estimate))
            attempt = {"timestamp": now, "estimated_tokens": estimate, "reported_tokens": None, "outcome": "error"}
            record["attempts"].append(attempt)
            try:
                text, usage = self.provider(prompt)
                if isinstance(usage, int) and usage >= 0:
                    self.attempts[-1] = (now, usage)
                    attempt["reported_tokens"] = usage
                if isinstance(text, str) and text.strip():
                    attempt["outcome"] = "success"
                    return record | {"text": text.strip(), "source": "gemini", "reason": None}
                attempt["outcome"] = "empty"
            except Exception:
                # Avoid persisting provider exception messages or headers.
                pass
        return record | {"reason": "provider_failure"}


def from_environment() -> Commentary:
    if os.getenv("PORTFOLIO_GEMINI", "0") != "1":
        return Commentary(None)
    key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL")
    defaults = Limits()
    limits = Limits(**{
        field: int(os.getenv(f"GEMINI_{field.upper()}", getattr(defaults, field)))
        for field in ("rpm", "rpd", "tpm", "tpd")
    })

    def request(prompt):
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + quote(model, safe="") + ":generateContent"
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 160}}
        call = Request(url, json.dumps(body).encode(),
                       {"Content-Type": "application/json", "x-goog-api-key": key})
        with urlopen(call, timeout=5) as response:
            payload = json.load(response)
        usage = payload.get("usageMetadata", {}).get("totalTokenCount")
        candidates = payload.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        return "".join(part.get("text", "") for part in parts if not part.get("thought")), usage

    return Commentary(request if key and model else None, limits, enabled=True)
