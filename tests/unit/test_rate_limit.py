"""Rate limiters: login per-IP/per-account and the generic sliding window."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest

from staffloop.infrastructure.security.rate_limit import (
    LoginRateLimiter,
    ToolRateLimiter,
    offer_accept_keys,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)


def test_per_ip_limit_opens_and_closes_with_the_window() -> None:
    limiter = LoginRateLimiter(per_ip_limit=2, per_ip_window=timedelta(minutes=1))
    limiter.record(ip="10.0.0.1", account="a", now=NOW)
    limiter.record(ip="10.0.0.1", account="b", now=NOW)

    retry = limiter.retry_after(ip="10.0.0.1", account="c", now=NOW + timedelta(seconds=1))
    assert retry is not None
    assert retry == 59
    assert limiter.retry_after(ip="10.0.0.2", account="c", now=NOW + timedelta(seconds=1)) is None
    assert limiter.retry_after(ip="10.0.0.1", account="c", now=NOW + timedelta(minutes=1)) is None


def test_per_account_limit_counts_attempts_from_any_ip() -> None:
    limiter = LoginRateLimiter(
        per_ip_limit=100,
        per_account_limit=2,
        per_account_window=timedelta(hours=1),
    )
    limiter.record(ip="10.0.0.1", account="victim", now=NOW)
    limiter.record(ip="10.0.0.2", account="victim", now=NOW)

    retry = limiter.retry_after(ip="10.0.0.3", account="victim", now=NOW + timedelta(seconds=1))
    assert retry == 3599
    assert limiter.retry_after(ip="10.0.0.3", account="other", now=NOW) is None


def test_tool_limiter_allows_the_limit_and_reports_retry_after() -> None:
    limiter = ToolRateLimiter()
    key = f"offer-accept:token:{sha256(b'offer-token').hexdigest()}"

    for _ in range(10):
        assert limiter.retry_after(key=key, limit=10, window_seconds=60, now=NOW) is None
        limiter.record(key=key, now=NOW)

    assert limiter.retry_after(key=key, limit=10, window_seconds=60, now=NOW) == 60


def test_tool_limiter_window_rolls_forward() -> None:
    limiter = ToolRateLimiter()
    key = "offer-accept:ip:203.0.113.7"
    for _ in range(10):
        limiter.record(key=key, now=NOW)

    later = NOW + timedelta(seconds=61)
    assert limiter.retry_after(key=key, limit=10, window_seconds=60, now=later) is None


def test_tool_limiter_token_and_ip_keys_are_independent() -> None:
    limiter = ToolRateLimiter()
    token_key = f"offer-accept:token:{sha256(b'offer-token').hexdigest()}"
    ip_key = "offer-accept:ip:203.0.113.7"
    for _ in range(10):
        limiter.record(key=token_key, now=NOW)

    assert limiter.retry_after(key=token_key, limit=10, window_seconds=60, now=NOW) == 60
    assert limiter.retry_after(key=ip_key, limit=10, window_seconds=60, now=NOW) is None

    for _ in range(10):
        limiter.record(key=ip_key, now=NOW)
    other_token = f"offer-accept:token:{sha256(b'other-token').hexdigest()}"
    assert limiter.retry_after(key=ip_key, limit=10, window_seconds=60, now=NOW) == 60
    assert limiter.retry_after(key=other_token, limit=10, window_seconds=60, now=NOW) is None


def test_offer_accept_keys_hash_the_token_and_keep_the_ip() -> None:
    raw_token = "opaque-offer-token-value"

    token_key, ip_key = offer_accept_keys(raw_token, "203.0.113.7")

    assert raw_token not in token_key
    assert token_key == f"offer-accept:token:{sha256(raw_token.encode()).hexdigest()}"
    assert ip_key == "offer-accept:ip:203.0.113.7"
    assert offer_accept_keys(raw_token, None)[1] == "offer-accept:ip:unknown"
