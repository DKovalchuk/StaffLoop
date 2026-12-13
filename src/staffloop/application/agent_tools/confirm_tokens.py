"""Issue, claim and release single-use confirmation tokens (SPEC/12 protocol)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.identity_access.confirm_token import (
    ConfirmToken,
    confirm_token_hash,
    issue_confirm_token,
    parse_confirm_token,
)
from staffloop.domain.shared.errors import InvariantViolation

CONFIRM_TTL = timedelta(seconds=600)


@dataclass(frozen=True, slots=True)
class IssuedConfirmation:
    """The one-time confirm value, its id for audit and its absolute expiry."""

    id: UUID
    raw: str = field(repr=False)
    expires_at: datetime


class ConfirmTokenService:
    """Bound, single-use tokens with an atomic claim.

    The claim is committed before the tool executes so a concurrent duplicate cannot run the
    effect twice. A failed execution calls :meth:`release` so the client may retry the same
    token; the tool's own idempotency guard still protects a crash between execute and
    release.
    """

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def issue(
        self,
        *,
        organization_id: UUID,
        tool: str,
        arguments_hash: str,
        preview_hash: str,
        agent_token_id: UUID | None = None,
        offer_token_hash: str | None = None,
        subject_user_id: UUID | None = None,
        facts_hash: str | None = None,
        correlation_id: UUID | None = None,
    ) -> IssuedConfirmation:
        now = self._clock.now()
        issued = issue_confirm_token()
        token = ConfirmToken(
            id=issued.id,
            organization_id=organization_id,
            agent_token_id=agent_token_id,
            offer_token_hash=offer_token_hash,
            tool=tool,
            subject_user_id=subject_user_id,
            token_hash=issued.token_hash,
            arguments_hash=arguments_hash,
            preview_hash=preview_hash,
            facts_hash=facts_hash,
            correlation_id=correlation_id,
            expires_at=now + CONFIRM_TTL,
            created_at=now,
        )
        with self._uow_factory() as uow:
            uow.confirm_tokens.add(token)
            uow.commit()
        return IssuedConfirmation(id=issued.id, raw=issued.raw, expires_at=token.expires_at)

    def claim(
        self,
        *,
        raw_token: str,
        organization_id: UUID,
        tool: str,
        arguments_hash: str,
        preview_hash: str,
        agent_token_id: UUID | None = None,
        offer_token_hash: str | None = None,
        subject_user_id: UUID | None = None,
    ) -> ConfirmToken:
        now = self._clock.now()
        try:
            parse_confirm_token(raw_token)
        except InvariantViolation as error:
            raise ApplicationError("confirm_token_invalid", status=409) from error
        token_hash = confirm_token_hash(raw_token)
        with self._uow_factory() as uow:
            token = uow.confirm_tokens.find_by_hash(token_hash)
            if token is None or token.organization_id != organization_id:
                raise ApplicationError("confirm_token_invalid", status=409)
            if token.tool != tool:
                raise ApplicationError("confirm_token_invalid", status=409)
            if token.agent_token_id != agent_token_id:
                raise ApplicationError("confirm_token_invalid", status=409)
            if token.offer_token_hash != offer_token_hash:
                raise ApplicationError("confirm_token_invalid", status=409)
            if token.subject_user_id != subject_user_id:
                raise ApplicationError("confirm_token_invalid", status=409)
            if token.arguments_hash != arguments_hash:
                raise ApplicationError("preview_mismatch", status=409)
            if token.preview_hash != preview_hash:
                raise ApplicationError("preview_mismatch", status=409)
            if token.is_consumed():
                raise ApplicationError("confirm_token_consumed", status=409)
            if token.is_expired(now):
                raise ApplicationError("confirm_token_expired", status=410)
            if not uow.confirm_tokens.claim(token.id, now=now):
                raise ApplicationError("confirm_token_consumed", status=409)
            uow.commit()
            return token

    def lookup(self, *, raw_token: str, organization_id: UUID) -> ConfirmToken | None:
        """Read a token by raw value without claiming it, for correlation lookup."""
        try:
            parse_confirm_token(raw_token)
        except InvariantViolation:
            return None
        token_hash = confirm_token_hash(raw_token)
        with self._uow_factory() as uow:
            token = uow.confirm_tokens.find_by_hash(token_hash)
        if token is None or token.organization_id != organization_id:
            return None
        return token

    def release(self, *, token_id: UUID) -> None:
        now = self._clock.now()
        with self._uow_factory() as uow:
            uow.confirm_tokens.release(token_id, now=now)
            uow.commit()
