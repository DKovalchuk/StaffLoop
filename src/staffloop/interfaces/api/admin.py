"""Administration API: roles, scoped assignments, and reference labels (no UI in Tier-0)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from staffloop.application.administration.manage_access import (
    AdminMutation,
    AssignmentView,
    GrantRoleAssignment,
    ListAssignments,
    ListReferenceLabels,
    ListRoles,
    RevokeRoleAssignment,
    RoleView,
    UpdateReferenceLabel,
    UpdateRolePermissions,
)
from staffloop.application.ports.identity import UnitOfWorkFactory
from staffloop.domain.administration.assignment import AssignmentScope
from staffloop.interfaces.api.deps import (
    CsrfProtected,
    CurrentSession,
    IdempotencyKey,
    canonical_request_hash,
    get_clock,
    get_uow_factory,
)
from staffloop.interfaces.api.schemas import (
    AssignmentCreateRequest,
    AssignmentList,
    AssignmentRevokeRequest,
    AssignmentViewSchema,
    ReferenceLabelList,
    ReferenceLabelUpdateRequest,
    ReferenceLabelView,
    RoleList,
    RolePermissionsUpdateRequest,
    RoleViewSchema,
)

router = APIRouter(prefix="/api/v1", tags=["admin"])


def _role_schema(view: RoleView) -> RoleViewSchema:
    return RoleViewSchema(
        id=view.id,
        code=view.code,
        scope_kind=view.scope_kind,
        rank=view.rank,
        is_system=view.is_system,
        permissions=list(view.permission_codes),
        version=view.version,
    )


def _mutation_response(result: AdminMutation) -> JSONResponse:
    headers = {"Idempotency-Replayed": "true"} if result.replayed else None
    return JSONResponse(content=result.body, status_code=result.status_code, headers=headers)


def _assignment_schema(view: AssignmentView) -> AssignmentViewSchema:
    return AssignmentViewSchema(
        id=view.id,
        user_id=view.user_id,
        role_code=view.role_code,
        scope_type=view.scope_type,
        scope_id=view.scope_id,
        valid_from=view.valid_from,
        valid_to=view.valid_to,
        is_active=view.is_active,
        version=view.version,
    )


@router.get("/admin/roles", response_model=RoleList)
def admin_roles_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> RoleList:
    roles = ListRoles(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id, request_id=request.state.request_id
    )
    return RoleList(items=[_role_schema(role) for role in roles])


@router.put("/admin/roles/{code}/permissions", response_model=RoleViewSchema)
def admin_role_permissions_update(
    code: str,
    payload: RolePermissionsUpdateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = UpdateRolePermissions(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        role_code=code,
        permission_codes=frozenset(payload.permission_codes),
        expected_version=payload.expected_version,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "PUT", request.url.path, payload.model_dump(mode="json")
        ),
        method="PUT",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.get("/admin/assignments", response_model=AssignmentList)
def admin_assignments_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    user_id: Annotated[UUID, Query()],
) -> AssignmentList:
    assignments = ListAssignments(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        user_id=user_id,
        request_id=request.state.request_id,
    )
    return AssignmentList(items=[_assignment_schema(item) for item in assignments])


@router.post("/admin/assignments", response_model=AssignmentViewSchema)
def admin_assignments_create(
    payload: AssignmentCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = GrantRoleAssignment(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        user_id=payload.user_id,
        role_code=payload.role_code,
        scope_type=AssignmentScope(payload.scope_type),
        valid_from=payload.valid_from,
        scope_id=payload.scope_id,
        valid_to=payload.valid_to,
        reason=payload.reason,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.post("/admin/assignments/{assignment_id}/revoke", response_model=AssignmentViewSchema)
def admin_assignments_revoke(
    assignment_id: UUID,
    payload: AssignmentRevokeRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = RevokeRoleAssignment(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        assignment_id=assignment_id,
        expected_version=payload.expected_version,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.get("/admin/reference-labels", response_model=ReferenceLabelList)
def admin_reference_labels_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    namespace: Annotated[str, Query()],
) -> ReferenceLabelList:
    labels = ListReferenceLabels(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        namespace_code=namespace,
        request_id=request.state.request_id,
    )
    return ReferenceLabelList(
        items=[
            ReferenceLabelView(
                namespace_code=label.namespace_code,
                item_code=label.item_code,
                locale_code=label.locale_code,
                label=label.label,
                description=label.description,
            )
            for label in labels
        ]
    )


@router.put(
    "/admin/reference-labels/{namespace_code}/{item_code}/{locale_code}",
    response_model=ReferenceLabelView,
)
def admin_reference_label_update(
    namespace_code: str,
    item_code: str,
    locale_code: str,
    payload: ReferenceLabelUpdateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = UpdateReferenceLabel(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        namespace_code=namespace_code,
        item_code=item_code,
        locale_code=locale_code,
        label=payload.label,
        description=payload.description,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "PUT", request.url.path, payload.model_dump(mode="json")
        ),
        method="PUT",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)
