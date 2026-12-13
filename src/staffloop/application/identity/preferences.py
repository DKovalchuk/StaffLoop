"""User UI preferences (locale) with the standard audit/event trail."""

from __future__ import annotations

from uuid import UUID

from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.platform.audit import AuditRecord

SUPPORTED_LOCALES = frozenset({"ru", "ro", "en"})


class SetPreferredLocale:
    """Persist the caller's language and emit an audit entry."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(
        self,
        *,
        actor_user_id: UUID,
        locale: str,
        request_id: str | None = None,
    ) -> AccessProfile:
        if locale not in SUPPORTED_LOCALES:
            raise ApplicationError("invalid_locale", status=422)
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None:
                raise AuthenticationFailed("authentication_required")
            if not profile.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            user = uow.users.get(actor_user_id)
            if user is None:
                raise AuthenticationFailed("authentication_required")
            version = user.version
            user.change_preferred_locale(locale, now)
            uow.users.save(user, expected_version=version)
            uow.audit.append(
                AuditRecord(
                    organization_id=user.organization_id,
                    action="user.locale_changed",
                    entity_type="user",
                    actor_type="user",
                    actor_user_id=user.id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    entity_id=user.id,
                    after_state={"preferred_locale": locale},
                    outcome="success",
                    request_id=request_id,
                )
            )
            for event in user.pull_events():
                uow.events.append(event, organization_id=user.organization_id)
            uow.commit()
        return profile
