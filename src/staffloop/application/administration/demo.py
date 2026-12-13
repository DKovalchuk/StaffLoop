"""Demo persona roster and operator authorization (T07 shell role switcher).

The roster is read by the anonymous sign-in page and by the shell switcher for a demo operator.
It contains synthetic names and emails only; no credential is exposed.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from uuid import UUID

from staffloop.application.administration.demo_ports import (
    DemoClockState,
    DemoLedgerView,
    DemoPersona,
    DemoReadModel,
    DemoResetPort,
)
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.application.ports.platform import IdempotencyRecord
from staffloop.core.clock import Clock
from staffloop.domain.platform.audit import AuditRecord

DEMO_OPERATOR_ROLES = frozenset({"owner", "director"})


class ListDemoPersonas:
    """Return the persona roster for sign-in or for a demo operator's shell switcher."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(
        self, *, actor_user_id: UUID | None, request_id: str | None = None
    ) -> tuple[DemoPersona, ...]:
        if not self._demo_mode or self._is_prod:
            raise ApplicationError("demo_mode_disabled", status=404)
        with self._uow_factory() as uow:
            if actor_user_id is not None:
                self._require_operator(uow, actor_user_id)
            roster = uow.demo_read.personas(now=self._clock.now())
            uow.commit()
        return roster

    def _require_operator(self, uow: UnitOfWork, user_id: UUID) -> None:
        profile = uow.directory.load_profile(user_id, now=self._clock.now())
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        if not DEMO_OPERATOR_ROLES & set(profile.role_codes):
            raise ApplicationError("forbidden", status=403)


__all__ = ["DEMO_OPERATOR_ROLES", "DemoPersona", "DemoReadModel", "ListDemoPersonas"]


class ReadDemoLedger:
    """Automation/human counters and the last ten auditable entries."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(self, *, actor_user_id: UUID, request_id: str | None = None) -> DemoLedgerView:
        with self._uow_factory() as uow:
            _require_demo(
                uow,
                actor_user_id,
                self._clock.now(),
                demo_mode=self._demo_mode,
                is_prod=self._is_prod,
            )
            view = uow.demo_state.ledger(now=self._clock.now())
            uow.audit.append(
                AuditRecord(
                    organization_id=uow.directory.default_organization_id(),
                    action="read_access_demo",
                    entity_type="demo",
                    actor_type="user",
                    actor_user_id=actor_user_id,
                    occurred_at=self._clock.now(),
                    outcome="success",
                    request_id=request_id,
                )
            )
            uow.commit()
        return view

    def _require_operator(self, uow: UnitOfWork, user_id: UUID) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=self._clock.now())
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        if not DEMO_OPERATOR_ROLES & set(profile.role_codes):
            raise ApplicationError("forbidden", status=403)
        return profile


class ReadDemoState:
    """Virtual-clock state shown in the shell demo panel."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(self, *, actor_user_id: UUID, real_now: datetime) -> DemoClockState:
        with self._uow_factory() as uow:
            _require_demo(
                uow,
                actor_user_id,
                self._clock.now(),
                demo_mode=self._demo_mode,
                is_prod=self._is_prod,
            )
            state = uow.demo_state.state(now=real_now)
            uow.commit()
        return state


class SetDemoClock:
    """Set the virtual clock; the shell and all application use cases follow it."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(
        self,
        *,
        actor_user_id: UUID,
        now: datetime | None = None,
        offset_seconds: int | None = None,
        request_id: str | None = None,
        real_now: datetime,
        idempotency_key: str,
        request_hash: str,
        method: str = "POST",
        path: str = "/demo/clock",
    ) -> DemoClockState:
        if now is not None and now.tzinfo is None:
            raise ApplicationError("validation_failed", status=422)
        if now is not None and not 2000 <= now.year <= 2099:
            raise ApplicationError("validation_failed", status=422)
        if offset_seconds is not None and abs(offset_seconds) > 10 * 365 * 86400:
            raise ApplicationError("validation_failed", status=422)
        target = now or (
            real_now + timedelta(seconds=offset_seconds)
            if offset_seconds is not None
            else self._clock.now()
        )
        with self._uow_factory() as uow:
            profile = _require_demo(
                uow,
                actor_user_id,
                self._clock.now(),
                demo_mode=self._demo_mode,
                is_prod=self._is_prod,
            )
            replay = _claim(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=real_now,
            )
            if replay is not None:
                return _clock_state_from_body(replay.response_body or {}, real_now)
            state = uow.demo_state.set_clock(instant=target, now=real_now)
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="demo.clock_set",
                    entity_type="demo_state",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=real_now,
                    after_state={
                        "now": target.isoformat(),
                        "offset_seconds": state.offset_seconds,
                    },
                    outcome="success",
                    request_id=request_id,
                )
            )
            _complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body={
                    "now": state.now.isoformat(),
                    "virtual": state.virtual,
                    "offset_seconds": state.offset_seconds,
                },
                now=real_now,
            )
            uow.commit()
        return state


class ToggleDemoUser:
    """Enable/disable a demo account with session revocation and an audit trail."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(
        self,
        *,
        actor_user_id: UUID,
        user_id: UUID,
        active: bool,
        reason: str,
        request_id: str | None = None,
        idempotency_key: str,
        request_hash: str,
        method: str = "POST",
        path: str = "/demo/toggle-user",
    ) -> dict[str, object]:
        if len(reason.strip()) < 5 or len(reason) > 500:
            raise ApplicationError("validation_failed", status=422)
        now = self._clock.now()
        with self._uow_factory() as uow:
            actor = _require_demo(
                uow,
                actor_user_id,
                now,
                demo_mode=self._demo_mode,
                is_prod=self._is_prod,
            )
            replay = _claim(
                uow,
                profile=actor,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=now,
            )
            if replay is not None:
                return dict(replay.response_body or {})
            if actor.user_id == user_id:
                raise ApplicationError("forbidden", status=403)
            user = uow.users.get(user_id)
            if user is None:
                raise ApplicationError("not_found", status=404)
            before = user.status.value
            version = user.version
            if active:
                user.enable(now=now)
            else:
                user.disable(reason=reason, now=now)
            uow.users.save(user, expected_version=version)
            revoked = 0 if active else uow.sessions.revoke_all_for_user(user.id, now)
            uow.audit.append(
                AuditRecord(
                    organization_id=user.organization_id,
                    action="demo.user_toggle",
                    entity_type="user",
                    actor_type="user",
                    actor_user_id=actor.user_id,
                    actor_role=actor.primary_role_code,
                    occurred_at=now,
                    entity_id=user.id,
                    before_state={"status": before},
                    after_state={"status": user.status.value, "revoked_sessions": revoked},
                    outcome="success",
                    request_id=request_id,
                )
            )
            for event in user.pull_events():
                uow.events.append(event, organization_id=user.organization_id)
            body = {
                "user_id": str(user_id),
                "active": active,
                "sessions_revoked": revoked,
                "agent_tokens_revoked": 0,
                "delegations_created": [],
                "warnings": [],
            }
            _complete(
                uow,
                profile=actor,
                idempotency_key=idempotency_key,
                body=body,
                now=now,
            )
            uow.commit()
        return body


def _claim(
    uow: UnitOfWork,
    *,
    profile: AccessProfile,
    idempotency_key: str,
    request_hash: str,
    method: str,
    path: str,
    now: datetime,
) -> IdempotencyRecord | None:
    return uow.idempotency.begin(
        organization_id=profile.organization_id,
        principal_id=profile.user_id,
        method=method,
        path=path,
        key=idempotency_key,
        request_hash=request_hash,
        now=now,
        ttl=timedelta(hours=24),
    )


def _complete(
    uow: UnitOfWork,
    *,
    profile: AccessProfile,
    idempotency_key: str,
    body: Mapping[str, object],
    now: datetime,
) -> None:
    uow.idempotency.complete(
        principal_id=profile.user_id,
        key=idempotency_key,
        response_status=200,
        response_body=dict(body),
        now=now,
    )


def _clock_state_from_body(body: Mapping[str, object], real_now: datetime) -> DemoClockState:
    return DemoClockState(
        now=datetime.fromisoformat(str(body["now"])),
        virtual=bool(body["virtual"]),
        offset_seconds=int(str(body["offset_seconds"])),
    )


def _require_operator(uow: UnitOfWork, user_id: UUID, now: datetime) -> AccessProfile:
    profile = uow.directory.load_profile(user_id, now=now)
    if profile is None:
        raise AuthenticationFailed("authentication_required")
    if not profile.is_active:
        raise AuthenticationFailed("user_disabled", status=403)
    if not DEMO_OPERATOR_ROLES & set(profile.role_codes):
        raise ApplicationError("forbidden", status=403)
    return profile


def _require_demo(
    uow: UnitOfWork,
    user_id: UUID,
    now: datetime,
    *,
    demo_mode: bool,
    is_prod: bool,
) -> AccessProfile:
    if not demo_mode or is_prod:
        raise ApplicationError("demo_mode_disabled", status=404)
    return _require_operator(uow, user_id, now)


class ResetDemo:
    """Authorize and execute the destructive demo reset through a bootstrap adapter."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        reset_port: DemoResetPort,
        demo_mode: bool = True,
        is_prod: bool = False,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._reset_port = reset_port
        self._demo_mode = demo_mode
        self._is_prod = is_prod

    def execute(
        self, *, actor_user_id: UUID, request_id: str | None = None
    ) -> Mapping[str, object]:
        with self._uow_factory() as uow:
            _require_demo(
                uow,
                actor_user_id,
                self._clock.now(),
                demo_mode=self._demo_mode,
                is_prod=self._is_prod,
            )
            uow.commit()
        return self._reset_port.reset()
