"""Agent-token lifecycle: issue, list, revoke and authenticate.

The admin API is the only issuance path (D-41). The raw token is returned once; only its
SHA-256 hash is stored. The bearer authentication use case resolves the scoped principal and
intersects the token scopes with the actor's effective role/delegation scopes; it never
escalates the actor.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from staffloop.application.administration.manage_access import AdminMutation
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.identity_access.access import (
    AccessScope,
    AuthorizationDenied,
    assert_permission,
)
from staffloop.domain.identity_access.agent_token import (
    AGENT_SCOPES,
    AgentToken,
    AgentTokenStatus,
    issue_agent_token,
    parse_agent_token,
    verify_agent_token,
)
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.events import DomainEvent

ADMIN_PERMISSION = "admin.agent_token.manage"
IDEMPOTENCY_TTL = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class AgentTokenView:
    """Serializable token metadata; the raw secret is never part of this view."""

    id: UUID
    user_id: UUID
    name: str
    token_prefix: str
    scopes: tuple[str, ...]
    status: str
    expires_at: datetime
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    version: int


@dataclass(frozen=True, slots=True)
class IssuedAgentTokenResult:
    """The one-time raw value plus its persisted metadata."""

    raw: str = field(repr=False)
    view: AgentTokenView


@dataclass(frozen=True, slots=True)
class AgentPrincipal:
    """Authenticated agent call: the token and the resolved actor profile."""

    token: AgentToken
    profile: AccessProfile


def _effective_status(token: AgentToken, now: datetime) -> str:
    if token.status is AgentTokenStatus.REVOKED:
        return AgentTokenStatus.REVOKED.value
    if token.is_expired(now) or token.status is AgentTokenStatus.EXPIRED:
        return AgentTokenStatus.EXPIRED.value
    return token.status.value


def _view(token: AgentToken, now: datetime) -> AgentTokenView:
    return AgentTokenView(
        id=token.id,
        user_id=token.user_id,
        name=token.name,
        token_prefix=token.token_prefix,
        scopes=tuple(sorted(token.scopes)),
        status=_effective_status(token, now),
        expires_at=token.expires_at,
        created_at=token.created_at,
        last_used_at=token.last_used_at,
        revoked_at=token.revoked_at,
        version=token.version,
    )


def _revoked_body(token: AgentToken) -> dict[str, object]:
    return {
        "id": str(token.id),
        "user_id": str(token.user_id),
        "name": token.name,
        "token_prefix": token.token_prefix,
        "scopes": sorted(token.scopes),
        "status": AgentTokenStatus.REVOKED.value,
        "expires_at": token.expires_at.isoformat(),
        "created_at": token.created_at.isoformat(),
        "last_used_at": token.last_used_at.isoformat() if token.last_used_at else None,
        "revoked_at": token.revoked_at.isoformat() if token.revoked_at else None,
        "version": token.version,
    }


class _AgentTokenUseCase:
    """Shared admin authorization and audit shape."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def _actor(
        self, uow: UnitOfWork, user_id: UUID, now: datetime, request_id: str | None
    ) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=now)
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        try:
            assert_permission(profile.grant(), ADMIN_PERMISSION, scope_type=AccessScope.COMPANY)
        except AuthorizationDenied as denied:
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="agent_token.authorize",
                    entity_type="permission",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="denied",
                    error_code=denied.code,
                    request_id=request_id,
                    after_state={"permission": ADMIN_PERMISSION},
                )
            )
            uow.commit()
            raise
        return profile

    def _audit(
        self,
        uow: UnitOfWork,
        *,
        actor: AccessProfile,
        now: datetime,
        action: str,
        entity_id: UUID | None,
        after_state: dict[str, object],
        request_id: str | None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=actor.organization_id,
                action=action,
                entity_type="agent_token",
                actor_type="user",
                actor_user_id=actor.user_id,
                actor_role=actor.primary_role_code,
                occurred_at=now,
                entity_id=entity_id,
                after_state=after_state,
                outcome="success",
                request_id=request_id,
            )
        )

    def _audit_read(
        self,
        uow: UnitOfWork,
        *,
        actor: AccessProfile,
        now: datetime,
        request_id: str | None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=actor.organization_id,
                action="read_access",
                entity_type="agent_token",
                actor_type="user",
                actor_user_id=actor.user_id,
                actor_role=actor.primary_role_code,
                occurred_at=now,
                outcome="success",
                request_id=request_id,
            )
        )


def _append_events(uow: UnitOfWork, token: AgentToken) -> None:
    for event in token.pull_events():
        uow.events.append(event, organization_id=token.organization_id)


class IssueAgentToken(_AgentTokenUseCase):
    """Issue a scoped token for an active user; return the raw secret exactly once."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        user_id: UUID,
        name: str,
        scopes: frozenset[str],
        ttl_hours: int,
        request_id: str | None = None,
    ) -> IssuedAgentTokenResult:
        now = self._clock.now()
        normalized_name = name.strip()
        if not normalized_name or len(normalized_name) > 100:
            raise ApplicationError("validation_failed", status=422)
        if not scopes or scopes - AGENT_SCOPES:
            raise ApplicationError("validation_failed", status=422)
        if not 1 <= ttl_hours <= 24:
            raise ApplicationError("validation_failed", status=422)
        with self._uow_factory() as uow:
            actor = self._actor(uow, actor_user_id, now, request_id)
            target = uow.users.get(user_id)
            if target is None or target.organization_id != actor.organization_id:
                raise ApplicationError("not_found", status=404)
            if not target.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            issued = issue_agent_token(uuid4())
            token = AgentToken(
                id=issued.token_id,
                organization_id=actor.organization_id,
                user_id=target.id,
                name=normalized_name,
                token_prefix=issued.token_prefix,
                token_hash=issued.token_hash,
                scopes=frozenset(scopes),
                status=AgentTokenStatus.ACTIVE,
                created_at=now,
                expires_at=now + timedelta(hours=ttl_hours),
            )
            token.record(
                DomainEvent(
                    event_id=uuid4(),
                    event_type="agent_token.issued",
                    event_version=1,
                    occurred_at=now,
                    aggregate_type="agent_token",
                    aggregate_id=token.id,
                    aggregate_version=token.version,
                    actor_id=actor.user_id,
                    actor_type="user",
                    payload={
                        "user_id": str(target.id),
                        "scopes": sorted(token.scopes),
                        "expires_at": token.expires_at.isoformat(),
                    },
                )
            )
            uow.agent_tokens.add(token, now=now)
            self._audit(
                uow,
                actor=actor,
                now=now,
                action="agent_token.issue",
                entity_id=token.id,
                after_state={
                    "user_id": str(target.id),
                    "name": token.name,
                    "token_prefix": token.token_prefix,
                    "scopes": sorted(token.scopes),
                    "expires_at": token.expires_at.isoformat(),
                },
                request_id=request_id,
            )
            _append_events(uow, token)
            uow.commit()
            return IssuedAgentTokenResult(raw=issued.raw, view=_view(token, now))


class ListAgentTokens(_AgentTokenUseCase):
    """List token metadata visible to a company-scoped administrator."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        user_id: UUID | None = None,
        status: str | None = None,
        request_id: str | None = None,
    ) -> tuple[AgentTokenView, ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(uow, actor_user_id, now, request_id)
            tokens = uow.agent_tokens.list_for_organization(
                actor.organization_id,
                user_id=user_id,
                status=status,
                now=now,
            )
            self._audit_read(uow, actor=actor, now=now, request_id=request_id)
            uow.commit()
            return tuple(_view(token, now) for token in tokens)


class RevokeAgentToken(_AgentTokenUseCase):
    """Revoke a token immediately; replay returns the stored response."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        token_id: UUID,
        expected_version: int,
        reason: str | None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> AdminMutation:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(uow, actor_user_id, now, request_id)
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=IDEMPOTENCY_TTL,
            )
            if replay is not None:
                return AdminMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 200,
                    replayed=True,
                )
            token = uow.agent_tokens.get(token_id)
            if token is None or token.organization_id != actor.organization_id:
                raise ApplicationError("not_found", status=404)
            if token.version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            if token.status is AgentTokenStatus.REVOKED:
                body = _revoked_body(token)
            else:
                token.revoke(now=now, revoked_by_user_id=actor.user_id)
                uow.agent_tokens.save(token, expected_version=expected_version, now=now)
                self._audit(
                    uow,
                    actor=actor,
                    now=now,
                    action="agent_token.revoke",
                    entity_id=token.id,
                    after_state={
                        "user_id": str(token.user_id),
                        "revoked_by_user_id": str(actor.user_id),
                        "reason": reason,
                    },
                    request_id=request_id,
                )
                _append_events(uow, token)
                body = _revoked_body(token)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return AdminMutation(body=body, status_code=200, replayed=False)


class AuthenticateAgentToken:
    """Resolve a bearer token to a scoped principal; no escalation."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(self, *, raw_token: str, request_id: str | None = None) -> AgentPrincipal:
        now = self._clock.now()
        try:
            token_id, _ = parse_agent_token(raw_token)
        except InvariantViolation as error:
            raise AuthenticationFailed("token_invalid") from error
        with self._uow_factory() as uow:
            token = uow.agent_tokens.get(token_id)
            if token is None:
                raise AuthenticationFailed("token_invalid")
            try:
                matches = verify_agent_token(raw_token, token.token_hash)
            except InvariantViolation as error:
                raise AuthenticationFailed("token_invalid") from error
            if not matches:
                raise AuthenticationFailed("token_invalid")
            if token.status is AgentTokenStatus.REVOKED:
                self._deny(uow, token, now, request_id, "token_revoked")
                raise AuthenticationFailed("token_revoked")
            if token.status is AgentTokenStatus.EXPIRED or token.is_expired(now):
                self._deny(uow, token, now, request_id, "token_expired")
                raise AuthenticationFailed("token_expired")
            profile = uow.directory.load_profile(token.user_id, now=now)
            if profile is None or not profile.is_active:
                self._deny(uow, token, now, request_id, "user_disabled")
                raise AuthenticationFailed("user_disabled", status=403)
            uow.agent_tokens.touch_last_used(token.id, now)
            uow.commit()
            scoped = replace(profile, agent_token_scopes=token.scopes)
            return AgentPrincipal(token=token, profile=scoped)

    @staticmethod
    def _deny(
        uow: UnitOfWork,
        token: AgentToken,
        now: datetime,
        request_id: str | None,
        code: str,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=token.organization_id,
                action="agent.authenticate",
                entity_type="agent_token",
                actor_type="agent",
                agent_token_id=token.id,
                on_behalf_of_user_id=token.user_id,
                occurred_at=now,
                entity_id=token.id,
                outcome="denied",
                error_code=code,
                request_id=request_id,
            )
        )
        uow.commit()
