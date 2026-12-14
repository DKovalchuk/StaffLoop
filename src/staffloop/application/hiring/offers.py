"""Offer use cases: create/send the offer, then accept it once and create the employee.

Acceptance is the single path that creates an Employee, an EmploymentContract, the schedule
assignment, the probation clause, the accrual start date and the onboarding checklist in one
unit of work (SPEC/02 INV-HIRE-01). The offer token is the only credential; it is single-use
and its SHA-256 is all that is stored.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

from staffloop.application.documents.hiring import GenerateHiringDocument
from staffloop.application.hiring.common import (
    HiringMutation,
    HiringUseCase,
    RandomTokenFactory,
    token_hash,
)
from staffloop.application.hiring.views import (
    document_meta_view,
    employee_summary_view,
    lifecycle_task_view,
    money,
    offer_view,
)
from staffloop.application.ports.hiring import TokenFactory
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.document import (
    Document,
    DocumentFamily,
    DocumentTemplate,
)
from staffloop.domain.hiring.candidate import Candidate, CandidateStatus, interview_summary
from staffloop.domain.hiring.offer import Offer, OfferStatus, add_months
from staffloop.domain.hiring.onboarding import ONBOARDING_CHECKLIST, OnboardingTask
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.contract import ContractTerm, EmploymentContract
from staffloop.domain.people.employee import Employee
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.errors import DomainError
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id
from staffloop.domain.shared.value_objects import Fte, Money

OFFER_MANAGE = "hiring.offer.manage"
_NAME = re.compile(r"\s+")


def _normalise_name(value: str) -> str:
    return _NAME.sub(" ", value.strip()).casefold()


def _probation_months(start: date, end: date | None) -> Decimal | None:
    if end is None:
        return None
    from staffloop.domain.hiring.offer import add_months

    for months in range(1, 7):
        if add_months(start, months) == end:
            return Decimal(months)
    raise ApplicationError("validation_failed", status=422)


def authorize_offer_document_read(
    uow: Any,
    *,
    document: Document | None,
    token: str,
    now: datetime,
    request_id: str | None = None,
) -> Offer | None:
    """Resolve the one-time candidate token for a P13 document read and audit it.

    Returns the offer when the token is the document's own unexpired offer token; None means
    the caller answers 404 without revealing whether the document exists (SPEC/04
    documents_read, SPEC/16 §13.1). The audit row carries ``public_token: true``.
    """
    if document is None or document.family is not DocumentFamily.OFFER or document.offer_id is None:
        return None
    offer = uow.offers.get_by_token_hash(token_hash(token))
    if offer is None or offer.id != document.offer_id:
        return None
    if offer.status is OfferStatus.EXPIRED or offer.is_expired(now=now):
        return None
    uow.audit.append(
        AuditRecord(
            organization_id=offer.organization_id,
            action="read_access_sensitive",
            entity_type="document",
            actor_type="system",
            occurred_at=now,
            entity_id=document.id,
            after_state={"public_token": True, "offer_id": str(offer.id)},
            outcome="success",
            request_id=request_id,
        )
    )
    uow.commit()
    return offer


class CreateOffer(HiringUseCase):
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        token_factory: TokenFactory | None = None,
        documents: GenerateHiringDocument | None = None,
    ) -> None:
        super().__init__(uow_factory, clock=clock)
        self._token_factory = token_factory or RandomTokenFactory()
        self._documents = documents

    def preview(
        self,
        *,
        actor_user_id: UUID,
        candidate_id: UUID,
        requisition_id: UUID,
        position_id: UUID,
        start_date: date,
        salary: Decimal,
        currency: str,
        probation_months: int,
        work_schedule_id: UUID,
        end_date: date | None,
        expires_at: datetime,
        locale: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate an offer without writing (agent dry_run, D-44)."""
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=OFFER_MANAGE,
                now=now,
                request_id=request_id,
                audit_denial=False,
            )
            candidate, requisition, template = self._validated(
                uow,
                actor=actor,
                candidate_id=candidate_id,
                requisition_id=requisition_id,
                position_id=position_id,
                start_date=start_date,
                salary=salary,
                currency=currency,
                probation_months=probation_months,
                work_schedule_id=work_schedule_id,
                end_date=end_date,
                expires_at=expires_at,
                locale=locale,
                now=now,
                require_template=True,
            )
        assert template is not None
        probation_end_date = (
            add_months(start_date, probation_months).isoformat() if probation_months else None
        )
        return {
            "candidate_id": str(candidate.id),
            "offer_preview": {
                "start_date": start_date.isoformat(),
                "salary": money(salary, currency),
                "probation_months": probation_months,
                "probation_end_date": probation_end_date,
                "expires_at": expires_at.isoformat(),
            },
            "documents": [
                {
                    "family": DocumentFamily.OFFER.value,
                    "locale": locale,
                    "template_version": template.template_version,
                }
            ],
            "checks": {
                "requisition_open": requisition.is_open,
                "candidate_status": candidate.status.value,
                "schedule_matches_fte": True,
            },
            "warnings": [],
        }

    def execute(
        self,
        *,
        actor_user_id: UUID,
        candidate_id: UUID,
        requisition_id: UUID,
        position_id: UUID,
        start_date: date,
        salary: Decimal,
        currency: str,
        probation_months: int,
        work_schedule_id: UUID,
        end_date: date | None,
        expires_at: datetime,
        send: bool,
        locale: str = "ro",
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=OFFER_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            candidate, requisition, _template = self._validated(
                uow,
                actor=actor,
                candidate_id=candidate_id,
                requisition_id=requisition_id,
                position_id=position_id,
                start_date=start_date,
                salary=salary,
                currency=currency,
                probation_months=probation_months,
                work_schedule_id=work_schedule_id,
                end_date=end_date,
                expires_at=expires_at,
                locale=locale,
                now=now,
                require_template=self._documents is not None,
            )
            offer = Offer.create(
                offer_id=uuid4(),
                organization_id=actor.organization_id,
                candidate_id=candidate.id,
                requisition_id=requisition.id,
                offer_no=uow.offers.next_offer_no(
                    organization_id=actor.organization_id, year=now.year
                ),
                position_id=position_id,
                org_unit_id=requisition.org_unit_id,
                work_schedule_id=work_schedule_id,
                term_type=requisition.term_type,
                fte=requisition.fte,
                salary=Money(amount=salary, currency=currency),
                start_date=start_date,
                end_date=end_date,
                probation_months=probation_months,
                expires_at=expires_at,
                created_by_user_id=actor.user_id,
                now=now,
            )
            raw_token: str | None = None
            if send:
                raw_token, hashed = self._token_factory.issue()
                offer.send(token_hash=hashed, now=now)
            uow.offers.add(offer)
            loaded_version = candidate.version
            if send:
                try:
                    candidate.make_offer(offer_id=offer.id, offer_no=offer.offer_no, now=now)
                except DomainError as error:
                    raise ApplicationError("state_conflict", status=409) from error
                uow.candidates.save(candidate, expected_version=loaded_version)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="offer.create",
                entity_type="offer",
                entity_id=offer.id,
                after_state={
                    "offer_no": offer.offer_no,
                    "status": offer.status.value,
                    "candidate_id": str(candidate.id),
                },
                request_id=request_id,
            )
            self._publish(uow, offer, organization_id=actor.organization_id)
            if candidate.has_events:
                self._publish(uow, candidate, organization_id=actor.organization_id)
            body = offer_view(offer, document=None)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        if self._documents is not None:
            document = self._generate_offer(
                actor_user_id=actor.user_id,
                organization_id=actor.organization_id,
                offer_id=offer.id,
                locale=locale,
            )
            if document is not None:
                body = offer_view(offer, document=document_meta_view(document))
                with self._uow_factory() as update:
                    stored = update.offers.get(offer.id)
                    if stored is not None:
                        stored.document_id = document.id
                        update.offers.save(stored, expected_version=stored.version)
                        update.commit()
        return HiringMutation(body=body, status_code=201, token=raw_token)

    def _validated(
        self,
        uow: UnitOfWork,
        *,
        actor: AccessProfile,
        candidate_id: UUID,
        requisition_id: UUID,
        position_id: UUID,
        start_date: date,
        salary: Decimal,
        currency: str,
        probation_months: int,
        work_schedule_id: UUID,
        end_date: date | None,
        expires_at: datetime,
        locale: str,
        now: datetime,
        require_template: bool,
    ) -> tuple[Candidate, Requisition, DocumentTemplate | None]:
        candidate = uow.candidates.get(candidate_id)
        requisition = uow.requisitions.get(requisition_id)
        if candidate is None or requisition is None:
            raise ApplicationError("not_found", status=404)
        if candidate.requisition_id != requisition.id:
            raise ApplicationError("validation_failed", status=422)
        if not requisition.is_open:
            raise ApplicationError("state_conflict", status=409)
        if uow.offers.active_for_candidate(candidate.id) is not None:
            raise ApplicationError("offer_exists", status=409)
        if candidate.status not in {CandidateStatus.INTERVIEW, CandidateStatus.DECISION}:
            raise ApplicationError("state_conflict", status=409)
        if requisition.term_type is ContractTerm.FIXED_TERM and end_date is None:
            raise ApplicationError("validation_failed", status=422)
        if requisition.term_type is not ContractTerm.FIXED_TERM and end_date is not None:
            raise ApplicationError("validation_failed", status=422)
        if not uow.provisioning.position_exists(
            organization_id=actor.organization_id, position_id=position_id
        ):
            raise ApplicationError("validation_failed", status=422)
        schedule = uow.provisioning.schedule(work_schedule_id)
        if schedule is None:
            raise ApplicationError("validation_failed", status=422)
        if Decimal(str(schedule.fte)) != requisition.fte.value:
            raise ApplicationError("validation_failed", status=422)
        if currency != requisition.salary_min.currency or not (
            requisition.salary_min.amount <= salary <= requisition.salary_max.amount
        ):
            raise ApplicationError("validation_failed", status=422)
        if expires_at <= now:
            raise ApplicationError("validation_failed", status=422)
        template: DocumentTemplate | None = None
        if require_template:
            # The SQL unit of work exposes the template repository; the shared protocol stays
            # in the identity port to avoid a document-context import cycle.
            template = cast(Any, uow).document_templates.active(
                organization_id=actor.organization_id,
                family=DocumentFamily.OFFER,
                locale=locale,
            )
            if template is None:
                raise ApplicationError("not_eligible", status=422)
        return candidate, requisition, template

    def _generate_offer(
        self, *, actor_user_id: UUID, organization_id: UUID, offer_id: UUID, locale: str
    ) -> Any:
        assert self._documents is not None
        try:
            return self._documents.offer(
                actor_user_id=actor_user_id,
                organization_id=organization_id,
                offer_id=offer_id,
                locale=locale,
            )
        except ApplicationError as error:
            if error.code == "document_template_not_found":
                return None
            raise


class AcceptOffer(HiringUseCase):
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        documents: GenerateHiringDocument | None = None,
    ) -> None:
        super().__init__(uow_factory, clock=clock)
        self._documents = documents

    def preview(
        self,
        *,
        offer_token_hash: str,
        full_name: str,
        consent: bool,
    ) -> dict[str, Any]:
        now = self._now()
        with self._uow_factory() as uow:
            offer = uow.offers.get_by_token_hash(offer_token_hash)
            if offer is None:
                raise ApplicationError("offer_token_invalid", status=401)
            if offer.status in {OfferStatus.ACCEPTED, OfferStatus.DECLINED}:
                raise ApplicationError("offer_already_accepted", status=409)
            if offer.status is OfferStatus.EXPIRED or offer.is_expired(now=now):
                raise ApplicationError("offer_expired", status=410)
            if offer.status is not OfferStatus.SENT:
                raise ApplicationError("state_conflict", status=409)
            if not consent:
                raise ApplicationError("validation_failed", status=422)
            candidate = uow.candidates.get(offer.candidate_id)
            if candidate is None:
                raise ApplicationError("not_found", status=404)
            expected_name = _normalise_name(f"{candidate.first_name} {candidate.last_name}")
            if _normalise_name(full_name) != expected_name:
                raise ApplicationError("validation_failed", status=422)
            if offer.position_id is None:
                raise ApplicationError("not_eligible", status=422)
            return {
                "offer_id": str(offer.id),
                "candidate_id": str(candidate.id),
                "candidate_full_name": f"{candidate.first_name} {candidate.last_name}",
                "start_date": offer.start_date.isoformat(),
                "position_id": str(offer.position_id),
                "employee_preview": {
                    "status": "active",
                    "org_unit_id": str(offer.org_unit_id),
                },
                "onboarding_task_titles": [task.key for task in ONBOARDING_CHECKLIST],
                "documents": [],
                "warnings": [],
            }

    def execute(
        self,
        *,
        token: str | None = None,
        offer_token_hash: str | None = None,
        full_name: str,
        consent: bool,
        locale: str,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        if offer_token_hash is None:
            if token is None:
                raise ApplicationError("offer_token_invalid", status=401)
            offer_token_hash = token_hash(token)
        with self._uow_factory() as uow:
            offer = uow.offers.get_by_token_hash(offer_token_hash)
            if offer is None:
                raise ApplicationError("offer_token_invalid", status=401)
            principal_id = offer.candidate_id
            replay = uow.idempotency.begin(
                organization_id=offer.organization_id,
                principal_id=principal_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            if offer.status.value == "accepted":
                raise ApplicationError("offer_already_accepted", status=409)
            if offer.status.value == "declined":
                raise ApplicationError("offer_already_accepted", status=409)
            if offer.status.value in {"expired"} or offer.is_expired(now=now):
                if offer.status.value == "sent":
                    offer.expire(now=now)
                    uow.offers.save(offer, expected_version=offer.version - 1)
                    self._audit_system(
                        uow,
                        organization_id=offer.organization_id,
                        now=now,
                        action="offer.expire",
                        entity_type="offer",
                        entity_id=offer.id,
                        after_state={"offer_no": offer.offer_no},
                        request_id=request_id,
                    )
                    self._publish(uow, offer, organization_id=offer.organization_id)
                    uow.commit()
                raise ApplicationError("offer_expired", status=410)
            if offer.status is not OfferStatus.SENT:
                raise ApplicationError("state_conflict", status=409)
            if not consent:
                raise ApplicationError("validation_failed", status=422)
            candidate = uow.candidates.get(offer.candidate_id)
            if candidate is None:
                raise ApplicationError("not_found", status=404)
            expected_name = _normalise_name(f"{candidate.first_name} {candidate.last_name}")
            if _normalise_name(full_name) != expected_name:
                raise ApplicationError("validation_failed", status=422)
            requisition = uow.requisitions.get(offer.requisition_id)
            if requisition is None:
                raise ApplicationError("not_found", status=404)
            work_schedule_id = offer.work_schedule_id
            schedule = (
                uow.provisioning.schedule(work_schedule_id)
                if work_schedule_id is not None
                else None
            )
            if schedule is None or work_schedule_id is None:
                raise ApplicationError("state_conflict", status=409)
            if offer.term_type is ContractTerm.FIXED_TERM and offer.end_date is None:
                raise ApplicationError("state_conflict", status=409)

            employee_id = uuid4()
            contract_id = uuid4()
            person_id = candidate.person_id or uow.provisioning.create_person(
                organization_id=offer.organization_id,
                first_name=candidate.first_name,
                last_name=candidate.last_name,
                email=candidate.email,
                phone=candidate.phone,
                locale=locale,
                now=now,
            )
            contract_no = uow.provisioning.next_contract_no(
                organization_id=offer.organization_id, year=offer.start_date.year
            )
            probation_months = _probation_months(offer.start_date, offer.probation_end_date)
            contract = EmploymentContract(
                id=contract_id,
                organization_id=offer.organization_id,
                employee_id=employee_id,
                contract_no=contract_no,
                contract_type="cim",
                term_type=offer.term_type,
                start_date=offer.start_date,
                end_date=offer.end_date,
                probation_applies=offer.probation_end_date is not None,
                probation_months=probation_months,
                probation_end_date=offer.probation_end_date,
                weekly_hours=schedule.weekly_hours,
                fte=offer.fte,
                gross_salary=offer.salary,
                signed_at=None,
                effective_from=offer.start_date,
                effective_to=None,
                terminated_at=None,
                termination_reason=None,
                is_current=True,
            )
            employee = Employee.hire(
                employee_id=employee_id,
                organization_id=offer.organization_id,
                person_id=person_id,
                employee_no=uow.provisioning.next_employee_no(
                    organization_id=offer.organization_id
                ),
                org_unit_id=offer.org_unit_id,
                schedule_id=work_schedule_id,
                hire_date=offer.start_date,
                fte=Fte(offer.fte.value),
                contract=contract,
                now=now,
                position_id=offer.position_id,
                manager_employee_id=requisition.hiring_manager_employee_id,
            )
            uow.employees.add(employee)
            tasks = tuple(
                OnboardingTask.create(
                    task_id=uuid4(),
                    organization_id=offer.organization_id,
                    employee_id=employee_id,
                    spec=spec,
                    now=now,
                )
                for spec in ONBOARDING_CHECKLIST
            )
            uow.onboarding_tasks.add_many(tasks)
            for task in tasks:
                uow.events.append(
                    DomainEvent(
                        event_id=new_id(),
                        event_type="task.created",
                        event_version=1,
                        occurred_at=now,
                        aggregate_type="lifecycle_task",
                        aggregate_id=task.id,
                        aggregate_version=task.version,
                        actor_type="system",
                        payload={
                            "employee_id": str(employee_id),
                            "task_type": task.task_type,
                            "sequence": task.sequence,
                        },
                    ),
                    organization_id=offer.organization_id,
                )

            loaded_offer_version = offer.version
            offer.accept(now=now)
            uow.offers.save(offer, expected_version=loaded_offer_version)

            loaded_candidate_version = candidate.version
            candidate.accept_offer(offer_id=offer.id, now=now)
            candidate.hire(
                employee_id=employee_id,
                contract_id=contract_id,
                onboarding_task_ids=tuple(task.id for task in tasks),
                now=now,
            )
            uow.candidates.save(candidate, expected_version=loaded_candidate_version)
            if requisition.is_open:
                hired = uow.candidates.hired_count(requisition.id)
                if hired >= requisition.headcount:
                    loaded_requisition_version = requisition.version
                    requisition.fill(now=now)
                    uow.requisitions.save(requisition, expected_version=loaded_requisition_version)
                    self._publish(uow, requisition, organization_id=offer.organization_id)

            summary = None
            if candidate.interviews:
                last = sorted(candidate.interviews, key=lambda item: item.round)[-1]
                summary = interview_summary(candidate, last.id)
            decision_evidence = {
                "offer_no": offer.offer_no,
                "candidate_id": str(candidate.id),
                "employee_id": str(employee_id),
                "contract_id": str(contract_id),
                "scorecards": (
                    [rec.value for _, rec in summary.recommendations] if summary else []
                ),
                "dissent_detected": bool(summary.dissent_detected) if summary else False,
            }
            self._audit_system(
                uow,
                organization_id=offer.organization_id,
                now=now,
                action="offer.accept",
                entity_type="offer",
                entity_id=offer.id,
                after_state=decision_evidence,
                request_id=request_id,
            )
            self._audit_system(
                uow,
                organization_id=offer.organization_id,
                now=now,
                action="hire.accepted",
                entity_type="candidate",
                entity_id=candidate.id,
                after_state=decision_evidence,
                request_id=request_id,
            )
            self._publish(uow, offer, organization_id=offer.organization_id)
            self._publish(uow, employee, organization_id=offer.organization_id)
            self._publish(uow, candidate, organization_id=offer.organization_id)
            body: dict[str, Any] = {
                "offer_id": str(offer.id),
                "offer_status": offer.status.value,
                "candidate_id": str(candidate.id),
                "candidate_status": candidate.status.value,
                "employee": employee_summary_view(
                    employee_id=employee.id,
                    status=employee.status.value,
                    org_unit_id=employee.org_unit_id,
                    position_id=employee.position_id,
                    manager_employee_id=employee.manager_employee_id,
                    fte=employee.fte.value,
                ),
                "contract_id": str(contract_id),
                "onboarding_tasks": [lifecycle_task_view(task) for task in tasks],
                "documents": [],
                "accepted_at": now.isoformat(),
                "state_transition": {
                    "from": "offer_sent",
                    "to": "hired",
                    "trigger": "offer_accept",
                },
            }
            uow.idempotency.complete(
                principal_id=principal_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        if self._documents is not None:
            try:
                document = self._documents.cim(
                    actor_user_id=offer.created_by_user_id,
                    organization_id=offer.organization_id,
                    employee_id=employee_id,
                )
            except ApplicationError as error:
                if error.code != "document_template_not_found":
                    raise
                document = None
            if document is not None:
                body["documents"] = [document_meta_view(document)]
        return HiringMutation(body=body, status_code=201)
