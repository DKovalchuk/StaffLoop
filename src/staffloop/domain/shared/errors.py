"""Typed domain errors.

Every error carries a stable machine code so the API, i18n catalogs, and tests can rely on
it without parsing human text. Codes are lower-case dot-separated identifiers.
"""

from __future__ import annotations

from collections.abc import Mapping


class DomainError(Exception):
    """Base class for rule violations raised by the domain."""

    code = "domain.error"

    def __init__(
        self,
        code: str | None = None,
        *,
        details: Mapping[str, object] | None = None,
    ) -> None:
        self.code = code or type(self).code
        self.details = dict(details or {})
        super().__init__(self.code)

    def __str__(self) -> str:
        return self.code


class InvariantViolation(DomainError):
    """A value or transition would break an aggregate invariant."""

    code = "domain.invariant_violation"


class InvalidTransition(DomainError):
    """A state machine transition is not allowed from the current state."""

    code = "domain.invalid_transition"


class ConcurrencyConflict(DomainError):
    """A stale write lost the optimistic-lock race."""

    code = "domain.concurrency_conflict"
