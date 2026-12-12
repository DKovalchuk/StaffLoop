"""Effective-dated policy selection (SPEC/15 §11, AC-15)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from staffloop.domain.policy.ast import parse_condition
from staffloop.domain.policy.catalogue import (
    find_version,
    select_policy,
    validate_catalogue,
)
from staffloop.domain.policy.document import PolicyDocument, PolicyRule, PolicyScope, PolicyStatus
from staffloop.domain.policy.errors import PolicyVersionError
from staffloop.domain.policy.outcomes import Outcome
from staffloop.infrastructure.policy.files import load_policy_documents

pytestmark = pytest.mark.unit

ABSENCE_TYPES = [
    "annual",
    "sick",
    "unpaid",
    "maternity",
    "parental_paid",
    "parental_unpaid",
    "time_off",
]


def _fallback() -> PolicyRule:
    return PolicyRule(
        id="fallback",
        priority=999,
        when=parse_condition({"fact": "request.absence_type", "op": "in", "value": ABSENCE_TYPES}),
        outcome=Outcome.REQUIRE_MANAGER,
        reason_code="FALLBACK_MANAGER",
    )


def _document(
    *,
    policy_id: str = "test_policy",
    version: int = 1,
    effective_from: date = date(2028, 1, 1),
    effective_to: date | None = None,
    absence_types: tuple[str, ...] = ("annual",),
    org_unit: str = "*",
    status: PolicyStatus = PolicyStatus.ACTIVE,
    **overrides: Any,
) -> PolicyDocument:
    return PolicyDocument(
        policy_id=policy_id,
        version=version,
        name="Test policy",
        status=status,
        effective_from=effective_from,
        effective_to=effective_to,
        owner_role="director",
        scope=PolicyScope(absence_types=frozenset(absence_types), org_unit=org_unit),
        facts_used=("request.absence_type",),
        rules=(_fallback(),),
        **overrides,
    )


@pytest.fixture(scope="module")
def documents() -> tuple[PolicyDocument, ...]:
    return load_policy_documents()


def test_2026_selects_v1_and_2028_selects_v2(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v1 = select_policy(
        documents,
        submitted_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
        absence_type="annual",
    )
    v2 = select_policy(
        documents,
        submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
        absence_type="annual",
    )

    assert v1.version == 1
    assert v1.annual_entitlement == (Decimal("28"), "calendar_days")
    assert v2.version == 2
    assert v2.annual_entitlement == (Decimal("22"), "working_days")


def test_effective_dates_are_evaluated_in_chisinau(
    documents: tuple[PolicyDocument, ...],
) -> None:
    late_utc = select_policy(
        documents,
        submitted_at=datetime(2027, 12, 31, 23, 59, 59, tzinfo=UTC),
        absence_type="annual",
    )
    at_instant = select_policy(
        documents,
        submitted_at=datetime(2027, 12, 31, 22, 0, tzinfo=UTC),
        absence_type="annual",
    )

    # 2027-12-31T23:59:59Z is already 2028-01-01T01:59:59 in Chisinau.
    assert late_utc.version == 2
    # 2027-12-31T22:00Z is exactly 2028-01-01T00:00 in Chisinau.
    assert at_instant.version == 2


def test_just_before_the_local_instant_selects_v1(
    documents: tuple[PolicyDocument, ...],
) -> None:
    selected = select_policy(
        documents,
        submitted_at=datetime(2027, 12, 31, 21, 59, 59, tzinfo=UTC),
        absence_type="annual",
    )

    assert selected.version == 1


def test_an_explicit_chisinau_instant_is_inclusive(
    documents: tuple[PolicyDocument, ...],
) -> None:
    from zoneinfo import ZoneInfo

    chisinau = ZoneInfo("Europe/Chisinau")
    selected = select_policy(
        documents,
        submitted_at=datetime(2028, 1, 1, 0, 0, tzinfo=chisinau),
        absence_type="annual",
    )

    assert selected.version == 2


def test_a_naive_submission_instant_is_rejected(
    documents: tuple[PolicyDocument, ...],
) -> None:
    with pytest.raises(PolicyVersionError) as error:
        select_policy(
            documents,
            submitted_at=datetime(2026, 6, 1, 10, 0),  # noqa: DTZ001
            absence_type="annual",
        )

    assert error.value.code == "POLICY_TIMEZONE_NAIVE"


def test_no_version_before_the_first_effective_date(
    documents: tuple[PolicyDocument, ...],
) -> None:
    with pytest.raises(PolicyVersionError) as error:
        select_policy(
            documents,
            submitted_at=datetime(2025, 12, 31, 10, 0, tzinfo=UTC),
            absence_type="annual",
        )

    assert error.value.code == "POLICY_VERSION_NOT_FOUND"


def test_effective_to_is_exclusive() -> None:
    document = _document(effective_from=date(2028, 1, 1), effective_to=date(2029, 1, 1))

    inside = select_policy(
        (document,),
        submitted_at=datetime(2028, 12, 31, 10, 0, tzinfo=UTC),
        absence_type="annual",
    )
    assert inside is document

    with pytest.raises(PolicyVersionError):
        select_policy(
            (document,),
            submitted_at=datetime(2029, 1, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
        )


def test_absence_type_scope_filters_versions() -> None:
    document = _document(absence_types=("annual",))

    assert (
        select_policy(
            (document,),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
        )
        is document
    )
    with pytest.raises(PolicyVersionError):
        select_policy(
            (document,),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="sick",
        )


def test_org_unit_scope_requires_the_subtree_path() -> None:
    document = _document(org_unit="OU-DOCS")

    assert (
        select_policy(
            (document,),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
            org_unit_path=("OU-ROOT", "OU-DOCS"),
        )
        is document
    )
    with pytest.raises(PolicyVersionError):
        select_policy(
            (document,),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
            org_unit_path=("OU-ROOT", "OU-HR"),
        )


def test_the_most_specific_scope_wins() -> None:
    broad = _document(policy_id="broad")
    narrow = _document(policy_id="narrow", org_unit="OU-DOCS")

    selected = select_policy(
        (broad, narrow),
        submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
        absence_type="annual",
        org_unit_path=("OU-DOCS",),
    )

    assert selected.policy_id == "narrow"


def test_equal_specificity_with_two_policy_ids_is_ambiguous() -> None:
    first = _document(policy_id="policy_a")
    second = _document(policy_id="policy_b")

    with pytest.raises(PolicyVersionError) as error:
        select_policy(
            (first, second),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
        )

    assert error.value.code == "POLICY_VERSION_AMBIGUOUS"


def test_a_retired_version_is_not_selected() -> None:
    retired = _document(status=PolicyStatus.RETIRED)

    with pytest.raises(PolicyVersionError):
        select_policy(
            (retired,),
            submitted_at=datetime(2028, 2, 1, 10, 0, tzinfo=UTC),
            absence_type="annual",
        )


def test_find_version_never_reads_the_current_date(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v1 = find_version(documents, policy_id="leave_approval", version=1)
    v2 = find_version(documents, policy_id="leave_approval", version=2)

    assert v1.annual_entitlement == (Decimal("28"), "calendar_days")
    assert v2.annual_entitlement == (Decimal("22"), "working_days")
    with pytest.raises(PolicyVersionError):
        find_version(documents, policy_id="leave_approval", version=9)


def test_versions_may_not_move_backwards_in_time() -> None:
    first = _document(version=1, effective_from=date(2028, 1, 1))
    second = _document(version=2, effective_from=date(2027, 1, 1))

    with pytest.raises(PolicyVersionError):
        validate_catalogue((first, second))


def test_a_later_version_shadows_an_open_ended_earlier_one() -> None:
    first = _document(version=1, effective_from=date(2026, 1, 1), effective_to=None)
    second = _document(version=2, effective_from=date(2028, 1, 1), effective_to=None)
    validate_catalogue((first, second))

    selected = select_policy(
        (first, second),
        submitted_at=datetime(2029, 1, 1, 10, 0, tzinfo=UTC),
        absence_type="annual",
    )

    assert selected.version == 2
