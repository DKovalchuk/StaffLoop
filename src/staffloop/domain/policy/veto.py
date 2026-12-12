"""Veto-window evaluation (SPEC/15 section 10).

The veto is a human override of a machine auto-approval, not a policy rule. The engine
records an open window in the trace; this module decides whether a later veto attempt is
authorised inside that window. All instants arrive from ``Clock.now()``; the module never
reads the wall clock. At exactly ``veto_until`` the window is closed; at exactly the local
start of the leave a veto is refused because the absence has started.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from staffloop.domain.policy.document import VetoPolicy
from staffloop.domain.policy.errors import PolicyValidationError

CHISINAU: ZoneInfo = ZoneInfo("Europe/Chisinau")
VETO_WINDOW_HOURS = 24
ELIGIBLE_VETO_ROLES = frozenset({"manager", "director"})


class VetoState(StrEnum):
    NOT_ELIGIBLE = "not_eligible"
    OPEN = "open"
    CLOSED = "closed"
    VETOED = "vetoed"


class VetoCode(StrEnum):
    ALLOWED = "ALLOWED"
    VETO_WINDOW_CLOSED = "VETO_WINDOW_CLOSED"
    VETO_AFTER_START = "VETO_AFTER_START"
    VETO_NOT_AUTHORIZED = "VETO_NOT_AUTHORIZED"
    VETO_REASON_REQUIRED = "VETO_REASON_REQUIRED"
    VETO_ALREADY_RECORDED = "VETO_ALREADY_RECORDED"


@dataclass(frozen=True, slots=True)
class VetoWindow:
    eligible: bool
    window_hours: int
    veto_until: datetime | None
    state: VetoState
    vetoed_by: str | None = None
    reason: str | None = None

    def to_payload(self) -> dict[str, object]:
        return {
            "eligible": self.eligible,
            "window_hours": self.window_hours,
            "veto_until": self.veto_until.isoformat() if self.veto_until else None,
            "state": self.state.value,
            "vetoed_by": self.vetoed_by,
            "reason": self.reason,
        }


def start_guard(starts_on: date) -> datetime:
    """Local midnight of the first leave day, as a timezone-aware instant."""
    return datetime.combine(starts_on, time.min, tzinfo=CHISINAU)


def build_veto_window(
    *,
    eligible: bool,
    decided_at: datetime,
    starts_on: date,
    window_hours: int = VETO_WINDOW_HOURS,
) -> VetoWindow:
    """Compute the window recorded in the DecisionTrace at evaluation time."""
    _require_aware(decided_at)
    if not eligible:
        return VetoWindow(
            eligible=False,
            window_hours=window_hours,
            veto_until=None,
            state=VetoState.NOT_ELIGIBLE,
        )
    veto_until = decided_at + timedelta(hours=window_hours)
    state = (
        VetoState.OPEN
        if decided_at < start_guard(starts_on) and window_hours > 0
        else VetoState.CLOSED
    )
    return VetoWindow(
        eligible=True,
        window_hours=window_hours,
        veto_until=veto_until,
        state=state,
    )


@dataclass(frozen=True, slots=True)
class ExistingVeto:
    actor_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class VetoAttempt:
    """One manager/director veto attempt against an auto-approved request."""

    decided_at: datetime
    now: datetime
    starts_on: date
    status: str
    actor_employee_id: str
    actor_role: str
    requester_employee_id: str
    assigned_approver_ids: tuple[str, ...]
    reason: str | None
    existing: ExistingVeto | None = None

    def __post_init__(self) -> None:
        _require_aware(self.decided_at)
        _require_aware(self.now)


@dataclass(frozen=True, slots=True)
class VetoDecision:
    allowed: bool
    code: VetoCode
    veto_until: datetime
    idempotent: bool = False


def evaluate_veto(
    attempt: VetoAttempt,
    *,
    config: VetoPolicy | None = None,
    window_hours: int = VETO_WINDOW_HOURS,
    eligible_roles: frozenset[str] = ELIGIBLE_VETO_ROLES,
    eligible_statuses: frozenset[str] = frozenset({"auto_approved", "materialized"}),
    reason_required: bool = True,
) -> VetoDecision:
    """Authorise or refuse a veto, in the order fixed by SPEC/15 section 10.3.

    ``config`` is the immutable veto policy of the selected version; explicit keyword
    arguments remain for focused unit tests and default to the SPEC/15 section 10.2 values.
    """
    if config is not None:
        if not config.enabled:
            return VetoDecision(
                allowed=False,
                code=VetoCode.VETO_NOT_AUTHORIZED,
                veto_until=attempt.decided_at,
            )
        window_hours = config.window_hours
        eligible_roles = config.eligible_roles
        eligible_statuses = config.eligible_statuses
        reason_required = config.reason_required
    veto_until = attempt.decided_at + timedelta(hours=window_hours)
    eligible_status = attempt.status in eligible_statuses
    authorized = (
        eligible_status
        and attempt.actor_role in eligible_roles
        and attempt.actor_employee_id != attempt.requester_employee_id
        and attempt.actor_employee_id in attempt.assigned_approver_ids
    )
    if not authorized:
        return VetoDecision(allowed=False, code=VetoCode.VETO_NOT_AUTHORIZED, veto_until=veto_until)
    if attempt.existing is not None:
        if (
            attempt.existing.actor_id == attempt.actor_employee_id
            and attempt.existing.reason == attempt.reason
        ):
            return VetoDecision(
                allowed=True,
                code=VetoCode.ALLOWED,
                veto_until=veto_until,
                idempotent=True,
            )
        return VetoDecision(
            allowed=False, code=VetoCode.VETO_ALREADY_RECORDED, veto_until=veto_until
        )
    if reason_required and not attempt.reason:
        return VetoDecision(
            allowed=False, code=VetoCode.VETO_REASON_REQUIRED, veto_until=veto_until
        )
    if attempt.now >= veto_until:
        return VetoDecision(allowed=False, code=VetoCode.VETO_WINDOW_CLOSED, veto_until=veto_until)
    if attempt.now >= start_guard(attempt.starts_on):
        return VetoDecision(allowed=False, code=VetoCode.VETO_AFTER_START, veto_until=veto_until)
    return VetoDecision(allowed=True, code=VetoCode.ALLOWED, veto_until=veto_until)


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise PolicyValidationError("veto.timestamp.naive")
