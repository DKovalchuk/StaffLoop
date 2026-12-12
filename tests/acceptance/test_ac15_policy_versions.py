"""AC-15 acceptance: effective-dated policy versions and the 2028 fixture.

The scenarios bind the AC-15 Gherkin to the policy catalogue boundary. T14/T16 rebind the
same scenarios to the request API when the request layer lands; the behaviour and assertions
stay the same.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from staffloop.domain.policy.ast import parse_condition
from staffloop.domain.policy.catalogue import (
    find_version,
    select_policy,
    validate_catalogue,
)
from staffloop.domain.policy.document import (
    PolicyDocument,
    PolicyRule,
    PolicyScope,
    PolicyStatus,
)
from staffloop.domain.policy.errors import PolicyVersionError
from staffloop.domain.policy.outcomes import Outcome
from staffloop.domain.policy.replay import replay
from staffloop.infrastructure.policy.files import load_policy_documents
from tests.support.policy_fixtures import evaluate

pytestmark = pytest.mark.acceptance

CHISINAU = ZoneInfo("Europe/Chisinau")
ABSENCE_TYPES = [
    "annual",
    "sick",
    "unpaid",
    "maternity",
    "parental_paid",
    "parental_unpaid",
    "time_off",
]


def _documents() -> tuple[PolicyDocument, ...]:
    return load_policy_documents()


def _exclusive_document() -> PolicyDocument:
    rule = PolicyRule(
        id="fallback",
        priority=999,
        when=parse_condition({"fact": "request.absence_type", "op": "in", "value": ABSENCE_TYPES}),
        outcome=Outcome.REQUIRE_MANAGER,
        reason_code="FALLBACK_MANAGER",
    )
    return PolicyDocument(
        policy_id="test_policy",
        version=1,
        name="Test effective-to policy",
        status=PolicyStatus.ACTIVE,
        effective_from=date(2028, 1, 1),
        effective_to=date(2029, 1, 1),
        owner_role="director",
        scope=PolicyScope(frozenset({"annual"})),
        facts_used=("request.absence_type",),
        rules=(rule,),
    )


def test_ac15_a_2026_request_uses_policy_version_1_with_28_calendar_days() -> None:
    selected = select_policy(
        _documents(),
        submitted_at=datetime(2026, 6, 1, 10, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )

    assert selected.version == 1
    assert selected.annual_entitlement == (Decimal("28"), "calendar_days")


def test_ac15_the_2028_fixture_switches_to_22_working_days_without_code_change() -> None:
    selected = select_policy(
        _documents(),
        submitted_at=datetime(2028, 2, 1, 9, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )

    assert selected.version == 2
    assert selected.annual_entitlement == (Decimal("22"), "working_days")
    assert selected.status is PolicyStatus.FIXTURE
    assert selected.pending_reform is True
    assert selected.fixture_for == "AC-15"
    split_rule = next(rule for rule in selected.rules if rule.id == "annual_split_part")
    assert split_rule.enabled is False
    assert split_rule.when is None


def test_ac15_a_future_version_is_not_used_before_its_effective_date() -> None:
    selected = select_policy(
        _documents(),
        submitted_at=datetime(2027, 12, 31, 10, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )

    assert selected.version == 1
    assert selected.annual_entitlement == (Decimal("28"), "calendar_days")


def test_ac15_effective_dates_are_evaluated_in_chisinau() -> None:
    documents = _documents()

    just_before = select_policy(
        documents,
        submitted_at=datetime(2027, 12, 31, 23, 59, 59, tzinfo=CHISINAU),
        absence_type="annual",
    )
    at_instant = select_policy(
        documents,
        submitted_at=datetime(2028, 1, 1, 0, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )

    assert just_before.version == 1
    assert at_instant.version == 2


def test_ac15_recorded_decisions_keep_their_policy_version() -> None:
    documents = _documents()

    recorded = find_version(documents, policy_id="leave_approval", version=1)
    current = select_policy(
        documents,
        submitted_at=datetime(2029, 6, 1, 10, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )
    trace = evaluate().to_payload()
    replayed = replay(trace, recorded)

    assert current.version == 2
    assert recorded.version == 1
    assert recorded.annual_entitlement == (Decimal("28"), "calendar_days")
    assert trace["policy_version"] == 1
    assert replayed.ok is True


def test_ac15_a_version_applies_before_its_exclusive_effective_to() -> None:
    document = _exclusive_document()
    validate_catalogue((document,))

    selected = select_policy(
        (document,),
        submitted_at=datetime(2028, 12, 31, 10, 0, tzinfo=CHISINAU),
        absence_type="annual",
    )

    assert selected is document


def test_ac15_a_version_does_not_apply_at_its_exclusive_effective_to() -> None:
    document = _exclusive_document()

    with pytest.raises(PolicyVersionError) as error:
        select_policy(
            (document,),
            submitted_at=datetime(2029, 1, 1, 10, 0, tzinfo=CHISINAU),
            absence_type="annual",
        )

    assert error.value.code == "POLICY_VERSION_NOT_FOUND"


def test_ac15_the_fixture_is_marked_as_a_draft_not_current_law() -> None:
    v2 = find_version(_documents(), policy_id="leave_approval", version=2)

    assert v2.status is PolicyStatus.FIXTURE
    assert v2.verify is True
    assert v2.pending_reform is True
    assert v2.description is not None
    assert "not applied in 2026" in v2.description
