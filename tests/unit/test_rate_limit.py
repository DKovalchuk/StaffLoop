"""Login rate limiter: per-IP and per-account sliding windows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from staffloop.infrastructure.security.rate_limit import LoginRateLimiter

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
