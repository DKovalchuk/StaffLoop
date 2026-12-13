"""Issue and consume single-use payroll export download tokens (SPEC/04 export_tokens)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID

from staffloop.application.ports.identity import ApplicationError, UnitOfWork, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.identity_access.export_token import (
    ExportToken,
    export_token_hash,
    issue_export_token,
    parse_export_token,
)
from staffloop.domain.shared.errors import InvariantViolation

EXPORT_TOKEN_TTL = timedelta(seconds=300)


@dataclass(frozen=True, slots=True)
class IssuedExportTokenResult:
    """The one-time raw value, its id for audit and its absolute expiry."""

    id: UUID
    raw: str = field(repr=False)
    expires_at: datetime


class ExportTokenService:
    """Bound, single-use download tokens with an atomic version-checked claim."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def issue(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        period_month: date,
        export_kind: ExportKind,
        agent_token_id: UUID | None = None,
    ) -> IssuedExportTokenResult:
        now = self._clock.now()
        issued = issue_export_token()
        token = ExportToken(
            id=issued.id,
            organization_id=organization_id,
            agent_token_id=agent_token_id,
            user_id=user_id,
            period_month=period_month,
            export_kind=export_kind,
            token_hash=issued.token_hash,
            expires_at=now + EXPORT_TOKEN_TTL,
            created_at=now,
        )
        with self._uow_factory() as uow:
            uow.export_tokens.add(token)
            uow.commit()
        return IssuedExportTokenResult(id=issued.id, raw=issued.raw, expires_at=token.expires_at)

    def consume(
        self,
        uow: UnitOfWork,
        *,
        raw_token: str,
        organization_id: UUID,
        user_id: UUID,
        period_month: date,
        export_kind: ExportKind,
    ) -> ExportToken:
        """Validate and atomically consume a token inside the caller's transaction."""
        now = self._clock.now()
        try:
            parse_export_token(raw_token)
        except InvariantViolation as error:
            raise ApplicationError("export_token_invalid", status=401) from error
        token = uow.export_tokens.find_by_hash(export_token_hash(raw_token))
        if (
            token is None
            or token.organization_id != organization_id
            or token.user_id != user_id
            or token.period_month != period_month
            or token.export_kind != export_kind
            or token.is_consumed()
            or token.is_expired(now)
        ):
            raise ApplicationError("export_token_invalid", status=401)
        if not uow.export_tokens.claim(token.id, expected_version=token.version, now=now):
            raise ApplicationError("export_token_invalid", status=401)
        return token
