"""Typed condition AST: parsing, semantic validation and evaluation.

SPEC/15_POLICY_ENGINE.md section 4 defines the closed grammar. There is no arithmetic,
function call, attribute access or string interpolation: conditions are a fixed tree walk
over the closed fact vocabulary. ``all``/``any`` evaluate every child so the trace records the
complete rule result; a fact error aborts the rule and fails the policy closed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Final

from staffloop.domain.policy.errors import (
    ConditionEvaluationError,
    PolicyValidationError,
)
from staffloop.domain.policy.facts import (
    FactDefinition,
    FactType,
    canonical_decimal,
    fact_definition,
)

_MAX_DEPTH: Final = 8
_MAX_LEAVES: Final = 64
_MAX_CHILDREN: Final = 32


class Operator(StrEnum):
    EQ = "eq"
    NE = "ne"
    LT = "lt"
    LTE = "lte"
    GT = "gt"
    GTE = "gte"
    IN = "in"
    NOT_IN = "not_in"
    BETWEEN = "between"
    IS_NULL = "is_null"
    IS_NOT_NULL = "is_not_null"
    CONTAINS = "contains"


_ORDERED_TYPES: Final = frozenset({FactType.INT, FactType.DECIMAL, FactType.DATE})
_EQUALITY_TYPES: Final = frozenset(
    {
        FactType.BOOL,
        FactType.INT,
        FactType.DECIMAL,
        FactType.STRING,
        FactType.ENUM,
        FactType.DATE,
    }
)
_MEMBERSHIP_TYPES: Final = frozenset({FactType.STRING, FactType.ENUM})
_CONTAINS_TYPES: Final = frozenset({FactType.LIST_STRING, FactType.LIST_DATE})
_NULL_OPS: Final = frozenset({Operator.IS_NULL, Operator.IS_NOT_NULL})
_SCALAR_OPS: Final = frozenset(
    {Operator.EQ, Operator.NE, Operator.LT, Operator.LTE, Operator.GT, Operator.GTE}
)


class ConditionNode:
    """Marker base class for the four typed AST node forms."""

    __slots__ = ()


@dataclass(frozen=True, slots=True)
class AllNode(ConditionNode):
    children: tuple[ConditionNode, ...]


@dataclass(frozen=True, slots=True)
class AnyNode(ConditionNode):
    children: tuple[ConditionNode, ...]


@dataclass(frozen=True, slots=True)
class NotNode(ConditionNode):
    child: ConditionNode


@dataclass(frozen=True, slots=True)
class LeafNode(ConditionNode):
    """One fact-to-literal comparison.

    ``values`` is empty for the null checks, one element for scalar and ``contains``
    comparisons, the whole list for ``in``/``not_in`` and exactly two elements for
    ``between``.
    """

    fact: str
    op: Operator
    values: tuple[object, ...] = ()

    def scalar(self) -> object:
        if len(self.values) != 1:
            raise PolicyValidationError(
                "policy.ast.invalid_arity",
                details={"fact": self.fact, "op": self.op.value},
            )
        return self.values[0]


def _as_leaf(node: ConditionNode) -> LeafNode:
    if not isinstance(node, LeafNode):
        raise ConditionEvaluationError("policy.invalid_node")
    return node


def _shape_error(raw: object) -> PolicyValidationError:
    return PolicyValidationError("policy.ast.invalid_shape", details={"node": repr(raw)[:200]})


def _parse_literal(
    definition: FactDefinition,
    raw: object,
    *,
    element: bool = False,
) -> object:
    fact_type = definition.type
    if element and fact_type is FactType.LIST_STRING:
        if not isinstance(raw, str):
            raise _literal_error(definition, raw, "string")
        return raw
    if element and fact_type is FactType.LIST_DATE:
        return _parse_date(definition, raw)
    if fact_type is FactType.BOOL:
        if not isinstance(raw, bool):
            raise _literal_error(definition, raw, "bool")
        return raw
    if fact_type is FactType.INT:
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise _literal_error(definition, raw, "int")
        return raw
    if fact_type is FactType.DECIMAL:
        if isinstance(raw, bool) or not isinstance(raw, (Decimal, int, float, str)):
            raise _literal_error(definition, raw, "decimal")
        try:
            parsed = Decimal(str(raw))
        except (InvalidOperation, ValueError) as error:
            raise _literal_error(definition, raw, "decimal") from error
        if not parsed.is_finite():
            raise _literal_error(definition, raw, "finite decimal")
        return parsed
    if fact_type is FactType.STRING:
        if not isinstance(raw, str):
            raise _literal_error(definition, raw, "string")
        return raw
    if fact_type is FactType.ENUM:
        if not isinstance(raw, str) or raw not in definition.enum_values:
            raise PolicyValidationError(
                "policy.ast.unknown_enum_value",
                details={"fact": definition.id, "value": repr(raw)},
            )
        return raw
    if fact_type is FactType.DATE:
        return _parse_date(definition, raw)
    raise _literal_error(definition, raw, "a comparable fact type")


def _parse_date(definition: FactDefinition, raw: object) -> date:
    if isinstance(raw, datetime):
        raise _literal_error(definition, raw, "date")
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw)
        except ValueError as error:
            raise _literal_error(definition, raw, "date") from error
    raise _literal_error(definition, raw, "date")


def _literal_error(definition: FactDefinition, raw: object, expected: str) -> PolicyValidationError:
    return PolicyValidationError(
        "policy.ast.type_mismatch",
        details={"fact": definition.id, "value": repr(raw), "expected": expected},
    )


def _operator_allowed(definition: FactDefinition, op: Operator) -> bool:
    if op in {Operator.EQ, Operator.NE}:
        return definition.type in _EQUALITY_TYPES
    if op in {Operator.LT, Operator.LTE, Operator.GT, Operator.GTE}:
        return definition.type in _ORDERED_TYPES
    if op in {Operator.IN, Operator.NOT_IN}:
        return definition.type in _MEMBERSHIP_TYPES
    if op is Operator.BETWEEN:
        return definition.type in _ORDERED_TYPES
    if op is Operator.CONTAINS:
        return definition.type in _CONTAINS_TYPES
    if op in _NULL_OPS:
        return definition.nullable
    return False


class _Parser:
    """Stateful parser enforcing depth, leaf and child limits."""

    __slots__ = ("_leaves",)

    def __init__(self) -> None:
        self._leaves = 0

    def parse(self, raw: object, depth: int) -> ConditionNode:
        if depth > _MAX_DEPTH:
            raise PolicyValidationError(
                "policy.ast.depth_exceeded",
                details={"max_depth": _MAX_DEPTH},
            )
        if not isinstance(raw, Mapping):
            raise _shape_error(raw)
        keys = set(raw)
        if "all" in keys:
            if keys != {"all"}:
                raise _shape_error(raw)
            return AllNode(children=self._parse_children(raw["all"], depth))
        if "any" in keys:
            if keys != {"any"}:
                raise _shape_error(raw)
            return AnyNode(children=self._parse_children(raw["any"], depth))
        if "not" in keys:
            if keys != {"not"}:
                raise _shape_error(raw)
            return NotNode(child=self.parse(raw["not"], depth + 1))
        if "fact" not in keys or "op" not in keys:
            raise _shape_error(raw)
        if keys - {"fact", "op", "value"}:
            raise _shape_error(raw)
        return self._parse_leaf(raw)

    def _parse_children(self, raw: object, depth: int) -> tuple[ConditionNode, ...]:
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
            raise _shape_error(raw)
        children = list(raw)
        if not 1 <= len(children) <= _MAX_CHILDREN:
            raise PolicyValidationError(
                "policy.ast.invalid_children_count",
                details={"count": len(children), "max": _MAX_CHILDREN},
            )
        return tuple(self.parse(child, depth + 1) for child in children)

    def _parse_leaf(self, raw: Mapping[str, object]) -> LeafNode:
        fact = raw["fact"]
        op_raw = raw["op"]
        if not isinstance(fact, str) or not isinstance(op_raw, str):
            raise _shape_error(raw)
        definition = fact_definition(fact)
        if definition.is_object:
            raise PolicyValidationError("policy.ast.object_fact_forbidden", details={"fact": fact})
        try:
            op = Operator(op_raw)
        except ValueError as error:
            raise PolicyValidationError(
                "policy.ast.unknown_operator", details={"op": op_raw, "fact": fact}
            ) from error
        if not _operator_allowed(definition, op):
            raise PolicyValidationError(
                "policy.ast.operator_not_allowed",
                details={
                    "fact": fact,
                    "op": op.value,
                    "type": definition.type.value,
                    "nullable": definition.nullable,
                },
            )
        has_value = "value" in raw
        if op in _NULL_OPS:
            if has_value:
                raise PolicyValidationError(
                    "policy.ast.invalid_arity",
                    details={"fact": fact, "op": op.value},
                )
            self._count_leaf()
            return LeafNode(fact=fact, op=op)

        if not has_value:
            raise PolicyValidationError(
                "policy.ast.missing_value", details={"fact": fact, "op": op.value}
            )
        value = raw["value"]
        if op in {Operator.IN, Operator.NOT_IN}:
            if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
                raise PolicyValidationError(
                    "policy.ast.invalid_arity",
                    details={"fact": fact, "op": op.value},
                )
            items = list(value)
            if not 1 <= len(items) <= _MAX_CHILDREN:
                raise PolicyValidationError(
                    "policy.ast.invalid_arity",
                    details={"fact": fact, "op": op.value, "count": len(items)},
                )
            parsed_values = tuple(_parse_literal(definition, item) for item in items)
            self._count_leaf()
            return LeafNode(fact=fact, op=op, values=parsed_values)

        if op is Operator.BETWEEN:
            if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
                raise PolicyValidationError(
                    "policy.ast.invalid_arity",
                    details={"fact": fact, "op": op.value},
                )
            bounds = list(value)
            if len(bounds) != 2:
                raise PolicyValidationError(
                    "policy.ast.invalid_arity",
                    details={"fact": fact, "op": op.value, "count": len(bounds)},
                )
            low = _parse_literal(definition, bounds[0])
            high = _parse_literal(definition, bounds[1])
            if low > high:  # type: ignore[operator]
                raise PolicyValidationError(
                    "policy.ast.invalid_range",
                    details={"fact": fact, "low": repr(low), "high": repr(high)},
                )
            self._count_leaf()
            return LeafNode(fact=fact, op=op, values=(low, high))

        parsed = (
            _parse_literal(definition, value, element=True)
            if op is Operator.CONTAINS
            else _parse_literal(definition, value)
        )
        self._count_leaf()
        return LeafNode(fact=fact, op=op, values=(parsed,))

    def _count_leaf(self) -> None:
        self._leaves += 1
        if self._leaves > _MAX_LEAVES:
            raise PolicyValidationError(
                "policy.ast.too_many_leaves",
                details={"max_leaves": _MAX_LEAVES},
            )


def parse_condition(raw: object) -> ConditionNode:
    """Parse and semantically validate one condition tree."""
    node = _Parser().parse(raw, depth=1)
    _check_null_guards(node, guarded=frozenset())
    return node


def _check_null_guards(node: ConditionNode, guarded: frozenset[str]) -> None:
    """A nullable fact needs a preceding ``is_not_null`` guard in the same ``all``.

    Guards never escape an ``any``/``not`` branch or a nested ``all``.
    """
    if isinstance(node, AllNode):
        local = set(guarded)
        for child in node.children:
            _check_null_guards(child, frozenset(local))
            if (
                isinstance(child, LeafNode)
                and child.op is Operator.IS_NOT_NULL
                and child.fact not in local
            ):
                local.add(child.fact)
        return
    if isinstance(node, (AnyNode, NotNode)):
        for child in node.children if isinstance(node, AnyNode) else (node.child,):
            _check_null_guards(child, guarded)
        return
    leaf = _as_leaf(node)
    definition = fact_definition(leaf.fact)
    if definition.nullable and leaf.op not in _NULL_OPS and leaf.fact not in guarded:
        raise PolicyValidationError(
            "policy.ast.null_guard_missing",
            details={"fact": leaf.fact, "op": leaf.op.value},
        )


def collect_facts(node: ConditionNode) -> frozenset[str]:
    if isinstance(node, LeafNode):
        return frozenset({node.fact})
    if isinstance(node, NotNode):
        return collect_facts(node.child)
    if isinstance(node, (AllNode, AnyNode)):
        facts: set[str] = set()
        for child in node.children:
            facts.update(collect_facts(child))
        return frozenset(facts)
    raise ConditionEvaluationError("policy.invalid_node")


def is_total(node: ConditionNode) -> bool:
    """Conservative totality check used for the priority-999 fallback rule.

    A leaf is total when it is an ``in`` membership over the complete enum value set. A
    conjunction of total nodes is total; a disjunction is total when one child is. The
    compiler never accepts anything it cannot prove, which keeps the fallback honest.
    """
    if isinstance(node, AllNode):
        return all(is_total(child) for child in node.children)
    if isinstance(node, AnyNode):
        return any(is_total(child) for child in node.children)
    if isinstance(node, NotNode):
        return False
    leaf = _as_leaf(node)
    if leaf.op is not Operator.IN:
        return False
    definition = fact_definition(leaf.fact)
    if definition.type is not FactType.ENUM:
        return False
    return set(leaf.values) == set(definition.enum_values)


def to_mapping(node: ConditionNode) -> dict[str, object]:
    """Serialise the AST back to the JSON/YAML shape (used by content hashes/tests)."""

    def serialise(value: object) -> object:
        if isinstance(value, Decimal):
            return canonical_decimal(value)
        if isinstance(value, date):
            return value.isoformat()
        return value

    if isinstance(node, AllNode):
        return {"all": [to_mapping(child) for child in node.children]}
    if isinstance(node, AnyNode):
        return {"any": [to_mapping(child) for child in node.children]}
    if isinstance(node, NotNode):
        return {"not": to_mapping(node.child)}
    leaf = _as_leaf(node)
    body: dict[str, object] = {"fact": leaf.fact, "op": leaf.op.value}
    if leaf.op in _NULL_OPS:
        return body
    if leaf.op in {Operator.IN, Operator.NOT_IN, Operator.BETWEEN}:
        body["value"] = [serialise(item) for item in leaf.values]
    else:
        body["value"] = serialise(leaf.values[0])
    return body


@dataclass(frozen=True, slots=True)
class ConditionResult:
    value: bool
    nodes_evaluated: int


def evaluate_condition(node: ConditionNode, facts: Mapping[str, object]) -> ConditionResult:
    """Evaluate a validated condition tree; never short-circuits."""
    if isinstance(node, AllNode):
        results = [evaluate_condition(child, facts) for child in node.children]
        return ConditionResult(
            value=all(result.value for result in results),
            nodes_evaluated=1 + sum(result.nodes_evaluated for result in results),
        )
    if isinstance(node, AnyNode):
        results = [evaluate_condition(child, facts) for child in node.children]
        return ConditionResult(
            value=any(result.value for result in results),
            nodes_evaluated=1 + sum(result.nodes_evaluated for result in results),
        )
    if isinstance(node, NotNode):
        result = evaluate_condition(node.child, facts)
        return ConditionResult(value=not result.value, nodes_evaluated=1 + result.nodes_evaluated)
    return ConditionResult(value=_evaluate_leaf(_as_leaf(node), facts), nodes_evaluated=1)


def _evaluate_leaf(leaf: LeafNode, facts: Mapping[str, object]) -> bool:
    if leaf.fact not in facts:
        raise ConditionEvaluationError("policy.fact_missing", details={"fact": leaf.fact})
    definition = fact_definition(leaf.fact)
    value = facts[leaf.fact]
    if value is None:
        if leaf.op is Operator.IS_NULL:
            return True
        if leaf.op is Operator.IS_NOT_NULL:
            return False
        raise ConditionEvaluationError("policy.null_in_comparison", details={"fact": leaf.fact})
    _check_runtime_type(definition, value)
    if leaf.op is Operator.IS_NULL:
        return False
    if leaf.op is Operator.IS_NOT_NULL:
        return True
    if leaf.op is Operator.EQ:
        return bool(value == leaf.scalar())
    if leaf.op is Operator.NE:
        return bool(value != leaf.scalar())
    if leaf.op is Operator.LT:
        return bool(value < leaf.scalar())  # type: ignore[operator]
    if leaf.op is Operator.LTE:
        return bool(value <= leaf.scalar())  # type: ignore[operator]
    if leaf.op is Operator.GT:
        return bool(value > leaf.scalar())  # type: ignore[operator]
    if leaf.op is Operator.GTE:
        return bool(value >= leaf.scalar())  # type: ignore[operator]
    if leaf.op is Operator.IN:
        return value in leaf.values
    if leaf.op is Operator.NOT_IN:
        return value not in leaf.values
    if leaf.op is Operator.BETWEEN:
        low, high = leaf.values
        return bool(low <= value <= high)  # type: ignore[operator]
    if leaf.op is Operator.CONTAINS:
        if isinstance(value, (str, bytes)):
            raise ConditionEvaluationError("policy.type_mismatch", details={"fact": leaf.fact})
        return leaf.scalar() in value  # type: ignore[operator]
    raise ConditionEvaluationError("policy.unknown_operator", details={"op": leaf.op.value})


def _check_runtime_type(definition: FactDefinition, value: object) -> None:
    fact_type = definition.type
    matches = True
    if fact_type is FactType.BOOL:
        matches = isinstance(value, bool)
    elif fact_type is FactType.INT:
        matches = isinstance(value, int) and not isinstance(value, bool)
    elif fact_type is FactType.DECIMAL:
        matches = isinstance(value, Decimal)
    elif fact_type in {FactType.STRING, FactType.ENUM}:
        matches = isinstance(value, str)
    elif fact_type is FactType.DATE:
        matches = isinstance(value, date) and not isinstance(value, datetime)
    elif fact_type is FactType.TIMESTAMP:
        matches = isinstance(value, datetime) and value.tzinfo is not None
    elif fact_type in {FactType.LIST_STRING, FactType.LIST_DATE}:
        matches = isinstance(value, (tuple, list))
    if not matches:
        raise ConditionEvaluationError(
            "policy.type_mismatch",
            details={"fact": definition.id, "expected": fact_type.value},
        )
