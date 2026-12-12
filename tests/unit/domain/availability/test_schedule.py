"""Schedule patterns, FTE and working-day semantics from SPEC/14 §4 and §13.4–13.5."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.availability.schedule import (
    ScheduleKind,
    WorkSchedule,
    resolve_schedule,
)
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")


def _schedule(**overrides: object) -> WorkSchedule:
    values: dict[str, object] = {
        "id": SCHEDULE_ID,
        "code": "SCH-TEST",
        "kind": ScheduleKind.WEEKLY,
        "timezone": "Europe/Chisinau",
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
        "weekly_hours": Decimal("40"),
        "daily_hours": Decimal("8"),
        "workdays": (1, 2, 3, 4, 5),
        "break_minutes": 60,
        "fte": Decimal("1"),
    }
    values.update(overrides)
    return WorkSchedule(**values)  # type: ignore[arg-type]


def _scheduled_days(schedule: WorkSchedule, start: date, end: date) -> int:
    return sum(1 for day in DateRange(start, end) if schedule.is_scheduled_day(day))


def _scheduled_hours(schedule: WorkSchedule, start: date, end: date) -> Decimal:
    return sum(
        (
            schedule.scheduled_hours_on(day)
            for day in DateRange(start, end)
            if schedule.is_scheduled_day(day)
        ),
        Decimal("0"),
    )


def _calendar_working_days(schedule: WorkSchedule, calendar: object, start: date, end: date) -> int:
    from staffloop.domain.availability.calendar import HolidayCalendar

    assert isinstance(calendar, HolidayCalendar)
    return sum(1 for day in DateRange(start, end) if calendar.is_working_day(day, schedule))


def _calendar_hours(schedule: WorkSchedule, calendar: object, start: date, end: date) -> Decimal:
    from staffloop.domain.availability.calendar import HolidayCalendar

    assert isinstance(calendar, HolidayCalendar)
    return sum(
        (
            schedule.scheduled_hours_on(day)
            for day in DateRange(start, end)
            if calendar.is_working_day(day, schedule)
        ),
        Decimal("0"),
    )


def test_standard_schedule_working_day_and_hour_vectors(
    std_schedule: WorkSchedule, w2_calendar: object
) -> None:
    january = DateRange(date(2026, 1, 1), date(2026, 1, 31))
    april = DateRange(date(2026, 4, 1), date(2026, 4, 30))

    assert (
        _calendar_working_days(std_schedule, w2_calendar, january.starts_on, january.ends_on) == 19
    )
    assert _calendar_hours(
        std_schedule, w2_calendar, january.starts_on, january.ends_on
    ) == Decimal("152")
    assert _calendar_working_days(std_schedule, w2_calendar, april.starts_on, april.ends_on) == 20
    assert _calendar_hours(std_schedule, w2_calendar, april.starts_on, april.ends_on) == Decimal(
        "160"
    )


def test_hourly_schedule_charges_four_hours_per_working_day(
    hourly_schedule: WorkSchedule, w2_calendar: object
) -> None:
    start, end = date(2026, 1, 1), date(2026, 1, 31)

    assert _calendar_working_days(hourly_schedule, w2_calendar, start, end) == 19
    assert _calendar_hours(hourly_schedule, w2_calendar, start, end) == Decimal("76")


def test_rotation_schedule_counts_on_duty_weekends(rotation_schedule: WorkSchedule) -> None:
    # §13.4 counts the 16 on-duty days of January, including 1 January. Whether a public
    # holiday is chargeable is a calendar question covered by test_duration; this test isolates
    # the rotation pattern.
    assert _scheduled_days(rotation_schedule, date(2026, 1, 1), date(2026, 1, 31)) == 16
    assert _scheduled_hours(rotation_schedule, date(2026, 1, 1), date(2026, 1, 31)) == Decimal(
        "192"
    )
    assert _scheduled_days(rotation_schedule, date(2026, 3, 16), date(2026, 3, 22)) == 3
    assert _scheduled_hours(rotation_schedule, date(2026, 3, 16), date(2026, 3, 22)) == Decimal(
        "36"
    )


@pytest.mark.parametrize(
    ("day", "on_duty"),
    [
        (date(2026, 1, 5), True),
        (date(2026, 1, 6), True),
        (date(2026, 1, 7), False),
        (date(2026, 1, 8), False),
        (date(2026, 1, 9), True),
    ],
)
def test_rotation_cycle_indices_around_the_anchor(
    rotation_schedule: WorkSchedule, day: date, on_duty: bool
) -> None:
    assert rotation_schedule.is_on_duty(day) is on_duty


@pytest.mark.parametrize(
    ("day", "on_duty"),
    [
        (date(2026, 1, 4), False),
        (date(2026, 1, 3), False),
        (date(2026, 1, 2), True),
        (date(2026, 1, 1), True),
    ],
)
def test_rotation_cycle_before_the_anchor_uses_floor_modulo(
    rotation_schedule: WorkSchedule, day: date, on_duty: bool
) -> None:
    assert rotation_schedule.is_on_duty(day) is on_duty


@pytest.mark.parametrize(
    ("schedule", "hours", "presence_fte"),
    [
        ("std_schedule", Decimal("8"), Decimal("1.0")),
        ("hourly_schedule", Decimal("4"), Decimal("0.5")),
        ("rotation_schedule", Decimal("12"), Decimal("1.5")),
    ],
)
def test_presence_fte_is_scheduled_hours_over_eight(
    schedule: str, hours: Decimal, presence_fte: Decimal, request: pytest.FixtureRequest
) -> None:
    work_schedule = request.getfixturevalue(schedule)
    day = date(2026, 1, 5)

    assert work_schedule.scheduled_hours_on(day) == hours
    assert work_schedule.presence_fte_on(day) == presence_fte


def test_schedule_effective_range_is_half_open(std_schedule: WorkSchedule) -> None:
    schedule = _schedule(effective_from=date(2026, 1, 1), effective_to=date(2026, 2, 1))

    assert schedule.covers(date(2026, 1, 1))
    assert schedule.covers(date(2026, 1, 31))
    assert not schedule.covers(date(2026, 2, 1))
    assert std_schedule.covers(date(2026, 12, 31))


def test_resolve_schedule_requires_exactly_one_effective_version() -> None:
    version = _schedule()

    with pytest.raises(InvariantViolation) as missing:
        resolve_schedule((), date(2026, 3, 16))
    assert missing.value.code == "schedule.not_effective"

    with pytest.raises(InvariantViolation) as ambiguous:
        resolve_schedule((version, version), date(2026, 3, 16))
    assert ambiguous.value.code == "schedule.ambiguous"

    assert resolve_schedule((version,), date(2026, 3, 16)) is version


def test_weekly_schedule_requires_ordered_workdays_and_consistent_hours() -> None:
    normalized = _schedule(workdays=(5, 1, 2, 2, 3, 4))
    assert normalized.workdays == (1, 2, 3, 4, 5)

    with pytest.raises(InvariantViolation) as workdays:
        _schedule(workdays=())
    assert workdays.value.code == "schedule.workdays.invalid"

    with pytest.raises(InvariantViolation) as weekday_range:
        _schedule(workdays=(0, 1, 2))
    assert weekday_range.value.code == "schedule.workdays.invalid"

    with pytest.raises(InvariantViolation) as weekly_hours:
        _schedule(weekly_hours=Decimal("39"))
    assert weekly_hours.value.code == "schedule.weekly_hours.invalid"

    with pytest.raises(InvariantViolation) as daily_hours:
        _schedule(daily_hours=Decimal("7"))
    assert daily_hours.value.code == "schedule.daily_hours.invalid"


def test_rotation_schedule_requires_a_complete_cycle_and_anchor() -> None:
    with pytest.raises(InvariantViolation) as cycle:
        _schedule(kind=ScheduleKind.ROTATION_2_2, rotation_on_days=2)
    assert cycle.value.code == "schedule.rotation.invalid"

    with pytest.raises(InvariantViolation) as on_days:
        _schedule(
            kind=ScheduleKind.ROTATION_2_2,
            rotation_cycle_days=4,
            rotation_on_days=4,
            rotation_anchor_date=date(2026, 1, 5),
        )
    assert on_days.value.code == "schedule.rotation.invalid"

    with pytest.raises(InvariantViolation) as anchor:
        _schedule(
            kind=ScheduleKind.ROTATION_2_2,
            rotation_cycle_days=4,
            rotation_on_days=2,
        )
    assert anchor.value.code == "schedule.rotation.invalid"


def test_schedule_rejects_invalid_fte_kind_timezone_and_effectivity() -> None:
    with pytest.raises(InvariantViolation) as fte:
        _schedule(fte=Decimal("0"))
    assert fte.value.code == "fte.value.out_of_range"

    with pytest.raises(InvariantViolation) as kind:
        _schedule(kind="weekly")
    assert kind.value.code == "schedule.kind.invalid"

    with pytest.raises(InvariantViolation) as timezone:
        _schedule(timezone="UTC")
    assert timezone.value.code == "schedule.timezone.invalid"

    with pytest.raises(InvariantViolation) as effective:
        _schedule(effective_from=date(2026, 2, 1), effective_to=date(2026, 2, 1))
    assert effective.value.code == "schedule.effective_range.invalid"

    with pytest.raises(InvariantViolation) as breaks:
        _schedule(break_minutes=-1)
    assert breaks.value.code == "schedule.break_minutes.invalid"


def test_rotation_weekly_hours_are_not_derived_from_fte(rotation_schedule: WorkSchedule) -> None:
    assert rotation_schedule.weekly_hours == Decimal("42")
    assert rotation_schedule.fte == Decimal("1")


def test_weekly_and_hourly_schedules_without_workdays_are_rejected() -> None:
    with pytest.raises(InvariantViolation) as weekly:
        _schedule(workdays=())
    assert weekly.value.code == "schedule.workdays.invalid"

    with pytest.raises(InvariantViolation) as hourly:
        _schedule(kind=ScheduleKind.HOURLY, workdays=())
    assert hourly.value.code == "schedule.workdays.invalid"


def test_fte_one_and_a_half_is_accepted_by_the_schedule() -> None:
    schedule = _schedule(
        fte=Decimal("1.5"),
        weekly_hours=Decimal("60"),
        daily_hours=Decimal("12"),
    )

    assert schedule.fte == Decimal("1.5")
    assert schedule.weekly_hours == Decimal("60")
