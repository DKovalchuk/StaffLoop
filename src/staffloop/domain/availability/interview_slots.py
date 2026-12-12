"""Interview slot search across a hiring panel (SPEC/14 §10, §11.2, §13.8-§13.10).

The module is a pure domain service. It consumes the schedule versions, holiday calendar and
busy intervals the caller passes in, and never reads the clock, a repository or configuration.
Instants are normalised to UTC; local wall-clock arithmetic uses ``Europe/Chisinau``.

Work windows are derived, never persisted (SPEC/14 §4.1-§4.3):

- ``weekly`` with a full day (``daily_hours >= 8``): 09:00-13:00 and 14:00-18:00 local, the
  §4.1 standard window; the 13:00-14:00 lunch is the gap between the two windows.
- ``weekly`` part time (``daily_hours < 8``) and ``hourly``: 09:00 to 09:00 + ``daily_hours``.
- ``rotation_2_2``: 08:00-20:00 local with a break that starts at 12:00 and lasts
  ``break_minutes``: 08:00-12:00 and 12:00 + break to 20:00. A zero break leaves one
  08:00-20:00 window; a break that reaches the end of the shift leaves only the morning one.

A request is bounded by §10.1: 1..5 panel members, a window of at most 60 days, a 15..240
minute duration, a 1..60 minute granularity, a non-negative buffer and 1..3 results (AV-10).
The holiday calendar must cover the whole window; a window that crosses 31 December fails
with ``calendar.scope.invalid`` and is split by the caller (§13.10).
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import (
    BUSINESS_TIMEZONE,
    ScheduleKind,
    WorkSchedule,
    resolve_schedule,
)
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

MAX_PANEL_MEMBERS = 5
MAX_WINDOW_DAYS = 60
MIN_DURATION_MINUTES = 15
MAX_DURATION_MINUTES = 240
MIN_GRANULARITY_MINUTES = 1
MAX_GRANULARITY_MINUTES = 60
MAX_RESULTS = 3

REASON_EARLIEST_FREE = "earliest_free"
REASON_NEXT_DISTINCT_DATE = "next_distinct_date"
REASON_ADDITIONAL_SAME_DATE = "additional_same_date"

_MINUTES_PER_HOUR = 60
_MINUTES_PER_HOUR_DECIMAL = Decimal(60)
_MINUTES_PER_DAY = 24 * 60
_FULL_DAY_HOURS = Decimal(8)
_WEEKLY_DAY_START_MINUTES = 9 * 60
_WEEKLY_LUNCH_START_MINUTES = 13 * 60
_WEEKLY_LUNCH_END_MINUTES = 14 * 60
_WEEKLY_DAY_END_MINUTES = 18 * 60
_ROTATION_START_MINUTES = 8 * 60
_ROTATION_BREAK_START_MINUTES = 12 * 60
_ROTATION_END_MINUTES = 20 * 60
_MAX_DST_GAP_MINUTES = 120

_SCHEDULE_NOT_EFFECTIVE_CODE = "schedule.not_effective"
_NONEXISTENT_LOCAL_CODE = "interview_slots.time.nonexistent"

_ZONE = ZoneInfo(BUSINESS_TIMEZONE)

_Interval = tuple[datetime, datetime]


class BusyKind(StrEnum):
    """Canonical busy-interval kinds from SPEC/14 §3.7."""

    INTERVIEW = "interview"
    ABSENCE = "absence"
    OTHER = "other"


def _aware_utc(value: object, code: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolation(code)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewPanelMember:
    """One panel member with the schedule versions the engine may resolve."""

    employee_id: UUID
    schedules: tuple[WorkSchedule, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.employee_id, UUID):
            raise InvariantViolation("interview_slots.panel.invalid")
        schedules = tuple(self.schedules)
        if any(not isinstance(schedule, WorkSchedule) for schedule in schedules):
            raise InvariantViolation(
                "interview_slots.panel.invalid",
                details={"employee_id": str(self.employee_id)},
            )
        object.__setattr__(self, "schedules", schedules)


@dataclass(frozen=True, slots=True, kw_only=True)
class BusyInterval:
    """An existing interval that blocks panel availability (SPEC/14 §3.7).

    ``starts_at`` and ``ends_at`` are aware datetimes; they are normalised to UTC so every
    later comparison is instant based. The interval is inclusive-start and exclusive-end.
    """

    employee_id: UUID
    starts_at: datetime
    ends_at: datetime
    kind: BusyKind = BusyKind.OTHER

    def __post_init__(self) -> None:
        if not isinstance(self.employee_id, UUID):
            raise InvariantViolation("interview_slots.busy_interval.invalid")
        if not isinstance(self.kind, BusyKind):
            raise InvariantViolation("interview_slots.busy_interval.kind_invalid")
        starts_at = _aware_utc(self.starts_at, "interview_slots.busy_interval.naive")
        ends_at = _aware_utc(self.ends_at, "interview_slots.busy_interval.naive")
        if ends_at <= starts_at:
            raise InvariantViolation(
                "interview_slots.busy_interval.invalid",
                details={
                    "employee_id": str(self.employee_id),
                    "starts_at": starts_at.isoformat(),
                    "ends_at": ends_at.isoformat(),
                },
            )
        object.__setattr__(self, "starts_at", starts_at)
        object.__setattr__(self, "ends_at", ends_at)


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewSlot:
    """One ranked slot; ``rank`` is 1-based and ``reason_code`` is stable for the UI."""

    start_at: datetime
    end_at: datetime
    rank: int
    panel_load: int
    panel_ids: tuple[UUID, ...]
    reason_code: str

    def __post_init__(self) -> None:
        start_at = _aware_utc(self.start_at, "interview_slots.slot.invalid")
        end_at = _aware_utc(self.end_at, "interview_slots.slot.invalid")
        if end_at <= start_at:
            raise InvariantViolation("interview_slots.slot.range_invalid")
        if not isinstance(self.rank, int) or self.rank < 1:
            raise InvariantViolation("interview_slots.slot.rank_invalid")
        if not isinstance(self.panel_load, int) or self.panel_load < 0:
            raise InvariantViolation("interview_slots.slot.panel_load_invalid")
        panel_ids = tuple(self.panel_ids)
        if not panel_ids or any(not isinstance(panel_id, UUID) for panel_id in panel_ids):
            raise InvariantViolation("interview_slots.slot.panel_invalid")
        if len(set(panel_ids)) != len(panel_ids):
            raise InvariantViolation("interview_slots.slot.panel_invalid")
        if not isinstance(self.reason_code, str) or not self.reason_code:
            raise InvariantViolation("interview_slots.slot.reason_invalid")
        object.__setattr__(self, "start_at", start_at)
        object.__setattr__(self, "end_at", end_at)
        object.__setattr__(self, "panel_ids", tuple(sorted(panel_ids)))


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewSlotResult:
    """Ranked slots plus the completeness and distinct-date flags of SPEC/14 §10.4."""

    slots: tuple[InterviewSlot, ...]
    complete: bool
    distinct_dates: bool

    def __post_init__(self) -> None:
        slots = tuple(self.slots)
        if any(not isinstance(slot, InterviewSlot) for slot in slots):
            raise InvariantViolation("interview_slots.result.invalid")
        if not isinstance(self.complete, bool) or not isinstance(self.distinct_dates, bool):
            raise InvariantViolation("interview_slots.result.invalid")
        object.__setattr__(self, "slots", slots)


@dataclass(frozen=True, slots=True, kw_only=True)
class InterviewSlotRequest:
    """A validated interview slot search request (SPEC/14 §10.1)."""

    panel: tuple[InterviewPanelMember, ...]
    window: DateRange
    duration_minutes: int = 60
    granularity_minutes: int = 15
    buffer_minutes: int = 15
    candidate_windows: tuple[tuple[time, time], ...] = ((time(9, 0), time(18, 0)),)
    max_results: int = 3
    distinct_dates: bool = True

    def __post_init__(self) -> None:
        panel = tuple(self.panel)
        if not 1 <= len(panel) <= MAX_PANEL_MEMBERS:
            raise InvariantViolation(
                "interview_slots.panel.size_invalid", details={"size": len(panel)}
            )
        if any(not isinstance(member, InterviewPanelMember) for member in panel):
            raise InvariantViolation("interview_slots.panel.invalid")
        employee_ids = [member.employee_id for member in panel]
        if len(set(employee_ids)) != len(employee_ids):
            raise InvariantViolation("interview_slots.panel.duplicate")
        if not isinstance(self.window, DateRange):
            raise InvariantViolation("interview_slots.window.invalid")
        if self.window.days > MAX_WINDOW_DAYS:
            raise InvariantViolation(
                "interview_slots.window.too_long",
                details={"days": self.window.days, "max_days": MAX_WINDOW_DAYS},
            )
        if not isinstance(self.duration_minutes, int) or not (
            MIN_DURATION_MINUTES <= self.duration_minutes <= MAX_DURATION_MINUTES
        ):
            raise InvariantViolation(
                "interview_slots.duration.invalid",
                details={"duration_minutes": str(self.duration_minutes)},
            )
        if not isinstance(self.granularity_minutes, int) or not (
            MIN_GRANULARITY_MINUTES <= self.granularity_minutes <= MAX_GRANULARITY_MINUTES
        ):
            raise InvariantViolation(
                "interview_slots.granularity.invalid",
                details={"granularity_minutes": str(self.granularity_minutes)},
            )
        if not isinstance(self.buffer_minutes, int) or self.buffer_minutes < 0:
            raise InvariantViolation(
                "interview_slots.buffer.invalid", details={"buffer_minutes": self.buffer_minutes}
            )
        if not isinstance(self.max_results, int) or not 1 <= self.max_results <= MAX_RESULTS:
            raise InvariantViolation(
                "interview_slots.max_results.invalid", details={"max_results": self.max_results}
            )
        if not isinstance(self.distinct_dates, bool):
            raise InvariantViolation("interview_slots.distinct_dates.invalid")
        candidate_windows = tuple(self.candidate_windows) or ((time(9, 0), time(18, 0)),)
        for candidate_window in candidate_windows:
            if (
                not isinstance(candidate_window, tuple)
                or len(candidate_window) != 2
                or not isinstance(candidate_window[0], time)
                or not isinstance(candidate_window[1], time)
            ):
                raise InvariantViolation("interview_slots.candidate_windows.invalid")
            if candidate_window[0].tzinfo is not None or candidate_window[1].tzinfo is not None:
                raise InvariantViolation(
                    "interview_slots.candidate_window.invalid",
                    details={"reason": "timezone_required_local"},
                )
            if candidate_window[0] >= candidate_window[1]:
                raise InvariantViolation(
                    "interview_slots.candidate_window.invalid",
                    details={
                        "starts_at": candidate_window[0].isoformat(),
                        "ends_at": candidate_window[1].isoformat(),
                    },
                )
        object.__setattr__(self, "panel", panel)
        object.__setattr__(self, "candidate_windows", candidate_windows)


def local_to_utc(day: date, at: time) -> datetime:
    """Convert a ``Europe/Chisinau`` wall-clock time to UTC using fold 0.

    SPEC/14 §2.1 and §13.8: a local time skipped by the spring-forward gap does not exist, so
    it raises ``interview_slots.time.nonexistent``. An ambiguous fall-back time is emitted
    once at fold 0 (the first, EEST occurrence); fold 1 is never produced.
    """
    if not isinstance(day, date) or isinstance(day, datetime):
        raise InvariantViolation("interview_slots.date.invalid")
    if not isinstance(at, time) or at.tzinfo is not None:
        raise InvariantViolation("interview_slots.time.invalid")
    local = datetime(
        day.year,
        day.month,
        day.day,
        at.hour,
        at.minute,
        at.second,
        at.microsecond,
        tzinfo=_ZONE,
        fold=0,
    )
    utc = local.astimezone(UTC)
    if utc.astimezone(_ZONE).replace(tzinfo=None) != local.replace(tzinfo=None):
        raise InvariantViolation(
            _NONEXISTENT_LOCAL_CODE,
            details={"date": day.isoformat(), "time": at.isoformat()},
        )
    return utc


def work_windows_for(schedule: WorkSchedule) -> tuple[tuple[time, time], ...]:
    """Derive the local interview windows for one schedule version (SPEC/14 §4.1-§4.3).

    The windows are never persisted. A full ``weekly`` day uses the 09:00-13:00 and
    14:00-18:00 standard window; a shorter weekly or ``hourly`` day runs 09:00 to
    09:00 + ``daily_hours``; a 2/2 rotation runs 08:00-20:00 minus the configured break.
    """
    if not isinstance(schedule, WorkSchedule):
        raise InvariantViolation("interview_slots.schedule.invalid")

    if schedule.kind is ScheduleKind.WEEKLY:
        if schedule.daily_hours >= _FULL_DAY_HOURS:
            return (
                (
                    _minutes_to_time(_WEEKLY_DAY_START_MINUTES),
                    _minutes_to_time(_WEEKLY_LUNCH_START_MINUTES),
                ),
                (
                    _minutes_to_time(_WEEKLY_LUNCH_END_MINUTES),
                    _minutes_to_time(_WEEKLY_DAY_END_MINUTES),
                ),
            )
        end_minutes = _WEEKLY_DAY_START_MINUTES + _daily_minutes(schedule)
        _require_day_window(end_minutes, schedule)
        return ((_minutes_to_time(_WEEKLY_DAY_START_MINUTES), _minutes_to_time(end_minutes)),)

    if schedule.kind is ScheduleKind.HOURLY:
        end_minutes = _WEEKLY_DAY_START_MINUTES + _daily_minutes(schedule)
        _require_day_window(end_minutes, schedule)
        return ((_minutes_to_time(_WEEKLY_DAY_START_MINUTES), _minutes_to_time(end_minutes)),)

    if schedule.kind is ScheduleKind.ROTATION_2_2:
        return _rotation_windows(schedule)

    raise InvariantViolation(
        "interview_slots.schedule.invalid", details={"kind": str(schedule.kind)}
    )


def find_interview_slots(
    request: InterviewSlotRequest,
    *,
    busy: tuple[BusyInterval, ...],
    calendar: HolidayCalendar,
) -> InterviewSlotResult:
    """Return up to ``request.max_results`` ranked interview slots (SPEC/14 §10.2-§10.4).

    For each panel member and local date the schedule version is resolved; a missing version
    or a non-working day makes the member unavailable that day (§13.10). Member free
    intervals are the derived work windows minus busy intervals expanded by the buffer, and
    are intersected across the panel and with the candidate availability windows. Slots are
    enumerated on the local wall clock, deduplicated by ``(start, end, sorted(panel_ids))``
    and ranked by start instant, panel load and panel id.
    """
    if not isinstance(calendar, HolidayCalendar):
        raise InvariantViolation("interview_slots.calendar.invalid")
    busy_intervals = tuple(busy)
    if any(not isinstance(interval, BusyInterval) for interval in busy_intervals):
        raise InvariantViolation("interview_slots.busy.invalid")
    calendar.guard_scope(request.window)

    panel_ids = tuple(sorted(member.employee_id for member in request.panel))
    panel_id_set = frozenset(panel_ids)
    interview_busy = tuple(
        interval
        for interval in busy_intervals
        if interval.kind is BusyKind.INTERVIEW and interval.employee_id in panel_id_set
    )
    duration = timedelta(minutes=request.duration_minutes)
    step = timedelta(minutes=request.granularity_minutes)

    candidates: dict[tuple[datetime, datetime, tuple[UUID, ...]], _Candidate] = {}
    for day in request.window:
        panel_load = _panel_load_for_day(day, interview_busy)
        member_free = _panel_free_intervals(request, day, busy_intervals, calendar)
        if not member_free:
            continue
        available = _intersect_intervals(
            member_free, _candidate_intervals(day, request.candidate_windows)
        )
        for interval_start, interval_end in available:
            for start_at in _slot_starts(interval_start, interval_end, duration, step):
                end_at = start_at + duration
                key = (start_at, end_at, panel_ids)
                candidates.setdefault(
                    key,
                    _Candidate(
                        start_at=start_at,
                        end_at=end_at,
                        local_date=day,
                        panel_load=panel_load,
                        panel_ids=panel_ids,
                    ),
                )

    ordered = sorted(candidates.values(), key=_candidate_sort_key)
    selection = _select(
        ordered,
        max_results=request.max_results,
        distinct_dates=request.distinct_dates,
    )
    ranked = sorted(selection.chosen, key=lambda item: _candidate_sort_key(item[0]))
    slots = tuple(
        InterviewSlot(
            start_at=candidate.start_at,
            end_at=candidate.end_at,
            rank=rank,
            panel_load=candidate.panel_load,
            panel_ids=candidate.panel_ids,
            reason_code=reason_code,
        )
        for rank, (candidate, reason_code) in enumerate(ranked, start=1)
    )
    return InterviewSlotResult(
        slots=slots,
        complete=len(slots) >= request.max_results,
        distinct_dates=request.distinct_dates and not selection.relaxed,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class _Candidate:
    start_at: datetime
    end_at: datetime
    local_date: date
    panel_load: int
    panel_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class _Selection:
    chosen: tuple[tuple[_Candidate, str], ...]
    relaxed: bool


def _candidate_sort_key(candidate: _Candidate) -> tuple[datetime, int, tuple[str, ...]]:
    """The §10.4 total order: start instant, panel load, then sorted panel ids."""
    return (
        candidate.start_at,
        candidate.panel_load,
        tuple(str(panel_id) for panel_id in candidate.panel_ids),
    )


def _select(
    ordered: Sequence[_Candidate],
    *,
    max_results: int,
    distinct_dates: bool,
) -> _Selection:
    if not distinct_dates:
        chosen: list[tuple[_Candidate, str]] = []
        for candidate in ordered[:max_results]:
            reason = REASON_EARLIEST_FREE if not chosen else REASON_ADDITIONAL_SAME_DATE
            chosen.append((candidate, reason))
        return _Selection(chosen=tuple(chosen), relaxed=False)

    chosen = []
    seen_dates: set[date] = set()
    for candidate in ordered:
        if candidate.local_date in seen_dates:
            continue
        seen_dates.add(candidate.local_date)
        reason = REASON_EARLIEST_FREE if not chosen else REASON_NEXT_DISTINCT_DATE
        chosen.append((candidate, reason))
        if len(chosen) >= max_results:
            break
    if len(chosen) >= max_results:
        return _Selection(chosen=tuple(chosen), relaxed=False)

    taken = {(candidate.start_at, candidate.end_at) for candidate, _ in chosen}
    relaxed = False
    for candidate in ordered:
        key = (candidate.start_at, candidate.end_at)
        if key in taken:
            continue
        chosen.append((candidate, REASON_ADDITIONAL_SAME_DATE))
        taken.add(key)
        relaxed = True
        if len(chosen) >= max_results:
            break
    return _Selection(chosen=tuple(chosen), relaxed=relaxed)


def _panel_load_for_day(day: date, interview_busy: Sequence[BusyInterval]) -> int:
    day_start = local_to_utc(day, time(0, 0))
    day_end = local_to_utc(day + timedelta(days=1), time(0, 0))
    return sum(
        1
        for interval in interview_busy
        if interval.starts_at < day_end and interval.ends_at > day_start
    )


def _panel_free_intervals(
    request: InterviewSlotRequest,
    day: date,
    busy: Sequence[BusyInterval],
    calendar: HolidayCalendar,
) -> tuple[_Interval, ...]:
    free_by_member: list[tuple[_Interval, ...]] = []
    for member in request.panel:
        free = _member_free_intervals(
            member,
            day,
            busy,
            request.buffer_minutes,
            calendar,
        )
        if not free:
            return ()
        free_by_member.append(free)
    intersection = free_by_member[0]
    for free in free_by_member[1:]:
        intersection = _intersect_intervals(intersection, free)
        if not intersection:
            return ()
    return intersection


def _member_free_intervals(
    member: InterviewPanelMember,
    day: date,
    busy: Sequence[BusyInterval],
    buffer_minutes: int,
    calendar: HolidayCalendar,
) -> tuple[_Interval, ...] | None:
    try:
        schedule = resolve_schedule(member.schedules, day)
    except InvariantViolation as error:
        if error.code == _SCHEDULE_NOT_EFFECTIVE_CODE:
            return None
        raise
    if not calendar.is_working_day(day, schedule):
        return None

    buffer = timedelta(minutes=buffer_minutes)
    cuts = sorted(
        (
            (interval.starts_at - buffer, interval.ends_at + buffer)
            for interval in busy
            if interval.employee_id == member.employee_id
        ),
        key=lambda cut: (cut[0], cut[1]),
    )
    free: list[_Interval] = []
    for window_start, window_end in work_windows_for(schedule):
        pieces: list[_Interval] = [(local_to_utc(day, window_start), local_to_utc(day, window_end))]
        for cut_start, cut_end in cuts:
            pieces = [
                piece for current in pieces for piece in _subtract(current, cut_start, cut_end)
            ]
            if not pieces:
                break
        free.extend(pieces)
    free.sort(key=lambda interval: (interval[0], interval[1]))
    return tuple(free)


def _subtract(interval: _Interval, cut_start: datetime, cut_end: datetime) -> tuple[_Interval, ...]:
    start, end = interval
    if cut_end <= start or cut_start >= end:
        return (interval,)
    pieces: list[_Interval] = []
    if cut_start > start:
        pieces.append((start, cut_start))
    if cut_end < end:
        pieces.append((cut_end, end))
    return tuple(pieces)


def _intersect_intervals(
    left: Sequence[_Interval], right: Sequence[_Interval]
) -> tuple[_Interval, ...]:
    intersection: list[_Interval] = []
    left_index = 0
    right_index = 0
    while left_index < len(left) and right_index < len(right):
        start = max(left[left_index][0], right[right_index][0])
        end = min(left[left_index][1], right[right_index][1])
        if start < end:
            intersection.append((start, end))
        if left[left_index][1] <= right[right_index][1]:
            left_index += 1
        else:
            right_index += 1
    return tuple(intersection)


def _candidate_intervals(day: date, windows: Sequence[tuple[time, time]]) -> tuple[_Interval, ...]:
    intervals = sorted(
        (_local_instant(day, window_start), _local_instant(day, window_end))
        for window_start, window_end in windows
    )
    merged: list[_Interval] = []
    for start, end in intervals:
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _local_instant(day: date, at: time) -> datetime:
    """Local boundary to UTC; a wall time inside the DST gap moves to the first real one."""
    try:
        return local_to_utc(day, at)
    except InvariantViolation as error:
        if error.code != _NONEXISTENT_LOCAL_CODE:
            raise
    minutes = at.hour * _MINUTES_PER_HOUR + at.minute + 1
    limit = min(minutes + _MAX_DST_GAP_MINUTES, _MINUTES_PER_DAY)
    while minutes < limit:
        candidate = time(minutes // 60, minutes % 60, at.second, at.microsecond)
        try:
            return local_to_utc(day, candidate)
        except InvariantViolation as error:
            if error.code != _NONEXISTENT_LOCAL_CODE:
                raise
            minutes += 1
    raise InvariantViolation(
        _NONEXISTENT_LOCAL_CODE, details={"date": day.isoformat(), "time": at.isoformat()}
    )


def _slot_starts(
    interval_start: datetime,
    interval_end: datetime,
    duration: timedelta,
    step: timedelta,
) -> Iterator[datetime]:
    """Enumerate local wall-clock starts that fit entirely inside one free interval."""
    local_start = interval_start.astimezone(_ZONE).replace(tzinfo=None)
    local_end = interval_end.astimezone(_ZONE).replace(tzinfo=None)
    current = local_start
    while current + duration <= local_end:
        try:
            start_at = local_to_utc(current.date(), current.time())
        except InvariantViolation as error:
            if error.code != _NONEXISTENT_LOCAL_CODE:
                raise
        else:
            if start_at >= interval_start and start_at + duration <= interval_end:
                yield start_at
        current += step


def _daily_minutes(schedule: WorkSchedule) -> int:
    minutes = schedule.daily_hours * _MINUTES_PER_HOUR_DECIMAL
    return int(minutes.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _minutes_to_time(minutes: int) -> time:
    return time(minutes // _MINUTES_PER_HOUR, minutes % _MINUTES_PER_HOUR)


def _require_day_window(end_minutes: int, schedule: WorkSchedule) -> None:
    if end_minutes <= _WEEKLY_DAY_START_MINUTES or end_minutes >= _MINUTES_PER_DAY:
        raise InvariantViolation(
            "interview_slots.schedule.invalid",
            details={"daily_hours": str(schedule.daily_hours)},
        )


def _rotation_windows(schedule: WorkSchedule) -> tuple[tuple[time, time], ...]:
    if schedule.break_minutes == 0:
        return (
            (
                _minutes_to_time(_ROTATION_START_MINUTES),
                _minutes_to_time(_ROTATION_END_MINUTES),
            ),
        )
    break_end = _ROTATION_BREAK_START_MINUTES + schedule.break_minutes
    morning = (
        _minutes_to_time(_ROTATION_START_MINUTES),
        _minutes_to_time(_ROTATION_BREAK_START_MINUTES),
    )
    if break_end >= _ROTATION_END_MINUTES:
        return (morning,)
    return (morning, (_minutes_to_time(break_end), _minutes_to_time(_ROTATION_END_MINUTES)))
