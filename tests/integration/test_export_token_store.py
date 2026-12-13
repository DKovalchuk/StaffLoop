"""Export token store: single-use consume, binding, expiry and optimistic claim (T21a)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from staffloop.application.agent_tools.export_tokens import ExportTokenService
from staffloop.application.ports.identity import ApplicationError
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.core.clock import FixedClock
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.identity_access.export_token import export_token_hash
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 31, 10, 0, tzinfo=UTC)
PERIOD = date(2026, 3, 1)
ACCOUNTANT = 12
DIRECTOR = 1


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def service_for(seeded: MigratedDb, *, now: datetime = NOW) -> ExportTokenService:
    return ExportTokenService(SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(now))


def issue(
    seeded: MigratedDb,
    *,
    user_index: int = ACCOUNTANT,
    kind: ExportKind = ExportKind.BORDEROU,
    period: date = PERIOD,
) -> str:
    return (
        service_for(seeded)
        .issue(
            organization_id=ORG_ID,
            user_id=user_id(user_index),
            period_month=period,
            export_kind=kind,
        )
        .raw
    )


def test_export_token_is_single_use_and_hashes_at_rest(seeded: MigratedDb) -> None:
    raw = issue(seeded)
    service = service_for(seeded)
    factory = SqlUnitOfWorkFactory(seeded.engine)
    with factory() as uow:
        token = service.consume(
            uow,
            raw_token=raw,
            organization_id=ORG_ID,
            user_id=user_id(ACCOUNTANT),
            period_month=PERIOD,
            export_kind=ExportKind.BORDEROU,
        )
        uow.commit()
    with pytest.raises(ApplicationError) as consumed, factory() as uow:
        service.consume(
            uow,
            raw_token=raw,
            organization_id=ORG_ID,
            user_id=user_id(ACCOUNTANT),
            period_month=PERIOD,
            export_kind=ExportKind.BORDEROU,
        )
    assert consumed.value.code == "export_token_invalid"
    with seeded.engine.connect() as connection:
        row = (
            connection.execute(
                text("SELECT token_hash, consumed_at, version FROM export_tokens WHERE id = :id"),
                {"id": token.id},
            )
            .mappings()
            .one()
        )
    assert row["token_hash"] == export_token_hash(raw)
    assert row["token_hash"] != raw
    assert row["consumed_at"] is not None
    assert row["version"] == 1


def test_export_token_is_bound_to_user_kind_and_period(seeded: MigratedDb) -> None:
    raw = issue(seeded)
    service = service_for(seeded)
    factory = SqlUnitOfWorkFactory(seeded.engine)
    for kwargs in (
        {"user_id": user_id(DIRECTOR), "period_month": PERIOD, "export_kind": ExportKind.BORDEROU},
        {
            "user_id": user_id(ACCOUNTANT),
            "period_month": date(2026, 2, 1),
            "export_kind": ExportKind.BORDEROU,
        },
        {"user_id": user_id(ACCOUNTANT), "period_month": PERIOD, "export_kind": ExportKind.PONTAJ},
    ):
        with pytest.raises(ApplicationError) as denied, factory() as uow:
            service.consume(
                uow,
                raw_token=raw,
                organization_id=ORG_ID,
                **kwargs,
            )
        assert denied.value.code == "export_token_invalid"


def test_export_token_expires_after_300_seconds(seeded: MigratedDb) -> None:
    raw = issue(seeded)
    later = service_for(seeded, now=NOW + timedelta(seconds=301))
    with pytest.raises(ApplicationError) as expired, SqlUnitOfWorkFactory(seeded.engine)() as uow:
        later.consume(
            uow,
            raw_token=raw,
            organization_id=ORG_ID,
            user_id=user_id(ACCOUNTANT),
            period_month=PERIOD,
            export_kind=ExportKind.BORDEROU,
        )
    assert expired.value.code == "export_token_invalid"


def test_export_token_claim_is_version_checked(seeded: MigratedDb) -> None:
    raw = issue(seeded)
    factory = SqlUnitOfWorkFactory(seeded.engine)
    with factory() as uow:
        token = uow.export_tokens.find_by_hash(export_token_hash(raw))
        assert token is not None
        assert not uow.export_tokens.claim(token.id, expected_version=99, now=NOW)
        assert uow.export_tokens.claim(token.id, expected_version=token.version, now=NOW)
        assert not uow.export_tokens.claim(token.id, expected_version=token.version, now=NOW)
        uow.commit()
