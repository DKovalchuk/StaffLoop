"""Process-local login rate limiter.

Tier-0 runs a single local process; this guard stops credential stuffing from one IP and
one account without an external dependency. A multi-worker deployment must replace it with
a shared store (T14 hardening); the limits and the 429 contract stay the same.
"""

from __future__ import annotations

import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta
from hashlib import sha256

PER_IP_LIMIT = 5
PER_IP_WINDOW = timedelta(minutes=1)
PER_ACCOUNT_LIMIT = 10
PER_ACCOUNT_WINDOW = timedelta(hours=1)


def offer_accept_keys(token: str, ip: str | None) -> tuple[str, str]:
    """Rate-limit keys for public offer acceptance; the raw token is never stored."""
    return (
        f"offer-accept:token:{sha256(token.encode('utf-8')).hexdigest()}",
        f"offer-accept:ip:{ip or 'unknown'}",
    )


class LoginRateLimiter:
    """Sliding-window counters keyed by client IP and account identifier."""

    def __init__(
        self,
        *,
        per_ip_limit: int = PER_IP_LIMIT,
        per_ip_window: timedelta = PER_IP_WINDOW,
        per_account_limit: int = PER_ACCOUNT_LIMIT,
        per_account_window: timedelta = PER_ACCOUNT_WINDOW,
    ) -> None:
        self._per_ip_limit = per_ip_limit
        self._per_ip_window = per_ip_window
        self._per_account_limit = per_account_limit
        self._per_account_window = per_account_window
        self._ip: dict[str, deque[datetime]] = defaultdict(deque)
        self._account: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = threading.Lock()

    def retry_after(self, *, ip: str | None, account: str, now: datetime) -> int | None:
        """Return the seconds to wait when the attempt is limited, else None."""
        with self._lock:
            ip_hits = self._trim(self._ip[ip or "unknown"], now, self._per_ip_window)
            account_hits = self._trim(self._account[account], now, self._per_account_window)
            if len(ip_hits) >= self._per_ip_limit:
                return max(1, int((ip_hits[0] + self._per_ip_window - now).total_seconds()))
            if len(account_hits) >= self._per_account_limit:
                return max(
                    1, int((account_hits[0] + self._per_account_window - now).total_seconds())
                )
            return None

    def record(self, *, ip: str | None, account: str, now: datetime) -> None:
        with self._lock:
            self._ip[ip or "unknown"].append(now)
            self._account[account].append(now)

    @staticmethod
    def _trim(hits: deque[datetime], now: datetime, window: timedelta) -> deque[datetime]:
        boundary = now - window
        while hits and hits[0] <= boundary:
            hits.popleft()
        return hits


class ToolRateLimiter:
    """Sliding-window limits for agent tools, keyed by token + tool.

    The contract in SPEC/12 is per-tool (for example 30/minute for `propose_leave`). Tier-0
    runs one process; a multi-worker deployment replaces this with a shared store and keeps
    the 429 + Retry-After contract.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = threading.Lock()

    def retry_after(
        self, *, key: str, limit: int, window_seconds: int, now: datetime
    ) -> int | None:
        """Return seconds to wait when the call is over the limit, else None."""
        window = timedelta(seconds=window_seconds)
        with self._lock:
            hits = self._trim(self._hits[key], now, window)
            if len(hits) >= limit:
                return max(1, int((hits[0] + window - now).total_seconds()))
            return None

    def record(self, *, key: str, now: datetime) -> None:
        with self._lock:
            self._hits[key].append(now)

    @staticmethod
    def _trim(hits: deque[datetime], now: datetime, window: timedelta) -> deque[datetime]:
        boundary = now - window
        while hits and hits[0] <= boundary:
            hits.popleft()
        return hits
