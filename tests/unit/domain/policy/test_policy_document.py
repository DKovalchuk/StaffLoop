"""Policy document compilation, v1/v2 catalogue and content identity (SPEC/15 §5, §11.3)."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from staffloop.domain.policy.ast import parse_condition
from staffloop.domain.policy.catalogue import validate_catalogue
from staffloop.domain.policy.document import (
    PolicyDocument,
    PolicyRule,
    parse_policy_config,
)
from staffloop.domain.policy.errors import PolicyValidationError, PolicyVersionError
from staffloop.infrastructure.policy.files import (
    default_policy_dir,
    load_policy_documents,
)

pytestmark = pytest.mark.unit

V1_PATH = Path(__file__).resolve().parents[4] / "config" / "policies" / "leave_approval_v1.yaml"

EXPECTED_PRIORITIES = [
    90,
    100,
    200,
    210,
    300,
    400,
    410,
    420,
    430,
    440,
    450,
    500,
    510,
    520,
    680,
    700,
    710,
    720,
    730,
    740,
    900,
    910,
    920,
    930,
    999,
]


def _v1_raw() -> dict[str, Any]:
    raw = yaml.safe_load(V1_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def _raw_with(mutate: Any) -> dict[str, Any]:
    raw = copy.deepcopy(_v1_raw())
    mutate(raw)
    return raw


@pytest.fixture(scope="module")
def documents() -> tuple[PolicyDocument, ...]:
    return load_policy_documents()


def _v1(documents: tuple[PolicyDocument, ...]) -> PolicyDocument:
    return next(document for document in documents if document.version == 1)


def _v2(documents: tuple[PolicyDocument, ...]) -> PolicyDocument:
    return next(document for document in documents if document.version == 2)


def test_the_v1_catalogue_compiles_all_25_rules(documents: tuple[PolicyDocument, ...]) -> None:
    v1 = _v1(documents)

    assert v1.policy_id == "leave_approval"
    assert v1.status.value == "active"
    assert v1.effective_from == date(2026, 1, 1)
    assert v1.effective_to is None
    assert [rule.priority for rule in v1.rules_by_priority] == EXPECTED_PRIORITIES
    assert v1.rules_by_priority[-1].id == "fallback"
    assert v1.rules_by_priority[-1].enabled is True
    by_id = {rule.id: rule for rule in v1.rules}
    assert by_id["annual_auto"].outcome.value == "auto_approve"
    assert by_id["annual_auto"].reason_code == "AUTO_APPROVED_ANNUAL"
    assert by_id["conflict_coverage"].alternatives_required is True
    assert by_id["balance"].outcome.value == "reject"
    assert by_id["balance"].alternatives_required is True
    assert by_id["sick_documents"].document_gate is True
    assert by_id["sick_documents"].required_documents == ("medical_certificate",)
    assert by_id["annual_first_year"].when is not None


def test_v1_constants_and_annual_entitlement(documents: tuple[PolicyDocument, ...]) -> None:
    v1 = _v1(documents)

    assert v1.constants["auto_approve_max_charged_days"] == 3
    assert v1.constants["veto_window_hours"] == 24
    assert v1.constants["alternatives_count"] == 3
    assert v1.annual_entitlement == (Decimal("28"), "calendar_days")
    assert v1.scope.absence_types == frozenset(
        {
            "annual",
            "sick",
            "unpaid",
            "maternity",
            "parental_paid",
            "parental_unpaid",
            "time_off",
        }
    )
    assert v1.scope.org_unit == "*"


def test_the_content_hash_is_stable_and_rule_sensitive() -> None:
    first = parse_policy_config(_v1_raw())
    second = parse_policy_config(_v1_raw())

    assert first.content_hash == second.content_hash
    assert len(first.content_hash) == 64

    changed = _raw_with(lambda raw: raw["rules"][20].__setitem__("priority", 901))
    changed_document = parse_policy_config(changed)
    assert changed_document.content_hash != first.content_hash


def test_the_v2_fixture_inherits_every_v1_rule_unchanged(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v1 = _v1(documents)
    v2 = _v2(documents)
    v1_by_id = {rule.id: rule for rule in v1.rules}
    v2_by_id = {rule.id: rule for rule in v2.rules}

    assert set(v2_by_id) == set(v1_by_id)
    for rule_id in set(v1_by_id) - {"annual_split_part"}:
        assert v2_by_id[rule_id].to_payload() == v1_by_id[rule_id].to_payload()

    split = v2_by_id["annual_split_part"]
    assert split.priority == 210
    assert split.reason_code == "SPLIT_PART_MIN_14"
    assert split.enabled is False
    assert split.when is None
    assert split.verify is True


def test_the_v2_fixture_changes_only_the_entitlement_and_unit(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v2 = _v2(documents)

    assert v2.version == 2
    assert v2.status.value == "fixture"
    assert v2.effective_from == date(2028, 1, 1)
    assert v2.effective_to is None
    assert v2.pending_reform is True
    assert v2.fixture_for == "AC-15"
    assert v2.annual_entitlement == (Decimal("22"), "working_days")
    assert v2.constants["annual_min_days"] == 22
    assert v2.content_hash != _v1(documents).content_hash


def test_the_two_versions_form_a_valid_catalogue(
    documents: tuple[PolicyDocument, ...],
) -> None:
    assert [document.version for document in documents] == [1, 2]

    validate_catalogue(documents)


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (
            lambda raw: raw["rules"][1].__setitem__("priority", raw["rules"][0]["priority"]),
            "policy.rules.duplicate_priority",
        ),
        (
            lambda raw: raw["rules"][1].__setitem__("id", raw["rules"][0]["id"]),
            "policy.rules.duplicate_id",
        ),
        (
            lambda raw: raw["rules"][-1].__setitem__("outcome", "approve"),
            "policy.rule.unknown_outcome",
        ),
        (
            lambda raw: raw["rules"].pop(),
            "policy.rules.fallback_missing",
        ),
        (
            lambda raw: raw["rules"][-1].__setitem__(
                "when", {"fact": "request.absence_type", "op": "eq", "value": "annual"}
            ),
            "policy.rules.fallback_not_total",
        ),
        (
            lambda raw: raw["rules"][-1].__setitem__("enabled", False),
            "policy.rules.fallback_disabled",
        ),
        (
            lambda raw: raw["rules"][3].__setitem__("when", None),
            "policy.rule.condition_required",
        ),
        (
            lambda raw: raw["rules"][0].__setitem__("required_documents", []),
            "policy.rule.document_gate_without_documents",
        ),
        (
            lambda raw: raw["rules"][0].__setitem__("unexpected", 1),
            "policy.rule.unknown_field",
        ),
        (
            lambda raw: raw["rules"][20]["when"]["all"].append(
                {
                    "fact": "requester.hire_date",
                    "op": "eq",
                    "value": "2020-01-20",
                }
            ),
            "policy.facts.undeclared",
        ),
        (
            lambda raw: raw["rules"][20]["when"]["all"][0].__setitem__("fact", "unknown.fact"),
            "policy.facts.unknown_fact",
        ),
        (
            lambda raw: raw["policy"].__setitem__("effective_to", "2026-01-01"),
            "policy.document.invalid_effective_range",
        ),
        (
            lambda raw: raw["policy"].__setitem__("applies_to_types", ["holiday"]),
            "policy.scope.unknown_absence_type",
        ),
        (
            lambda raw: raw["constants"].pop("veto_window_hours"),
            "policy.constants.missing",
        ),
        (
            lambda raw: raw["balance"]["annual"].__setitem__("unit", "weeks"),
            "policy.document.invalid_annual_unit",
        ),
        (
            lambda raw: raw["constants"].__setitem__("alternatives_count", 4),
            "policy.constants.invalid",
        ),
        (
            lambda raw: raw["policy"].__setitem__("status", "draft"),
            "policy.document.invalid_status",
        ),
    ],
)
def test_an_invalid_policy_document_is_rejected(mutate: Any, code: str) -> None:
    with pytest.raises(PolicyValidationError) as error:
        parse_policy_config(_raw_with(mutate))

    assert error.value.code == code


def test_an_inheritance_cycle_is_rejected(tmp_path: Path) -> None:
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "a.yaml").write_text("inherits: b.yaml\npolicy: {}\n", encoding="utf-8")
    (policy_dir / "b.yaml").write_text("inherits: a.yaml\npolicy: {}\n", encoding="utf-8")

    with pytest.raises(PolicyValidationError) as error:
        load_policy_documents(policy_dir)

    assert error.value.code == "policy.config.inheritance_cycle"


def test_a_missing_inherited_file_is_rejected(tmp_path: Path) -> None:
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "a.yaml").write_text("inherits: missing.yaml\npolicy: {}\n", encoding="utf-8")

    with pytest.raises(PolicyValidationError) as error:
        load_policy_documents(policy_dir)

    assert error.value.code == "policy.config.missing_base"


def test_duplicate_versions_are_rejected(documents: tuple[PolicyDocument, ...]) -> None:
    v1 = _v1(documents)

    with pytest.raises(PolicyVersionError):
        validate_catalogue((v1, v1))


def test_explicit_effective_ranges_may_not_overlap(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v1 = _v1(documents)
    v2 = _v2(documents)
    overlapping_v1 = replace(v1, effective_to=date(2027, 1, 1), content_hash="")
    moving_v2 = replace(v2, effective_from=date(2026, 6, 1), content_hash="")

    with pytest.raises(PolicyVersionError):
        validate_catalogue((overlapping_v1, moving_v2))


def test_an_open_ended_version_may_be_superseded(
    documents: tuple[PolicyDocument, ...],
) -> None:
    # v1 is open-ended and v2 starts later; selection shadows v1 without mutating it.
    validate_catalogue(documents)

    assert [document.version for document in documents] == [1, 2]


def test_default_policy_directory_is_the_repository_config() -> None:
    assert default_policy_dir() == V1_PATH.parent


def test_the_rule_ast_is_rebuilt_from_data() -> None:
    v1 = parse_policy_config(_v1_raw())
    fallback = v1.fallback

    assert fallback.when is not None
    absence_types = [
        "annual",
        "sick",
        "unpaid",
        "maternity",
        "parental_paid",
        "parental_unpaid",
        "time_off",
    ]
    reparsed = parse_condition({"fact": "request.absence_type", "op": "in", "value": absence_types})
    assert reparsed == fallback.when


def test_a_forged_content_hash_is_rejected() -> None:
    with pytest.raises(PolicyValidationError) as error:
        replace(_v1(load_policy_documents()), content_hash="0" * 64)

    assert error.value.code == "policy.content_hash.mismatch"


@pytest.mark.parametrize("owner_role", ["employee", "manager", "owner", "hr"])
def test_an_owner_role_other_than_director_is_rejected(owner_role: str) -> None:
    document = _v1(load_policy_documents())

    with pytest.raises(PolicyValidationError) as error:
        replace(document, owner_role=owner_role, content_hash="")

    assert error.value.code == "policy.document.invalid_owner_role"


def test_a_directly_constructed_document_enforces_the_fact_closure() -> None:
    document = _v1(load_policy_documents())
    extra_rule = PolicyRule(
        id="references_undeclared",
        priority=998,
        when=parse_condition({"fact": "coverage.ok", "op": "eq", "value": True}),
        outcome=parse_policy_config(_v1_raw()).rules[-1].outcome,
        reason_code="FALLBACK_MANAGER",
    )

    with pytest.raises(PolicyValidationError) as error:
        replace(
            document,
            rules=(*document.rules, extra_rule),
            facts_used=("request.absence_type",),
            content_hash="",
        )

    assert error.value.code == "policy.facts.undeclared"


def test_the_spec_shaped_scope_and_metadata_are_supported() -> None:
    raw = _v1_raw()
    raw["scope"] = {"absence_types": ["annual", "time_off"], "org_unit": "*"}
    raw["metadata"] = {"verify": True, "fixture_for": "AC-15"}
    raw.pop("applies_to_types", None)

    document = parse_policy_config(raw)

    assert document.scope.absence_types == frozenset({"annual", "time_off"})
    assert document.verify is True
    assert document.fixture_for == "AC-15"
    assert document.metadata["fixture_for"] == "AC-15"


def test_the_v1_veto_and_alternatives_blocks_are_policy_data(
    documents: tuple[PolicyDocument, ...],
) -> None:
    v1 = _v1(documents)
    v2 = _v2(documents)

    assert v1.veto.enabled is True
    assert v1.veto.window_hours == 24
    assert v1.veto.eligible_roles == frozenset({"manager", "director"})
    assert v1.veto.reason_required is True
    assert v1.alternatives.enabled is True
    assert v1.alternatives.count == 3
    assert v1.alternatives.minimum == 1
    assert "COVERAGE_CONFLICT" in v1.alternatives.required_for_reason_codes
    assert v2.veto.window_hours == v1.veto.window_hours
    assert v2.alternatives.count == v1.alternatives.count


def test_the_v2_fixture_sets_the_unused_split_constant_to_null(
    documents: tuple[PolicyDocument, ...],
) -> None:
    assert _v2(documents).constants["annual_split_min_longest_part_days"] is None


def test_an_invalid_veto_configuration_is_rejected() -> None:
    raw = copy.deepcopy(_v1_raw())
    raw["veto"]["window_hours"] = 100

    with pytest.raises(PolicyValidationError):
        parse_policy_config(raw)


def test_an_invalid_alternatives_configuration_is_rejected() -> None:
    raw = copy.deepcopy(_v1_raw())
    raw["alternatives"]["count"] = 4

    with pytest.raises(PolicyValidationError):
        parse_policy_config(raw)


def test_an_effective_to_datetime_is_rejected() -> None:
    with pytest.raises(PolicyValidationError) as error:
        replace(
            _v1(load_policy_documents()),
            effective_to=datetime(2027, 1, 1),
            content_hash="",
        )

    assert error.value.code == "policy.document.invalid_effective_to"


def test_the_veto_policy_is_immutable() -> None:
    v1 = _v1(load_policy_documents())

    with pytest.raises(AttributeError):
        v1.veto.window_hours = 1  # type: ignore[misc]
