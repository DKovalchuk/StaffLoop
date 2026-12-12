"""Pure policy configuration composition (v1 base plus the 2028 fixture).

The YAML loader lives in ``staffloop.infrastructure.policy``; this module only composes
mappings so the composition is testable without file I/O. SPEC/06_SEED.yaml keeps
``config/policies/leave_approval_v1.yaml`` as the single source of truth, and the v2 fixture
inherits every v1 rule instead of duplicating the condition catalogue.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from staffloop.domain.policy.errors import PolicyValidationError


def merge_policy_config(
    base: Mapping[str, object], override: Mapping[str, object]
) -> dict[str, object]:
    """Deep-merge an override document over a base document.

    Rule lists merge by stable rule ID so the fixture can disable or retune one rule without
    copying the whole catalogue. Every other list (for example ``facts_used``) is replaced
    wholesale.
    """
    if not isinstance(base, Mapping) or not isinstance(override, Mapping):
        raise PolicyValidationError("policy.config.invalid_shape")
    merged: dict[str, object] = dict(base)
    for key, value in override.items():
        if key == "rules":
            merged[key] = _merge_rules(base.get("rules"), value)
            continue
        current = merged.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            merged[key] = merge_policy_config(current, value)
        else:
            merged[key] = value
    return merged


def _merge_rules(base: object, override: object) -> list[object]:
    if base is None:
        return _as_rule_list(override)
    if override is None:
        return _as_rule_list(base)
    base_rules = _as_rule_list(base)
    override_rules = _as_rule_list(override)
    merged = list(base_rules)
    index: dict[str, int] = {}
    for position, rule in enumerate(merged):
        rule_id = _rule_id(rule)
        if rule_id in index:
            raise PolicyValidationError("policy.rules.duplicate_id", details={"rule": rule_id})
        index[rule_id] = position
    for rule in override_rules:
        rule_id = _rule_id(rule)
        existing_position = index.get(rule_id)
        if existing_position is None:
            index[rule_id] = len(merged)
            merged.append(rule)
            continue
        merged[existing_position] = merge_policy_config(
            _as_rule(merged[existing_position]), _as_rule(rule)
        )
    return merged


def _as_rule_list(value: object) -> list[object]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise PolicyValidationError("policy.config.invalid_rules")
    return list(value)


def _as_rule(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise PolicyValidationError("policy.config.invalid_rule")
    return value


def _rule_id(value: object) -> str:
    rule = _as_rule(value)
    rule_id = rule.get("id")
    if not isinstance(rule_id, str):
        raise PolicyValidationError("policy.config.invalid_rule")
    return rule_id
