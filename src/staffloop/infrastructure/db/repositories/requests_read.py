# mypy: disable-error-code="no-untyped-def,call-overload,arg-type,var-annotated,return-value"
"""SQL read model for request facts, coverage and approver routing (T06).

The adapter returns domain DTOs only. It never mutates, and every query is parameterized. The
demo has one organisation and one process; the queries are intentionally direct rather than a
generic query layer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.absences.ports import (
    AnnualPart,
    ApprovalData,
    CoverageContext,
    EmployeeSnapshot,
)
from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import (
    AbsenceCode,
    AbsenceUnit,
)
from staffloop.domain.absences.accrual import AnnualAccrualRule
from staffloop.domain.availability.blackout import BlackoutPeriod
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import (
    CoverageAppliesOn,
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
    CoverageResult,
    CoverageSeverity,
    compute_coverage,
)
from staffloop.domain.availability.intervals import AbsenceInterval, ProjectedAbsence
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.policy.approval import Delegation, Person, Requester
from staffloop.domain.shared.value_objects import DateRange
from staffloop.infrastructure.calendars.files import load_calendar
from staffloop.infrastructure.db.mappers.absence import absence_type_to_domain, balance_to_domain

CHISINAU = ZoneInfo("Europe/Chisinau")


def _day_noon(day: date) -> datetime:
    return datetime.combine(day, time(12, 0), tzinfo=CHISINAU)


def _decimal(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _schedule(row: object) -> WorkSchedule:
    return WorkSchedule(
        id=row.id,  # type: ignore[attr-defined]
        code=row.code,  # type: ignore[attr-defined]
        kind=ScheduleKind(row.kind),  # type: ignore[attr-defined]
        timezone=row.timezone,  # type: ignore[attr-defined]
        effective_from=row.effective_from,  # type: ignore[attr-defined]
        effective_to=row.effective_to,  # type: ignore[attr-defined]
        weekly_hours=_decimal(row.weekly_hours),  # type: ignore[attr-defined]
        daily_hours=_decimal(row.daily_hours),  # type: ignore[attr-defined]
        workdays=tuple(row.workdays or ()),  # type: ignore[attr-defined]
        break_minutes=row.break_minutes,  # type: ignore[attr-defined]
        fte=_decimal(row.fte),  # type: ignore[attr-defined]
        rotation_cycle_days=row.rotation_cycle_days,  # type: ignore[attr-defined]
        rotation_on_days=row.rotation_on_days,  # type: ignore[attr-defined]
        rotation_anchor_date=row.rotation_anchor_date,  # type: ignore[attr-defined]
    )


class SqlRequestReadModel:
    """SQL implementation of ``RequestReadModel``."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def employee_snapshot(self, employee_id, *, on_date: date) -> EmployeeSnapshot | None:
        row = self._session.execute(
            text(
                """
                SELECT e.id, e.organization_id, e.org_unit_id, e.manager_employee_id,
                       e.status, e.hire_date, e.probation_end_date, e.fte,
                       e.schedule_id, e.termination_date, u.id AS user_id,
                       c.start_date AS contract_starts_on, c.end_date AS contract_ends_on,
                       ou.path AS org_unit_path
                FROM employees e
                JOIN org_units ou ON ou.id = e.org_unit_id
                LEFT JOIN users u ON u.person_id = e.person_id
                    AND u.organization_id = e.organization_id
                LEFT JOIN LATERAL (
                    SELECT start_date, end_date FROM employment_contracts
                    WHERE employee_id = e.id AND is_current
                    ORDER BY start_date DESC LIMIT 1
                ) c ON true
                WHERE e.id = :employee_id
                """
            ),
            {"employee_id": employee_id},
        ).one_or_none()
        if row is None:
            return None
        schedule = self._session.execute(
            text("SELECT * FROM work_schedules WHERE id = :id"),
            {"id": row.schedule_id},
        ).one()
        role = (
            self._role_for_user(row.user_id, on_date=on_date)
            if row.user_id is not None
            else "employee"
        )
        path = self._path(row.org_unit_path)
        return EmployeeSnapshot(
            employee_id=row.id,
            user_id=row.user_id,
            organization_id=row.organization_id,
            org_unit_id=row.org_unit_id,
            org_unit_path=path,
            role=role,
            status=row.status,
            hire_date=row.hire_date,
            probation_end_date=row.probation_end_date,
            fte=_decimal(row.fte),
            manager_employee_id=row.manager_employee_id,
            contract_starts_on=row.contract_starts_on or row.hire_date,
            contract_ends_on=row.contract_ends_on,
            last_working_day=row.termination_date,
            schedule=_schedule(schedule),
        )

    def absence_type(self, organization_id, absence_type_id):
        row = self._session.execute(
            text("SELECT * FROM absence_types WHERE organization_id = :org AND id = :id"),
            {"org": organization_id, "id": absence_type_id},
        ).one_or_none()
        return absence_type_to_domain(row) if row is not None else None

    def employee_for_user(self, user_id):
        return self._session.execute(
            text(
                """
                SELECT e.id FROM users u JOIN employees e
                ON e.person_id = u.person_id AND e.organization_id = u.organization_id
                WHERE u.id = :user_id AND e.status <> 'alumni'
                ORDER BY e.hire_date DESC LIMIT 1
                """
            ),
            {"user_id": user_id},
        ).scalar_one_or_none()

    def user_locale(self, user_id) -> str:
        locale = self._session.execute(
            text("SELECT preferred_locale FROM users WHERE id = :user_id"),
            {"user_id": user_id},
        ).scalar_one_or_none()
        return locale or "ru"

    def calendar(self, organization_id, year: int) -> HolidayCalendar | None:
        return load_calendar(year)

    def balance(self, employee_id, absence_type_id, period_year: int):
        row = self._session.execute(
            text(
                """
                SELECT * FROM leave_balances
                WHERE employee_id = :employee_id AND absence_type_id = :type_id
                  AND period_year = :year
                ORDER BY created_at DESC LIMIT 1
                """
            ),
            {
                "employee_id": employee_id,
                "type_id": absence_type_id,
                "year": period_year,
            },
        ).one_or_none()
        return balance_to_domain(row) if row is not None else None

    def annual_accrual_rule(self, organization_id, absence_type_id, *, on_date: date):
        row = self._session.execute(
            text(
                """
                SELECT r.days_per_year, r.waiting_period_months, r.prorate_by_fte,
                       t.unit AS unit
                FROM accrual_rules r
                JOIN absence_types t ON t.id = r.absence_type_id
                WHERE r.organization_id = :org
                  AND r.absence_type_id = :type_id
                  AND r.is_active
                  AND r.method = 'annual_grant'
                  AND r.effective_from <= :on_date
                  AND (r.effective_to IS NULL OR r.effective_to > :on_date)
                ORDER BY r.effective_from DESC
                LIMIT 1
                """
            ),
            {"org": organization_id, "type_id": absence_type_id, "on_date": on_date},
        ).one_or_none()
        if row is None:
            return None
        return AnnualAccrualRule(
            entitlement_days=_decimal(row.days_per_year),
            unit=AbsenceUnit(row.unit),
            prorate_by_fte=bool(row.prorate_by_fte),
            first_year_months=int(row.waiting_period_months),
        )

    def absences(self, employee_id, *, starts_on: date, ends_on: date):
        rows = self._session.execute(
            text(
                """
                SELECT a.*, t.code AS absence_type_code
                FROM absences a JOIN absence_types t ON t.id = a.absence_type_id
                WHERE a.employee_id = :employee_id
                  AND a.status IN ('planned', 'active', 'completed')
                  AND a.starts_on <= :ends_on AND a.ends_on >= :starts_on
                ORDER BY a.starts_on, a.id
                """
            ),
            {"employee_id": employee_id, "starts_on": starts_on, "ends_on": ends_on},
        ).all()
        return tuple(self._interval(row) for row in rows)

    def coverage(
        self,
        *,
        employee: EmployeeSnapshot,
        calendar: HolidayCalendar,
        absence_type: str,
        starts_on: date,
        ends_on: date,
        unit: str,
        charged_amount: Decimal,
    ) -> CoverageContext:
        period = DateRange(starts_on, ends_on)
        requirements = self._requirements(employee, period)
        if not requirements:
            return self._empty_coverage(requirements=())
        if calendar.year != starts_on.year or calendar.year != ends_on.year:
            return self._empty_coverage(requirements=requirements)
        population = self._population(employee, starts_on, ends_on)
        absences = self._population_absences(
            tuple(item.id for item in population), starts_on, ends_on
        )
        candidate = ProjectedAbsence(
            employee_id=employee.employee_id,
            unit=AbsenceUnit(unit),
            period=period,
            daily_hours=(
                {day: charged_amount / Decimal(period.days) for day in period}
                if unit == "hours"
                else None
            ),
        )
        result = compute_coverage(
            period=period,
            requirements=requirements,
            employees=population,
            absences=absences,
            calendar=calendar,
            candidate=candidate,
        )
        return CoverageContext(
            requirements=requirements,
            employees=population,
            absences=absences,
            result=result,
        )

    def blackouts(self, *, employee: EmployeeSnapshot, starts_on: date, ends_on: date):
        rows = self._session.execute(
            text(
                """
                SELECT b.* FROM blackout_periods b
                WHERE (b.org_unit_id IS NULL OR b.org_unit_id = ANY(:path))
                  AND b.starts_on <= :ends_on AND b.ends_on >= :starts_on
                ORDER BY b.starts_on, b.id
                """
            ),
            {"path": list(employee.org_unit_path), "starts_on": starts_on, "ends_on": ends_on},
        ).all()
        periods: list[BlackoutPeriod] = []
        for row in rows:
            raw_types = row.affects_absence_types or []
            types = frozenset(
                AbsenceCode(item)
                for item in raw_types
                if item in {code.value for code in AbsenceCode}
            )
            periods.append(
                BlackoutPeriod(
                    id=row.id,
                    org_unit_id=row.org_unit_id,
                    starts_on=row.starts_on,
                    ends_on=row.ends_on,
                    absence_types=types,
                    blocks_auto_approve=row.blocks_auto_approval,
                    allows_exceptions=row.allows_exceptions,
                    reason_code=row.reason,
                )
            )
        return tuple(periods)

    def annual_parts(self, employee_id, year: int):
        rows = self._session.execute(
            text(
                """
                SELECT r.starts_on, r.ends_on, r.days_count
                FROM requests r JOIN absence_types t ON t.id = r.absence_type_id
                WHERE r.subject_employee_id = :employee_id AND t.code = 'annual'
                  AND r.status IN ('auto_approved', 'pending_manager', 'pending_director',
                                   'approved', 'materialized')
                  AND extract(year from r.starts_on) = :year
                ORDER BY r.starts_on, r.id
                """
            ),
            {"employee_id": employee_id, "year": year},
        ).all()
        return tuple(
            AnnualPart(
                starts_on=row.starts_on,
                ends_on=row.ends_on,
                charged_days=_decimal(row.days_count),
            )
            for row in rows
        )

    def sick_used_by_year(self, employee_id, years: Sequence[int]) -> Mapping[int, Decimal]:
        rows = self._session.execute(
            text(
                """
                SELECT extract(year from period_month)::int AS year, coalesce(sum(days), 0) AS days
                FROM payroll_export_rows
                WHERE employee_id = :employee_id AND pay_code = 'SICK_ER'
                  AND extract(year from period_month)::int = ANY(:years)
                GROUP BY 1
                """
            ),
            {"employee_id": employee_id, "years": list(years)},
        ).all()
        used = {int(row.year): _decimal(row.days) for row in rows}
        for year in years:
            if year in used:
                continue
            fallback = self._session.execute(
                text(
                    """
                    SELECT coalesce(sum((a.pay_split->>'employer_days')::numeric), 0)
                    FROM absences a JOIN absence_types t ON t.id = a.absence_type_id
                    WHERE a.employee_id = :employee_id AND t.code = 'sick'
                      AND a.pay_split IS NOT NULL
                      AND extract(year from a.starts_on)::int = :year
                    """
                ),
                {"employee_id": employee_id, "year": year},
            ).scalar_one()
            used[year] = _decimal(fallback or 0)
        return {year: used.get(year, Decimal("0")) for year in years}

    def absence_type_id(self, organization_id, code: str):
        return self._session.execute(
            text("SELECT id FROM absence_types WHERE organization_id = :org AND code = :code"),
            {"org": organization_id, "code": code},
        ).scalar_one_or_none()

    def documents_exist(self, organization_id, document_ids) -> bool:
        if not document_ids:
            return True
        count = self._session.execute(
            text("SELECT count(*) FROM documents WHERE organization_id = :org AND id = ANY(:ids)"),
            {"org": organization_id, "ids": list(document_ids)},
        ).scalar_one()
        return int(count) == len(set(document_ids))

    def policy_rules(self, policy_code: str, version: int):
        rows = self._session.execute(
            text(
                """
                SELECT pr.code, pr.priority, pr.condition, pr.outcome,
                       pr.reason_code, pr.is_fallback
                FROM policy_rules pr
                JOIN approval_policies p ON p.id = pr.approval_policy_id
                WHERE p.code = :code AND p.version_no = :version
                ORDER BY pr.priority
                """
            ),
            {"code": policy_code, "version": version},
        ).all()
        return tuple(
            {
                "code": row.code,
                "priority": row.priority,
                "condition": row.condition,
                "outcome": row.outcome,
                "reason_code": row.reason_code,
                "is_fallback": row.is_fallback,
            }
            for row in rows
        )

    def policy_row_id(self, policy_code: str, version: int):
        from uuid import UUID

        value = self._session.execute(
            text(
                """
                SELECT id FROM approval_policies
                WHERE code = :code AND version_no = :version
                ORDER BY effective_from DESC LIMIT 1
                """
            ),
            {"code": policy_code, "version": version},
        ).scalar_one_or_none()
        return UUID(str(value)) if value is not None else None

    def approval_data(
        self,
        *,
        organization_id,
        requester_employee_id,
        on_date: date,
        absence_type: str,
        now: datetime,
    ) -> ApprovalData:
        requester = self._person(requester_employee_id, on_date)
        if requester is None:
            return ApprovalData(
                requester=Requester(
                    employee_id=str(requester_employee_id),
                    role="employee",
                    manager_id=None,
                    org_unit_id="",
                ),
                people={},
                delegations=(),
                director_id=None,
                owner_id=None,
                employee_user_ids={},
            )
        chain_ids: list[object] = []
        current = requester
        for _ in range(3):
            if current is None or current.manager_employee_id is None:
                break
            chain_ids.append(current.manager_employee_id)
            current = self._person(current.manager_employee_id, on_date)
        people: dict[str, Person] = {}
        user_ids: dict[str, object] = {}
        for employee_id in chain_ids:
            person = self._person(employee_id, on_date)
            if person is not None:
                people[str(person.employee_id)] = Person(
                    id=str(person.employee_id),
                    role=person.role or "employee",
                    manager_id=(
                        str(person.manager_employee_id)
                        if person.manager_employee_id is not None
                        else None
                    ),
                    active=person.user_status == "active",
                    on_leave=self._on_leave(person.employee_id, on_date),
                )
                if person.user_id is not None:
                    user_ids[str(person.employee_id)] = person.user_id
        director_id = self._employee_for_role(organization_id, "director", now)
        owner_id = self._employee_for_role(organization_id, "owner", now)
        for role_id in (director_id, owner_id):
            if role_id is None:
                continue
            person = self._person(role_id, on_date)
            if person is not None:
                people[str(person.employee_id)] = Person(
                    id=str(person.employee_id),
                    role=person.role or "employee",
                    manager_id=(
                        str(person.manager_employee_id)
                        if person.manager_employee_id is not None
                        else None
                    ),
                    active=person.user_status == "active",
                    on_leave=self._on_leave(person.employee_id, on_date),
                )
                if person.user_id is not None:
                    user_ids[str(person.employee_id)] = person.user_id
        delegations = self._delegations(
            organization_id=organization_id,
            absence_type=absence_type,
            now=now,
            people=people,
            user_ids=user_ids,
            on_date=on_date,
        )
        for delegation in delegations:
            if delegation.to_id in people:
                continue
            person = self._person(delegation.to_id, on_date)
            if person is None:
                continue
            people[delegation.to_id] = Person(
                id=str(person.employee_id),
                role=person.role or "employee",
                manager_id=(
                    str(person.manager_employee_id)
                    if person.manager_employee_id is not None
                    else None
                ),
                active=person.user_status == "active",
                on_leave=self._on_leave(person.employee_id, on_date),
            )
            if person.user_id is not None:
                user_ids[delegation.to_id] = person.user_id
        return ApprovalData(
            requester=Requester(
                employee_id=str(requester.employee_id),
                role=requester.role,
                manager_id=(
                    str(requester.manager_employee_id)
                    if requester.manager_employee_id is not None
                    else None
                ),
                org_unit_id=str(requester.org_unit_id),
            ),
            people=people,
            delegations=delegations,
            director_id=str(director_id) if director_id is not None else None,
            owner_id=str(owner_id) if owner_id is not None else None,
            employee_user_ids=user_ids,
        )

    # -- helpers --------------------------------------------------------

    @staticmethod
    def _path(value: str) -> tuple[object, ...]:
        from uuid import UUID

        return tuple(UUID(part) for part in value.strip("/").split("/") if part)

    def _role_for_user(self, user_id, *, on_date: date) -> str:
        code = self._session.execute(
            text(
                """
                SELECT r.code FROM user_role_assignments a JOIN roles r ON r.id = a.role_id
                WHERE a.user_id = :user_id AND a.valid_from <= :now
                  AND (a.valid_to IS NULL OR :now < a.valid_to)
                ORDER BY r.rank DESC, r.code LIMIT 1
                """
            ),
            {"user_id": user_id, "now": _day_noon(on_date)},
        ).scalar_one_or_none()
        return code or "employee"

    def _requirements(self, employee: EmployeeSnapshot, period: DateRange):
        rows = self._session.execute(
            text(
                """
                SELECT * FROM coverage_requirements
                WHERE org_unit_id = ANY(:path) AND is_active
                  AND effective_from <= :ends_on
                  AND (effective_to IS NULL OR effective_to > :starts_on)
                ORDER BY id
                """
            ),
            {
                "path": list(employee.org_unit_path),
                "starts_on": period.starts_on,
                "ends_on": period.ends_on,
            },
        ).all()
        requirements: list[CoverageRequirement] = []
        for row in rows:
            weekdays = row.days_of_week or None
            requirements.append(
                CoverageRequirement(
                    id=row.id,
                    org_unit_id=row.org_unit_id,
                    role=row.applies_to_role,
                    required_staff=row.minimum_staff,
                    required_fte=_decimal(row.minimum_fte),
                    applies_on=CoverageAppliesOn(row.applies_on),
                    days_of_week=tuple(weekdays) if weekdays else (),
                    includes_holidays=row.includes_holidays,
                    severity=CoverageSeverity(row.severity),
                    effective_from=row.effective_from,
                    effective_to=row.effective_to,
                )
            )
        return tuple(requirements)

    def _empty_coverage(self, *, requirements) -> CoverageContext:
        return CoverageContext(
            requirements=tuple(requirements),
            employees=(),
            absences=(),
            result=CoverageResult(
                requirement_configured=bool(requirements),
                ok=True,
                required_staff=0,
                present_staff=0,
                shortfall=0,
                required_fte=Decimal("0"),
                present_fte=Decimal("0"),
                shortfall_fte=Decimal("0"),
                affected_units=(),
                checks=(),
                soft_alerts=(),
            ),
        )

    def _population(
        self, employee: EmployeeSnapshot, starts_on: date, ends_on: date
    ) -> tuple[CoverageEmployee, ...]:
        path = self._session.execute(
            text("SELECT path FROM org_units WHERE id = :id"),
            {"id": employee.org_unit_path[-1]},
        ).scalar_one()
        rows = self._session.execute(
            text(
                """
                SELECT e.id, e.status, e.hire_date, e.termination_date, e.schedule_id,
                       c.start_date AS contract_starts_on, c.end_date AS contract_ends_on,
                       ou.path AS org_unit_path, p.role_family AS role
                FROM employees e
                JOIN org_units ou ON ou.id = e.org_unit_id
                LEFT JOIN positions p ON p.id = e.position_id
                LEFT JOIN LATERAL (
                    SELECT start_date, end_date FROM employment_contracts
                    WHERE employee_id = e.id AND is_current
                    ORDER BY start_date DESC LIMIT 1
                ) c ON true
                WHERE ou.path LIKE :prefix AND e.status <> 'alumni'
                ORDER BY e.id
                """
            ),
            {"prefix": path + "%"},
        ).all()
        schedules = {
            row.id: _schedule(row)
            for row in self._session.execute(text("SELECT * FROM work_schedules")).all()
        }
        population: list[CoverageEmployee] = []
        for row in rows:
            status = CoverageEmployeeStatus(row.status)
            population.append(
                CoverageEmployee(
                    id=row.id,
                    org_unit_path=self._path(row.org_unit_path),
                    role=row.role,
                    status=status,
                    contract_starts_on=row.contract_starts_on or row.hire_date,
                    contract_ends_on=row.contract_ends_on,
                    last_working_day=row.termination_date,
                    schedule=schedules[row.schedule_id],
                )
            )
        return tuple(population)

    def _population_absences(
        self, employee_ids: tuple[object, ...], starts_on: date, ends_on: date
    ):
        if not employee_ids:
            return ()
        rows = self._session.execute(
            text(
                """
                SELECT a.*, t.code AS absence_type_code
                FROM absences a JOIN absence_types t ON t.id = a.absence_type_id
                WHERE a.employee_id = ANY(:ids)
                  AND a.status IN ('planned', 'active')
                  AND a.starts_on <= :ends_on AND a.ends_on >= :starts_on
                """
            ),
            {"ids": list(employee_ids), "starts_on": starts_on, "ends_on": ends_on},
        ).all()
        return tuple(self._interval(row) for row in rows)

    @staticmethod
    def _interval(row) -> AbsenceInterval:
        period = DateRange(row.starts_on, row.ends_on)
        unit = AbsenceUnit(row.unit)
        daily_hours = None
        if unit is AbsenceUnit.HOURS:
            per_day = _decimal(row.hours_count) / Decimal(period.days)
            daily_hours = {day: per_day for day in period}
        return AbsenceInterval(
            id=row.id,
            employee_id=row.employee_id,
            absence_type=AbsenceCode(row.absence_type_code),
            period=period,
            unit=unit,
            status=AbsenceStatus(row.status),
            daily_hours=daily_hours,
        )

    def _person(self, employee_id, on_date: date):
        return self._session.execute(
            text(
                """
                SELECT e.id AS employee_id, e.user_id AS user_id,
                       e.manager_employee_id, e.status, e.org_unit_id,
                       e.person_id, u.status AS user_status, u.preferred_locale,
                       (SELECT r.code FROM user_role_assignments a JOIN roles r ON r.id = a.role_id
                         WHERE a.user_id = e.user_id
                           AND a.valid_from <= :now
                           AND (a.valid_to IS NULL OR :now < a.valid_to)
                         ORDER BY r.rank DESC, r.code LIMIT 1) AS role
                FROM (
                    SELECT e.*, u2.id AS user_id FROM employees e
                    LEFT JOIN users u2 ON u2.person_id = e.person_id
                      AND u2.organization_id = e.organization_id
                ) e
                LEFT JOIN users u ON u.id = e.user_id
                WHERE e.id = :employee_id
                """
            ),
            {"employee_id": employee_id, "now": _day_noon(on_date)},
        ).one_or_none()

    def _on_leave(self, employee_id, on_date: date) -> bool:
        return (
            self._session.execute(
                text(
                    """
                    SELECT 1 FROM absences
                    WHERE employee_id = :employee_id
                      AND status IN ('planned', 'active')
                      AND starts_on <= :day AND ends_on >= :day
                    LIMIT 1
                    """
                ),
                {"employee_id": employee_id, "day": on_date},
            ).scalar_one_or_none()
            is not None
        )

    def _employee_for_role(self, organization_id, role_code: str, now: datetime):
        return self._session.execute(
            text(
                """
                SELECT e.id FROM users u
                JOIN user_role_assignments a ON a.user_id = u.id
                JOIN roles r ON r.id = a.role_id
                JOIN employees e ON e.person_id = u.person_id
                  AND e.organization_id = u.organization_id
                WHERE u.organization_id = :org AND r.code = :role
                  AND u.status = 'active' AND e.status <> 'alumni'
                  AND a.valid_from <= :now AND (a.valid_to IS NULL OR :now < a.valid_to)
                ORDER BY e.id LIMIT 1
                """
            ),
            {"org": organization_id, "role": role_code, "now": now},
        ).scalar_one_or_none()

    def _delegations(
        self,
        *,
        organization_id,
        absence_type: str,
        now: datetime,
        people: dict[str, Person],
        user_ids: dict[str, object],
        on_date: date,
    ) -> tuple[Delegation, ...]:
        rows = self._session.execute(
            text(
                """
                SELECT d.*, delegator.person_id AS delegator_person_id,
                       delegate.person_id AS delegate_person_id
                FROM delegation_rules d
                JOIN users delegator ON delegator.id = d.delegator_user_id
                JOIN users delegate ON delegate.id = d.delegate_user_id
                WHERE d.is_active AND d.revoked_at IS NULL
                  AND d.starts_at <= :now AND :now < d.ends_at
                  AND d.scope IN ('all', 'leave', 'sick')
                ORDER BY d.starts_at, d.id
                """
            ),
            {"now": now},
        ).all()
        delegations: list[Delegation] = []
        for row in rows:
            if row.scope == "sick" and absence_type != "sick":
                continue
            if row.scope == "leave" and absence_type == "sick":
                continue
            from_id = self._employee_for_person(row.delegator_person_id, organization_id)
            to_id = self._employee_for_person(row.delegate_person_id, organization_id)
            if from_id is None or to_id is None:
                continue
            types = (
                frozenset({AbsenceCode.SICK.value})
                if row.scope == "sick"
                else frozenset(code.value for code in AbsenceCode if code is not AbsenceCode.SICK)
            )
            delegations.append(
                Delegation(
                    from_id=str(from_id),
                    to_id=str(to_id),
                    effective_from=row.starts_at.date(),
                    effective_to=row.ends_at.date() + timedelta(days=1),
                    absence_types=types,
                    roles=frozenset(),
                    org_unit_ids=frozenset(),
                    reason_code=row.reason_code,
                )
            )
        return tuple(delegations)

    def _employee_for_person(self, person_id, organization_id):
        return self._session.execute(
            text(
                """
                SELECT id FROM employees
                WHERE person_id = :person_id AND organization_id = :org
                  AND status <> 'alumni'
                ORDER BY hire_date DESC LIMIT 1
                """
            ),
            {"person_id": person_id, "org": organization_id},
        ).scalar_one_or_none()
