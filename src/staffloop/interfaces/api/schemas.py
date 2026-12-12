"""Pydantic request/response models for the auth, me, and admin routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from staffloop.application.identity.authenticate import LoginResult
from staffloop.application.ports.identity import AccessProfile
from staffloop.domain.identity_access.delegation import DelegationRule
from staffloop.domain.identity_access.session import UserSession


class LoginRequest(BaseModel):
    """Password or demo login; fields are selected by the discriminator."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["password", "demo"]
    email: str | None = None
    password: str | None = None
    user_id: UUID | None = None

    @model_validator(mode="after")
    def _require_mode_fields(self) -> LoginRequest:
        if self.mode == "password" and (not self.email or not self.password):
            raise ValueError("email and password are required for password login")
        if self.mode == "demo" and self.user_id is None:
            raise ValueError("user_id is required for demo login")
        return self


class UserView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    person_id: UUID
    employee_id: UUID | None
    email: str
    display_name: str
    role: str | None
    scopes: list[str]
    org_unit_ids: list[UUID]
    locale: str
    active: bool
    version: int


class SessionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_at: datetime
    idle_expires_at: datetime


class DelegationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    delegator_user_id: UUID
    delegate_user_id: UUID
    scope: str
    reason_code: str
    reason: str | None = None
    starts_at: datetime
    ends_at: datetime
    is_active: bool
    revoked_at: datetime | None = None
    created_by_user_id: UUID
    version: int


class LoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user: UserView
    session: SessionView
    csrf_token: str
    locale: str
    demo_mode: bool


class MeResponse(LoginResponse):
    delegations: list[DelegationView] = Field(default_factory=list)
    delegated_from: list[DelegationView] = Field(default_factory=list)


class RoleViewSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    code: str
    scope_kind: str
    rank: int
    is_system: bool
    permissions: list[str]
    version: int


class RoleList(BaseModel):
    items: list[RoleViewSchema]


class RolePermissionsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission_codes: list[str]
    expected_version: int = Field(ge=0)


class AssignmentViewSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    user_id: UUID
    role_code: str
    scope_type: str
    scope_id: UUID | None
    valid_from: datetime
    valid_to: datetime | None
    is_active: bool
    version: int


class AssignmentList(BaseModel):
    items: list[AssignmentViewSchema]


class AssignmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    role_code: str
    scope_type: Literal["self", "org_unit", "company"]
    scope_id: UUID | None = None
    valid_from: datetime
    valid_to: datetime | None = None
    reason: str | None = None


class AssignmentRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=0)


class ReferenceLabelView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    namespace_code: str
    item_code: str
    locale_code: str
    label: str
    description: str | None = None


class ReferenceLabelList(BaseModel):
    items: list[ReferenceLabelView]


class ReferenceLabelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1)
    description: str | None = None


def user_view(profile: AccessProfile) -> UserView:
    from staffloop.domain.identity_access.access import agent_scopes_for_roles

    delegation_scope = profile.delegated_grants[0].scope if profile.delegated_grants else None
    scopes = agent_scopes_for_roles(profile.role_codes, delegated_scope=delegation_scope)
    return UserView(
        id=profile.user_id,
        person_id=profile.person_id,
        employee_id=profile.employee_id,
        email=profile.email,
        display_name=profile.display_name,
        role=profile.primary_role_code,
        scopes=sorted(scopes),
        org_unit_ids=list(profile.org_unit_ids),
        locale=profile.preferred_locale,
        active=profile.is_active,
        version=profile.user_version,
    )


def session_view(session: UserSession) -> SessionView:
    return SessionView(
        expires_at=session.absolute_expires_at,
        idle_expires_at=session.idle_expires_at,
    )


def delegation_view(rule: DelegationRule) -> DelegationView:
    return DelegationView(
        id=rule.id,
        delegator_user_id=rule.delegator_user_id,
        delegate_user_id=rule.delegate_user_id,
        scope=rule.scope.value,
        reason_code=rule.reason_code.value,
        reason=rule.reason,
        starts_at=rule.starts_at,
        ends_at=rule.ends_at,
        is_active=rule.is_active,
        revoked_at=rule.revoked_at,
        created_by_user_id=rule.created_by_user_id,
        version=rule.version,
    )


def login_response(result: LoginResult) -> LoginResponse:
    return LoginResponse(
        user=user_view(result.profile),
        session=session_view(result.session),
        csrf_token=result.csrf_token,
        locale=result.profile.preferred_locale,
        demo_mode=result.demo_mode,
    )
