"""Typed condition AST validation and evaluation (SPEC/15 §4, §19.3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.policy.ast import (
    AllNode,
    AnyNode,
    LeafNode,
    NotNode,
    Operator,
    collect_facts,
    evaluate_condition,
    is_total,
    parse_condition,
    to_mapping,
)
from staffloop.domain.policy.errors import (
    ConditionEvaluationError,
    PolicyValidationError,
)
from staffloop.domain.policy.facts import FactSnapshot

pytestmark = pytest.mark.unit

ALL_ABSENCE_TYPES = [
    "annual",
    "sick",
    "unpaid",
    "maternity",
    "parental_paid",
    "parental_unpaid",
    "time_off",
]
ANNUAL_AUTO_CONDITION: dict[str, object] = {
    "all": [
        {"fact": "request.absence_type", "op": "eq", "value": "annual"},
        {"fact": "request.charged_amount", "op": "lte", "value": 3},
        {"fact": "annual.first_year_eligible", "op": "eq", "value": True},
        {"fact": "annual.split_plan_valid", "op": "eq", "value": True},
        {"fact": "balance.covers_request", "op": "eq", "value": True},
        {"fact": "coverage.ok", "op": "eq", "value": True},
        {"fact": "blackout.active", "op": "eq", "value": False},
        {"fact": "notice.satisfied", "op": "eq", "value": True},
        {"fact": "schedule.compatible", "op": "eq", "value": True},
        {"fact": "request.is_retroactive", "op": "eq", "value": False},
    ]
}
GOLDEN_FACT_VALUES: dict[str, object] = {
    "annual.first_year_eligible": True,
    "annual.split_plan_valid": True,
    "balance.covers_request": True,
    "blackout.active": False,
    "coverage.ok": True,
    "notice.satisfied": True,
    "request.absence_type": "annual",
    "request.charged_amount": Decimal("3"),
    "request.charged_unit": "calendar_days",
    "request.is_retroactive": False,
    "schedule.compatible": True,
}


def _values() -> dict[str, object]:
    return dict(FactSnapshot(GOLDEN_FACT_VALUES).values)


@pytest.mark.parametrize(
    ("condition", "facts", "expected"),
    [
        (
            {"all": [{"fact": "coverage.ok", "op": "eq", "value": True}]},
            {"coverage.ok": True},
            True,
        ),
        (
            {
                "all": [
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                    {"fact": "blackout.active", "op": "eq", "value": True},
                ]
            },
            {"coverage.ok": True, "blackout.active": False},
            False,
        ),
        (
            {
                "any": [
                    {"fact": "blackout.active", "op": "eq", "value": False},
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                ]
            },
            {"blackout.active": True, "coverage.ok": True},
            True,
        ),
        (
            {
                "any": [
                    {"fact": "blackout.active", "op": "eq", "value": False},
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                ]
            },
            {"blackout.active": True, "coverage.ok": False},
            False,
        ),
        (
            {"not": {"fact": "coverage.ok", "op": "eq", "value": True}},
            {"coverage.ok": True},
            False,
        ),
        (
            {
                "fact": "annual.entitlement_days",
                "op": "between",
                "value": [22, 28],
            },
            {"annual.entitlement_days": Decimal("22")},
            True,
        ),
        (
            {
                "fact": "annual.entitlement_days",
                "op": "between",
                "value": [22, 28],
            },
            {"annual.entitlement_days": Decimal("28")},
            True,
        ),
        (
            {
                "fact": "annual.entitlement_days",
                "op": "between",
                "value": [22, 28],
            },
            {"annual.entitlement_days": Decimal("21.99")},
            False,
        ),
        (
            {
                "fact": "request.absence_type",
                "op": "in",
                "value": ["annual", "time_off"],
            },
            {"request.absence_type": "time_off"},
            True,
        ),
        (
            {
                "fact": "request.absence_type",
                "op": "not_in",
                "value": ["sick"],
            },
            {"request.absence_type": "annual"},
            True,
        ),
        (
            {"fact": "request.hours", "op": "is_null"},
            {"request.hours": None},
            True,
        ),
        (
            {"fact": "request.calendar_days", "op": "is_not_null"},
            {"request.calendar_days": Decimal("3")},
            True,
        ),
        (
            {
                "fact": "coverage.affected_units",
                "op": "contains",
                "value": "DOCS",
            },
            {"coverage.affected_units": ("DOCS", "HRADM")},
            True,
        ),
        (
            {"fact": "request.starts_on", "op": "eq", "value": "2026-03-16"},
            {"request.starts_on": date(2026, 3, 16)},
            True,
        ),
        (
            {"fact": "request.starts_on", "op": "gte", "value": "2026-03-16"},
            {"request.starts_on": date(2026, 3, 17)},
            True,
        ),
        (
            {"fact": "request.charged_amount", "op": "gt", "value": 3},
            {"request.charged_amount": Decimal("3.5")},
            True,
        ),
        (
            {"fact": "blackout.active", "op": "ne", "value": True},
            {"blackout.active": False},
            True,
        ),
        (
            {"fact": "coverage.required_staff", "op": "lt", "value": 3},
            {"coverage.required_staff": 2},
            True,
        ),
    ],
)
def test_operator_vectors(
    condition: dict[str, object],
    facts: dict[str, object],
    expected: bool,
) -> None:
    result = evaluate_condition(parse_condition(condition), facts)

    assert result.value is expected


def test_annual_auto_condition_records_all_eleven_nodes() -> None:
    node = parse_condition(ANNUAL_AUTO_CONDITION)

    result = evaluate_condition(node, _values())

    assert result.value is True
    assert result.nodes_evaluated == 11


def test_all_evaluates_every_child_without_short_circuit() -> None:
    node = parse_condition(
        {
            "all": [
                {"fact": "coverage.ok", "op": "eq", "value": False},
                {"fact": "blackout.active", "op": "eq", "value": False},
            ]
        }
    )

    result = evaluate_condition(node, {"coverage.ok": True, "blackout.active": False})

    assert result.value is False
    assert result.nodes_evaluated == 3


def test_a_failing_child_after_a_false_child_still_raises() -> None:
    node = parse_condition(
        {
            "all": [
                {"fact": "coverage.ok", "op": "eq", "value": False},
                {"fact": "annual.split_plan_valid", "op": "eq", "value": True},
            ]
        }
    )

    with pytest.raises(ConditionEvaluationError) as error:
        evaluate_condition(node, {"coverage.ok": True})

    assert error.value.code == "policy.fact_missing"
    assert error.value.details["fact"] == "annual.split_plan_valid"


def test_guard_in_the_same_all_node_allows_a_nullable_comparison() -> None:
    node = parse_condition(
        {
            "all": [
                {"fact": "request.hours", "op": "is_not_null"},
                {"fact": "request.hours", "op": "gt", "value": 1},
            ]
        }
    )

    result = evaluate_condition(node, {"request.hours": Decimal("2")})

    assert result.value is True


@pytest.mark.parametrize(
    ("condition", "code"),
    [
        (
            {"fact": "unknown.fact", "op": "eq", "value": 1},
            "policy.facts.unknown_fact",
        ),
        (
            {"fact": "coverage.ok", "op": "matches", "value": True},
            "policy.ast.unknown_operator",
        ),
        (
            {"fact": "request.charged_amount", "op": "eq", "value": "three"},
            "policy.ast.type_mismatch",
        ),
        (
            {"fact": "coverage.required_staff", "op": "eq", "value": True},
            "policy.ast.type_mismatch",
        ),
        (
            {"fact": "request.absence_type", "op": "eq", "value": "holiday"},
            "policy.ast.unknown_enum_value",
        ),
        (
            {"fact": "request.hours", "op": "gt", "value": 1},
            "policy.ast.null_guard_missing",
        ),
        (
            {
                "all": [
                    {"not": {"fact": "request.hours", "op": "is_not_null"}},
                    {"fact": "request.hours", "op": "gt", "value": 1},
                ]
            },
            "policy.ast.null_guard_missing",
        ),
        (
            {
                "all": [
                    {"fact": "request.hours", "op": "gt", "value": 1},
                    {"fact": "request.hours", "op": "is_not_null"},
                ]
            },
            "policy.ast.null_guard_missing",
        ),
        (
            {
                "any": [
                    {
                        "all": [
                            {"fact": "request.hours", "op": "is_not_null"},
                            {"fact": "request.hours", "op": "gt", "value": 1},
                        ]
                    },
                    {"fact": "request.hours", "op": "gt", "value": 2},
                ]
            },
            "policy.ast.null_guard_missing",
        ),
        (
            {"fact": "coverage.ok", "op": "is_null"},
            "policy.ast.operator_not_allowed",
        ),
        (
            {
                "fact": "request.submitted_at",
                "op": "eq",
                "value": "2026-03-02T10:00:00+02:00",
            },
            "policy.ast.operator_not_allowed",
        ),
        (
            {"fact": "sick.employer_days_used_by_year", "op": "is_not_null"},
            "policy.ast.object_fact_forbidden",
        ),
        (
            {"fact": "annual.entitlement_days", "op": "between", "value": [28, 22]},
            "policy.ast.invalid_range",
        ),
        (
            {"fact": "annual.entitlement_days", "op": "between", "value": [22, 28, 30]},
            "policy.ast.invalid_arity",
        ),
        (
            {"fact": "request.hours", "op": "is_null", "value": 1},
            "policy.ast.invalid_arity",
        ),
        (
            {"fact": "request.absence_type", "op": "in", "value": "annual"},
            "policy.ast.invalid_arity",
        ),
        (
            {"all": []},
            "policy.ast.invalid_children_count",
        ),
        (
            {
                "all": [
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                ],
                "any": [{"fact": "coverage.ok", "op": "eq", "value": True}],
            },
            "policy.ast.invalid_shape",
        ),
        (
            {"fact": "coverage.ok", "op": "eq", "value": True, "extra": 1},
            "policy.ast.invalid_shape",
        ),
        (
            {"fact": "coverage.ok"},
            "policy.ast.invalid_shape",
        ),
        (
            {
                "all": [
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                ]
                * 33
            },
            "policy.ast.invalid_children_count",
        ),
    ],
)
def test_invalid_conditions_are_rejected(condition: dict[str, object], code: str) -> None:
    with pytest.raises(PolicyValidationError) as error:
        parse_condition(condition)

    assert error.value.code == code


def test_the_depth_limit_is_eight_nodes() -> None:
    valid: object = {"fact": "coverage.ok", "op": "eq", "value": True}
    for _ in range(7):
        valid = {"not": valid}

    assert isinstance(parse_condition(valid), NotNode)

    too_deep: object = {"fact": "coverage.ok", "op": "eq", "value": True}
    for _ in range(8):
        too_deep = {"not": too_deep}
    with pytest.raises(PolicyValidationError) as error:
        parse_condition(too_deep)

    assert error.value.code == "policy.ast.depth_exceeded"


def test_the_leaf_limit_is_sixty_four() -> None:
    leaf = {"fact": "coverage.ok", "op": "eq", "value": True}
    condition = {"all": [{"all": [leaf] * 32}, {"all": [leaf] * 31}, leaf]}

    node = parse_condition(condition)

    assert len(collect_facts(node)) == 1
    assert node is not None

    too_many = {"all": [{"all": [leaf] * 32}, {"all": [leaf] * 32}, {"all": [leaf] * 2}]}
    with pytest.raises(PolicyValidationError) as error:
        parse_condition(too_many)
    assert error.value.code == "policy.ast.too_many_leaves"


def test_collect_facts_returns_the_referenced_closure() -> None:
    node = parse_condition(
        {
            "any": [
                {"fact": "coverage.ok", "op": "eq", "value": True},
                {"not": {"fact": "blackout.active", "op": "eq", "value": True}},
            ]
        }
    )

    assert collect_facts(node) == {"coverage.ok", "blackout.active"}


def test_the_fallback_condition_is_total() -> None:
    fallback = parse_condition(
        {"fact": "request.absence_type", "op": "in", "value": ALL_ABSENCE_TYPES}
    )
    annual_auto = parse_condition(ANNUAL_AUTO_CONDITION)
    partial = parse_condition(
        {"fact": "request.absence_type", "op": "in", "value": ["annual", "sick"]}
    )

    assert is_total(fallback) is True
    assert is_total(partial) is False
    assert is_total(annual_auto) is False


def test_ast_round_trips_through_its_mapping() -> None:
    node = parse_condition(
        {
            "all": [
                {
                    "fact": "request.starts_on",
                    "op": "between",
                    "value": ["2026-03-01", "2026-03-31"],
                },
                {"fact": "request.absence_type", "op": "in", "value": ["annual", "time_off"]},
                {"fact": "annual.entitlement_days", "op": "gte", "value": 28},
                {"fact": "request.hours", "op": "is_null"},
            ]
        }
    )

    assert parse_condition(to_mapping(node)) == node
    assert isinstance(node, AllNode)


def test_a_fact_failure_uses_the_stable_evaluation_codes() -> None:
    null_node = parse_condition({"fact": "request.calendar_days", "op": "is_not_null"})
    with pytest.raises(ConditionEvaluationError) as error:
        evaluate_condition(null_node, {"request.hours": None})
    assert error.value.code == "policy.fact_missing"

    comparison = parse_condition(
        {
            "all": [
                {"fact": "request.calendar_days", "op": "is_not_null"},
                {"fact": "request.calendar_days", "op": "gt", "value": 1},
            ]
        }
    )
    with pytest.raises(ConditionEvaluationError) as error:
        evaluate_condition(comparison, {"request.calendar_days": None})
    assert error.value.code == "policy.null_in_comparison"

    with pytest.raises(ConditionEvaluationError) as error:
        evaluate_condition(
            parse_condition({"fact": "coverage.required_staff", "op": "eq", "value": 2}),
            {"coverage.required_staff": 2.0},
        )
    assert error.value.code == "policy.type_mismatch"


def test_any_node_evaluates_every_branch() -> None:
    node = parse_condition(
        {
            "any": [
                {"fact": "coverage.ok", "op": "eq", "value": True},
                {"fact": "blackout.active", "op": "eq", "value": True},
            ]
        }
    )

    result = evaluate_condition(node, {"coverage.ok": True, "blackout.active": False})

    assert result.value is True
    assert result.nodes_evaluated == 3
    assert isinstance(node, AnyNode)
    assert isinstance(node.children[0], LeafNode)
    assert node.children[0].op is Operator.EQ
