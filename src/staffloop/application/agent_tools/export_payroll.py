"""`export_payroll` read-only agent tool (SPEC/12).

The tool is the only issuer of one-time export download tokens. It generates the deterministic
CSV again, returns the summary plus a 300-second token, and the gateway writes the
`agent.export_payroll` audit row with the export fields.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    validation_error,
)
from staffloop.application.agent_tools.export_tokens import ExportTokenService
from staffloop.application.documents.exports import BuildPayrollExport
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.payroll import ExportKind


class ExportPayrollInput(BaseModel):
    """SPEC/12 input_schema for export_payroll."""

    model_config = ConfigDict(extra="forbid")

    period: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    export: Literal["pontaj", "borderou"]
    org_unit_id: UUID | None = None
    include_zero_rows: bool = False
    format: Literal["csv"] = "csv"


class ExportPayrollTool(AgentTool):
    """Accountant-only payroll CSV generation with a one-time download token."""

    name = "export_payroll"
    version = "1.0"
    two_phase = False
    scope_groups = (frozenset({"accountant"}),)
    rate_limit = (10, 3600)

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        tokens: ExportTokenService,
        calendars: CalendarProvider,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tokens = tokens
        self._calendars = calendars
        self._builder = BuildPayrollExport(uow_factory, clock=clock)

    def validate(self, arguments: Mapping[str, Any]) -> ExportPayrollInput:
        try:
            return ExportPayrollInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("export_payroll arguments") from error

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def read(self, context: ToolContext, arguments: ExportPayrollInput) -> ToolOutcome:
        profile = context.principal.profile
        period_month = _parse_period(arguments.period)
        now = self._clock.now()
        if period_month > date(now.year, now.month, 1):
            raise ApplicationError("invalid_period", status=422)
        kind = ExportKind(arguments.export)
        if arguments.org_unit_id is not None:
            with self._uow_factory() as uow:
                exists = uow.provisioning.org_unit_exists(
                    organization_id=profile.organization_id,
                    org_unit_id=arguments.org_unit_id,
                )
            if not exists:
                raise ApplicationError("forbidden", status=403)
        # include_zero_rows is accepted for SPEC/12 compatibility; the one-time token binds
        # only principal/period/kind, so the export bytes must not depend on extra options.
        export = self._builder.execute(
            organization_id=profile.organization_id,
            period_month=period_month,
            kind=kind,
            calendar=self._calendars(period_month.year),
            org_unit_id=arguments.org_unit_id,
        )
        issued = self._tokens.issue(
            organization_id=profile.organization_id,
            user_id=profile.user_id,
            period_month=period_month,
            export_kind=kind,
            agent_token_id=context.principal.token.id,
        )
        period = f"{period_month:%Y-%m}"
        audit_fields = {
            "export_id": str(issued.id),
            "period": period,
            "kind": kind.value,
            "row_count": export.row_count,
            "sha256": export.sha256,
        }
        return ToolOutcome(
            result={
                "export_id": str(issued.id),
                "export": kind.value,
                "period": period,
                "row_count": export.row_count,
                "sha256": export.sha256,
                "content_type": "text/csv",
                "download_path": f"/api/v1/exports/{kind.value}?period={period}",
                "download_token": issued.raw,
                "expires_at": issued.expires_at.isoformat(),
                "generated_at": now.isoformat(),
            },
            entity_type="payroll_export",
            entity_id=issued.id,
            audit_fields=audit_fields,
        )


def _parse_period(period: str) -> date:
    try:
        year, month = (int(part) for part in period.split("-"))
        return date(year, month, 1)
    except (ValueError, TypeError) as error:
        raise ApplicationError("invalid_period", status=422) from error
