"""Composition root for the outbox dispatcher (CLI, worker entry point)."""

from __future__ import annotations

from staffloop.application.platform.dispatch_outbox import DispatchOutbox
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import SystemClock
from staffloop.infrastructure.db import build_engine
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.notifications.email import StubEmailSender


def run_outbox_dispatch(settings: Settings) -> dict[str, int]:
    """Claim and dispatch one outbox batch; safe to call repeatedly."""
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required for outbox dispatch")
    engine = build_engine(settings.database_url)
    try:
        factory = SqlUnitOfWorkFactory(engine)
        report = DispatchOutbox(
            factory,  # type: ignore[arg-type]
            clock=SystemClock(),
            email_sender=StubEmailSender(),
        ).execute()
        return {
            "claimed": report.claimed,
            "published": report.published,
            "failed": report.failed,
            "dead_lettered": report.dead_lettered,
        }
    finally:
        engine.dispose()
