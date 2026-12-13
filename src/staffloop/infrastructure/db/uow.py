"""SQLAlchemy unit of work for the identity/access and administration contexts."""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from staffloop.infrastructure.audit.sql import SqlAuditLog
from staffloop.infrastructure.db.repositories.absence import (
    SqlAbsenceRepository,
    SqlAbsenceTypeRepository,
    SqlLeaveBalanceRepository,
)
from staffloop.infrastructure.db.repositories.access import SqlAccessDirectory
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.repositories.agent_read import SqlAgentRequestReadModel
from staffloop.infrastructure.db.repositories.agent_token import SqlAgentTokenRepository
from staffloop.infrastructure.db.repositories.cabinet_read import SqlCabinetReadModel
from staffloop.infrastructure.db.repositories.calendar_read import SqlCalendarReadModel
from staffloop.infrastructure.db.repositories.confirm_token import SqlConfirmTokenRepository
from staffloop.infrastructure.db.repositories.decision_traces import SqlDecisionTraceRepository
from staffloop.infrastructure.db.repositories.delegation import SqlDelegationRepository
from staffloop.infrastructure.db.repositories.demo_read import SqlDemoReadModel
from staffloop.infrastructure.db.repositories.demo_state import SqlDemoStateRepository
from staffloop.infrastructure.db.repositories.documents import (
    SqlDocumentRepository,
    SqlDocumentTemplateRepository,
)
from staffloop.infrastructure.db.repositories.dossier_read import SqlDossierReadModel
from staffloop.infrastructure.db.repositories.employee import SqlEmployeeRepository
from staffloop.infrastructure.db.repositories.export_token import SqlExportTokenRepository
from staffloop.infrastructure.db.repositories.hiring import (
    SqlCandidateRepository,
    SqlHireProvisioning,
    SqlHiringScheduling,
    SqlOfferRepository,
    SqlOnboardingTaskRepository,
    SqlRequisitionRepository,
)
from staffloop.infrastructure.db.repositories.hiring_document_read import (
    SqlHiringDocumentReadModel,
)
from staffloop.infrastructure.db.repositories.idempotency import SqlIdempotencyStore
from staffloop.infrastructure.db.repositories.notifications import SqlNotificationRepository
from staffloop.infrastructure.db.repositories.offboarding import (
    SqlCompensationRuleRepository,
    SqlNoticeRuleRepository,
    SqlOffboardingRepository,
)
from staffloop.infrastructure.db.repositories.offboarding_read import SqlOffboardingReadModel
from staffloop.infrastructure.db.repositories.outbox import SqlOutboxRepository
from staffloop.infrastructure.db.repositories.payroll import SqlPayrollRepository
from staffloop.infrastructure.db.repositories.payroll_read import SqlPayrollExportReadModel
from staffloop.infrastructure.db.repositories.reference import SqlReferenceRepository
from staffloop.infrastructure.db.repositories.requests import SqlRequestRepository
from staffloop.infrastructure.db.repositories.requests_read import SqlRequestReadModel
from staffloop.infrastructure.db.repositories.user import (
    SqlUserRepository,
    SqlUserSessionRepository,
)
from staffloop.infrastructure.events.sql import SqlEventLog


class SqlUnitOfWork:
    """One session, one transaction, one commit by the use case."""

    def __init__(self, engine: Engine) -> None:
        self._session = Session(engine)
        self.users = SqlUserRepository(self._session)
        self.sessions = SqlUserSessionRepository(self._session)
        self.roles = SqlRoleRepository(self._session)
        self.assignments = SqlUserRoleAssignmentRepository(self._session)
        self.delegations = SqlDelegationRepository(self._session)
        self.references = SqlReferenceRepository(self._session)
        self.agent_tokens = SqlAgentTokenRepository(self._session)
        self.confirm_tokens = SqlConfirmTokenRepository(self._session)
        self.export_tokens = SqlExportTokenRepository(self._session)
        self.agent_read = SqlAgentRequestReadModel(self._session)
        self.directory = SqlAccessDirectory(self._session)
        self.audit = SqlAuditLog(self._session)
        self.events = SqlEventLog(self._session)
        self.idempotency = SqlIdempotencyStore(self._session)
        self.requisitions = SqlRequisitionRepository(self._session)
        self.candidates = SqlCandidateRepository(self._session)
        self.employees = SqlEmployeeRepository(self._session)
        self.offers = SqlOfferRepository(self._session)
        self.onboarding_tasks = SqlOnboardingTaskRepository(self._session)
        self.scheduling = SqlHiringScheduling(self._session)
        self.hiring_document_read = SqlHiringDocumentReadModel(self._session)
        self.provisioning = SqlHireProvisioning(self._session)
        self.requests = SqlRequestRepository(self._session)
        self.traces = SqlDecisionTraceRepository(self._session)
        self.outbox = SqlOutboxRepository(self._session)
        self.notifications = SqlNotificationRepository(self._session)
        self.payroll = SqlPayrollRepository(self._session)
        self.payroll_read = SqlPayrollExportReadModel(self._session)
        self.documents = SqlDocumentRepository(self._session)
        self.document_templates = SqlDocumentTemplateRepository(self._session)
        self.dossier_read = SqlDossierReadModel(self._session)
        self.absences = SqlAbsenceRepository(self._session)
        self.balances = SqlLeaveBalanceRepository(self._session)
        self.absence_types = SqlAbsenceTypeRepository(self._session)
        self.request_read = SqlRequestReadModel(self._session)
        self.offboarding = SqlOffboardingRepository(self._session)
        self.offboarding_read = SqlOffboardingReadModel(self._session)
        self.notice_rules = SqlNoticeRuleRepository(self._session)
        self.compensation_rules = SqlCompensationRuleRepository(self._session)
        self.cabinet_read = SqlCabinetReadModel(self._session)
        self.demo_read = SqlDemoReadModel(self._session)
        self.calendar_read = SqlCalendarReadModel(self._session)
        self.demo_state = SqlDemoStateRepository(self._session)

    def __enter__(self) -> SqlUnitOfWork:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None:
        self._session.close()
        return None

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()


class SqlUnitOfWorkFactory:
    """Build a fresh unit of work per use case."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def __call__(self) -> SqlUnitOfWork:
        return SqlUnitOfWork(self._engine)
