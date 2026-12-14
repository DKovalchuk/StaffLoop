"""SQLAlchemy repositories for the hiring context and the hire-side provisioning reads.

The repositories own the transaction boundary of one aggregate each: load and save never
commit. Optimistic locking uses the aggregate ``version``; interview and scorecard members are
upserted by id inside the candidate save.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.application.ports.hiring import (
    HiringOption,
    RequisitionFormOptions,
    RequisitionSummary,
)
from staffloop.domain.hiring.candidate import Candidate
from staffloop.domain.hiring.offer import Offer
from staffloop.domain.hiring.onboarding import OnboardingTask
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.employee import EmployeeStatus
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.domain.shared.value_objects import DateRange
from staffloop.infrastructure.db.mappers.hiring import (
    candidate_to_domain,
    candidate_to_row,
    interview_to_row,
    offer_to_domain,
    offer_to_row,
    onboarding_task_to_row,
    requisition_to_domain,
    requisition_to_row,
    schedule_to_domain,
    scorecard_to_row,
)
from staffloop.infrastructure.db.tables.absences import absences
from staffloop.infrastructure.db.tables.hiring import (
    candidates,
    interviews,
    offers,
    requisitions,
    scorecards,
)
from staffloop.infrastructure.db.tables.identity_access import org_units, people
from staffloop.infrastructure.db.tables.lifecycle import lifecycle_tasks
from staffloop.infrastructure.db.tables.people import (
    employees,
    employment_contracts,
    positions,
    work_schedules,
)

BUSINESS_TIMEZONE = ZoneInfo("Europe/Chisinau")


class SqlRequisitionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, requisition_id: UUID) -> Requisition | None:
        row = self._session.execute(
            sa.select(requisitions).where(requisitions.c.id == requisition_id)
        ).one_or_none()
        return requisition_to_domain(row) if row is not None else None

    def add(self, requisition: Requisition) -> None:
        self._session.execute(sa.insert(requisitions).values(**requisition_to_row(requisition)))
        self._session.flush()

    def save(self, requisition: Requisition, *, expected_version: int) -> None:
        row = requisition_to_row(requisition)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                sa.update(requisitions)
                .where(
                    requisitions.c.id == requisition.id,
                    requisitions.c.version == expected_version,
                )
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "requisition.version.stale",
                details={"requisition_id": str(requisition.id)},
            )
        self._session.flush()

    def list_page(
        self,
        *,
        organization_id: UUID,
        org_unit_id: UUID | None = None,
        open_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Requisition], int]:
        conditions = [requisitions.c.organization_id == organization_id]
        if org_unit_id is not None:
            conditions.append(requisitions.c.org_unit_id == org_unit_id)
        if open_only:
            conditions.extend(
                [requisitions.c.opened_at.is_not(None), requisitions.c.closed_at.is_(None)]
            )
        total = self._session.execute(
            sa.select(sa.func.count()).select_from(requisitions).where(*conditions)
        ).scalar_one()
        rows = self._session.execute(
            sa.select(requisitions)
            .where(*conditions)
            .order_by(requisitions.c.created_at.desc(), requisitions.c.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return [requisition_to_domain(row) for row in rows], int(total)

    def filled_counts(self, requisition_ids: list[UUID]) -> dict[UUID, int]:
        if not requisition_ids:
            return {}
        rows = self._session.execute(
            sa.select(candidates.c.requisition_id, sa.func.count())
            .where(
                candidates.c.requisition_id.in_(requisition_ids),
                candidates.c.status == "hired",
            )
            .group_by(candidates.c.requisition_id)
        ).all()
        return {row[0]: int(row[1]) for row in rows}

    def candidate_counts(self, requisition_ids: list[UUID]) -> dict[UUID, int]:
        if not requisition_ids:
            return {}
        rows = self._session.execute(
            sa.select(candidates.c.requisition_id, sa.func.count())
            .where(candidates.c.requisition_id.in_(requisition_ids))
            .group_by(candidates.c.requisition_id)
        ).all()
        return {row[0]: int(row[1]) for row in rows}

    def form_options(self, *, organization_id: UUID) -> RequisitionFormOptions:
        """Read the F-08 select choices; ordering is stable so the HTML is deterministic."""
        unit_rows = self._session.execute(
            sa.select(org_units.c.id, org_units.c.name)
            .where(
                org_units.c.organization_id == organization_id,
                org_units.c.is_active.is_(True),
            )
            .order_by(org_units.c.name)
        ).all()
        position_rows = self._session.execute(
            sa.select(positions.c.id, positions.c.title)
            .where(
                positions.c.organization_id == organization_id,
                positions.c.is_active.is_(True),
            )
            .order_by(positions.c.title)
        ).all()
        manager_rows = self._session.execute(
            sa.select(employees.c.id, people.c.first_name, people.c.last_name)
            .join(people, people.c.id == employees.c.person_id)
            .where(
                employees.c.organization_id == organization_id,
                employees.c.status.in_(
                    (EmployeeStatus.ACTIVE.value, EmployeeStatus.ON_LEAVE.value)
                ),
            )
            .order_by(people.c.last_name, people.c.first_name)
        ).all()
        return RequisitionFormOptions(
            org_units=tuple(HiringOption(value=str(row.id), label=row.name) for row in unit_rows),
            positions=tuple(
                HiringOption(value=str(row.id), label=row.title) for row in position_rows
            ),
            managers=tuple(
                HiringOption(value=str(row.id), label=f"{row.first_name} {row.last_name}")
                for row in manager_rows
            ),
        )

    def requisition_summaries(self, *, organization_id: UUID) -> tuple[RequisitionSummary, ...]:
        rows = self._session.execute(
            sa.select(
                requisitions.c.id,
                requisitions.c.title,
                requisitions.c.opened_at,
                requisitions.c.closed_at,
            )
            .where(requisitions.c.organization_id == organization_id)
            .order_by(requisitions.c.created_at.desc(), requisitions.c.id)
        ).all()
        return tuple(
            RequisitionSummary(
                requisition_id=row.id,
                title=row.title,
                is_open=row.opened_at is not None and row.closed_at is None,
            )
            for row in rows
        )

    def next_code(self, *, organization_id: UUID, year: int) -> str:
        count = self._session.execute(
            sa.select(sa.func.count())
            .select_from(requisitions)
            .where(requisitions.c.organization_id == organization_id)
        ).scalar_one()
        return f"VAC-{year}-{int(count) + 1:03d}"


class SqlCandidateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # ------------------------------------------------------------------ reads
    def get(self, candidate_id: UUID) -> Candidate | None:
        row = self._session.execute(
            sa.select(candidates).where(candidates.c.id == candidate_id)
        ).one_or_none()
        if row is None:
            return None
        interview_rows = self._session.execute(
            sa.select(interviews)
            .where(interviews.c.candidate_id == candidate_id)
            .order_by(interviews.c.round)
        ).all()
        interview_ids = [interview.id for interview in interview_rows]
        scorecard_rows = (
            self._session.execute(
                sa.select(scorecards)
                .where(scorecards.c.interview_id.in_(interview_ids))
                .order_by(scorecards.c.created_at, scorecards.c.id)
            ).all()
            if interview_ids
            else []
        )
        return candidate_to_domain(row, list(interview_rows), list(scorecard_rows))

    def get_by_interview(self, interview_id: UUID) -> Candidate | None:
        candidate_id = self._session.execute(
            sa.select(interviews.c.candidate_id).where(interviews.c.id == interview_id)
        ).scalar_one_or_none()
        if candidate_id is None:
            return None
        return self.get(candidate_id)

    def list_page(
        self,
        *,
        organization_id: UUID,
        requisition_id: UUID | None = None,
        candidate_id: UUID | None = None,
        status: str | None = None,
        query: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Candidate], int]:
        conditions = [candidates.c.organization_id == organization_id]
        if requisition_id is not None:
            conditions.append(candidates.c.requisition_id == requisition_id)
        if candidate_id is not None:
            conditions.append(candidates.c.id == candidate_id)
        if status is not None:
            conditions.append(candidates.c.status == status)
        if query:
            pattern = f"%{query.strip().lower()}%"
            conditions.append(
                sa.or_(
                    sa.func.lower(candidates.c.first_name).like(pattern),
                    sa.func.lower(candidates.c.last_name).like(pattern),
                    sa.func.lower(candidates.c.email).like(pattern),
                )
            )
        total = self._session.execute(
            sa.select(sa.func.count()).select_from(candidates).where(*conditions)
        ).scalar_one()
        rows = self._session.execute(
            sa.select(candidates)
            .where(*conditions)
            .order_by(candidates.c.applied_at.desc(), candidates.c.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        ids = [row.id for row in rows]
        if not ids:
            return [], int(total)
        interview_rows = self._session.execute(
            sa.select(interviews)
            .where(interviews.c.candidate_id.in_(ids))
            .order_by(interviews.c.round)
        ).all()
        interview_ids = [row.id for row in interview_rows]
        scorecard_rows = (
            self._session.execute(
                sa.select(scorecards)
                .where(scorecards.c.interview_id.in_(interview_ids))
                .order_by(scorecards.c.created_at, scorecards.c.id)
            ).all()
            if interview_ids
            else []
        )
        by_candidate: dict[UUID, list[Any]] = defaultdict(list)
        for row in interview_rows:
            by_candidate[row.candidate_id].append(row)
        by_interview: dict[UUID, list[Any]] = defaultdict(list)
        for row in scorecard_rows:
            by_interview[row.interview_id].append(row)
        items = [
            candidate_to_domain(
                row,
                by_candidate[row.id],
                [
                    scorecard
                    for interview in by_candidate[row.id]
                    for scorecard in by_interview[interview.id]
                ],
            )
            for row in rows
        ]
        return items, int(total)

    # ------------------------------------------------------------------ writes
    def hired_count(self, requisition_id: UUID) -> int:
        return int(
            self._session.execute(
                sa.select(sa.func.count())
                .select_from(candidates)
                .where(
                    candidates.c.requisition_id == requisition_id,
                    candidates.c.status == "hired",
                )
            ).scalar_one()
        )

    def status_counts(self, *, organization_id: UUID) -> dict[str, int]:
        rows = self._session.execute(
            sa.select(candidates.c.status, sa.func.count())
            .where(candidates.c.organization_id == organization_id)
            .group_by(candidates.c.status)
        ).all()
        return {row[0]: int(row[1]) for row in rows}

    def interviewer_options(self, *, organization_id: UUID) -> tuple[HiringOption, ...]:
        rows = self._session.execute(
            sa.select(employees.c.id, people.c.first_name, people.c.last_name)
            .join(people, people.c.id == employees.c.person_id)
            .where(
                employees.c.organization_id == organization_id,
                employees.c.status.in_(
                    (EmployeeStatus.ACTIVE.value, EmployeeStatus.ON_LEAVE.value)
                ),
            )
            .order_by(people.c.last_name, people.c.first_name)
        ).all()
        return tuple(
            HiringOption(value=str(row.id), label=f"{row.first_name} {row.last_name}")
            for row in rows
        )

    def add(self, candidate: Candidate) -> None:
        self._session.execute(sa.insert(candidates).values(**candidate_to_row(candidate)))
        for interview in candidate.interviews:
            self._session.execute(sa.insert(interviews).values(**interview_to_row(interview)))
        for scorecard in candidate.scorecards:
            self._session.execute(sa.insert(scorecards).values(**scorecard_to_row(scorecard)))
        self._session.flush()

    def save(self, candidate: Candidate, *, expected_version: int) -> None:
        row = candidate_to_row(candidate)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                sa.update(candidates)
                .where(candidates.c.id == candidate.id, candidates.c.version == expected_version)
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "candidate.version.stale", details={"candidate_id": str(candidate.id)}
            )
        self._upsert_members(candidate)
        self._session.flush()

    def _upsert_members(self, candidate: Candidate) -> None:
        existing_interviews: set[UUID] = set(
            self._session.execute(
                sa.select(interviews.c.id).where(interviews.c.candidate_id == candidate.id)
            ).scalars()
        )
        for interview in candidate.interviews:
            values = interview_to_row(interview)
            if interview.id in existing_interviews:
                self._session.execute(
                    sa.update(interviews).where(interviews.c.id == interview.id).values(**values)
                )
            else:
                self._session.execute(sa.insert(interviews).values(**values))
        member_interview_ids = [interview.id for interview in candidate.interviews]
        existing_scorecards: set[UUID] = (
            set(
                self._session.execute(
                    sa.select(scorecards.c.id).where(
                        scorecards.c.interview_id.in_(member_interview_ids)
                    )
                ).scalars()
            )
            if member_interview_ids
            else set()
        )
        for scorecard in candidate.scorecards:
            values = scorecard_to_row(scorecard)
            if scorecard.id in existing_scorecards:
                self._session.execute(
                    sa.update(scorecards).where(scorecards.c.id == scorecard.id).values(**values)
                )
            else:
                self._session.execute(sa.insert(scorecards).values(**values))


class SqlOfferRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, offer_id: UUID) -> Offer | None:
        row = self._session.execute(sa.select(offers).where(offers.c.id == offer_id)).one_or_none()
        return offer_to_domain(row) if row is not None else None

    def get_by_token_hash(self, token_hash: str) -> Offer | None:
        row = self._session.execute(
            sa.select(offers).where(offers.c.acceptance_token_hash == token_hash)
        ).one_or_none()
        return offer_to_domain(row) if row is not None else None

    def active_for_candidate(self, candidate_id: UUID) -> Offer | None:
        row = self._session.execute(
            sa.select(offers)
            .where(
                offers.c.candidate_id == candidate_id,
                offers.c.status.in_(("draft", "sent")),
            )
            .order_by(offers.c.created_at.desc())
            .limit(1)
        ).one_or_none()
        return offer_to_domain(row) if row is not None else None

    def add(self, offer: Offer) -> None:
        self._session.execute(sa.insert(offers).values(**offer_to_row(offer)))
        self._session.flush()

    def save(self, offer: Offer, *, expected_version: int) -> None:
        row = offer_to_row(offer)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                sa.update(offers)
                .where(offers.c.id == offer.id, offers.c.version == expected_version)
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict("offer.version.stale", details={"offer_id": str(offer.id)})
        self._session.flush()

    def next_offer_no(self, *, organization_id: UUID, year: int) -> str:
        count = self._session.execute(
            sa.select(sa.func.count())
            .select_from(offers)
            .where(
                offers.c.organization_id == organization_id,
                offers.c.offer_no.like(f"OF-{year}-%"),
            )
        ).scalar_one()
        return f"OF-{year}-{int(count) + 1:04d}"


class SqlOnboardingTaskRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, tasks: tuple[OnboardingTask, ...]) -> None:
        if not tasks:
            return
        self._session.execute(
            sa.insert(lifecycle_tasks).values([onboarding_task_to_row(task) for task in tasks])
        )
        self._session.flush()

    def list_for_employee(self, employee_id: UUID) -> list[OnboardingTask]:
        rows = self._session.execute(
            sa.select(lifecycle_tasks)
            .where(lifecycle_tasks.c.employee_id == employee_id)
            .order_by(lifecycle_tasks.c.sequence, lifecycle_tasks.c.id)
        ).all()
        from staffloop.infrastructure.db.mappers.hiring import onboarding_task_to_domain

        return [onboarding_task_to_domain(row) for row in rows]


class SqlHiringScheduling:
    """Read model for the interview slot search: schedules, absences and interviews."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def employee_schedule_ids(self, employee_ids: tuple[UUID, ...]) -> dict[UUID, UUID]:
        rows = self._session.execute(
            sa.select(employees.c.id, employees.c.schedule_id).where(
                employees.c.id.in_(employee_ids)
            )
        ).all()
        return {row[0]: row[1] for row in rows}

    def schedules(self, schedule_ids: tuple[UUID, ...]) -> dict[UUID, Any]:
        if not schedule_ids:
            return {}
        rows = self._session.execute(
            sa.select(work_schedules).where(work_schedules.c.id.in_(schedule_ids))
        ).all()
        return {row.id: schedule_to_domain(row) for row in rows}

    def busy_intervals(
        self, *, employee_ids: tuple[UUID, ...], window: DateRange
    ) -> tuple[Any, ...]:
        from staffloop.domain.availability.interview_slots import BusyInterval, BusyKind

        window_start = datetime.combine(
            window.starts_on, time.min, tzinfo=BUSINESS_TIMEZONE
        ).astimezone(UTC)
        window_end = datetime.combine(
            window.ends_on + timedelta(days=1), time.min, tzinfo=BUSINESS_TIMEZONE
        ).astimezone(UTC)
        busy: list[Any] = []
        interview_rows = self._session.execute(
            sa.select(interviews).where(
                interviews.c.scheduled_at.is_not(None),
                interviews.c.scheduled_at >= window_start,
                interviews.c.scheduled_at < window_end,
            )
        ).all()
        for row in interview_rows:
            members = {UUID(str(item)) for item in row.interviewer_employee_ids}
            for employee_id in employee_ids:
                if employee_id not in members:
                    continue
                busy.append(
                    BusyInterval(
                        employee_id=employee_id,
                        starts_at=row.scheduled_at,
                        ends_at=row.scheduled_at + timedelta(minutes=row.duration_minutes),
                        kind=BusyKind.INTERVIEW,
                    )
                )
        absence_rows = self._session.execute(
            sa.select(absences).where(
                absences.c.employee_id.in_(employee_ids),
                absences.c.status.in_(("planned", "active", "completed")),
                absences.c.starts_on <= window.ends_on,
                absences.c.ends_on >= window.starts_on,
            )
        ).all()
        for row in absence_rows:
            busy.append(
                BusyInterval(
                    employee_id=row.employee_id,
                    starts_at=datetime.combine(row.starts_on, time.min, tzinfo=BUSINESS_TIMEZONE),
                    ends_at=datetime.combine(
                        row.ends_on + timedelta(days=1), time.min, tzinfo=BUSINESS_TIMEZONE
                    ),
                    kind=BusyKind.ABSENCE,
                )
            )
        return tuple(busy)


class SqlHireProvisioning:
    """Hire-side reads and inserts that are not part of a hiring aggregate."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_person(
        self,
        *,
        organization_id: UUID,
        first_name: str,
        last_name: str,
        email: str,
        phone: str | None,
        locale: str,
        now: datetime,
    ) -> UUID:
        existing = self._session.execute(
            sa.select(people.c.id).where(
                people.c.organization_id == organization_id,
                sa.func.lower(people.c.email) == email.strip().lower(),
                people.c.email.is_not(None),
            )
        ).scalar_one_or_none()
        if existing is not None:
            # A person is unique per organisation and email; an internal candidate who
            # already has a person row is linked, never duplicated.
            return existing
        person_id = uuid4()
        self._session.execute(
            sa.insert(people).values(
                id=person_id,
                organization_id=organization_id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=phone,
                locale=locale,
                created_at=now,
                updated_at=now,
                version=0,
            )
        )
        self._session.flush()
        return person_id

    def next_employee_no(self, *, organization_id: UUID) -> str:
        count = self._session.execute(
            sa.select(sa.func.count())
            .select_from(employees)
            .where(employees.c.organization_id == organization_id)
        ).scalar_one()
        return f"EMP-{int(count) + 1:04d}"

    def next_contract_no(self, *, organization_id: UUID, year: int) -> str:
        count = self._session.execute(
            sa.select(sa.func.count())
            .select_from(employment_contracts)
            .where(
                employment_contracts.c.organization_id == organization_id,
                employment_contracts.c.contract_no.like(f"CIM-{year}-%"),
            )
        ).scalar_one()
        return f"CIM-{year}-{int(count) + 1:03d}"

    def schedule(self, schedule_id: UUID) -> Any | None:
        row = self._session.execute(
            sa.select(work_schedules).where(work_schedules.c.id == schedule_id)
        ).one_or_none()
        return schedule_to_domain(row) if row is not None else None

    def active_schedules(self, *, organization_id: UUID, fte: Decimal) -> tuple[HiringOption, ...]:
        """F-13 wizard choices: active schedules whose FTE matches the requisition."""
        rows = self._session.execute(
            sa.select(work_schedules.c.id, work_schedules.c.name)
            .where(
                work_schedules.c.organization_id == organization_id,
                work_schedules.c.is_active.is_(True),
                work_schedules.c.fte == fte,
            )
            .order_by(work_schedules.c.name)
        ).all()
        return tuple(HiringOption(value=str(row.id), label=row.name) for row in rows)

    def org_unit_exists(self, *, organization_id: UUID, org_unit_id: UUID) -> bool:
        return (
            self._session.execute(
                sa.select(org_units.c.id).where(
                    org_units.c.id == org_unit_id,
                    org_units.c.organization_id == organization_id,
                )
            ).scalar_one_or_none()
            is not None
        )

    def position_exists(self, *, organization_id: UUID, position_id: UUID) -> bool:
        return (
            self._session.execute(
                sa.select(positions.c.id).where(
                    positions.c.id == position_id,
                    positions.c.organization_id == organization_id,
                )
            ).scalar_one_or_none()
            is not None
        )
