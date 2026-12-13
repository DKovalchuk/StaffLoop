"""Export download token invariants (SPEC/04 export_tokens)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.identity_access.export_token import (
    ExportToken,
    export_token_hash,
    issue_export_token,
    parse_export_token,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 3, 31, 10, 0, tzinfo=UTC)


def _token(**overrides: object) -> ExportToken:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": uuid4(),
        "user_id": uuid4(),
        "period_month": date(2026, 3, 1),
        "export_kind": ExportKind.BORDEROU,
        "token_hash": "a" * 64,
        "expires_at": NOW + timedelta(seconds=300),
        "created_at": NOW,
    }
    values.update(overrides)
    return ExportToken(**values)  # type: ignore[arg-type]


def test_issued_token_has_a_parseable_sha256_hash() -> None:
    issued = issue_export_token()
    assert issued.raw.startswith("et_")
    assert parse_export_token(issued.raw)
    assert issued.token_hash == export_token_hash(issued.raw)
    assert len(issued.token_hash) == 64


def test_export_token_rejects_non_first_day_periods_and_inverted_expiry() -> None:
    with pytest.raises(InvariantViolation):
        _token(period_month=date(2026, 3, 2))
    with pytest.raises(InvariantViolation):
        _token(expires_at=NOW)
    with pytest.raises(InvariantViolation):
        _token(token_hash="not-a-hash")


def test_export_token_expiry_and_consumption_are_terminal() -> None:
    token = _token()
    assert not token.is_expired(NOW + timedelta(seconds=299))
    assert token.is_expired(NOW + timedelta(seconds=300))
    assert not token.is_consumed()
    assert _token(consumed_at=NOW).is_consumed()


def test_parse_rejects_foreign_prefixes() -> None:
    with pytest.raises(InvariantViolation):
        parse_export_token("ct_not-an-export-token")
