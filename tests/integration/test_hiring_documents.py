"""Offer and CIM documents are wired into the hiring responses (T10o, AC-11)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from staffloop.application.documents.generation import GenerateDocument
from staffloop.application.documents.hiring import GenerateHiringDocument
from staffloop.application.hiring.offers import AcceptOffer, CreateOffer
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.infrastructure.db.tables.hiring import candidates
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 6, 15, 9, 0, tzinfo=BUSINESS_TIMEZONE)
POSITION = UUID("03000000-0000-4000-8000-000000000004")
UNIT = UUID("02000000-0000-4000-8000-000000000003")
SCHEDULE = UUID("08000000-0000-4000-8000-000000000001")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )
    return migrated_db


def client(seeded: MigratedDb, tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
        documents_root=str(tmp_path),
        templates_root=str(ROOT),
    )
    app = create_app(settings)
    app.state.clock = FixedClock(NOW)
    return TestClient(app)


def test_offer_and_cim_documents_are_returned(seeded: MigratedDb, tmp_path: Path) -> None:
    with client(seeded, tmp_path) as api:
        csrf = api.post(
            "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))}
        ).json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "t10o-setup-0001"}
        requisition = api.post(
            "/api/v1/hr/requisitions",
            json={
                "title": "Backend Developer",
                "org_unit_id": str(UNIT),
                "position_id": str(POSITION),
                "headcount": 1,
                "term_type": "indefinite",
                "fte": 1.0,
                "salary_range": {
                    "min": {"amount": "13000.00", "currency": "MDL"},
                    "max": {"amount": "15500.00", "currency": "MDL"},
                },
                "target_start_date": "2026-07-06",
                "reason": "Replacement",
                "hiring_manager_employee_id": "06000000-0000-4000-8000-000000000004",
                "locale": "ro",
            },
            headers=headers,
        )
        assert requisition.status_code == 201, requisition.text
        candidate = api.post(
            "/api/v1/hr/candidates",
            json={
                "requisition_id": requisition.json()["id"],
                "first_name": "Elena",
                "last_name": "Rusu",
                "email": "elena.rusu@example.invalid",
                "source": "referral",
                "locale": "ro",
            },
            headers={**headers, "Idempotency-Key": "t10o-candidate-0001"},
        )
        assert candidate.status_code == 201, candidate.text

    with Session(seeded.engine) as session, session.begin():
        session.execute(
            sa.update(candidates)
            .where(candidates.c.id == UUID(candidate.json()["id"]))
            .values(status="decision")
        )

    uow_factory = SqlUnitOfWorkFactory(seeded.engine)
    generator = GenerateDocument(
        uow_factory,
        renderer=DocxTemplateRenderer(),
        storage=LocalDocumentStorage(tmp_path),
        templates=FileTemplateSource(ROOT),
        clock=FixedClock(NOW),
    )
    documents = GenerateHiringDocument(uow_factory, generator=generator)
    offer = CreateOffer(uow_factory, clock=FixedClock(NOW), documents=documents).execute(
        actor_user_id=user_id(1),
        candidate_id=UUID(candidate.json()["id"]),
        requisition_id=UUID(requisition.json()["id"]),
        position_id=POSITION,
        start_date=date(2026, 7, 6),
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=SCHEDULE,
        end_date=None,
        expires_at=datetime(2026, 7, 1, 17, 0, tzinfo=BUSINESS_TIMEZONE),
        send=True,
        idempotency_key="t10o-offer-0001",
        request_hash="a" * 64,
        method="POST",
        path="/api/v1/hr/offers",
    )
    assert offer.body["document"]["family"] == "offer"
    assert offer.body["document"]["sha256"]

    acceptance = AcceptOffer(uow_factory, clock=FixedClock(NOW), documents=documents).execute(
        token=offer.token or "",
        full_name="Elena Rusu",
        consent=True,
        locale="ro",
        idempotency_key="t10o-accept-0001",
        request_hash="b" * 64,
        method="POST",
        path="/api/v1/offers/token/accept",
    )
    assert [item["family"] for item in acceptance.body["documents"]] == ["cim"]
