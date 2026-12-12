"""Closed policy fact vocabulary and canonical fact snapshots.

SPEC/15_POLICY_ENGINE.md section 3 closes the fact vocabulary: a policy may reference only
the facts declared here, and a new fact needs a specification change (ADR-0003). The snapshot
is immutable, sorted by fact ID, and hashed as canonical JSON for the ``DecisionTrace``
(AC-10). Decimal values are serialised as plain decimal strings so no binary float ever
enters a comparison or a hash.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final

from staffloop.domain.policy.errors import PolicyValidationError

_FACT_ID_PATTERN = "^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$"
_CONCRETE_UNITS: Final = frozenset({"calendar_days", "working_days", "hours"})
_UNIT_FACT_IDS: Final = frozenset({"request.charged_unit", "balance.unit", "notice.unit"})


class FactType(StrEnum):
    """Fact types from the SPEC/15 JSON schema plus the internal object type."""

    BOOL = "bool"
    INT = "int"
    DECIMAL = "decimal"
    STRING = "string"
    ENUM = "enum"
    DATE = "date"
    TIMESTAMP = "timestamp"
    LIST_STRING = "list<string>"
    LIST_DATE = "list<date>"
    OBJECT = "object"


@dataclass(frozen=True, slots=True)
class FactDefinition:
    """One closed-vocabulary fact: type, unit, nullability and source."""

    id: str
    type: FactType
    source: str
    unit: str | None = None
    nullable: bool = False
    enum_values: tuple[str, ...] = ()
    tier: int = 0

    def __post_init__(self) -> None:
        if not re.match(_FACT_ID_PATTERN, self.id):
            raise PolicyValidationError("policy.facts.invalid_id", details={"fact": self.id})
        if not isinstance(self.type, FactType):
            raise PolicyValidationError("policy.facts.invalid_type", details={"fact": self.id})
        if self.tier not in (0, 1):
            raise PolicyValidationError(
                "policy.facts.invalid_tier", details={"fact": self.id, "tier": self.tier}
            )
        if self.type is FactType.ENUM:
            if not self.enum_values or len(set(self.enum_values)) != len(self.enum_values):
                raise PolicyValidationError("policy.facts.invalid_enum", details={"fact": self.id})
        elif self.enum_values:
            raise PolicyValidationError("policy.facts.invalid_enum", details={"fact": self.id})
        if (
            self.unit is not None
            and self.unit not in _CONCRETE_UNITS
            and self.unit not in _UNIT_FACT_IDS
        ):
            raise PolicyValidationError(
                "policy.facts.invalid_unit",
                details={"fact": self.id, "unit": self.unit},
            )

    @property
    def is_dynamic_unit(self) -> bool:
        """True when the unit is another fact (``request.charged_unit``)."""
        return self.unit is not None and self.unit in _UNIT_FACT_IDS

    @property
    def is_object(self) -> bool:
        return self.type is FactType.OBJECT


def _fact(
    fact_id: str,
    fact_type: FactType,
    source: str,
    *,
    unit: str | None = None,
    nullable: bool = False,
    values: Sequence[str] = (),
    tier: int = 0,
) -> FactDefinition:
    return FactDefinition(
        id=fact_id,
        type=fact_type,
        source=source,
        unit=unit,
        nullable=nullable,
        enum_values=tuple(values),
        tier=tier,
    )


_ABSENCE_TYPES: Final = (
    "annual",
    "sick",
    "unpaid",
    "maternity",
    "parental_paid",
    "parental_unpaid",
    "time_off",
)

_FACTS: Final = (
    # Request facts.
    _fact("request.absence_type", FactType.ENUM, "request", values=_ABSENCE_TYPES),
    _fact(
        "request.subtype",
        FactType.ENUM,
        "request",
        nullable=True,
        values=(
            "standard",
            "complicated",
            "twins",
            "multiple_3_plus",
            "paid_until_3",
            "unpaid_3_4",
        ),
    ),
    _fact("request.charged_amount", FactType.DECIMAL, "request", unit="request.charged_unit"),
    _fact(
        "request.charged_unit",
        FactType.ENUM,
        "request",
        values=("calendar_days", "working_days", "hours"),
    ),
    _fact(
        "request.calendar_days",
        FactType.DECIMAL,
        "request",
        unit="calendar_days",
        nullable=True,
    ),
    _fact(
        "request.working_days",
        FactType.DECIMAL,
        "request",
        unit="working_days",
        nullable=True,
    ),
    _fact("request.hours", FactType.DECIMAL, "request", unit="hours", nullable=True),
    _fact("request.starts_on", FactType.DATE, "request"),
    _fact("request.ends_on", FactType.DATE, "request"),
    _fact("request.submitted_at", FactType.TIMESTAMP, "request"),
    _fact("request.is_retroactive", FactType.BOOL, "computed", tier=1),
    # Balance facts.
    _fact(
        "balance.bucket",
        FactType.ENUM,
        "balance",
        values=("annual", "time_off_quota", "none"),
    ),
    _fact("balance.remaining_amount", FactType.DECIMAL, "balance", unit="balance.unit"),
    _fact(
        "balance.unit",
        FactType.ENUM,
        "balance",
        values=("calendar_days", "working_days", "hours"),
    ),
    _fact("balance.covers_request", FactType.BOOL, "computed"),
    _fact("balance.shortfall_amount", FactType.DECIMAL, "computed", unit="balance.unit"),
    # Coverage and blackout facts.
    _fact("coverage.requirement_configured", FactType.BOOL, "coverage"),
    _fact("coverage.ok", FactType.BOOL, "coverage"),
    _fact("coverage.required_staff", FactType.INT, "coverage"),
    _fact("coverage.present_staff", FactType.INT, "coverage"),
    _fact("coverage.shortfall", FactType.INT, "coverage"),
    _fact("coverage.affected_units", FactType.LIST_STRING, "coverage", tier=1),
    _fact("blackout.active", FactType.BOOL, "blackout"),
    _fact("blackout.ids", FactType.LIST_STRING, "blackout", tier=1),
    # Document and notice facts.
    _fact("document.required", FactType.BOOL, "absence_type"),
    _fact("document.present", FactType.BOOL, "documents"),
    _fact("document.pending", FactType.BOOL, "documents"),
    _fact("document.types", FactType.LIST_STRING, "absence_type", tier=1),
    _fact("document.missing_types", FactType.LIST_STRING, "documents", tier=1),
    _fact("notice.actual_days", FactType.INT, "computed", unit="notice.unit"),
    _fact("notice.required_days", FactType.INT, "policy", unit="notice.unit", nullable=True),
    _fact(
        "notice.unit",
        FactType.ENUM,
        "policy",
        values=("calendar_days", "working_days"),
    ),
    _fact("notice.satisfied", FactType.BOOL, "computed"),
    _fact("notice.shortfall_days", FactType.INT, "computed", unit="notice.unit", tier=1),
    # Approval, requester and delegation facts.
    _fact("approval.is_self", FactType.BOOL, "approval"),
    _fact(
        "approval.required_role",
        FactType.ENUM,
        "approval",
        values=("manager", "director", "owner", "none"),
    ),
    _fact("approval.chain", FactType.LIST_STRING, "approval", tier=1),
    _fact("approval.current_approver_id", FactType.STRING, "approval", nullable=True),
    _fact(
        "approval.resolved_by",
        FactType.ENUM,
        "approval",
        values=("direct", "delegation", "fallback"),
    ),
    _fact("requester.employee_id", FactType.STRING, "hr_data"),
    _fact(
        "requester.role",
        FactType.ENUM,
        "hr_data",
        values=("employee", "manager", "director", "hr", "accountant", "owner"),
    ),
    _fact("requester.org_unit_id", FactType.STRING, "hr_data"),
    _fact("requester.is_manager", FactType.BOOL, "hr_data"),
    _fact("requester.fte", FactType.DECIMAL, "hr_data"),
    _fact("requester.hire_date", FactType.DATE, "hr_data"),
    _fact("requester.tenure_months", FactType.INT, "computed"),
    _fact("requester.probation_active", FactType.BOOL, "hr_data", tier=1),
    _fact("delegation.active", FactType.BOOL, "delegation"),
    _fact("delegation.to_employee_id", FactType.STRING, "delegation", nullable=True),
    _fact("delegation.depth", FactType.INT, "delegation", tier=1),
    # Annual, sick, schedule and family facts.
    _fact("annual.first_year_eligible", FactType.BOOL, "computed"),
    _fact("annual.parts_count", FactType.INT, "computed"),
    _fact(
        "annual.longest_part_days",
        FactType.DECIMAL,
        "computed",
        unit="request.charged_unit",
        nullable=True,
    ),
    _fact("annual.split_plan_valid", FactType.BOOL, "computed"),
    _fact(
        "annual.entitlement_days",
        FactType.DECIMAL,
        "policy",
        unit="request.charged_unit",
    ),
    _fact("sick.episode_days", FactType.DECIMAL, "request", unit="calendar_days"),
    _fact(
        "sick.employer_days_used",
        FactType.DECIMAL,
        "computed",
        unit="calendar_days",
    ),
    _fact(
        "sick.employer_days_used_by_year",
        FactType.OBJECT,
        "computed",
        unit="calendar_days",
    ),
    _fact("sick.cap_days", FactType.INT, "policy", unit="calendar_days"),
    _fact(
        "sick.episode_employer_days",
        FactType.DECIMAL,
        "computed",
        unit="calendar_days",
    ),
    _fact("sick.cnas_days", FactType.DECIMAL, "computed", unit="calendar_days"),
    _fact(
        "schedule.kind",
        FactType.ENUM,
        "schedule",
        values=("weekly", "rotation_2_2", "hourly"),
    ),
    _fact("schedule.weekly_hours", FactType.DECIMAL, "schedule", unit="hours", tier=1),
    _fact("schedule.compatible", FactType.BOOL, "computed"),
    _fact("maternity.entitlement_days", FactType.DECIMAL, "policy", unit="calendar_days"),
    _fact("maternity.within_entitlement", FactType.BOOL, "computed"),
    _fact("parental.within_age_limit", FactType.BOOL, "computed"),
    _fact("parental.max_age_months", FactType.INT, "policy", tier=1),
    _fact("unpaid.parental_guarantee_applies", FactType.BOOL, "computed"),
    # Policy and calendar facts.
    _fact("policy.version", FactType.INT, "policy"),
    _fact("policy.effective_from", FactType.DATE, "policy"),
    _fact("calendar.holiday_count", FactType.INT, "calendar", tier=1),
    _fact("calendar.holiday_dates", FactType.LIST_DATE, "calendar", tier=1),
)

FACT_VOCABULARY: Final[Mapping[str, FactDefinition]] = MappingProxyType(
    {definition.id: definition for definition in _FACTS}
)
FACT_IDS: Final[frozenset[str]] = frozenset(FACT_VOCABULARY)


def fact_definition(fact_id: str) -> FactDefinition:
    """Return the closed-vocabulary definition or fail with a typed error."""
    definition = FACT_VOCABULARY.get(fact_id)
    if definition is None:
        raise PolicyValidationError("policy.facts.unknown_fact", details={"fact": fact_id})
    return definition


def _validate_dynamic_units(parsed: Mapping[str, object], ordered: Sequence[FactValue]) -> None:
    for fact in ordered:
        definition = FACT_VOCABULARY[fact.fact]
        if not definition.is_dynamic_unit:
            continue
        unit_fact = parsed.get(definition.unit) if definition.unit is not None else None
        if unit_fact is None:
            raise PolicyValidationError(
                "policy.facts.unit_missing",
                details={"fact": fact.fact, "unit_fact": definition.unit},
            )
        if fact.unit != unit_fact:
            raise PolicyValidationError(
                "policy.facts.unit_mismatch",
                details={
                    "fact": fact.fact,
                    "unit": fact.unit,
                    "unit_fact": definition.unit,
                    "unit_value": unit_fact,
                },
            )


def canonical_decimal(value: Decimal) -> str:
    """Canonical decimal text: plain notation, no exponent, no trailing zeros.

    This is the representation that reproduces the SPEC/15 section 9.5 golden facts hash:
    ``3`` and ``3.5``, not ``3.0000``. The golden hash is the tie-breaker for the earlier
    "scale 4" wording (patched in SPEC/15 section 9.4).
    """
    if not isinstance(value, Decimal):
        raise PolicyValidationError("policy.facts.type_mismatch", details={"value": str(value)})
    if not value.is_finite():
        raise PolicyValidationError("policy.facts.not_finite", details={"value": str(value)})
    integral = value.to_integral_value()
    text = format(integral, "f") if value == integral else format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        text = "0"
    return text


def _invalid(fact_id: str, value: object, expected: str) -> PolicyValidationError:
    return PolicyValidationError(
        "policy.facts.type_mismatch",
        details={"fact": fact_id, "value": repr(value), "expected": expected},
    )


def _as_decimal(fact_id: str, value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float, str)):
        raise _invalid(fact_id, value, "decimal")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise _invalid(fact_id, value, "decimal") from error
    if not parsed.is_finite():
        raise PolicyValidationError("policy.facts.not_finite", details={"fact": fact_id})
    return parsed


def parse_fact_value(fact_id: str, value: object) -> object:
    """Parse and type-check one raw fact value against the closed vocabulary."""
    definition = fact_definition(fact_id)
    fact_type = definition.type
    if value is None:
        if definition.nullable:
            return None
        raise _invalid(fact_id, value, "non-null " + str(fact_type))

    if fact_type is FactType.BOOL:
        if not isinstance(value, bool):
            raise _invalid(fact_id, value, "bool")
        return value
    if fact_type is FactType.INT:
        if isinstance(value, bool) or not isinstance(value, int):
            raise _invalid(fact_id, value, "int")
        return value
    if fact_type is FactType.DECIMAL:
        return _as_decimal(fact_id, value)
    if fact_type is FactType.STRING:
        if not isinstance(value, str):
            raise _invalid(fact_id, value, "string")
        return value
    if fact_type is FactType.ENUM:
        if not isinstance(value, str) or value not in definition.enum_values:
            raise PolicyValidationError(
                "policy.facts.unknown_enum_value",
                details={"fact": fact_id, "value": repr(value)},
            )
        return value
    if fact_type is FactType.DATE:
        if isinstance(value, datetime):
            raise _invalid(fact_id, value, "date")
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError as error:
                raise _invalid(fact_id, value, "date") from error
        raise _invalid(fact_id, value, "date")
    if fact_type is FactType.TIMESTAMP:
        if isinstance(value, datetime):
            if value.tzinfo is None:
                raise _invalid(fact_id, value, "timezone-aware timestamp")
            return value
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError as error:
                raise _invalid(fact_id, value, "timestamp") from error
            if parsed.tzinfo is None:
                raise _invalid(fact_id, value, "timezone-aware timestamp")
            return parsed
        raise _invalid(fact_id, value, "timestamp")
    if fact_type is FactType.LIST_STRING:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise _invalid(fact_id, value, "list<string>")
        items = tuple(value)
        if not all(isinstance(item, str) for item in items):
            raise _invalid(fact_id, value, "list<string>")
        return items
    if fact_type is FactType.LIST_DATE:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise _invalid(fact_id, value, "list<date>")
        parsed_items: list[date] = []
        for item in value:
            if isinstance(item, datetime):
                raise _invalid(fact_id, value, "list<date>")
            if isinstance(item, date):
                parsed_items.append(item)
            elif isinstance(item, str):
                try:
                    parsed_items.append(date.fromisoformat(item))
                except ValueError as error:
                    raise _invalid(fact_id, value, "list<date>") from error
            else:
                raise _invalid(fact_id, value, "list<date>")
        return tuple(parsed_items)
    if fact_type is FactType.OBJECT:
        if not isinstance(value, Mapping):
            raise _invalid(fact_id, value, "object")
        parsed_object: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise _invalid(fact_id, value, "object with string keys")
            parsed_object[key] = _as_decimal(fact_id, item)
        return MappingProxyType(parsed_object)
    raise _invalid(fact_id, value, "unknown fact type")


def serialise_fact_value(definition: FactDefinition, value: object) -> object:
    """Serialise a parsed fact value for canonical JSON (decimals become strings)."""
    if value is None:
        return None
    if definition.type is FactType.DECIMAL:
        if not isinstance(value, Decimal):
            raise _invalid(definition.id, value, "decimal")
        return canonical_decimal(value)
    if definition.type is FactType.DATE:
        if not isinstance(value, date):
            raise _invalid(definition.id, value, "date")
        return value.isoformat()
    if definition.type is FactType.TIMESTAMP:
        if not isinstance(value, datetime):
            raise _invalid(definition.id, value, "timestamp")
        return value.isoformat()
    if definition.type is FactType.LIST_STRING:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise _invalid(definition.id, value, "list<string>")
        return [item for item in value]
    if definition.type is FactType.LIST_DATE:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise _invalid(definition.id, value, "list<date>")
        return [item.isoformat() for item in value if isinstance(item, date)]
    if definition.type is FactType.OBJECT:
        if not isinstance(value, Mapping):
            raise _invalid(definition.id, value, "object")
        return {
            key: canonical_decimal(month_value) if isinstance(month_value, Decimal) else month_value
            for key, month_value in value.items()
        }
    return value


@dataclass(frozen=True, slots=True)
class FactValue:
    """One typed fact in a snapshot, with its resolved unit and source."""

    fact: str
    value: object
    type: FactType
    unit: str | None
    source: str

    def as_dict(self) -> dict[str, object]:
        definition = fact_definition(self.fact)
        return {
            "fact": self.fact,
            "value": serialise_fact_value(definition, self.value),
            "type": self.type.value,
            "unit": self.unit,
            "source": self.source,
        }


class FactSnapshot:
    """Immutable, sorted and hashable view of the facts used by one decision."""

    __slots__ = ("_ordered", "_values", "_hash")

    def __init__(self, values: Mapping[str, object]) -> None:
        parsed: dict[str, object] = {}
        for fact_id in sorted(values):
            parsed[fact_id] = parse_fact_value(fact_id, values[fact_id])
        ordered: list[FactValue] = []
        for fact_id in sorted(parsed):
            definition = FACT_VOCABULARY[fact_id]
            ordered.append(
                FactValue(
                    fact=fact_id,
                    value=parsed[fact_id],
                    type=definition.type,
                    unit=self._resolve_unit(definition, parsed),
                    source=definition.source,
                )
            )
        self._ordered = tuple(ordered)
        self._values = MappingProxyType(parsed)
        self._hash: str | None = None

    @classmethod
    def from_payload(cls, items: Sequence[Mapping[str, object]]) -> FactSnapshot:
        """Rebuild a snapshot from a stored DecisionTrace payload.

        The payload carries the resolved unit, so replay does not need the unit fact to be
        part of the snapshot. Unknown facts, declared type mismatches, unit mismatches and
        duplicate facts are rejected before hashing.
        """
        ordered: list[FactValue] = []
        parsed: dict[str, object] = {}
        for item in items:
            if not isinstance(item, Mapping):
                raise PolicyValidationError("policy.facts.invalid_snapshot_item")
            fact_id = item.get("fact")
            if not isinstance(fact_id, str):
                raise PolicyValidationError("policy.facts.invalid_snapshot_item")
            definition = fact_definition(fact_id)
            type_raw = item.get("type")
            if not isinstance(type_raw, str) or type_raw != definition.type.value:
                raise PolicyValidationError(
                    "policy.facts.type_mismatch",
                    details={"fact": fact_id, "type": repr(type_raw)},
                )
            if fact_id in parsed:
                raise PolicyValidationError("policy.facts.duplicate", details={"fact": fact_id})
            value = parse_fact_value(fact_id, item.get("value"))
            unit = item.get("unit")
            if unit is not None and not isinstance(unit, str):
                raise PolicyValidationError("policy.facts.invalid_unit", details={"fact": fact_id})
            if definition.unit in _CONCRETE_UNITS and unit != definition.unit:
                raise PolicyValidationError("policy.facts.unit_mismatch", details={"fact": fact_id})
            if unit is not None and unit not in _CONCRETE_UNITS:
                raise PolicyValidationError("policy.facts.invalid_unit", details={"fact": fact_id})
            source = item.get("source")
            ordered.append(
                FactValue(
                    fact=fact_id,
                    value=value,
                    type=definition.type,
                    unit=unit,
                    source=source if isinstance(source, str) else definition.source,
                )
            )
            parsed[fact_id] = value
        _validate_dynamic_units(parsed, ordered)
        ordered.sort(key=lambda fact: fact.fact)
        snapshot = object.__new__(cls)
        snapshot._ordered = tuple(ordered)
        snapshot._values = MappingProxyType(parsed)
        snapshot._hash = None
        return snapshot

    @staticmethod
    def _resolve_unit(definition: FactDefinition, parsed: Mapping[str, object]) -> str | None:
        unit = definition.unit
        if unit is None:
            return None
        if unit in _CONCRETE_UNITS:
            return unit
        unit_value = parsed.get(unit)
        if unit_value is None:
            raise PolicyValidationError(
                "policy.facts.unit_missing",
                details={"fact": definition.id, "unit_fact": unit},
            )
        if not isinstance(unit_value, str) or unit_value not in _CONCRETE_UNITS:
            raise PolicyValidationError(
                "policy.facts.unit_invalid",
                details={"fact": definition.id, "unit": unit_value},
            )
        return unit_value

    def __iter__(self) -> Iterator[FactValue]:
        return iter(self._ordered)

    def __len__(self) -> int:
        return len(self._ordered)

    def __contains__(self, fact_id: object) -> bool:
        return fact_id in self._values

    def value(self, fact_id: str) -> object:
        return self._values[fact_id]

    @property
    def values(self) -> Mapping[str, object]:
        """Parsed Python values for the evaluator (Decimal, date, tuple, ...)."""
        return self._values

    @property
    def fact_ids(self) -> tuple[str, ...]:
        return tuple(fact.fact for fact in self._ordered)

    def missing(self, required: Iterable[str]) -> tuple[str, ...]:
        return tuple(sorted(fact_id for fact_id in required if fact_id not in self._values))

    def to_list(self) -> list[dict[str, object]]:
        """Schema-shaped snapshot for the DecisionTrace."""
        return [fact.as_dict() for fact in self._ordered]

    def canonical_json(self) -> str:
        return json.dumps(
            self.to_list(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

    @property
    def facts_hash(self) -> str:
        if self._hash is None:
            self._hash = hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()
        return self._hash

    def __repr__(self) -> str:
        return f"FactSnapshot({len(self._ordered)} facts, hash={self.facts_hash[:12]})"


def canonical_json(value: Any) -> str:
    """Canonical JSON used for policy content hashes (SPEC/15 section 4.8)."""

    def normalise(item: Any) -> Any:
        if isinstance(item, Decimal):
            return canonical_decimal(item)
        if isinstance(item, date) and not isinstance(item, datetime):
            return item.isoformat()
        if isinstance(item, datetime):
            return item.isoformat()
        if isinstance(item, Mapping):
            return {str(key): normalise(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [normalise(child) for child in item]
        return item

    return json.dumps(
        normalise(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def content_hash(payload: Mapping[str, object]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
