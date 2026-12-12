"""Policy document schema, compiler and immutable content identity.

A policy version is data: identity, effective dates, scope, constants and an ordered rule
catalogue. The compiler validates the document against the typed AST and the closed fact
vocabulary before activation (SPEC/15_POLICY_ENGINE.md sections 4.5 and 5). Activation is
append-only: a change creates a new version with a new effective date and content hash.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from staffloop.domain.policy.ast import (
    ConditionNode,
    collect_facts,
    is_total,
    parse_condition,
    to_mapping,
)
from staffloop.domain.policy.errors import PolicyValidationError
from staffloop.domain.policy.facts import FACT_VOCABULARY
from staffloop.domain.policy.facts import content_hash as _content_hash
from staffloop.domain.policy.outcomes import Outcome

_POLICY_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_RULE_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_REASON_CODE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_OWNER_ROLES = frozenset({"director"})
_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant", "owner"})
_VETO_STATUSES = frozenset(
    {
        "draft",
        "submitted",
        "auto_approved",
        "pending_manager",
        "pending_director",
        "needs_doc",
        "approved",
        "rejected",
        "cancelled",
        "materialized",
        "recorded",
        "closed",
        "vetoed",
    }
)
_UNITS = frozenset({"calendar_days", "working_days", "hours"})
_MAX_RULES = 64
_FALLBACK_PRIORITY = 999

_ABSENCE_TYPES: Final = frozenset(FACT_VOCABULARY["request.absence_type"].enum_values)

_REQUIRED_CONSTANTS: Final = frozenset(
    {
        "auto_approve_max_charged_days",
        "annual_min_days",
        "annual_prorate_by_fte",
        "annual_split_min_longest_part_days",
        "annual_first_year_after_months",
        "unpaid_manager_max_calendar_days",
        "unpaid_max_calendar_days",
        "time_off_auto_approve_max_hours",
        "time_off_quota_hours_per_year",
        "sick_employer_first_calendar_days_per_episode",
        "sick_employer_max_calendar_days_per_year",
        "veto_window_hours",
        "alternatives_count",
        "alternatives_min",
    }
)
_INTEGER_CONSTANTS: Final = frozenset(
    {
        "auto_approve_max_charged_days",
        "annual_first_year_after_months",
        "unpaid_manager_max_calendar_days",
        "unpaid_max_calendar_days",
        "time_off_auto_approve_max_hours",
        "time_off_quota_hours_per_year",
        "sick_employer_first_calendar_days_per_episode",
        "sick_employer_max_calendar_days_per_year",
        "veto_window_hours",
        "alternatives_count",
        "alternatives_min",
    }
)
_DECIMAL_CONSTANTS: Final = frozenset({"annual_min_days", "annual_split_min_longest_part_days"})


@dataclass(frozen=True, slots=True)
class VetoPolicy:
    """Immutable veto configuration from the policy version (SPEC/15 §10.2)."""

    enabled: bool = True
    window_hours: int = 24
    eligible_roles: frozenset[str] = frozenset({"manager", "director"})
    eligible_statuses: frozenset[str] = frozenset({"auto_approved", "materialized"})
    not_after_start: bool = True
    reason_required: bool = True
    release_balance_reservation: bool = True
    status_on_veto: str = "vetoed"
    audit: bool = True

    def __post_init__(self) -> None:
        for flag in (
            self.enabled,
            self.not_after_start,
            self.reason_required,
            self.release_balance_reservation,
            self.audit,
        ):
            if not isinstance(flag, bool):
                raise PolicyValidationError("policy.veto.invalid_flag")
        if (
            isinstance(self.window_hours, bool)
            or not isinstance(self.window_hours, int)
            or not 0 <= self.window_hours <= 72
        ):
            raise PolicyValidationError("policy.veto.invalid_window")
        if not isinstance(self.eligible_roles, frozenset) or not self.eligible_roles <= _ROLES:
            raise PolicyValidationError("policy.veto.invalid_roles")
        if (
            not isinstance(self.eligible_statuses, frozenset)
            or not self.eligible_statuses <= _VETO_STATUSES
        ):
            raise PolicyValidationError("policy.veto.invalid_statuses")
        if not isinstance(self.status_on_veto, str) or not self.status_on_veto:
            raise PolicyValidationError("policy.veto.invalid_status")

    def to_payload(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "window_hours": self.window_hours,
            "eligible_roles": sorted(self.eligible_roles),
            "eligible_statuses": sorted(self.eligible_statuses),
            "not_after_start": self.not_after_start,
            "reason_required": self.reason_required,
            "release_balance_reservation": self.release_balance_reservation,
            "status_on_veto": self.status_on_veto,
            "audit": self.audit,
        }


@dataclass(frozen=True, slots=True)
class AlternativesPolicy:
    """Alternatives configuration from the policy version (SPEC/15 §12.1)."""

    enabled: bool = True
    count: int = 3
    minimum: int = 1
    required_for_reason_codes: frozenset[str] = frozenset()
    constraints: tuple[str, ...] = ()
    ranking: tuple[str, ...] = ()
    ranking_source: str = "AC-03; SPEC/14_AVAILABILITY.md section 9"

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise PolicyValidationError("policy.alternatives.invalid_flag")
        if isinstance(self.count, bool) or not isinstance(self.count, int):
            raise PolicyValidationError("policy.alternatives.invalid_count")
        if not 1 <= self.count <= 3:
            raise PolicyValidationError("policy.alternatives.invalid_count")
        if isinstance(self.minimum, bool) or not isinstance(self.minimum, int):
            raise PolicyValidationError("policy.alternatives.invalid_minimum")
        if not 1 <= self.minimum <= self.count:
            raise PolicyValidationError("policy.alternatives.invalid_minimum")
        if any(not isinstance(code, str) for code in self.required_for_reason_codes):
            raise PolicyValidationError("policy.alternatives.invalid_reason_codes")
        if any(not isinstance(row, str) for row in (*self.constraints, *self.ranking)):
            raise PolicyValidationError("policy.alternatives.invalid_rows")

    def to_payload(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "count": self.count,
            "minimum": self.minimum,
            "required_for_reason_codes": sorted(self.required_for_reason_codes),
        }


class PolicyStatus(StrEnum):
    ACTIVE = "active"
    FIXTURE = "fixture"
    RETIRED = "retired"


@dataclass(frozen=True, slots=True)
class PolicyScope:
    """Absence types and organisation subtree the version applies to."""

    absence_types: frozenset[str]
    org_unit: str = "*"

    def __post_init__(self) -> None:
        if not self.absence_types:
            raise PolicyValidationError("policy.scope.empty_absence_types")
        unknown = self.absence_types - _ABSENCE_TYPES
        if unknown:
            raise PolicyValidationError(
                "policy.scope.unknown_absence_type",
                details={"types": sorted(unknown)},
            )
        if not isinstance(self.org_unit, str) or not self.org_unit:
            raise PolicyValidationError("policy.scope.invalid_org_unit")

    def covers(self, absence_type: str, org_unit_path: Sequence[str]) -> bool:
        if absence_type not in self.absence_types:
            return False
        return self.org_unit == "*" or self.org_unit in org_unit_path

    @property
    def specificity(self) -> int:
        return 0 if self.org_unit == "*" else 1


@dataclass(frozen=True, slots=True)
class PolicyRule:
    """One immutable rule row of a policy version."""

    id: str
    priority: int
    when: ConditionNode | None
    outcome: Outcome
    reason_code: str
    alternatives_when: ConditionNode | None = None
    alternatives_required: bool = False
    document_gate: bool = False
    required_documents: tuple[str, ...] = ()
    statutory_guarantee: bool = False
    enabled: bool = True
    tags: tuple[str, ...] = ()
    verify: bool = False
    note: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _RULE_ID.match(self.id):
            raise PolicyValidationError("policy.rule.invalid_id", details={"id": self.id})
        if not isinstance(self.priority, int) or isinstance(self.priority, bool):
            raise PolicyValidationError("policy.rule.invalid_priority", details={"rule": self.id})
        if not 0 <= self.priority <= _FALLBACK_PRIORITY:
            raise PolicyValidationError(
                "policy.rule.invalid_priority",
                details={"rule": self.id, "priority": self.priority},
            )
        if not isinstance(self.outcome, Outcome):
            raise PolicyValidationError(
                "policy.rule.unknown_outcome",
                details={"rule": self.id, "outcome": repr(self.outcome)},
            )
        if not isinstance(self.reason_code, str) or not _REASON_CODE.match(self.reason_code):
            raise PolicyValidationError(
                "policy.rule.invalid_reason_code",
                details={"rule": self.id, "reason_code": self.reason_code},
            )
        if self.enabled and self.when is None:
            raise PolicyValidationError("policy.rule.condition_required", details={"rule": self.id})
        if self.document_gate and not self.required_documents:
            raise PolicyValidationError(
                "policy.rule.document_gate_without_documents", details={"rule": self.id}
            )
        if not all(isinstance(key, str) and key for key in self.required_documents):
            raise PolicyValidationError(
                "policy.rule.invalid_document_key", details={"rule": self.id}
            )
        if not all(isinstance(tag, str) for tag in self.tags):
            raise PolicyValidationError("policy.rule.invalid_tags", details={"rule": self.id})

    @property
    def is_fallback(self) -> bool:
        return self.priority == _FALLBACK_PRIORITY

    def to_payload(self) -> dict[str, object]:
        """Logical rule payload for the policy content hash."""
        return {
            "id": self.id,
            "priority": self.priority,
            "when": to_mapping(self.when) if self.when is not None else None,
            "outcome": self.outcome.value,
            "reason_code": self.reason_code,
            "alternatives_when": (
                to_mapping(self.alternatives_when) if self.alternatives_when is not None else None
            ),
            "alternatives_required": self.alternatives_required,
            "document_gate": self.document_gate,
            "required_documents": list(self.required_documents),
            "statutory_guarantee": self.statutory_guarantee,
            "enabled": self.enabled,
            "tags": list(self.tags),
        }


@dataclass(frozen=True, slots=True)
class PolicyDocument:
    """One immutable, effective-dated policy version."""

    policy_id: str
    version: int
    name: str
    status: PolicyStatus
    effective_from: date
    effective_to: date | None
    owner_role: str
    scope: PolicyScope
    facts_used: tuple[str, ...]
    rules: tuple[PolicyRule, ...]
    constants: Mapping[str, object] = field(default_factory=dict)
    explanation_facts: tuple[str, ...] = ()
    annual_unit: str = "calendar_days"
    description: str | None = None
    verify: bool = False
    pending_reform: bool = False
    fixture_for: str | None = None
    metadata: Mapping[str, object] = field(default_factory=dict)
    veto: VetoPolicy = field(default_factory=VetoPolicy)
    alternatives: AlternativesPolicy = field(default_factory=AlternativesPolicy)
    content_hash: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.policy_id, str) or not _POLICY_ID.match(self.policy_id):
            raise PolicyValidationError(
                "policy.document.invalid_id", details={"policy_id": self.policy_id}
            )
        if not isinstance(self.version, int) or isinstance(self.version, bool):
            raise PolicyValidationError("policy.document.invalid_version")
        if self.version < 1:
            raise PolicyValidationError("policy.document.invalid_version")
        if not isinstance(self.name, str) or not self.name:
            raise PolicyValidationError("policy.document.invalid_name")
        if not isinstance(self.status, PolicyStatus):
            raise PolicyValidationError("policy.document.invalid_status")
        if not isinstance(self.effective_from, date) or isinstance(self.effective_from, datetime):
            raise PolicyValidationError("policy.document.invalid_effective_from")
        if self.effective_to is not None:
            if not isinstance(self.effective_to, date) or isinstance(self.effective_to, datetime):
                raise PolicyValidationError("policy.document.invalid_effective_to")
            if self.effective_to <= self.effective_from:
                raise PolicyValidationError(
                    "policy.document.invalid_effective_range",
                    details={
                        "effective_from": self.effective_from.isoformat(),
                        "effective_to": self.effective_to.isoformat(),
                    },
                )
        if not isinstance(self.owner_role, str) or self.owner_role not in _OWNER_ROLES:
            raise PolicyValidationError("policy.document.invalid_owner_role")
        if not isinstance(self.scope, PolicyScope):
            raise PolicyValidationError("policy.document.invalid_scope")
        if self.annual_unit not in _UNITS:
            raise PolicyValidationError(
                "policy.document.invalid_annual_unit", details={"unit": self.annual_unit}
            )
        if not isinstance(self.metadata, Mapping):
            raise PolicyValidationError("policy.document.invalid_metadata")
        if any(not isinstance(key, str) for key in self.metadata):
            raise PolicyValidationError("policy.document.invalid_metadata")
        if not isinstance(self.veto, VetoPolicy):
            raise PolicyValidationError("policy.veto.invalid")
        if not isinstance(self.alternatives, AlternativesPolicy):
            raise PolicyValidationError("policy.alternatives.invalid")
        _validate_fact_list("facts_used", self.facts_used, rule_visible=True)
        _validate_fact_list(
            "explanation_facts",
            self.explanation_facts,
            rule_visible=False,
            allow_empty=True,
        )
        _validate_constants(self.policy_id, self.constants)
        _validate_rules(self.rules)
        _validate_rule_fact_closure(self.rules, self.facts_used)
        computed_hash = _content_hash(self.logical_payload())
        if self.content_hash and self.content_hash != computed_hash:
            raise PolicyValidationError(
                "policy.content_hash.mismatch",
                details={"policy": self.policy_id, "version": self.version},
            )
        if not self.content_hash:
            object.__setattr__(self, "content_hash", computed_hash)

    def logical_payload(self) -> dict[str, object]:
        """Logical payload hashed into the immutable content identity."""
        return {
            "policy": {
                "id": self.policy_id,
                "version": self.version,
                "status": self.status.value,
                "effective_from": self.effective_from.isoformat(),
                "effective_to": (self.effective_to.isoformat() if self.effective_to else None),
                "owner_role": self.owner_role,
                "scope": {
                    "absence_types": sorted(self.scope.absence_types),
                    "org_unit": self.scope.org_unit,
                },
                "annual_unit": self.annual_unit,
                "verify": self.verify,
                "pending_reform": self.pending_reform,
            },
            "constants": dict(self.constants),
            "veto": self.veto.to_payload(),
            "alternatives": self.alternatives.to_payload(),
            "facts_used": list(self.facts_used),
            "explanation_facts": list(self.explanation_facts),
            "rules": [rule.to_payload() for rule in self.rules],
        }

    @property
    def required_facts(self) -> tuple[str, ...]:
        """Rule-visible facts checked by ``G_FACTS_COMPLETE``."""
        return self.facts_used

    @property
    def rules_by_priority(self) -> tuple[PolicyRule, ...]:
        return tuple(sorted(self.rules, key=lambda rule: rule.priority))

    @property
    def fallback(self) -> PolicyRule:
        for rule in self.rules:
            if rule.priority == _FALLBACK_PRIORITY:
                return rule
        raise PolicyValidationError(
            "policy.rules.fallback_missing", details={"policy": self.policy_id}
        )

    @property
    def annual_entitlement(self) -> tuple[Decimal, str] | None:
        value = self.constants.get("annual_min_days")
        if value is None:
            return None
        return _as_decimal("annual_min_days", value), self.annual_unit

    def effective_on(self, day: date) -> bool:
        if day < self.effective_from:
            return False
        return self.effective_to is None or day < self.effective_to


def _validate_fact_list(
    field_name: str,
    facts: Sequence[str],
    *,
    rule_visible: bool,
    allow_empty: bool = False,
) -> None:
    if not facts:
        if allow_empty:
            return
        raise PolicyValidationError(
            "policy.document.empty_fact_list", details={"field": field_name}
        )
    if len(set(facts)) != len(facts):
        raise PolicyValidationError("policy.document.duplicate_fact", details={"field": field_name})
    for fact_id in facts:
        definition = FACT_VOCABULARY.get(fact_id)
        if definition is None:
            raise PolicyValidationError(
                "policy.facts.unknown_fact",
                details={"fact": fact_id, "field": field_name},
            )
        if rule_visible and definition.is_object:
            raise PolicyValidationError(
                "policy.facts.object_fact_forbidden",
                details={"fact": fact_id, "field": field_name},
            )


def _validate_constants(policy_id: str, constants: Mapping[str, object]) -> None:
    if not isinstance(constants, Mapping):
        raise PolicyValidationError("policy.constants.invalid")
    if policy_id == "leave_approval":
        missing = _REQUIRED_CONSTANTS - set(constants)
        if missing:
            raise PolicyValidationError(
                "policy.constants.missing", details={"keys": sorted(missing)}
            )
    for key, value in constants.items():
        if not isinstance(key, str):
            raise PolicyValidationError("policy.constants.invalid_key")
        if key in _INTEGER_CONSTANTS:
            if isinstance(value, bool) or not isinstance(value, int):
                raise PolicyValidationError(
                    "policy.constants.invalid", details={"key": key, "value": repr(value)}
                )
            if value < 0:
                raise PolicyValidationError(
                    "policy.constants.invalid", details={"key": key, "value": repr(value)}
                )
        elif key in _DECIMAL_CONSTANTS:
            if key == "annual_split_min_longest_part_days" and value is None:
                continue
            _as_decimal(key, value)
    count = constants.get("alternatives_count")
    if isinstance(count, int) and not isinstance(count, bool) and count > 3:
        raise PolicyValidationError(
            "policy.constants.invalid", details={"key": "alternatives_count", "value": count}
        )
    minimum = constants.get("alternatives_min")
    if isinstance(minimum, int) and not isinstance(minimum, bool) and minimum < 1:
        raise PolicyValidationError(
            "policy.constants.invalid", details={"key": "alternatives_min", "value": minimum}
        )


def _validate_rule_fact_closure(rules: Sequence[PolicyRule], facts_used: Sequence[str]) -> None:
    declared = set(facts_used)
    for rule in rules:
        referenced: set[str] = set()
        if rule.when is not None:
            referenced.update(collect_facts(rule.when))
        if rule.alternatives_when is not None:
            referenced.update(collect_facts(rule.alternatives_when))
        undeclared = referenced - declared
        if undeclared:
            raise PolicyValidationError(
                "policy.facts.undeclared",
                details={"facts": sorted(undeclared), "rule": rule.id},
            )


def _validate_rules(rules: Sequence[PolicyRule]) -> None:
    if not 1 <= len(rules) <= _MAX_RULES:
        raise PolicyValidationError("policy.rules.invalid_count", details={"count": len(rules)})
    ids: set[str] = set()
    priorities: set[int] = set()
    for rule in rules:
        if rule.id in ids:
            raise PolicyValidationError("policy.rules.duplicate_id", details={"rule": rule.id})
        if rule.priority in priorities:
            raise PolicyValidationError(
                "policy.rules.duplicate_priority", details={"priority": rule.priority}
            )
        ids.add(rule.id)
        priorities.add(rule.priority)
    fallbacks = [rule for rule in rules if rule.is_fallback]
    if len(fallbacks) != 1:
        raise PolicyValidationError(
            "policy.rules.fallback_missing", details={"count": len(fallbacks)}
        )
    fallback = fallbacks[0]
    if not fallback.enabled:
        raise PolicyValidationError("policy.rules.fallback_disabled")
    if fallback.when is None or not is_total(fallback.when):
        raise PolicyValidationError(
            "policy.rules.fallback_not_total", details={"rule": fallback.id}
        )


def _as_decimal(key: str, value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float, str)):
        raise PolicyValidationError(
            "policy.constants.invalid", details={"key": key, "value": repr(value)}
        )
    try:
        parsed = Decimal(str(value))
    except Exception as error:  # noqa: BLE001 - normalize the parse failure
        raise PolicyValidationError(
            "policy.constants.invalid", details={"key": key, "value": repr(value)}
        ) from error
    if not parsed.is_finite():
        raise PolicyValidationError(
            "policy.constants.invalid", details={"key": key, "value": repr(value)}
        )
    return parsed


def _bool_field(field_name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return value


def _int_field(field_name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return value


def _str_field(field_name: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return value


def _as_date(field_name: str, value: object) -> date:
    if isinstance(value, datetime):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as error:
            raise PolicyValidationError(
                "policy.document.invalid_field",
                details={"field": field_name, "value": repr(value)},
            ) from error
    raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})


def _mapping(field_name: str, raw: object) -> Mapping[str, object]:
    if not isinstance(raw, Mapping):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return raw


def _string_list(field_name: str, raw: object) -> tuple[str, ...]:
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    values = tuple(raw)
    if not all(isinstance(value, str) and value for value in values):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return values


def _fact_ids(field_name: str, raw: object) -> tuple[str, ...]:
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    ids: list[str] = []
    for entry in raw:
        if isinstance(entry, str):
            ids.append(entry)
            continue
        if isinstance(entry, Mapping):
            fact_id = entry.get("id")
            if isinstance(fact_id, str):
                ids.append(fact_id)
                continue
        raise PolicyValidationError("policy.document.invalid_field", details={"field": field_name})
    return tuple(ids)


def _parse_rule(raw: object) -> PolicyRule:
    if not isinstance(raw, Mapping):
        raise PolicyValidationError("policy.rule.invalid_shape")
    allowed = {
        "id",
        "priority",
        "when",
        "outcome",
        "reason_code",
        "alternatives_when",
        "alternatives_required",
        "document_gate",
        "required_documents",
        "statutory_guarantee",
        "enabled",
        "tags",
        "verify",
        "note",
    }
    unknown = set(raw) - allowed
    if unknown:
        raise PolicyValidationError(
            "policy.rule.unknown_field", details={"fields": sorted(unknown)}
        )
    rule_id = raw.get("id")
    if not isinstance(rule_id, str):
        raise PolicyValidationError("policy.rule.invalid_id")
    priority = raw.get("priority")
    if not isinstance(priority, int) or isinstance(priority, bool):
        raise PolicyValidationError("policy.rule.invalid_priority", details={"rule": rule_id})
    outcome_raw = raw.get("outcome")
    try:
        outcome = Outcome(outcome_raw)  # type: ignore[arg-type]
    except ValueError as error:
        raise PolicyValidationError(
            "policy.rule.unknown_outcome",
            details={"rule": rule_id, "outcome": repr(outcome_raw)},
        ) from error
    reason_code = raw.get("reason_code")
    if not isinstance(reason_code, str):
        raise PolicyValidationError("policy.rule.invalid_reason_code", details={"rule": rule_id})
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise PolicyValidationError(
            "policy.rule.invalid_field", details={"rule": rule_id, "field": "enabled"}
        )
    when_raw = raw.get("when")
    when = parse_condition(when_raw) if when_raw is not None else None
    alternatives_when_raw = raw.get("alternatives_when")
    alternatives_when = (
        parse_condition(alternatives_when_raw) if alternatives_when_raw is not None else None
    )
    required_documents = _string_list("required_documents", raw.get("required_documents", ()))
    tags = _string_list("tags", raw.get("tags", ()))
    flags: dict[str, bool] = {}
    for name in ("alternatives_required", "document_gate", "statutory_guarantee", "verify"):
        value = raw.get(name, False)
        if not isinstance(value, bool):
            raise PolicyValidationError(
                "policy.rule.invalid_field", details={"rule": rule_id, "field": name}
            )
        flags[name] = value
    note = raw.get("note")
    if note is not None and not isinstance(note, str):
        raise PolicyValidationError(
            "policy.rule.invalid_field", details={"rule": rule_id, "field": "note"}
        )
    return PolicyRule(
        id=rule_id,
        priority=priority,
        when=when,
        outcome=outcome,
        reason_code=reason_code,
        alternatives_when=alternatives_when,
        alternatives_required=flags["alternatives_required"],
        document_gate=flags["document_gate"],
        required_documents=required_documents,
        statutory_guarantee=flags["statutory_guarantee"],
        enabled=enabled,
        tags=tags,
        verify=flags["verify"],
        note=note,
    )


def parse_policy_config(raw: Mapping[str, object]) -> PolicyDocument:
    """Compile one policy configuration mapping into an immutable document."""
    if not isinstance(raw, Mapping):
        raise PolicyValidationError("policy.document.invalid_shape")
    header = _mapping("policy", raw.get("policy"))
    policy_id = header.get("id")
    if not isinstance(policy_id, str):
        raise PolicyValidationError("policy.document.invalid_id")
    version = header.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise PolicyValidationError("policy.document.invalid_version")
    name = header.get("name")
    if not isinstance(name, str) or not name:
        raise PolicyValidationError("policy.document.invalid_name")
    status_raw = header.get("status")
    try:
        status = PolicyStatus(status_raw)  # type: ignore[arg-type]
    except ValueError as error:
        raise PolicyValidationError(
            "policy.document.invalid_status", details={"status": repr(status_raw)}
        ) from error
    effective_from = _as_date("effective_from", header.get("effective_from"))
    effective_to_raw = header.get("effective_to")
    effective_to = None if effective_to_raw is None else _as_date("effective_to", effective_to_raw)
    owner_role = header.get("owner_role")
    if not isinstance(owner_role, str):
        raise PolicyValidationError("policy.document.invalid_owner_role")
    scope_raw = raw.get("scope")
    if scope_raw is not None:
        scope_mapping = _mapping("scope", scope_raw)
        applies_to = _string_list("scope.absence_types", scope_mapping.get("absence_types"))
        scope_org_unit = scope_mapping.get("org_unit", "*")
    else:
        applies_to = _string_list("applies_to_types", header.get("applies_to_types"))
        scope_org_unit = header.get("scope_org_unit", "*")
    if not isinstance(scope_org_unit, str):
        raise PolicyValidationError("policy.document.invalid_field")
    constants = dict(_mapping("constants", raw.get("constants", {})))
    balance = _mapping("balance", raw.get("balance", {}))
    annual_balance = balance.get("annual", {})
    annual_unit = "calendar_days"
    if isinstance(annual_balance, Mapping):
        annual_unit_raw = annual_balance.get("unit", "calendar_days")
        if not isinstance(annual_unit_raw, str):
            raise PolicyValidationError("policy.document.invalid_annual_unit")
        annual_unit = annual_unit_raw
    facts_used = _fact_ids("facts_used", raw.get("facts_used", ()))
    explanation_facts = _fact_ids("explanation_facts", raw.get("explanation_facts", ()))
    rules_raw = raw.get("rules")
    if isinstance(rules_raw, (str, bytes)) or not isinstance(rules_raw, Sequence):
        raise PolicyValidationError("policy.document.invalid_field")
    rules = tuple(_parse_rule(entry) for entry in rules_raw)
    description = header.get("description")
    if description is not None and not isinstance(description, str):
        raise PolicyValidationError("policy.document.invalid_field")
    veto_raw = _mapping("veto", raw.get("veto", {}))
    veto_policy = VetoPolicy(
        enabled=_bool_field("veto.enabled", veto_raw.get("enabled", True)),
        window_hours=_int_field("veto.window_hours", veto_raw.get("window_hours", 24)),
        eligible_roles=frozenset(
            _string_list(
                "veto.eligible_roles",
                veto_raw.get("eligible_roles", ["manager", "director"]),
            )
        ),
        eligible_statuses=frozenset(
            _string_list(
                "veto.eligible_statuses",
                veto_raw.get("eligible_statuses", ["auto_approved", "materialized"]),
            )
        ),
        not_after_start=_bool_field("veto.not_after_start", veto_raw.get("not_after_start", True)),
        reason_required=_bool_field("veto.reason_required", veto_raw.get("reason_required", True)),
        release_balance_reservation=_bool_field(
            "veto.release_balance_reservation",
            veto_raw.get("release_balance_reservation", True),
        ),
        status_on_veto=_str_field("veto.status_on_veto", veto_raw.get("status_on_veto", "vetoed")),
        audit=_bool_field("veto.audit", veto_raw.get("audit", True)),
    )
    alternatives_raw = _mapping("alternatives", raw.get("alternatives", {}))
    alternatives_policy = AlternativesPolicy(
        enabled=_bool_field("alternatives.enabled", alternatives_raw.get("enabled", True)),
        count=_int_field("alternatives.count", alternatives_raw.get("count", 3)),
        minimum=_int_field("alternatives.minimum", alternatives_raw.get("minimum", 1)),
        required_for_reason_codes=frozenset(
            _string_list(
                "alternatives.required_for_reason_codes",
                alternatives_raw.get("required_for_reason_codes", ()),
            )
        ),
        constraints=_string_list(
            "alternatives.constraints", alternatives_raw.get("constraints", ())
        ),
        ranking=_string_list("alternatives.ranking", alternatives_raw.get("ranking", ())),
        ranking_source=_str_field(
            "alternatives.ranking_source",
            alternatives_raw.get("ranking_source", "AC-03; SPEC/14_AVAILABILITY.md section 9"),
        ),
    )
    metadata_raw = raw.get("metadata")
    metadata = dict(_mapping("metadata", metadata_raw)) if metadata_raw is not None else {}
    fixture_for = header.get("fixture_for", metadata.get("fixture_for"))
    verify_flag = header.get("verify", metadata.get("verify", False))
    reform_flag = header.get("pending_reform", metadata.get("pending_reform", False))
    if not isinstance(verify_flag, bool):
        raise PolicyValidationError("policy.document.invalid_field", details={"field": "verify"})
    if not isinstance(reform_flag, bool):
        raise PolicyValidationError(
            "policy.document.invalid_field", details={"field": "pending_reform"}
        )
    if fixture_for is not None and not isinstance(fixture_for, str):
        raise PolicyValidationError("policy.document.invalid_field")

    # The AST is validated during parsing; enforce the declared fact closure now.
    referenced: set[str] = set()
    for rule in rules:
        if rule.when is not None:
            referenced.update(collect_facts(rule.when))
        if rule.alternatives_when is not None:
            referenced.update(collect_facts(rule.alternatives_when))
    undeclared = referenced - set(facts_used)
    if undeclared:
        raise PolicyValidationError(
            "policy.facts.undeclared", details={"facts": sorted(undeclared)}
        )
    unknown_referenced = referenced - set(FACT_VOCABULARY)
    if unknown_referenced:  # pragma: no cover - parse_condition rejects these first
        raise PolicyValidationError(
            "policy.facts.unknown_fact", details={"facts": sorted(unknown_referenced)}
        )

    return PolicyDocument(
        policy_id=policy_id,
        version=version,
        name=name,
        status=status,
        effective_from=effective_from,
        effective_to=effective_to,
        owner_role=owner_role,
        scope=PolicyScope(
            absence_types=frozenset(applies_to),
            org_unit=scope_org_unit,
        ),
        facts_used=facts_used,
        rules=rules,
        constants=MappingProxyType(constants),
        explanation_facts=explanation_facts,
        annual_unit=annual_unit,
        description=description,
        verify=verify_flag,
        pending_reform=reform_flag,
        fixture_for=fixture_for,
        metadata=MappingProxyType(metadata),
        veto=veto_policy,
        alternatives=alternatives_policy,
    )
