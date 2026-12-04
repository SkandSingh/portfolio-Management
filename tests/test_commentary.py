from portfolioguard.commentary import Commentary, Limits


def test_failure_retry_and_reported_usage():
    responses = iter([RuntimeError("secret"), ("Summary", 75)])

    def provider(prompt):
        answer = next(responses)
        if isinstance(answer, Exception):
            raise answer
        return answer

    notes = Commentary(provider, Limits(rpm=2), clock=lambda: 0, enabled=True)
    result = notes.describe("Market")
    assert result["text"] == "Summary"
    assert [item["outcome"] for item in result["attempts"]] == ["error", "success"]
    assert result["attempts"][1]["reported_tokens"] == 75
    assert "secret" not in str(result)
    assert notes.describe("Market")["reason"] == "quota"


def test_disabled_unavailable_and_token_limit():
    assert Commentary(None).describe("Market")["reason"] == "disabled"
    assert Commentary(None, enabled=True).describe("Market")["reason"] == "unavailable"

    def unexpected(prompt):
        raise AssertionError("Quota should prevent a provider call")

    note = Commentary(unexpected, Limits(tpm=1), enabled=True).describe("Market")
    assert note["reason"] == "quota"
    assert note["attempts"] == []


def test_daily_quota_follows_pacific_midnight():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 4, 23, 59, tzinfo=timezone.utc).timestamp()
    notes = Commentary(lambda prompt: ("Summary", 20), Limits(rpd=1),
                       clock=lambda: now, enabled=True)
    assert notes.describe("Market")["source"] == "gemini"
    now += 120
    assert notes.describe("Market")["reason"] == "quota"
    now += 8 * 3600
    assert notes.describe("Market")["source"] == "gemini"
