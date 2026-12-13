"""Authorized DOCX download at the API boundary (SPEC/16 §13)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from staffloop.application.documents.fields import DOCUMENT_FIELDS
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.document import DocumentFamily
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )
    return migrated_db


def api_client(seeded: MigratedDb, tmp_path: Path) -> TestClient:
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


def context(family: DocumentFamily) -> dict[str, Any]:
    value: dict[str, Any] = {
        "doc": {"date": "13.12.2026"},
        "org": {"legal_name": "Demo SRL", "fiscal_code": "1000000000001"},
        "signature": {"employer": "Demo SRL", "employee": "Ana Popescu", "date": "13.12.2026"},
    }
    for path in DOCUMENT_FIELDS[family]:
        if path.startswith(("doc.", "org.", "signature.")):
            continue
        target = value
        parts = path.split(".")
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = "value"
    return value


def test_hr_can_download_a_generated_document(seeded: MigratedDb, tmp_path: Path) -> None:
    with api_client(seeded, tmp_path) as client:
        login = client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        assert login.status_code == 200, login.text
        app = client.app
        document = app.state.document_generation.execute(
            actor_user_id=user_id(1),
            organization_id=ORG_ID,
            family=DocumentFamily.OFFER,
            locale="ro",
            issued_on=NOW.date(),
            context=context(DocumentFamily.OFFER),
            employee_id=employee_id(1),
        )

        response = client.get(f"/api/v1/documents/{document.id}")

    assert response.status_code == 200, response.text
    assert response.content.startswith(b"PK")
    assert response.headers["content-type"] == document.mime_type
    assert document.file_name in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_an_unrelated_employee_gets_404(seeded: MigratedDb, tmp_path: Path) -> None:
    with api_client(seeded, tmp_path) as client:
        client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        document = client.app.state.document_generation.execute(
            actor_user_id=user_id(1),
            organization_id=ORG_ID,
            family=DocumentFamily.OFFER,
            locale="ro",
            issued_on=NOW.date(),
            context=context(DocumentFamily.OFFER),
            employee_id=employee_id(1),
        )
        client.cookies.clear()
        login = client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(3))})
        assert login.status_code == 200, login.text

        response = client.get(f"/api/v1/documents/{document.id}")

    assert response.status_code == 404


def test_hr_can_download_the_employee_dossier(seeded: MigratedDb, tmp_path: Path) -> None:
    with api_client(seeded, tmp_path) as client:
        client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        document = client.app.state.document_generation.execute(
            actor_user_id=user_id(1),
            organization_id=ORG_ID,
            family=DocumentFamily.CIM,
            locale="ro",
            issued_on=NOW.date(),
            context=context(DocumentFamily.CIM),
            employee_id=employee_id(1),
        )

        response = client.get(f"/api/v1/employees/{employee_id(1)}/dossier?format=zip")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["x-dossier-sha256"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        metadata = json.loads(archive.read("metadata.json"))
        assert document.doc_number in {item["doc_number"] for item in metadata["documents"]}
        assert "audit.csv" in archive.namelist()


def test_an_employee_can_read_only_their_own_dossier(seeded: MigratedDb, tmp_path: Path) -> None:
    with api_client(seeded, tmp_path) as client:
        client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        client.app.state.document_generation.execute(
            actor_user_id=user_id(1),
            organization_id=ORG_ID,
            family=DocumentFamily.CIM,
            locale="ro",
            issued_on=NOW.date(),
            context=context(DocumentFamily.CIM),
            employee_id=employee_id(3),
        )
        client.cookies.clear()
        login = client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(3))})
        assert login.status_code == 200, login.text

        own = client.get(f"/api/v1/employees/{employee_id(3)}/dossier?format=zip")
        other = client.get(f"/api/v1/employees/{employee_id(1)}/dossier?format=zip")

    assert own.status_code == 200
    assert other.status_code == 404
