"""Row ↔ domain mapping for scoped agent tokens."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from staffloop.domain.identity_access.agent_token import AgentToken, AgentTokenStatus


def to_domain(row: Any) -> AgentToken:
    """Rebuild the aggregate from one ``agent_tokens`` row."""
    values = row._mapping
    return AgentToken(
        id=values["id"],
        organization_id=values["organization_id"],
        user_id=values["user_id"],
        name=values["name"],
        token_prefix=values["token_prefix"],
        token_hash=values["token_hash"],
        scopes=frozenset(values["scopes"] or ()),
        status=AgentTokenStatus(values["status"]),
        created_at=values["created_at"],
        expires_at=values["expires_at"],
        last_used_at=values["last_used_at"],
        revoked_at=values["revoked_at"],
        revoked_by_user_id=values["revoked_by_user_id"],
        version=values["version"],
    )


def to_values(token: AgentToken, *, now: datetime) -> dict[str, Any]:
    """Column values for insert/update; the caller owns the transaction."""
    return {
        "id": token.id,
        "organization_id": token.organization_id,
        "user_id": token.user_id,
        "name": token.name,
        "token_prefix": token.token_prefix,
        "token_hash": token.token_hash,
        "scopes": sorted(token.scopes),
        "status": token.status.value,
        "expires_at": token.expires_at,
        "last_used_at": token.last_used_at,
        "revoked_at": token.revoked_at,
        "revoked_by_user_id": token.revoked_by_user_id,
        "created_at": token.created_at,
        "updated_at": now,
        "version": token.version,
    }
