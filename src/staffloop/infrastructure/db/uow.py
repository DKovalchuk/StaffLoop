"""SQLAlchemy unit of work for the identity/access and administration contexts."""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from staffloop.infrastructure.audit.sql import SqlAuditLog
from staffloop.infrastructure.db.repositories.access import SqlAccessDirectory
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.repositories.delegation import SqlDelegationRepository
from staffloop.infrastructure.db.repositories.employee import SqlEmployeeRepository
from staffloop.infrastructure.db.repositories.hiring import (
    SqlCandidateRepository,
    SqlHireProvisioning,
    SqlHiringScheduling,
    SqlOfferRepository,
    SqlOnboardingTaskRepository,
    SqlRequisitionRepository,
)
from staffloop.infrastructure.db.repositories.idempotency import SqlIdempotencyStore
from staffloop.infrastructure.db.repositories.reference import SqlReferenceRepository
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
        self.provisioning = SqlHireProvisioning(self._session)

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
