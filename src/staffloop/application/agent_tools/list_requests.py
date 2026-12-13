"""`list_requests` read-only tool (SPEC/12)."""

from __future__ import annotations

import math
from datetime import date
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    validation_error,
)
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.absences.request import RequestStatus
from staffloop.domain.identity_access.access import AuthorizationDenied


class ListRequestsInput(BaseModel):
    """Input schema of the `list_requests` tool."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    scope: Literal["self", "team", "company"] = "self"
    status: list[RequestStatus] | None = None
    absence_type: list[AbsenceCode] | None = None
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    sort: str | None = Field(default=None, pattern=r"^-?[a-z_]+(,-?[a-z_]+)*$")


class ListRequestsTool(AgentTool):
    """Scope-filtered request list; the server owns the visibility rule."""

    name = "list_requests"
    version = "1.0"
    two_phase = False
    scope_groups = (
        frozenset({"employee"}),
        frozenset({"manager"}),
        frozenset({"hr"}),
        frozenset({"director"}),
    )
    rate_limit = (120, 60)

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def validate(self, arguments: Mapping[str, Any]) -> ListRequestsInput:
        try:
            return ListRequestsInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("list_requests arguments") from error

    def read(self, context: ToolContext, arguments: ListRequestsInput) -> ToolOutcome:
        profile = context.principal.profile
        scopes = profile.grant().scopes
        requested = arguments.scope
        if requested == "company" and not ({"hr", "director"} & scopes):
            raise AuthorizationDenied("forbidden")
        if requested == "team" and "manager" not in scopes:
            raise AuthorizationDenied("forbidden")
        subtree: tuple[Any, ...] = ()
        if requested == "team":
            if not profile.org_unit_ids:
                raise AuthorizationDenied("forbidden")
            units: set[Any] = set()
            with self._uow_factory() as uow:
                for unit in profile.org_unit_ids:
                    units.update(uow.directory.subtree_unit_ids(unit))
            subtree = tuple(sorted(units, key=str))
        with self._uow_factory() as uow:
            items, total = uow.agent_read.list_requests(
                organization_id=profile.organization_id,
                scope=requested,
                user_id=profile.user_id,
                subtree_unit_ids=subtree,
                statuses=(
                    tuple(status.value for status in arguments.status)
                    if arguments.status
                    else None
                ),
                absence_type_codes=(
                    tuple(code.value for code in arguments.absence_type)
                    if arguments.absence_type
                    else None
                ),
                from_date=arguments.from_,
                to_date=arguments.to,
                page=arguments.page,
                page_size=arguments.page_size,
                sort=arguments.sort,
            )
        pages = math.ceil(total / arguments.page_size) if total else 0
        return ToolOutcome(
            result={
                "items": items,
                "page": arguments.page,
                "page_size": arguments.page_size,
                "total": total,
                "pages": pages,
            }
        )

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)
