"""Mappers for outbox and dead-letter rows."""

from __future__ import annotations

from typing import Any

from staffloop.domain.platform.outbox import DeadLetterEvent, OutboxEvent, OutboxStatus


def outbox_to_domain(row: Any) -> OutboxEvent:
    return OutboxEvent.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        event_id=row.event_id,
        aggregate_type=row.aggregate_type,
        aggregate_id=row.aggregate_id,
        event_type=row.event_type,
        payload=dict(row.payload or {}),
        headers=dict(row.headers or {}),
        status=OutboxStatus(row.status),
        available_at=row.available_at,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        locked_by=row.locked_by,
        locked_at=row.locked_at,
        last_error=row.last_error,
        published_at=row.published_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def outbox_to_row(event: OutboxEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "organization_id": event.organization_id,
        "event_id": event.event_id,
        "aggregate_type": event.aggregate_type,
        "aggregate_id": event.aggregate_id,
        "event_type": event.event_type,
        "payload": event.payload,
        "headers": event.headers,
        "status": event.status.value,
        "available_at": event.available_at,
        "attempts": event.attempts,
        "max_attempts": event.max_attempts,
        "locked_by": event.locked_by,
        "locked_at": event.locked_at,
        "last_error": event.last_error,
        "published_at": event.published_at,
        "updated_at": event.updated_at,
        "version": event.version,
    }


def dead_letter_to_domain(row: Any) -> DeadLetterEvent:
    return DeadLetterEvent.reconstitute(
        id=row.id,
        organization_id=row.organization_id,
        outbox_event_id=row.outbox_event_id,
        event_type=row.event_type,
        payload=dict(row.payload or {}),
        error_code=row.error_code,
        error_message=row.error_message,
        attempts=row.attempts,
        failed_at=row.failed_at,
        requeued_at=row.requeued_at,
        requeued_by_user_id=row.requeued_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def dead_letter_to_row(letter: DeadLetterEvent) -> dict[str, Any]:
    return {
        "id": letter.id,
        "organization_id": letter.organization_id,
        "outbox_event_id": letter.outbox_event_id,
        "event_type": letter.event_type,
        "payload": letter.payload,
        "error_code": letter.error_code,
        "error_message": letter.error_message,
        "attempts": letter.attempts,
        "failed_at": letter.failed_at,
        "requeued_at": letter.requeued_at,
        "requeued_by_user_id": letter.requeued_by_user_id,
        "updated_at": letter.updated_at,
    }
