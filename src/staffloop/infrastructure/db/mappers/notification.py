"""Mapper for notification rows."""

from __future__ import annotations

from typing import Any

from staffloop.domain.documents_notifications.notification import (
    Notification,
    NotificationChannel,
)


def notification_to_domain(row: Any) -> Notification:
    return Notification.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        recipient_user_id=row.recipient_user_id,
        channel=NotificationChannel(row.channel),
        template_key=row.template_key,
        subject=row.subject,
        body=row.body,
        locale=row.locale,
        payload=dict(row.payload or {}),
        related_entity_type=row.related_entity_type,
        related_entity_id=row.related_entity_id,
        queued_at=row.queued_at,
        sent_at=row.sent_at,
        read_at=row.read_at,
        failed_at=row.failed_at,
        failure_count=row.failure_count,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def notification_to_row(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "organization_id": notification.organization_id,
        "recipient_user_id": notification.recipient_user_id,
        "channel": notification.channel.value,
        "template_key": notification.template_key,
        "subject": notification.subject,
        "body": notification.body,
        "locale": notification.locale,
        "payload": notification.payload,
        "related_entity_type": notification.related_entity_type,
        "related_entity_id": notification.related_entity_id,
        "queued_at": notification.queued_at,
        "sent_at": notification.sent_at,
        "read_at": notification.read_at,
        "failed_at": notification.failed_at,
        "failure_count": notification.failure_count,
        "last_error": notification.last_error,
        "updated_at": notification.updated_at,
        "version": notification.version,
    }
