"""Absence aggregate: planned/active/completed/cancelled periods.

Overlap detection needs another aggregate's absences and belongs to an application/domain
service with loaded facts; the aggregate itself validates dates and counts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id


class AbsenceStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


def _count(value: object, field_name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation("absence.count.invalid", details={"field": field_name}) from exc
    if not parsed.is_finite() or parsed < 0:
        raise InvariantViolation("absence.count.invalid", details={"field": field_name})
    return parsed


@dataclass(eq=False, kw_only=True)
class Absence(AggregateRoot[UUID]):
    """One planned or recorded absence period."""

    organization_id: UUID
    employee_id: UUID
    absence_type_id: UUID
    status: AbsenceStatus
    starts_on: date
    ends_on: date
    unit: AbsenceUnit
    days_count: Decimal
    working_days_count: Decimal = Decimal("0")
    hours_count: Decimal = Decimal("0")
    request_id: UUID | None = None
    document_id: UUID | None = None
    coverage_alert: bool = False
    pay_split: dict[str, object] | None = None
    coverage_snapshot: dict[str, object] | None = None
    recorded_by_user_id: UUID | None = None
    recorded_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.ends_on < self.starts_on:
            raise InvariantViolation("absence.period.invalid")
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("absence.unit.invalid")
        object.__setattr__(self, "days_count", _count(self.days_count, "days_count"))
        object.__setattr__(
            self, "working_days_count", _count(self.working_days_count, "working_days_count")
        )
        object.__setattr__(self, "hours_count", _count(self.hours_count, "hours_count"))
        if self.pay_split is not None:
            object.__setattr__(self, "pay_split", dict(self.pay_split))
        if self.coverage_snapshot is not None:
            object.__setattr__(self, "coverage_snapshot", dict(self.coverage_snapshot))
        if not any((self.days_count, self.working_days_count, self.hours_count)):
            raise InvariantViolation("absence.count.zero")
        if self.unit is AbsenceUnit.WORKING_DAYS and self.days_count != self.working_days_count:
            raise InvariantViolation("absence.working_days.mismatch")
        if self.unit is AbsenceUnit.HOURS and self.hours_count <= 0:
            raise InvariantViolation("absence.hours.required")

    @classmethod
    def plan(
        cls,
        *,
        absence_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        absence_type_id: UUID,
        starts_on: date,
        ends_on: date,
        unit: AbsenceUnit,
        days_count: object,
        now: datetime,
        working_days_count: object = Decimal("0"),
        hours_count: object = Decimal("0"),
        request_id: UUID | None = None,
        document_id: UUID | None = None,
        coverage_alert: bool = False,
        pay_split: dict[str, object] | None = None,
        coverage_snapshot: dict[str, object] | None = None,
        recorded_by_user_id: UUID | None = None,
        recorded_at: datetime | None = None,
    ) -> Absence:
        """Create a planned absence and record ``absence.planned``."""
        cls._require_aware(now)
        absence = cls(
            id=absence_id,
            organization_id=organization_id,
            employee_id=employee_id,
            absence_type_id=absence_type_id,
            status=AbsenceStatus.PLANNED,
            starts_on=starts_on,
            ends_on=ends_on,
            unit=unit,
            days_count=_count(days_count, "days_count"),
            working_days_count=_count(working_days_count, "working_days_count"),
            hours_count=_count(hours_count, "hours_count"),
            request_id=request_id,
            document_id=document_id,
            coverage_alert=coverage_alert,
            pay_split=pay_split,
            coverage_snapshot=coverage_snapshot,
            recorded_by_user_id=recorded_by_user_id,
            recorded_at=recorded_at,
        )
        absence._record(
            "absence.planned",
            now,
            starts_on=absence.starts_on.isoformat(),
            ends_on=absence.ends_on.isoformat(),
            unit=absence.unit.value,
            days_count=str(absence.days_count),
            request_id=str(absence.request_id) if absence.request_id else None,
            coverage_alert=absence.coverage_alert,
        )
        if absence.coverage_alert:
            absence._record(
                "absence.coverage_alert_raised",
                now,
                starts_on=absence.starts_on.isoformat(),
                ends_on=absence.ends_on.isoformat(),
            )
        return absence

    def activate(self, *, now: datetime, today: date) -> None:
        """Activate on a business-local date inside the period (``Clock.today()``)."""
        self._require_aware(now)
        self._require(AbsenceStatus.PLANNED, "absence.activate")
        if not self.starts_on <= today <= self.ends_on:
            raise InvalidTransition(
                "absence.activate.outside_period",
                details={
                    "starts_on": self.starts_on.isoformat(),
                    "ends_on": self.ends_on.isoformat(),
                },
            )
        self.status = AbsenceStatus.ACTIVE
        self._record("absence.activated", now, **self._period_payload())

    def complete(self, *, now: datetime, today: date) -> None:
        """Complete after the business-local end date."""
        self._require_aware(now)
        self._require(AbsenceStatus.ACTIVE, "absence.complete")
        if today <= self.ends_on:
            raise InvalidTransition(
                "absence.complete.before_end",
                details={"ends_on": self.ends_on.isoformat()},
            )
        self.status = AbsenceStatus.COMPLETED
        self._record("absence.completed", now, **self._period_payload())

    def cancel(self, *, now: datetime, reason: str | None = None) -> None:
        """Cancel a planned/active absence; active cancellation needs an audit reason."""
        self._require_aware(now)
        if self.status is AbsenceStatus.CANCELLED:
            return
        self._require({AbsenceStatus.PLANNED, AbsenceStatus.ACTIVE}, "absence.cancel")
        if self.status is AbsenceStatus.ACTIVE and not (reason and reason.strip()):
            raise InvariantViolation("absence.cancel.reason_required")
        self.status = AbsenceStatus.CANCELLED
        self._record("absence.cancelled", now, **self._period_payload(), reason=reason)

    def _period_payload(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "starts_on": self.starts_on.isoformat(),
            "ends_on": self.ends_on.isoformat(),
            "request_id": str(self.request_id) if self.request_id else None,
        }

    def _require(self, allowed: AbsenceStatus | set[AbsenceStatus], code: str) -> None:
        allowed_set = allowed if isinstance(allowed, set) else {allowed}
        if self.status not in allowed_set:
            raise InvalidTransition(code, details={"status": self.status.value})

    @staticmethod
    def _require_aware(now: datetime) -> None:
        if now.tzinfo is None:
            raise InvariantViolation("absence.instant.naive")

    def _record(self, event_type: str, now: datetime, **payload: object) -> None:
        self._require_aware(now)
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="absence",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=dict(payload),
            )
        )

    @classmethod
    def reconstitute(cls, **values: object) -> Absence:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
