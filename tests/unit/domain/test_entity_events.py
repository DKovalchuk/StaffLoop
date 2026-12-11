"""Aggregate event recording and the domain event envelope."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.events import DomainEvent

pytestmark = pytest.mark.unit


@dataclass(eq=False, kw_only=True)
class Sample(AggregateRoot[UUID]):
    name: str


def event(aggregate_id: UUID, **overrides: object) -> DomainEvent:
    values: dict[str, object] = {
        "event_id": uuid4(),
        "event_type": "employee.hired",
        "event_version": 1,
        "occurred_at": datetime(2026, 1, 5, tzinfo=UTC),
        "aggregate_type": "employee",
        "aggregate_id": aggregate_id,
        "aggregate_version": 1,
    }
    values.update(overrides)
    return DomainEvent(**values)  # type: ignore[arg-type]


def test_events_are_recorded_and_pulled_once() -> None:
    aggregate = Sample(id=uuid4(), name="sample")
    aggregate.record(event(aggregate.id))

    assert aggregate.has_events
    assert len(aggregate.pull_events()) == 1
    assert not aggregate.has_events
    assert aggregate.pull_events() == ()


def test_event_for_another_aggregate_is_rejected() -> None:
    aggregate = Sample(id=uuid4(), name="sample")
    with pytest.raises(ValueError):
        aggregate.record(event(uuid4()))


def test_event_type_must_be_namespaced() -> None:
    with pytest.raises(InvariantViolation):
        event(uuid4(), event_type="EmployeeHired")


def test_event_instant_must_be_aware() -> None:
    with pytest.raises(InvariantViolation):
        event(uuid4(), occurred_at=datetime(2026, 1, 5))


def test_payload_is_copied_defensively() -> None:
    payload = {"status": "sent"}
    created = event(uuid4(), payload=payload)
    payload["status"] = "mutated"
    assert created.payload == {"status": "sent"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"event_version": 0},
        {"actor_type": "robot"},
        {"aggregate_type": ""},
    ],
)
def test_invalid_envelopes_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(InvariantViolation):
        event(uuid4(), **overrides)
