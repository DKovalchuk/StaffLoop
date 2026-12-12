"""Tests for interview slot search (SPEC/14 §10, §11.2, §13.8-§13.10).

The dates and schedules mirror ``SPEC/14_AVAILABILITY.md`` §10.6 and §13.9. Only synthetic
employees appear. Every test passes explicit dates: the engine never reads the clock.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.interview_slots import (
    BusyInterval,
    BusyKind,
    InterviewPanelMember,
    InterviewSlot,
    InterviewSlotRequest,
    InterviewSlotResult,
    find_interview_slots,
    local_to_utc,
    work_windows_for,
)
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

CHISINAU = ZoneInfo("Europe/Chisinau")
E1 = UUID("0a000000-0000-4000-8000-000000000001")
E2 = UUID("0a000000-0000-4000-8000-000000000002")


def _member(employee_id: UUID, *schedules: WorkSchedule) -> InterviewPanelMember:
    return InterviewPanelMember(employee_id=employee_id, schedules=tuple(schedules))


def _busy(
    employee_id: UUID,
    starts_at: datetime,
    ends_at: datetime,
    kind: BusyKind = BusyKind.OTHER,
) -> BusyInterval:
    return BusyInterval(employee_id=employee_id, starts_at=starts_at, ends_at=ends_at, kind=kind)


def _request(schedule: WorkSchedule, **overrides: object) -> InterviewSlotRequest:
    values: dict[str, object] = {
        "panel": (_member(E1, schedule),),
        "window": DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 20)),
        "duration_minutes": 60,
        "granularity_minutes": 15,
        "buffer_minutes": 15,
        "max_results": 3,
        "distinct_dates": True,
    }
    values.update(overrides)
    return InterviewSlotRequest(**values)  # type: ignore[arg-type]


def _local_naive(moment: datetime) -> datetime:
    return moment.astimezone(CHISINAU).replace(tzinfo=None)


def _starts_local(result: InterviewSlotResult) -> list[datetime]:
    return [_local_naive(slot.start_at) for slot in result.slots]


def _interval_local(slot: InterviewSlot) -> tuple[datetime, datetime]:
    return (_local_naive(slot.start_at), _local_naive(slot.end_at))


def _dates_local(result: InterviewSlotResult) -> list[date]:
    return [_local_naive(slot.start_at).date() for slot in result.slots]


def test_golden_vector_slot_001(std_schedule: WorkSchedule, w2_calendar: HolidayCalendar) -> None:
    """SPEC/14 §10.6 and §13.9: the SLOT-001 panel vector."""
    request = _request(
        std_schedule,
        panel=(_member(E1, std_schedule), _member(E2, std_schedule)),
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 20)),
        duration_minutes=60,
        buffer_minutes=15,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 17, 10, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 17, 11, 0, tzinfo=CHISINAU),
            BusyKind.INTERVIEW,
        ),
        _busy(
            E2,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 12, 0, tzinfo=CHISINAU),
            BusyKind.INTERVIEW,
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert result.complete is True
    assert result.distinct_dates is True
    assert [slot.rank for slot in result.slots] == [1, 2, 3]
    assert _starts_local(result) == [
        datetime(2026, 3, 16, 14, 0),
        datetime(2026, 3, 17, 11, 15),
        datetime(2026, 3, 18, 9, 0),
    ]
    assert [slot.start_at for slot in result.slots] == [
        datetime(2026, 3, 16, 12, 0, tzinfo=UTC),
        datetime(2026, 3, 17, 9, 15, tzinfo=UTC),
        datetime(2026, 3, 18, 7, 0, tzinfo=UTC),
    ]
    for slot in result.slots:
        assert slot.end_at - slot.start_at == timedelta(minutes=60)
        assert slot.panel_ids == (E1, E2)
    assert [slot.panel_load for slot in result.slots] == [1, 1, 0]
    assert [slot.reason_code for slot in result.slots] == [
        "earliest_free",
        "next_distinct_date",
        "next_distinct_date",
    ]
    rejected = {datetime(2026, 3, 16, 12, 15), datetime(2026, 3, 17, 9, 0)}
    assert rejected.isdisjoint(_starts_local(result))


def test_lunch_gap_rejects_a_slot_crossing_1300(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
        max_results=3,
        distinct_dates=False,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 13, 0, tzinfo=CHISINAU),
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert _starts_local(result) == [
        datetime(2026, 3, 16, 14, 0),
        datetime(2026, 3, 16, 14, 15),
        datetime(2026, 3, 16, 14, 30),
    ]
    assert datetime(2026, 3, 16, 13, 0) not in _starts_local(result)
    for slot in result.slots:
        start, end = _interval_local(slot)
        assert not (start < datetime(2026, 3, 16, 13, 0) < end)
        assert not (start < datetime(2026, 3, 16, 14, 0) < end)


def test_lunch_gap_allows_a_slot_ending_at_1300(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
        max_results=3,
        distinct_dates=False,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 12, 0, tzinfo=CHISINAU),
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert _starts_local(result) == [
        datetime(2026, 3, 16, 12, 0),
        datetime(2026, 3, 16, 14, 0),
        datetime(2026, 3, 16, 14, 15),
    ]
    assert _interval_local(result.slots[0]) == (
        datetime(2026, 3, 16, 12, 0),
        datetime(2026, 3, 16, 13, 0),
    )
    assert datetime(2026, 3, 16, 12, 15) not in _starts_local(result)


def test_buffer_expands_busy_intervals(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    window = DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16))
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
        ),
    )

    buffered = find_interview_slots(
        _request(std_schedule, window=window, buffer_minutes=15, distinct_dates=False),
        busy=busy,
        calendar=w2_calendar,
    )
    buffered_starts = _starts_local(buffered)
    assert buffered_starts == [
        datetime(2026, 3, 16, 11, 15),
        datetime(2026, 3, 16, 11, 30),
        datetime(2026, 3, 16, 11, 45),
    ]
    assert datetime(2026, 3, 16, 9, 0) not in buffered_starts
    assert datetime(2026, 3, 16, 11, 15) in buffered_starts

    unbuffered = find_interview_slots(
        _request(std_schedule, window=window, buffer_minutes=0, distinct_dates=False),
        busy=busy,
        calendar=w2_calendar,
    )
    assert _starts_local(unbuffered) == [
        datetime(2026, 3, 16, 9, 0),
        datetime(2026, 3, 16, 11, 0),
        datetime(2026, 3, 16, 11, 15),
    ]


def test_fewer_slots_than_requested_is_incomplete(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 17, 0, tzinfo=CHISINAU),
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert len(result.slots) == 1
    assert result.complete is False
    assert result.distinct_dates is True
    assert _starts_local(result) == [datetime(2026, 3, 16, 17, 0)]
    assert _interval_local(result.slots[0]) == (
        datetime(2026, 3, 16, 17, 0),
        datetime(2026, 3, 16, 18, 0),
    )


def test_distinct_dates_relaxes_only_when_fewer_dates_exist(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 17)),
        buffer_minutes=0,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 17, 0, tzinfo=CHISINAU),
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert result.complete is True
    assert result.distinct_dates is False
    assert len(result.slots) == 3
    assert _dates_local(result) == [date(2026, 3, 16), date(2026, 3, 17), date(2026, 3, 17)]
    assert [slot.reason_code for slot in result.slots] == [
        "earliest_free",
        "next_distinct_date",
        "additional_same_date",
    ]
    assert _starts_local(result) == [
        datetime(2026, 3, 16, 17, 0),
        datetime(2026, 3, 17, 9, 0),
        datetime(2026, 3, 17, 9, 15),
    ]


def test_panel_member_without_a_schedule_version_is_unavailable(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    future_schedule = replace(
        std_schedule,
        id=UUID("08000000-0000-4000-8000-0000000000ff"),
        effective_from=date(2026, 3, 18),
    )
    request = _request(
        future_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 18)),
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert result.complete is True
    assert _dates_local(result) == [date(2026, 3, 18)] * 3
    assert _starts_local(result) == [
        datetime(2026, 3, 18, 9, 0),
        datetime(2026, 3, 18, 9, 15),
        datetime(2026, 3, 18, 9, 30),
    ]


def test_holiday_is_not_a_working_day(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 1, 5), ends_on=date(2026, 1, 9)),
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert result.complete is True
    assert _dates_local(result) == [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 9)]
    assert date(2026, 1, 7) not in _dates_local(result)
    assert date(2026, 1, 8) not in _dates_local(result)


def test_rotation_on_duty_days_start_at_0800(
    rotation_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        rotation_schedule,
        window=DateRange(starts_on=date(2026, 1, 5), ends_on=date(2026, 1, 8)),
        candidate_windows=((time(8, 0), time(20, 0)),),
        max_results=2,
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert result.complete is True
    assert result.distinct_dates is True
    assert _starts_local(result) == [datetime(2026, 1, 5, 8, 0), datetime(2026, 1, 6, 8, 0)]
    assert date(2026, 1, 7) not in _dates_local(result)
    assert date(2026, 1, 8) not in _dates_local(result)


def test_hourly_window_starts_at_0900_and_ends_at_1300(
    hourly_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    window = DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16))
    request = _request(hourly_schedule, window=window, max_results=3, distinct_dates=False)

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert _starts_local(result) == [
        datetime(2026, 3, 16, 9, 0),
        datetime(2026, 3, 16, 9, 15),
        datetime(2026, 3, 16, 9, 30),
    ]
    assert all(_local_naive(slot.end_at) <= datetime(2026, 3, 16, 13, 0) for slot in result.slots)

    long_request = _request(
        hourly_schedule,
        window=window,
        duration_minutes=240,
        max_results=3,
        distinct_dates=False,
    )
    long_result = find_interview_slots(long_request, busy=(), calendar=w2_calendar)
    assert len(long_result.slots) == 1
    assert _interval_local(long_result.slots[0]) == (
        datetime(2026, 3, 16, 9, 0),
        datetime(2026, 3, 16, 13, 0),
    )


def test_local_to_utc_dst_vectors() -> None:
    """SPEC/14 §13.8: spring-forward, fall-back and regular offsets."""
    assert local_to_utc(date(2026, 1, 15), time(9, 0)) == datetime(2026, 1, 15, 7, 0, tzinfo=UTC)
    assert local_to_utc(date(2026, 3, 29), time(1, 59)) == datetime(2026, 3, 28, 23, 59, tzinfo=UTC)
    assert local_to_utc(date(2026, 3, 29), time(4, 0)) == datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert local_to_utc(date(2026, 3, 30), time(9, 0)) == datetime(2026, 3, 30, 6, 0, tzinfo=UTC)
    assert local_to_utc(date(2026, 10, 25), time(3, 30)) == datetime(
        2026, 10, 25, 0, 30, tzinfo=UTC
    )
    assert local_to_utc(date(2026, 10, 25), time(4, 30)) == datetime(
        2026, 10, 25, 2, 30, tzinfo=UTC
    )

    with pytest.raises(InvariantViolation) as error:
        local_to_utc(date(2026, 3, 29), time(3, 30))
    assert error.value.code == "interview_slots.time.nonexistent"

    with pytest.raises(InvariantViolation) as bad_day:
        local_to_utc(datetime(2026, 3, 29, 3, 30), time(4, 0))
    assert bad_day.value.code == "interview_slots.date.invalid"

    with pytest.raises(InvariantViolation) as bad_time:
        local_to_utc(date(2026, 3, 29), time(4, 0, tzinfo=UTC))
    assert bad_time.value.code == "interview_slots.time.invalid"


def test_dst_window_uses_the_offset_of_each_local_day(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 27), ends_on=date(2026, 3, 30)),
        max_results=2,
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert result.complete is True
    assert [slot.start_at for slot in result.slots] == [
        datetime(2026, 3, 27, 7, 0, tzinfo=UTC),
        datetime(2026, 3, 30, 6, 0, tzinfo=UTC),
    ]


def test_work_windows_are_derived_from_the_schedule_kind(
    std_schedule: WorkSchedule,
    rotation_schedule: WorkSchedule,
    hourly_schedule: WorkSchedule,
) -> None:
    assert work_windows_for(std_schedule) == (
        (time(9, 0), time(13, 0)),
        (time(14, 0), time(18, 0)),
    )
    assert work_windows_for(hourly_schedule) == ((time(9, 0), time(13, 0)),)
    assert work_windows_for(rotation_schedule) == (
        (time(8, 0), time(12, 0)),
        (time(13, 0), time(20, 0)),
    )

    part_time = replace(
        std_schedule,
        id=UUID("08000000-0000-4000-8000-0000000000aa"),
        weekly_hours=Decimal("20"),
        daily_hours=Decimal("4"),
        fte=Decimal("0.5"),
    )
    assert work_windows_for(part_time) == ((time(9, 0), time(13, 0)),)

    no_break = replace(rotation_schedule, break_minutes=0)
    assert work_windows_for(no_break) == ((time(8, 0), time(20, 0)),)

    long_break = replace(rotation_schedule, break_minutes=480)
    assert work_windows_for(long_break) == ((time(8, 0), time(12, 0)),)


def test_work_windows_reject_a_schedule_that_leaves_the_day(
    hourly_schedule: WorkSchedule,
) -> None:
    oversized = replace(
        hourly_schedule,
        id=UUID("08000000-0000-4000-8000-0000000000ac"),
        weekly_hours=Decimal("60"),
        daily_hours=Decimal("60"),
        workdays=(1,),
        fte=Decimal("1.5"),
    )

    with pytest.raises(InvariantViolation) as error:
        work_windows_for(oversized)

    assert error.value.code == "interview_slots.schedule.invalid"

    with pytest.raises(InvariantViolation) as not_a_schedule:
        work_windows_for(object())  # type: ignore[arg-type]

    assert not_a_schedule.value.code == "interview_slots.schedule.invalid"


def test_busy_interval_is_normalised_to_utc() -> None:
    interval = _busy(
        E1,
        datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
        datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
    )

    assert interval.starts_at == datetime(2026, 3, 16, 8, 0, tzinfo=UTC)
    assert interval.ends_at == datetime(2026, 3, 16, 9, 0, tzinfo=UTC)
    assert interval.kind is BusyKind.OTHER


def test_busy_interval_rejects_naive_and_inverted_input() -> None:
    with pytest.raises(InvariantViolation) as naive:
        _busy(E1, datetime(2026, 3, 16, 10, 0), datetime(2026, 3, 16, 11, 0))
    assert naive.value.code == "interview_slots.busy_interval.naive"

    with pytest.raises(InvariantViolation) as inverted:
        _busy(
            E1,
            datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
        )
    assert inverted.value.code == "interview_slots.busy_interval.invalid"


def test_panel_member_and_busy_interval_error_contract(std_schedule: WorkSchedule) -> None:
    with pytest.raises(InvariantViolation) as bad_employee:
        InterviewPanelMember(employee_id="E1", schedules=(std_schedule,))  # type: ignore[arg-type]
    assert bad_employee.value.code == "interview_slots.panel.invalid"

    with pytest.raises(InvariantViolation) as bad_schedule:
        InterviewPanelMember(employee_id=E1, schedules=(object(),))  # type: ignore[arg-type]
    assert bad_schedule.value.code == "interview_slots.panel.invalid"

    with pytest.raises(InvariantViolation) as bad_busy_employee:
        BusyInterval(
            employee_id="E1",  # type: ignore[arg-type]
            starts_at=datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
            ends_at=datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
        )
    assert bad_busy_employee.value.code == "interview_slots.busy_interval.invalid"

    with pytest.raises(InvariantViolation) as bad_kind:
        BusyInterval(
            employee_id=E1,
            starts_at=datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
            ends_at=datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
            kind="interview",  # type: ignore[arg-type]
        )
    assert bad_kind.value.code == "interview_slots.busy_interval.kind_invalid"


def test_interview_slot_and_result_error_contract() -> None:
    starts_at = datetime(2026, 3, 16, 12, 0, tzinfo=UTC)
    ends_at = datetime(2026, 3, 16, 13, 0, tzinfo=UTC)

    def _slot(**overrides: object) -> InterviewSlot:
        values: dict[str, object] = {
            "start_at": starts_at,
            "end_at": ends_at,
            "rank": 1,
            "panel_load": 0,
            "panel_ids": (E1,),
            "reason_code": "earliest_free",
        }
        values.update(overrides)
        return InterviewSlot(**values)  # type: ignore[arg-type]

    with pytest.raises(InvariantViolation) as naive:
        _slot(start_at=datetime(2026, 3, 16, 12, 0))
    assert naive.value.code == "interview_slots.slot.invalid"

    with pytest.raises(InvariantViolation) as empty_range:
        _slot(end_at=starts_at)
    assert empty_range.value.code == "interview_slots.slot.range_invalid"

    with pytest.raises(InvariantViolation) as bad_rank:
        _slot(rank=0)
    assert bad_rank.value.code == "interview_slots.slot.rank_invalid"

    with pytest.raises(InvariantViolation) as bad_load:
        _slot(panel_load=-1)
    assert bad_load.value.code == "interview_slots.slot.panel_load_invalid"

    with pytest.raises(InvariantViolation) as empty_panel:
        _slot(panel_ids=())
    assert empty_panel.value.code == "interview_slots.slot.panel_invalid"

    with pytest.raises(InvariantViolation) as duplicate_panel:
        _slot(panel_ids=(E1, E1))
    assert duplicate_panel.value.code == "interview_slots.slot.panel_invalid"

    with pytest.raises(InvariantViolation) as bad_reason:
        _slot(reason_code="")
    assert bad_reason.value.code == "interview_slots.slot.reason_invalid"

    with pytest.raises(InvariantViolation) as bad_slots:
        InterviewSlotResult(slots=(object(),), complete=True, distinct_dates=True)  # type: ignore[arg-type]
    assert bad_slots.value.code == "interview_slots.result.invalid"

    with pytest.raises(InvariantViolation) as bad_flag:
        InterviewSlotResult(slots=(), complete="yes", distinct_dates=True)  # type: ignore[arg-type]
    assert bad_flag.value.code == "interview_slots.result.invalid"


def test_find_interview_slots_rejects_wrong_argument_types(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(std_schedule)

    with pytest.raises(InvariantViolation) as bad_calendar:
        find_interview_slots(request, busy=(), calendar=object())  # type: ignore[arg-type]
    assert bad_calendar.value.code == "interview_slots.calendar.invalid"

    with pytest.raises(InvariantViolation) as bad_busy:
        find_interview_slots(request, busy=(object(),), calendar=w2_calendar)  # type: ignore[arg-type]
    assert bad_busy.value.code == "interview_slots.busy.invalid"


def test_disjoint_panel_free_intervals_yield_no_slot(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        panel=(_member(E1, std_schedule), _member(E2, std_schedule)),
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 9, 30, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 18, 0, tzinfo=CHISINAU),
        ),
        _busy(
            E2,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 17, 0, tzinfo=CHISINAU),
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert result.slots == ()
    assert result.complete is False


def test_ambiguous_schedule_versions_propagate(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    duplicate = replace(std_schedule, id=UUID("08000000-0000-4000-8000-0000000000ab"))
    request = _request(
        std_schedule,
        panel=(_member(E1, std_schedule, duplicate),),
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
    )

    with pytest.raises(InvariantViolation) as error:
        find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert error.value.code == "schedule.ambiguous"


def test_candidate_windows_inside_the_spring_forward_gap(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    seven_day = replace(
        std_schedule,
        id=UUID("08000000-0000-4000-8000-0000000000ad"),
        workdays=(1, 2, 3, 4, 5, 6, 7),
        daily_hours=Decimal("5.71"),
    )
    request = _request(
        seven_day,
        window=DateRange(starts_on=date(2026, 3, 29), ends_on=date(2026, 3, 29)),
        candidate_windows=((time(3, 30), time(5, 0)), (time(3, 30), time(4, 0))),
        max_results=3,
        distinct_dates=False,
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert result.slots == ()
    assert result.complete is False


def test_overlapping_candidate_windows_do_not_duplicate_slots(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
        max_results=3,
        distinct_dates=False,
        candidate_windows=((time(9, 0), time(12, 0)), (time(9, 0), time(12, 0))),
    )

    result = find_interview_slots(request, busy=(), calendar=w2_calendar)

    assert _starts_local(result) == [
        datetime(2026, 3, 16, 9, 0),
        datetime(2026, 3, 16, 9, 15),
        datetime(2026, 3, 16, 9, 30),
    ]


def test_panel_load_counts_only_panel_interviews(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    request = _request(
        std_schedule,
        window=DateRange(starts_on=date(2026, 3, 16), ends_on=date(2026, 3, 16)),
        buffer_minutes=0,
        max_results=3,
        distinct_dates=False,
    )
    busy = (
        _busy(
            E1,
            datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 11, 0, tzinfo=CHISINAU),
            BusyKind.ABSENCE,
        ),
        _busy(
            E2,
            datetime(2026, 3, 16, 9, 0, tzinfo=CHISINAU),
            datetime(2026, 3, 16, 10, 0, tzinfo=CHISINAU),
            BusyKind.INTERVIEW,
        ),
    )

    result = find_interview_slots(request, busy=busy, calendar=w2_calendar)

    assert len(result.slots) == 3
    assert [slot.panel_load for slot in result.slots] == [0, 0, 0]


def test_request_rejects_an_empty_panel(std_schedule: WorkSchedule) -> None:
    with pytest.raises(InvariantViolation) as error:
        _request(std_schedule, panel=())

    assert error.value.code == "interview_slots.panel.size_invalid"


def test_request_rejects_more_than_five_members(std_schedule: WorkSchedule) -> None:
    panel = tuple(_member(UUID(int=index), std_schedule) for index in range(1, 7))

    with pytest.raises(InvariantViolation) as error:
        _request(std_schedule, panel=panel)

    assert error.value.code == "interview_slots.panel.size_invalid"


def test_request_rejects_duplicate_panel_members(std_schedule: WorkSchedule) -> None:
    panel = (_member(E1, std_schedule), _member(E1, std_schedule))

    with pytest.raises(InvariantViolation) as error:
        _request(std_schedule, panel=panel)

    assert error.value.code == "interview_slots.panel.duplicate"


def test_request_rejects_a_window_longer_than_sixty_days(std_schedule: WorkSchedule) -> None:
    long_window = DateRange(starts_on=date(2026, 1, 1), ends_on=date(2026, 3, 2))
    assert long_window.days == 61

    with pytest.raises(InvariantViolation) as error:
        _request(std_schedule, window=long_window)

    assert error.value.code == "interview_slots.window.too_long"


def test_an_inverted_window_is_rejected_by_the_shared_range() -> None:
    with pytest.raises(InvariantViolation) as error:
        DateRange(starts_on=date(2026, 3, 20), ends_on=date(2026, 3, 16))

    assert error.value.code == "date_range.invalid"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"duration_minutes": 14}, "interview_slots.duration.invalid"),
        ({"duration_minutes": 241}, "interview_slots.duration.invalid"),
        ({"granularity_minutes": 0}, "interview_slots.granularity.invalid"),
        ({"granularity_minutes": 61}, "interview_slots.granularity.invalid"),
        ({"buffer_minutes": -1}, "interview_slots.buffer.invalid"),
        ({"max_results": 0}, "interview_slots.max_results.invalid"),
        ({"max_results": 4}, "interview_slots.max_results.invalid"),
        (
            {"candidate_windows": ((time(18, 0), time(9, 0)),)},
            "interview_slots.candidate_window.invalid",
        ),
        (
            {"candidate_windows": ((time(9, 0), time(9, 0)),)},
            "interview_slots.candidate_window.invalid",
        ),
        (
            {"candidate_windows": ((time(9, 0),),)},
            "interview_slots.candidate_windows.invalid",
        ),
        (
            {"candidate_windows": ((time(9, 0, tzinfo=UTC), time(18, 0, tzinfo=UTC)),)},
            "interview_slots.candidate_window.invalid",
        ),
        ({"panel": (object(),)}, "interview_slots.panel.invalid"),
        ({"window": "2026-03-16"}, "interview_slots.window.invalid"),
        ({"distinct_dates": "yes"}, "interview_slots.distinct_dates.invalid"),
    ],
)
def test_request_validation(
    std_schedule: WorkSchedule, overrides: dict[str, object], code: str
) -> None:
    with pytest.raises(InvariantViolation) as error:
        _request(std_schedule, **overrides)

    assert error.value.code == code
