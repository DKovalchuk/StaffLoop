"""Administration use cases: role permissions, scoped assignments, reference labels.

Every mutation is authorized by ``admin.*``, audited, and emits the ``role.updated`` /
``assignment.*`` / ``reference.updated`` event in the same transaction. A role that no code
path checks cannot be invented: the permission catalogue is code-owned (ADR-0012).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role
from staffloop.domain.identity_access.access import (
    AccessScope,
    AuthorizationDenied,
    assert_permission,
)
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.platform.reference import ReferenceLabel
from staffloop.domain.shared.events import DomainEvent

REFERENCE_NAMESPACE = NAMESPACE_URL


@dataclass(frozen=True, slots=True)
class RoleView:
    id: UUID
    code: str
    scope_kind: str
    rank: int
    is_system: bool
    permission_codes: tuple[str, ...]
    version: int


@dataclass(frozen=True, slots=True)
class AssignmentView:
    id: UUID
    user_id: UUID
    role_id: UUID
    role_code: str
    scope_type: str
    scope_id: UUID | None
    valid_from: datetime
    valid_to: datetime | None
    version: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class ReferenceLabelData:
    namespace_code: str
    item_code: str
    locale_code: str
    label: str
    description: str | None


def _role_view(role: Role) -> RoleView:
    return RoleView(
        id=role.id,
        code=role.code,
        scope_kind=role.scope_kind.value,
        rank=role.rank,
        is_system=role.is_system,
        permission_codes=tuple(sorted(role.permission_codes)),
        version=role.version,
    )


def _assignment_view(
    assignment: UserRoleAssignment, *, role_code: str, now: datetime
) -> AssignmentView:
    return AssignmentView(
        id=assignment.id,
        user_id=assignment.user_id,
        role_id=assignment.role_id,
        role_code=role_code,
        scope_type=assignment.scope_type.value,
        scope_id=assignment.scope_id,
        valid_from=assignment.valid_from,
        valid_to=assignment.valid_to,
        version=assignment.version,
        is_active=assignment.is_active_at(now),
    )


class _AdminUseCase:
    """Shared read of the acting administrator and the audit shape."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def _actor(
        self,
        uow: UnitOfWork,
        user_id: UUID,
        permission: str,
        now: datetime,
        *,
        request_id: str | None = None,
    ) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=now)
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        try:
            assert_permission(profile.grant(), permission, scope_type=AccessScope.COMPANY)
        except AuthorizationDenied as denied:
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="admin.authorize",
                    entity_type="permission",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="denied",
                    error_code=denied.code,
                    request_id=request_id,
                    after_state={"permission": permission},
                )
            )
            uow.commit()
            raise
        return profile

    def _audit_read(
        self,
        uow: UnitOfWork,
        *,
        actor: AccessProfile,
        now: datetime,
        entity_type: str,
        request_id: str | None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=actor.organization_id,
                action="read_access",
                entity_type=entity_type,
                actor_type="user",
                actor_user_id=actor.user_id,
                actor_role=actor.primary_role_code,
                occurred_at=now,
                outcome="success",
                request_id=request_id,
            )
        )
        uow.commit()

    def _audit(
        self,
        uow: UnitOfWork,
        *,
        actor: AccessProfile,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        after_state: dict[str, object],
        request_id: str | None = None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=actor.organization_id,
                action=action,
                entity_type=entity_type,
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


IDEMPOTENCY_TTL = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class AdminMutation:
    """A completed admin mutation, replayable without re-executing the effect."""

    body: dict[str, object]
    status_code: int
    replayed: bool


def _role_body(view: RoleView) -> dict[str, object]:
    return {
        "id": str(view.id),
        "code": view.code,
        "scope_kind": view.scope_kind,
        "rank": view.rank,
        "is_system": view.is_system,
        "permissions": list(view.permission_codes),
        "version": view.version,
    }


def _assignment_body(view: AssignmentView) -> dict[str, object]:
    return {
        "id": str(view.id),
        "user_id": str(view.user_id),
        "role_code": view.role_code,
        "scope_type": view.scope_type,
        "scope_id": str(view.scope_id) if view.scope_id is not None else None,
        "valid_from": view.valid_from.isoformat(),
        "valid_to": view.valid_to.isoformat() if view.valid_to is not None else None,
        "is_active": view.is_active,
        "version": view.version,
    }


def _reference_body(data: ReferenceLabelData) -> dict[str, object]:
    return {
        "namespace_code": data.namespace_code,
        "item_code": data.item_code,
        "locale_code": data.locale_code,
        "label": data.label,
        "description": data.description,
    }


class ListRoles(_AdminUseCase):
    """Read the role matrix for the acting administrator's organisation."""

    def execute(
        self, *, actor_user_id: UUID, request_id: str | None = None
    ) -> tuple[RoleView, ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(uow, actor_user_id, "admin.role.manage", now, request_id=request_id)
            roles = uow.roles.list_for_organization(actor.organization_id)
            self._audit_read(uow, actor=actor, now=now, entity_type="role", request_id=request_id)
            return tuple(_role_view(role) for role in roles)


class UpdateRolePermissions(_AdminUseCase):
    """Replace one role's permission set with optimistic locking and idempotency."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        role_code: str,
        permission_codes: frozenset[str],
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> AdminMutation:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(uow, actor_user_id, "admin.role.manage", now, request_id=request_id)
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
            role = uow.roles.get_by_code(actor.organization_id, role_code)
            if role is None:
                raise ApplicationError("not_found", status=404)
            loaded_version = role.version
            if loaded_version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            if role.permission_codes != permission_codes:
                for code in sorted(role.permission_codes - permission_codes):
                    role.revoke_permission(code, now=now)
                for code in sorted(permission_codes - role.permission_codes):
                    role.grant_permission(code, now=now)
                uow.roles.save(role, expected_version=loaded_version)
                self._audit(
                    uow,
                    actor=actor,
                    now=now,
                    action="role.permissions.update",
                    entity_type="role",
                    entity_id=role.id,
                    after_state={"permission_codes": sorted(role.permission_codes)},
                    request_id=request_id,
                )
                for event in role.pull_events():
                    uow.events.append(event, organization_id=actor.organization_id)
            body = _role_body(_role_view(role))
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return AdminMutation(body=body, status_code=200, replayed=False)


class ListAssignments(_AdminUseCase):
    """List the active and historical role assignments of one user."""

    def execute(
        self, *, actor_user_id: UUID, user_id: UUID, request_id: str | None = None
    ) -> tuple[AssignmentView, ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(
                uow, actor_user_id, "admin.assignment.manage", now, request_id=request_id
            )
            assignments = uow.assignments.list_for_user(user_id)
            role_codes: dict[UUID, str] = {}
            for role in uow.roles.list_for_organization(actor.organization_id):
                role_codes[role.id] = role.code
            self._audit_read(
                uow,
                actor=actor,
                now=now,
                entity_type="user_role_assignment",
                request_id=request_id,
            )
            return tuple(
                _assignment_view(
                    assignment, role_code=role_codes.get(assignment.role_id, ""), now=now
                )
                for assignment in assignments
            )


class GrantRoleAssignment(_AdminUseCase):
    """Grant a role with an explicit scope and validity window."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        user_id: UUID,
        role_code: str,
        scope_type: AssignmentScope,
        valid_from: datetime,
        scope_id: UUID | None,
        valid_to: datetime | None,
        reason: str | None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> AdminMutation:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(
                uow, actor_user_id, "admin.assignment.manage", now, request_id=request_id
            )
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
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            user = uow.users.get(user_id)
            if user is None:
                raise ApplicationError("not_found", status=404)
            role = uow.roles.get_by_code(actor.organization_id, role_code)
            if role is None:
                raise ApplicationError("not_found", status=404)
            if scope_type is AssignmentScope.ORG_UNIT and (
                scope_id is None or not uow.directory.subtree_unit_ids(scope_id)
            ):
                raise ApplicationError("validation_failed", status=422)
            if role.scope_kind.value == "org_unit_subtree" and (
                scope_type is not AssignmentScope.ORG_UNIT or scope_id is None
            ):
                raise ApplicationError("validation_failed", status=422)
            if any(code.startswith("admin.") for code in role.permission_codes) and (
                scope_type is not AssignmentScope.COMPANY
            ):
                raise ApplicationError("validation_failed", status=422)
            for existing in uow.assignments.list_for_user(user_id):
                if (
                    existing.role_id == role.id
                    and existing.scope_type == scope_type
                    and existing.scope_id == scope_id
                    and existing.valid_from == valid_from
                    and existing.valid_to is None
                ):
                    body = _assignment_body(
                        _assignment_view(existing, role_code=role_code, now=now)
                    )
                    uow.idempotency.complete(
                        principal_id=actor.user_id,
                        key=idempotency_key,
                        response_status=201,
                        response_body=body,
                        now=now,
                    )
                    uow.commit()
                    return AdminMutation(body=body, status_code=201, replayed=False)
            assignment = UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id,
                role_id=role.id,
                scope_type=scope_type,
                valid_from=valid_from,
                valid_to=valid_to,
                scope_id=scope_id,
                granted_by_user_id=actor_user_id,
                reason=reason,
            )
            uow.assignments.add(assignment)
            view = _assignment_view(assignment, role_code=role_code, now=now)
            body = _assignment_body(view)
            self._audit(
                uow,
                actor=actor,
                now=now,
                action="assignment.grant",
                entity_type="user_role_assignment",
                entity_id=assignment.id,
                after_state={
                    "user_id": str(user_id),
                    "role_code": role_code,
                    "scope_type": scope_type.value,
                },
                request_id=request_id,
            )
            uow.events.append(
                DomainEvent(
                    event_id=uuid4(),
                    event_type="assignment.granted",
                    event_version=1,
                    occurred_at=now,
                    aggregate_type="user_role_assignment",
                    aggregate_id=assignment.id,
                    aggregate_version=assignment.version,
                    actor_type="user",
                    actor_id=actor_user_id,
                    payload={"user_id": str(user_id), "role_code": role_code},
                ),
                organization_id=actor.organization_id,
            )
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        return AdminMutation(body=body, status_code=201, replayed=False)


class RevokeRoleAssignment(_AdminUseCase):
    """Close an assignment window; the row stays for history and audit."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        assignment_id: UUID,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> AdminMutation:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(
                uow, actor_user_id, "admin.assignment.manage", now, request_id=request_id
            )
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
            assignment = uow.assignments.get(assignment_id)
            if assignment is None:
                raise ApplicationError("not_found", status=404)
            role = uow.roles.get(assignment.role_id)
            if role is None:
                raise ApplicationError("not_found", status=404)
            loaded_version = assignment.version
            if loaded_version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            assignment.revoke(at=now)
            uow.assignments.save(assignment, expected_version=loaded_version)
            view = _assignment_view(assignment, role_code=role.code, now=now)
            body = _assignment_body(view)
            self._audit(
                uow,
                actor=actor,
                now=now,
                action="assignment.revoke",
                entity_type="user_role_assignment",
                entity_id=assignment.id,
                after_state={"valid_to": now.isoformat()},
                request_id=request_id,
            )
            uow.events.append(
                DomainEvent(
                    event_id=uuid4(),
                    event_type="assignment.revoked",
                    event_version=1,
                    occurred_at=now,
                    aggregate_type="user_role_assignment",
                    aggregate_id=assignment.id,
                    aggregate_version=assignment.version,
                    actor_type="user",
                    actor_id=actor_user_id,
                    payload={"user_id": str(assignment.user_id), "role_code": role.code},
                ),
                organization_id=actor.organization_id,
            )
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return AdminMutation(body=body, status_code=200, replayed=False)


class ListReferenceLabels(_AdminUseCase):
    """Read translated dictionary labels for one namespace."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        namespace_code: str,
        request_id: str | None = None,
    ) -> tuple[ReferenceLabelData, ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(
                uow, actor_user_id, "admin.reference.manage", now, request_id=request_id
            )
            labels = uow.references.list_labels(namespace_code)
            self._audit_read(
                uow,
                actor=actor,
                now=now,
                entity_type="reference_label",
                request_id=request_id,
            )
            return tuple(
                ReferenceLabelData(
                    namespace_code=label.namespace_code,
                    item_code=label.item_code,
                    locale_code=label.locale_code,
                    label=label.label,
                    description=label.description,
                )
                for label in labels
            )


class UpdateReferenceLabel(_AdminUseCase):
    """Upsert one dictionary label; the label vocabulary is validated by the domain."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        namespace_code: str,
        item_code: str,
        locale_code: str,
        label: str,
        description: str | None = None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> AdminMutation:
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = self._actor(
                uow, actor_user_id, "admin.reference.manage", now, request_id=request_id
            )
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
            extensible = uow.references.namespace_is_extensible(namespace_code)
            if extensible is None:
                raise ApplicationError("not_found", status=404)
            if not uow.references.locale_exists(locale_code):
                raise ApplicationError("validation_failed", status=422)
            if not extensible and not uow.references.item_exists(namespace_code, item_code):
                raise ApplicationError("validation_failed", status=422)
            reference = ReferenceLabel(
                namespace_code=namespace_code,
                item_code=item_code,
                locale_code=locale_code,
                label=label,
                description=description,
            )
            uow.references.upsert_label(reference)
            self._audit(
                uow,
                actor=actor,
                now=now,
                action="reference.label.update",
                entity_type="reference_label",
                entity_id=uuid5(REFERENCE_NAMESPACE, f"{namespace_code}:{item_code}:{locale_code}"),
                after_state={
                    "namespace_code": namespace_code,
                    "item_code": item_code,
                    "locale_code": locale_code,
                    "label": label,
                },
                request_id=request_id,
            )
            uow.events.append(
                DomainEvent(
                    event_id=uuid4(),
                    event_type="reference.updated",
                    event_version=1,
                    occurred_at=now,
                    aggregate_type="reference_label",
                    aggregate_id=uuid5(REFERENCE_NAMESPACE, f"{namespace_code}:{item_code}"),
                    aggregate_version=0,
                    actor_type="user",
                    actor_id=actor_user_id,
                    payload={
                        "namespace_code": namespace_code,
                        "item_code": item_code,
                        "locale_code": locale_code,
                    },
                ),
                organization_id=actor.organization_id,
            )
            body = _reference_body(
                ReferenceLabelData(
                    namespace_code=namespace_code,
                    item_code=item_code,
                    locale_code=locale_code,
                    label=reference.label,
                    description=reference.description,
                )
            )
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return AdminMutation(body=body, status_code=200, replayed=False)
