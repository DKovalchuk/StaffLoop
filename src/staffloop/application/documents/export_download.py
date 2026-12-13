"""Download a payroll CSV by role or by a one-time export token (SPEC/04 export_tokens)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from staffloop.application.agent_tools.export_tokens import ExportTokenService
from staffloop.application.documents.exports import BuildPayrollExport, PayrollExport
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import ApplicationError, UnitOfWork, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.platform.audit import AuditRecord

_PERIOD = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
EXPORT_ROLES = frozenset({"accountant", "hr", "director"})


@dataclass(frozen=True, slots=True)
class ExportDownload:
    export_id: UUID
    file_name: str
    content: bytes
    sha256: str
    row_count: int
    agent_token_id: UUID | None


class DownloadPayrollExport:
    """Resolve the caller, build the deterministic CSV, consume the token and audit."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        tokens: ExportTokenService,
        builder: BuildPayrollExport,
        calendars: CalendarProvider,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._tokens = tokens
        self._builder = builder
        self._calendars = calendars

    def execute(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        actor_roles: tuple[str, ...],
        actor_role: str | None,
        period: str,
        kind: ExportKind,
        download_token: str | None,
        request_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> ExportDownload:
        period_month = _parse_period(period)
        now = self._clock.now()
        if period_month > date(now.year, now.month, 1):
            raise ApplicationError("period_in_future", status=422)
        if download_token is None:
            if not set(actor_roles) & EXPORT_ROLES:
                raise ApplicationError("forbidden", status=403)
            export = self._build(organization_id, period_month, kind)
            export_id = uuid4()
            with self._uow_factory() as uow:
                self._audit(
                    uow,
                    organization_id=organization_id,
                    user_id=user_id,
                    actor_role=actor_role,
                    export_id=export_id,
                    agent_token_id=None,
                    period_month=period_month,
                    kind=kind,
                    export=export,
                    request_id=request_id,
                    correlation_id=correlation_id,
                )
                uow.commit()
            return ExportDownload(
                export_id=export_id,
                file_name=export.file_name,
                content=export.content,
                sha256=export.sha256,
                row_count=export.row_count,
                agent_token_id=None,
            )
        with self._uow_factory() as uow:
            token = self._tokens.consume(
                uow,
                raw_token=download_token,
                organization_id=organization_id,
                user_id=user_id,
                period_month=period_month,
                export_kind=kind,
            )
            export = self._build(organization_id, period_month, kind)
            self._audit(
                uow,
                organization_id=organization_id,
                user_id=user_id,
                actor_role=actor_role,
                export_id=token.id,
                agent_token_id=token.agent_token_id,
                period_month=period_month,
                kind=kind,
                export=export,
                request_id=request_id,
                correlation_id=correlation_id,
            )
            uow.commit()
        return ExportDownload(
            export_id=token.id,
            file_name=export.file_name,
            content=export.content,
            sha256=export.sha256,
            row_count=export.row_count,
            agent_token_id=token.agent_token_id,
        )

    def _build(self, organization_id: UUID, period_month: date, kind: ExportKind) -> PayrollExport:
        return self._builder.execute(
            organization_id=organization_id,
            period_month=period_month,
            kind=kind,
            calendar=self._calendars(period_month.year),
        )

    def _audit(
        self,
        uow: UnitOfWork,
        *,
        organization_id: UUID,
        user_id: UUID,
        actor_role: str | None,
        export_id: UUID,
        agent_token_id: UUID | None,
        period_month: date,
        kind: ExportKind,
        export: PayrollExport,
        request_id: str | None,
        correlation_id: UUID | None,
    ) -> None:
        after_state: Mapping[str, Any] = {
            "export_id": str(export_id),
            "period": f"{period_month:%Y-%m}",
            "kind": kind.value,
            "row_count": export.row_count,
            "sha256": export.sha256,
        }
        uow.audit.append(
            AuditRecord(
                organization_id=organization_id,
                action="read_access_export",
                entity_type="payroll_export",
                actor_type="user",
                actor_user_id=user_id,
                actor_role=actor_role,
                agent_token_id=agent_token_id,
                on_behalf_of_user_id=user_id if agent_token_id is not None else None,
                occurred_at=self._clock.now(),
                entity_id=export_id,
                request_id=request_id,
                correlation_id=correlation_id,
                after_state=after_state,
            )
        )


def _parse_period(period: str) -> date:
    if not _PERIOD.match(period or ""):
        raise ApplicationError("validation_failed", status=422)
    year, month = (int(part) for part in period.split("-"))
    return date(year, month, 1)
