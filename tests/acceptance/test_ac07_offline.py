"""AC-07 offline demo: Tier-0 flows complete with OFFLINE=1, no LLM key, no outbound call."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID

import pytest
from sqlalchemy import text

from staffloop.application.hiring.offers import AcceptOffer, CreateOffer
from staffloop.application.ports.llm import LlmRequest, LlmUnavailable
from staffloop.core.clock import FixedClock
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.llm.offline import OfflineLlm
from staffloop.infrastructure.llm.openai import OpenAiCompatibleLlm
from tests.acceptance.request_api import DEMO, client_for, headers, login, submit
from tests.integration.support import MigratedDb

pytestmark = [pytest.mark.acceptance, pytest.mark.offline]

EMPLOYEE = 7
DIRECTOR = 1
CANDIDATE_ID = UUID("19000000-0000-4000-8000-000000000002")
REQUISITION_ID = UUID("18000000-0000-4000-8000-000000000001")
POSITION_ID = UUID("03000000-0000-4000-8000-000000000005")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")


def test_ac07_tier0_flows_complete_without_llm_keys(migrated_db: MigratedDb) -> None:
    client = client_for(migrated_db)
    with client:
        # Readiness reports the AI capability as offline and the LLM port never dials out.
        version = client.get("/version").json()
        assert version["offline"] is True
        assert version["ai"] == "disabled"
        assert isinstance(client.app.state.llm, OfflineLlm)

        csrf = login(client, EMPLOYEE)

        # Annual leave reaches its end state through the deterministic policy core.
        annual = submit(client, csrf, "ac07-annual-0001", "2026-09-07", "2026-09-09")
        assert annual.status_code == 201, annual.text
        assert annual.json()["request"]["status"] == "auto_approved"
        request_id = annual.json()["request"]["id"]

        # Summaries come from deterministic templates: the trace repeats byte for byte.
        first = client.get(f"/api/v1/requests/{request_id}/trace").json()
        second = client.get(f"/api/v1/requests/{request_id}/trace").json()
        assert first == second

        # Sick leave is recorded without an approval.
        sick = client.post(
            "/api/v1/me/sick",
            json={
                "start_date": "2026-09-14",
                "end_date": "2026-09-18",
                "medical_certificate": {"number": "MC-AC07-001", "issued_on": "2026-09-13"},
            },
            headers=headers(csrf, "ac07-sick-0001"),
        )
        assert sick.status_code == 201, sick.text
        assert sick.json()["request"]["status"] == "recorded"

        # Offboarding runs to its Tier-0 end state: notice running with a checklist.
        resignation = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers=headers(csrf, "ac07-resignation-0001"),
        )
        assert resignation.status_code == 201, resignation.text
        assert resignation.json()["offboarding_case"]["status"] == "notice_running"
        assert len(resignation.json()["offboarding_case"]["checklist"]) == 6

        # Natural-language intake falls back to the structured form path.
        assist = client.post(
            "/api/v1/me/requests/assist",
            json={"text": "vreau concediu in septembrie", "locale": "ro"},
            headers={"X-CSRF-Token": csrf},
        )
        assert assist.status_code == 200, assist.text
        body = assist.json()
        assert body["degraded"] is True
        assert body["source"] == "offline"
        assert body["form_hint"] == "structured_form"
        assert body["warnings"][0]["code"] == "ai_offline"

        # CV parsing degrades to an explicit empty profile without citations.
        hr_csrf = login(client, DIRECTOR)
        cv = client.post(
            f"/api/v1/hr/candidates/{CANDIDATE_ID}/parse-cv",
            json={},
            headers=headers(hr_csrf, "ac07-cv-0001"),
        )
        assert cv.status_code == 200, cv.text
        parsed = cv.json()
        assert parsed["degraded"] is True
        assert parsed["requires_human_review"] is True
        assert parsed["profile"]["citations"] == []

        # Hiring completes offline: offer and acceptance without documents or an LLM.
        with migrated_db.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE candidates SET status = 'decision', version = version + 1 "
                    "WHERE id = :id"
                ),
                {"id": CANDIDATE_ID},
            )
        uow_factory = SqlUnitOfWorkFactory(migrated_db.engine)
        offer = CreateOffer(uow_factory, clock=FixedClock(DEMO)).execute(
            actor_user_id=UUID("05000000-0000-4000-8000-000000000001"),
            candidate_id=CANDIDATE_ID,
            requisition_id=REQUISITION_ID,
            position_id=POSITION_ID,
            start_date=date(2026, 7, 6),
            salary=Decimal("15000"),
            currency="MDL",
            probation_months=3,
            work_schedule_id=SCHEDULE_ID,
            end_date=date(2027, 1, 6),
            expires_at=DEMO.replace(year=2026, month=7, day=1),
            send=True,
            locale="ro",
            idempotency_key="ac07-offer-0001",
            request_hash="a" * 64,
            method="POST",
            path="/api/v1/hr/offers",
        )
        assert offer.token is not None
        acceptance = AcceptOffer(uow_factory, clock=FixedClock(DEMO)).execute(
            token=offer.token,
            full_name="Diana Popa",
            consent=True,
            locale="ro",
            idempotency_key="ac07-accept-0001",
            request_hash="b" * 64,
            method="POST",
            path="/api/v1/offers/token/accept",
        )
        assert acceptance.body["offer_status"] == "accepted"
        assert acceptance.body["employee"]["status"] == "active"


def test_ac07_offline_guard_blocks_an_outbound_request(migrated_db: MigratedDb) -> None:
    client = client_for(migrated_db)
    with client:
        csrf = login(client, EMPLOYEE)
        assist = client.post(
            "/api/v1/me/requests/assist",
            json={"text": "concediu de odihna in iulie", "locale": "ro"},
            headers={"X-CSRF-Token": csrf},
        )
        assert assist.status_code == 200, assist.text

        # The blocked attempt is audited without any request content.
        with migrated_db.engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT after_state FROM audit_logs WHERE action = 'ai.nl_intake' "
                    "ORDER BY chain_seq DESC LIMIT 1"
                )
            ).scalar_one()
        assert row["source"] == "offline"
        assert "ai_offline" in row["warning_codes"]
        assert "concediu" not in str(row)

        # A component attempting an external HTTP call is blocked before any socket use.
        spy = Mock()
        llm = OpenAiCompatibleLlm(
            base_url="https://llm.invalid/v1",
            api_key="test-key",
            model="test-model",
            offline=True,
            client=spy,
        )
        with pytest.raises(LlmUnavailable) as blocked:
            llm.complete(
                LlmRequest(
                    operation="nl_intake",
                    system_prompt="system prompt",
                    user_prompt="concediu de odihna in iulie",
                    response_schema={"type": "object"},
                    locale="ro",
                    request_id="ac07-guard-0001",
                )
            )
        assert blocked.value.code == "ai_offline"
        assert spy.mock_calls == []
        # And the flow continues with the deterministic fallback asserted above.
        assert client.app.state.llm.provider == "offline"
