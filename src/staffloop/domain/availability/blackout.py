"""Blackout-period matching (SPEC/14 §8).

A blackout is a routing signal, not a silent rejection. The result carries the sorted ids and
the blocking/exception flags; the policy engine decides the outcome.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange


@dataclass(frozen=True, slots=True, kw_only=True)
class BlackoutPeriod:
    """One operational freeze window; ``org_unit_id`` null means organisation-wide.

    ``reason_code`` is a stable code, not free text: the mapper translates the database
    ``reason`` text and the trace/serializer must not carry operator-entered prose.
    """

    id: UUID
    org_unit_id: UUID | None
    starts_on: date
    ends_on: date
    absence_types: frozenset[AbsenceCode]
    blocks_auto_approve: bool
    allows_exceptions: bool
    reason_code: str

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or (
            self.org_unit_id is not None and not isinstance(self.org_unit_id, UUID)
        ):
            raise InvariantViolation("blackout.identity.invalid")
        if not isinstance(self.starts_on, date) or not isinstance(self.ends_on, date):
            raise InvariantViolation("blackout.period.invalid")
        if self.ends_on < self.starts_on:
            raise InvariantViolation("blackout.period.invalid")
        absence_types = frozenset(self.absence_types)
        if any(not isinstance(absence_type, AbsenceCode) for absence_type in absence_types):
            raise InvariantViolation("blackout.absence_type.invalid")
        if not isinstance(self.reason_code, str) or not self.reason_code.strip():
            raise InvariantViolation("blackout.reason.invalid")
        object.__setattr__(self, "absence_types", absence_types)

    def intersects(self, period: DateRange) -> bool:
        return self.starts_on <= period.ends_on and period.starts_on <= self.ends_on

    def in_scope(self, unit_path: Sequence[UUID]) -> bool:
        return self.org_unit_id is None or self.org_unit_id in unit_path


@dataclass(frozen=True, slots=True)
class BlackoutResult:
    active: bool
    ids: tuple[UUID, ...]
    matches: tuple[BlackoutPeriod, ...]
    blocks_auto_approve: bool
    allows_exception: bool


def match_blackouts(
    *,
    blackouts: Sequence[BlackoutPeriod],
    period: DateRange,
    absence_type: AbsenceCode,
    unit_path: Sequence[UUID],
) -> BlackoutResult:
    """Return the deterministic set of applicable blackouts for a request."""
    if not isinstance(absence_type, AbsenceCode):
        raise InvariantViolation("blackout.absence_type.invalid")
    matches = tuple(
        sorted(
            (
                blackout
                for blackout in blackouts
                if blackout.intersects(period)
                and blackout.in_scope(unit_path)
                and absence_type in blackout.absence_types
            ),
            key=lambda blackout: str(blackout.id),
        )
    )
    return BlackoutResult(
        active=bool(matches),
        ids=tuple(blackout.id for blackout in matches),
        matches=matches,
        blocks_auto_approve=any(blackout.blocks_auto_approve for blackout in matches),
        allows_exception=all(blackout.allows_exceptions for blackout in matches),
    )
