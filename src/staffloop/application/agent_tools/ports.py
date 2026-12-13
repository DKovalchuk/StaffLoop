"""Ports for the agent-tool gateway and the single-use confirmation tokens."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Protocol
from uuid import UUID

from staffloop.domain.identity_access.confirm_token import ConfirmToken
from staffloop.domain.identity_access.export_token import ExportToken


class ConfirmTokenRepository(Protocol):
    """Persistence for bound, single-use confirmation tokens."""

    def add(self, token: ConfirmToken) -> None: ...

    def get(self, token_id: UUID) -> ConfirmToken | None: ...

    def find_by_hash(self, token_hash: str) -> ConfirmToken | None: ...

    def claim(self, token_id: UUID, *, now: datetime) -> bool:
        """Atomically mark the token consumed; False when it was already consumed."""

    def release(self, token_id: UUID, *, now: datetime) -> None:
        """Undo a claim after a failed execution so the client can retry the token."""


class ExportTokenRepository(Protocol):
    """Persistence for bound, single-use payroll download tokens."""

    def add(self, token: ExportToken) -> None: ...

    def find_by_hash(self, token_hash: str) -> ExportToken | None: ...

    def claim(self, token_id: UUID, *, expected_version: int, now: datetime) -> bool:
        """Atomically mark the token consumed; False on a stale version or prior consumption."""


class AgentRequestReadModel(Protocol):
    """Read-only request list for the agent `list_requests` tool."""

    def list_requests(
        self,
        *,
        organization_id: UUID,
        scope: str,
        user_id: UUID,
        subtree_unit_ids: tuple[UUID, ...],
        statuses: tuple[str, ...] | None,
        absence_type_codes: tuple[str, ...] | None,
        from_date: date | None,
        to_date: date | None,
        page: int,
        page_size: int,
        sort: str | None,
    ) -> tuple[list[dict[str, Any]], int]: ...

    def employee_balances(
        self,
        *,
        organization_id: UUID,
        employee_id: UUID,
        period_year: int,
    ) -> list[dict[str, Any]]: ...
