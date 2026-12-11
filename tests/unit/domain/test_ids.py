"""Domain id helper tests."""

from __future__ import annotations

from uuid import UUID

import pytest

from staffloop.domain.shared.ids import is_uuid, new_id, parse_id


@pytest.mark.unit
def test_new_id_is_uuid() -> None:
    value = new_id()
    assert isinstance(value, UUID)
    assert value.version == 4


@pytest.mark.unit
def test_parse_id_round_trip() -> None:
    value = new_id()
    assert parse_id(str(value)) == value


@pytest.mark.unit
def test_is_uuid_accepts_and_rejects() -> None:
    assert is_uuid(str(new_id())) is True
    assert is_uuid("not-a-uuid") is False
    assert is_uuid(None) is False  # type: ignore[arg-type]
