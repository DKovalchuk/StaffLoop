"""Ports for authentication, access resolution, and administration.

Every adapter dependency of the T03 use cases is declared here: the password hasher, the
signed session token codec, the repositories, the access directory, and the unit of work.
The application layer never imports SQLAlchemy or a concrete adapter.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from staffloop.application.administration.demo_ports import DemoReadModel, DemoStateRepository
from staffloop.application.agent_tools.ports import (
    AgentRequestReadModel,
    ConfirmTokenRepository,
    ExportTokenRepository,
)
from staffloop.application.ports.hiring import (
    CandidateRepository,
    EmployeeRepository,
    HireProvisioning,
    HiringScheduling,
    OfferRepository,
    OnboardingTaskRepository,
    RequisitionRepository,
)
from staffloop.application.ports.platform import AuditLog, EventLog, IdempotencyStore
from staffloop.domain.administration.assignment import UserRoleAssignment
from staffloop.domain.administration.role import Role
from staffloop.domain.identity_access.access import (
    AccessGrant,
    DelegatedGrant,
    RoleGrant,
)
from staffloop.domain.identity_access.agent_token import AgentToken
from staffloop.domain.identity_access.delegation import DelegationRule
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import User
from staffloop.domain.platform.reference import ReferenceLabel
from staffloop.domain.shared.errors import DomainError


class ApplicationError(DomainError):
    """A use-case level failure with the HTTP status the boundary must return."""

    def __init__(self, code: str, *, status: int = 409) -> None:
        self.status = status
        super().__init__(code)


class AuthenticationFailed(DomainError):
    """Credentials or a session did not authenticate the principal."""

    def __init__(self, code: str, *, status: int = 401) -> None:
        self.status = status
        super().__init__(code)


class RateLimited(DomainError):
    """Too many login attempts; the caller must retry after the advertised delay."""

    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after
        super().__init__("rate_limited")


@dataclass(frozen=True, slots=True)
class IssuedSessionTokens:
    """Raw values produced once; only their hashes are persisted."""

    token: str
    token_hash: str
    csrf_token: str
    csrf_hash: str
    cookie_value: str


class PasswordHasher(Protocol):
    """Argon2id password hashing and verification."""

    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    def verify_unknown(self, password: str) -> None:
        """Run a verification against a dummy hash to keep timing comparable."""


class IdentityProvider(Protocol):
    """Verify one credential for a named provider.

    Tier-0 registers the ``local`` adapter only. OIDC, SAML, and LDAP rows exist in
    ``auth_providers`` and are schema-ready; their adapters land with a later task.
    """

    provider: str

    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    def verify_unknown(self, password: str) -> None:
        """Run a dummy verification so an unknown account is not a timing oracle."""


class SessionTokenCodec(Protocol):
    """Create and read signed session cookies; derive the CSRF token."""

    def issue(self) -> IssuedSessionTokens: ...

    def read_cookie(self, cookie_value: str | None) -> str | None:
        """Return the raw token when the signature is valid, else None."""

    def token_hash(self, token: str) -> str: ...

    def csrf_for(self, token: str) -> str: ...


@dataclass(frozen=True, slots=True)
class AccessProfile:
    """Resolved principal: identity, roles, permissions, delegations, and active scopes."""

    user_id: UUID
    organization_id: UUID
    person_id: UUID
    user_version: int
    email: str
    display_name: str
    employee_id: UUID | None
    org_unit_ids: tuple[UUID, ...]
    role_codes: tuple[str, ...]
    primary_role_code: str | None
    role_grants: tuple[RoleGrant, ...]
    delegated_grants: tuple[DelegatedGrant, ...]
    preferred_locale: str
    is_active: bool
    agent_token_scopes: frozenset[str] | None = None

    @property
    def permissions(self) -> frozenset[str]:
        delegated: set[str] = set()
        for delegated_grant in self.delegated_grants:
            delegated |= delegated_grant.permissions
        own: set[str] = set()
        for role_grant in self.role_grants:
            own |= role_grant.permissions
        return frozenset(own | delegated)

    def grant(self) -> AccessGrant:
        return AccessGrant(
            user_id=self.user_id,
            employee_id=self.employee_id,
            role_codes=self.role_codes,
            role_grants=self.role_grants,
            delegated_grants=self.delegated_grants,
            agent_token_scopes=self.agent_token_scopes,
        )


@dataclass(frozen=True, slots=True)
class DirectoryEmployee:
    """One employee row with the linked login account, for ABAC and routing."""

    employee_id: UUID
    organization_id: UUID
    user_id: UUID | None
    org_unit_id: UUID
    manager_employee_id: UUID | None
    user_active: bool


@dataclass(frozen=True, slots=True)
class ReferenceLabelView:
    """Read model for one translated dictionary label."""

    namespace_code: str
    item_code: str
    locale_code: str
    label: str
    description: str | None = None


class UserRepository(Protocol):
    def get(self, user_id: UUID) -> User | None: ...

    def find_by_local_email(self, email: str) -> User | None:
        """Find the active-or-disabled local account by its login email."""

    def add(self, user: User) -> None: ...

    def save(self, user: User, *, expected_version: int) -> None: ...


class SessionRepository(Protocol):
    def get_by_token_hash(self, token_hash: str) -> UserSession | None: ...

    def add(self, session: UserSession) -> None: ...

    def save(self, session: UserSession) -> None: ...

    def revoke(self, session: UserSession) -> None: ...

    def revoke_all_for_user(self, user_id: UUID, now: datetime) -> int: ...


class RoleRepository(Protocol):
    def get(self, role_id: UUID) -> Role | None: ...

    def get_by_code(self, organization_id: UUID, code: str) -> Role | None: ...

    def list_for_organization(self, organization_id: UUID) -> list[Role]: ...

    def save(self, role: Role, *, expected_version: int) -> None: ...


class AssignmentRepository(Protocol):
    def get(self, assignment_id: UUID) -> UserRoleAssignment | None: ...

    def list_for_user(self, user_id: UUID) -> list[UserRoleAssignment]: ...

    def add(self, assignment: UserRoleAssignment) -> None: ...

    def save(self, assignment: UserRoleAssignment, *, expected_version: int) -> None: ...


class DelegationRepository(Protocol):
    def get(self, delegation_id: UUID) -> DelegationRule | None: ...

    def list_for_delegate(self, delegate_user_id: UUID) -> list[DelegationRule]: ...

    def list_for_delegator(self, delegator_user_id: UUID) -> list[DelegationRule]: ...

    def add(self, rule: DelegationRule) -> None: ...

    def save(self, rule: DelegationRule, *, expected_version: int) -> None: ...


class ReferenceLabelRepository(Protocol):
    def list_labels(self, namespace_code: str | None = None) -> tuple[ReferenceLabel, ...]: ...

    def namespace_is_extensible(self, code: str) -> bool | None:
        """Return the extensibility flag, or None when the namespace does not exist."""

    def locale_exists(self, code: str) -> bool: ...

    def item_exists(self, namespace_code: str, item_code: str) -> bool: ...

    def upsert_label(self, label: ReferenceLabel) -> None: ...


class AccessDirectory(Protocol):
    """Read model queries for ABAC and approval routing."""

    def default_organization_id(self) -> UUID:
        """The single Phase 0 organisation, used for auditing unknown login attempts."""

    def load_profile(self, user_id: UUID, *, now: datetime) -> AccessProfile | None: ...

    def employee_for_user(self, user_id: UUID) -> DirectoryEmployee | None: ...

    def employee(self, employee_id: UUID) -> DirectoryEmployee | None: ...

    def user_is_active(self, user_id: UUID) -> bool: ...

    def user_ids_for_role(
        self, organization_id: UUID, role_code: str, *, now: datetime
    ) -> tuple[UUID, ...]: ...

    def is_absent_on(self, employee_id: UUID, on_date: date) -> bool: ...

    def subtree_unit_ids(self, org_unit_id: UUID) -> tuple[UUID, ...]: ...

    def active_delegate_for(
        self, delegator_user_id: UUID, *, now: datetime, on_date: date
    ) -> UUID | None:
        """Delegate of an active approval-relevant delegation, if any."""


class AgentTokenRepository(Protocol):
    """Scoped agent credentials; only SHA-256 hashes are stored."""

    def get(self, token_id: UUID) -> AgentToken | None: ...

    def list_for_organization(
        self,
        organization_id: UUID,
        *,
        user_id: UUID | None,
        status: str | None,
        now: datetime,
    ) -> list[AgentToken]: ...

    def list_active_for_user(self, user_id: UUID) -> list[AgentToken]: ...

    def add(self, token: AgentToken, *, now: datetime) -> None: ...

    def save(self, token: AgentToken, *, expected_version: int, now: datetime) -> None: ...

    def touch_last_used(self, token_id: UUID, now: datetime) -> None: ...


class UnitOfWork(Protocol):
    """One use-case transaction with the repositories the T03 use cases need."""

    users: UserRepository
    sessions: SessionRepository
    roles: RoleRepository
    assignments: AssignmentRepository
    delegations: DelegationRepository
    references: ReferenceLabelRepository
    agent_tokens: AgentTokenRepository
    confirm_tokens: ConfirmTokenRepository
    export_tokens: ExportTokenRepository
    agent_read: AgentRequestReadModel
    directory: AccessDirectory
    audit: AuditLog
    events: EventLog
    idempotency: IdempotencyStore
    requisitions: RequisitionRepository
    candidates: CandidateRepository
    employees: EmployeeRepository
    offers: OfferRepository
    onboarding_tasks: OnboardingTaskRepository
    scheduling: HiringScheduling
    provisioning: HireProvisioning
    demo_read: DemoReadModel
    demo_state: DemoStateRepository

    def __enter__(self) -> UnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]
