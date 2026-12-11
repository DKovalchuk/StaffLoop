"""Domain audit chain: hashing, sealing, tamper detection."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from staffloop.domain.platform.audit import (
    GENESIS_PREV_HASH,
    AuditEntry,
    AuditRecord,
    canonical_json,
    verify_chain,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

ORG = UUID("10000000-0000-4000-8000-000000000001")
NOW = datetime(2026, 1, 5, 9, 30, tzinfo=UTC)


def record(**overrides: object) -> AuditRecord:
    values: dict[str, object] = {
        "organization_id": ORG,
        "action": "leave_request.submit",
        "entity_type": "request",
        "actor_type": "user",
        "occurred_at": NOW,
        "entity_id": uuid4(),
        "actor_user_id": uuid4(),
        "after_state": {"status": "submitted", "days": 3},
        "trace_id": "trace-1",
    }
    values.update(overrides)
    return AuditRecord(**values)  # type: ignore[arg-type]


def chain(length: int = 3) -> list[AuditEntry]:
    entries: list[AuditEntry] = []
    prev = GENESIS_PREV_HASH
    for seq in range(1, length + 1):
        entry = AuditEntry.seal(record(action=f"action.{seq}"), chain_seq=seq, prev_hash=prev)
        entries.append(entry)
        prev = entry.entry_hash
    return entries


def test_canonical_json_is_key_sorted_and_compact() -> None:
    assert canonical_json({"b": 1, "a": "é"}) == '{"a":"é","b":1}'


def test_first_entry_links_to_genesis() -> None:
    entry = chain(1)[0]
    assert entry.prev_hash == GENESIS_PREV_HASH
    assert entry.verify()
    assert len(entry.entry_hash) == 64


def test_chain_verifies() -> None:
    result = verify_chain(chain(3))
    assert result.ok
    assert result.checked == 3
    assert result.first_broken_seq is None


def test_empty_chain_is_valid() -> None:
    assert verify_chain([]).ok


def test_changed_payload_breaks_the_entry_hash() -> None:
    entries = chain(2)
    tampered = replace(
        entries[0], record=replace(entries[0].record, after_state={"status": "approved"})
    )
    result = verify_chain([tampered, entries[1]])
    assert not result.ok
    assert result.first_broken_seq == 1
    assert result.reason == "chain.entry_hash_mismatch"


def test_changed_previous_hash_is_detected() -> None:
    entries = chain(2)
    tampered = replace(entries[1], prev_hash=GENESIS_PREV_HASH)
    result = verify_chain([entries[0], tampered])
    assert not result.ok
    assert result.first_broken_seq == 2
    assert result.reason == "chain.prev_hash_mismatch"


def test_sequence_gap_is_detected() -> None:
    entries = chain(3)
    result = verify_chain([entries[0], replace(entries[1], chain_seq=3)])
    assert not result.ok
    assert result.first_broken_seq == 3
    assert result.reason == "chain.sequence_gap"


def test_naive_instant_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        record(occurred_at=datetime(2026, 1, 5, 9, 30))


def test_seal_rejects_a_forged_hash() -> None:
    with pytest.raises(InvariantViolation):
        AuditEntry.seal(record(), chain_seq=1, prev_hash=GENESIS_PREV_HASH, entry_hash="f" * 64)


def test_unknown_hash_field_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        AuditEntry(
            record=record(),
            chain_seq=1,
            prev_hash="not-a-hash",
            entry_hash="f" * 64,
        )


def test_canonical_json_encodes_supported_scalars() -> None:
    payload = {
        "u": UUID("10000000-0000-4000-8000-000000000001"),
        "dt": NOW,
        "d": date(2026, 1, 5),
        "dec": Decimal("1.50"),
        "none": None,
    }
    decoded = json.loads(canonical_json(payload))
    assert decoded == {
        "u": "10000000-0000-4000-8000-000000000001",
        "dt": "2026-01-05T09:30:00.000000+00:00",
        "d": "2026-01-05",
        "dec": "1.50",
        "none": None,
    }


def test_canonical_json_rejects_unknown_types() -> None:
    with pytest.raises(TypeError):
        canonical_json({"x": object()})


def test_canonical_json_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError):
        canonical_json({"x": datetime(2026, 1, 5)})


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"action": ""}, "audit.action.empty"),
        ({"entity_type": ""}, "audit.entity_type.empty"),
        ({"actor_type": "robot"}, "audit.actor_type.invalid"),
    ],
)
def test_invalid_records_are_rejected(overrides: dict[str, object], code: str) -> None:
    with pytest.raises(InvariantViolation) as error:
        record(**overrides)
    assert error.value.code == code


def test_chain_sequence_must_start_at_one() -> None:
    entry = chain(1)[0]
    with pytest.raises(InvariantViolation):
        AuditEntry(
            record=entry.record,
            chain_seq=0,
            prev_hash=GENESIS_PREV_HASH,
            entry_hash=entry.entry_hash,
        )


def test_compute_hash_rejects_a_malformed_previous_hash() -> None:
    with pytest.raises(InvariantViolation):
        record().compute_hash("abc")
