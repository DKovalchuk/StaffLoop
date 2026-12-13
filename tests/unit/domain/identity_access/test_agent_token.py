"""Agent token domain: format, hashing, scopes, expiry and revocation."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from staffloop.domain.identity_access.agent_token import (
    AGENT_TOKEN_PREFIX,
    AgentToken,
    AgentTokenStatus,
    issue_agent_token,
    parse_agent_token,
    verify_agent_token,
)
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit

CREATED = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
TOKEN_ID = UUID("2b000000-0000-4000-8000-000000000001")


def make_token(**overrides: object) -> AgentToken:
    values: dict[str, object] = {
        "id": TOKEN_ID,
        "organization_id": uuid4(),
        "user_id": uuid4(),
        "name": "demo-agent",
        "token_prefix": f"{AGENT_TOKEN_PREFIX}{TOKEN_ID}",
        "token_hash": hashlib.sha256(b"a-secret").hexdigest(),
        "scopes": frozenset({"employee"}),
        "status": AgentTokenStatus.ACTIVE,
        "created_at": CREATED,
        "expires_at": CREATED + timedelta(hours=8),
    }
    values.update(overrides)
    return AgentToken(**values)  # type: ignore[arg-type]


def test_issue_creates_the_documented_format_and_a_verifiable_hash() -> None:
    issued = issue_agent_token(TOKEN_ID)

    assert issued.raw.startswith(f"{AGENT_TOKEN_PREFIX}{TOKEN_ID}.")
    token_id, secret = parse_agent_token(issued.raw)
    assert token_id == TOKEN_ID
    assert len(secret) == 43
    assert issued.token_hash == hashlib.sha256(secret.encode("utf-8")).hexdigest()
    assert verify_agent_token(issued.raw, issued.token_hash) is True
    assert verify_agent_token(issued.raw, hashlib.sha256(b"other").hexdigest()) is False


def test_issue_uses_a_fresh_secret_each_time() -> None:
    first = issue_agent_token(TOKEN_ID)
    second = issue_agent_token(TOKEN_ID)
    assert first.raw != second.raw
    assert first.token_hash != second.token_hash


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not-a-token",
        "sl_agent_not-a-uuid." + "a" * 43,
        "sl_agent_2b000000-0000-4000-8000-000000000001.short",
        "bearer_2b000000-0000-4000-8000-000000000001." + "a" * 43,
        "sl_agent_2b000000-0000-4000-8000-000000000001." + "!" * 43,
    ],
)
def test_parse_rejects_malformed_tokens(raw: str) -> None:
    with pytest.raises(InvariantViolation):
        parse_agent_token(raw)


def test_verify_rejects_a_malformed_token() -> None:
    with pytest.raises(InvariantViolation):
        verify_agent_token("not-a-token", hashlib.sha256(b"x").hexdigest())


def test_scope_set_must_be_non_empty_and_known() -> None:
    with pytest.raises(InvariantViolation):
        make_token(scopes=frozenset())
    with pytest.raises(InvariantViolation):
        make_token(scopes=frozenset({"root"}))


def test_token_prefix_must_match_the_identifier() -> None:
    with pytest.raises(InvariantViolation):
        make_token(token_prefix="sl_agent_other")


def test_hash_must_be_sha256_hex() -> None:
    with pytest.raises(InvariantViolation):
        make_token(token_hash="not-a-hash")


def test_naive_instants_are_rejected() -> None:
    with pytest.raises(InvariantViolation):
        make_token(created_at=datetime(2026, 6, 15, 9, 0))
    with pytest.raises(InvariantViolation):
        make_token(expires_at=CREATED)


def test_activity_window_and_expiry_boundary() -> None:
    token = make_token()
    assert token.is_active(CREATED)
    assert token.is_active(CREATED + timedelta(hours=8) - timedelta(seconds=1))
    assert not token.is_active(CREATED + timedelta(hours=8))
    assert token.is_expired(CREATED + timedelta(hours=8))


def test_revoke_is_terminal_and_records_an_event() -> None:
    token = make_token()
    revoker = uuid4()

    token.revoke(now=CREATED + timedelta(minutes=5), revoked_by_user_id=revoker)

    assert token.status is AgentTokenStatus.REVOKED
    assert token.revoked_at == CREATED + timedelta(minutes=5)
    assert token.revoked_by_user_id == revoker
    assert not token.is_active(CREATED + timedelta(minutes=6))
    events = token.pull_events()
    assert [event.event_type for event in events] == ["agent_token.revoked"]
    assert events[0].actor_id == revoker

    with pytest.raises(InvalidTransition):
        token.revoke(now=CREATED + timedelta(minutes=7), revoked_by_user_id=revoker)


def test_mark_used_updates_only_an_active_token() -> None:
    token = make_token()
    token.mark_used(CREATED + timedelta(minutes=1))
    assert token.last_used_at == CREATED + timedelta(minutes=1)

    token.revoke(now=CREATED + timedelta(minutes=2), revoked_by_user_id=uuid4())
    with pytest.raises(InvalidTransition):
        token.mark_used(CREATED + timedelta(minutes=3))
