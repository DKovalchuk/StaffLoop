"""Rehydrate an immutable policy version from its persisted rule rows (D-38)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from staffloop.domain.policy.ast import parse_condition
from staffloop.domain.policy.document import PolicyDocument, PolicyRule
from staffloop.domain.policy.outcomes import Outcome


def document_with_persisted_rules(
    document: PolicyDocument, rows: Sequence[Mapping[str, object]]
) -> PolicyDocument:
    """Replace the config rule catalogue with the append-only DB rows of the same version.

    The DB copy is the immutable activation record; config still supplies constants, veto and
    alternatives because the Tier-0 schema has no columns for them (D-38).
    """
    if not rows:
        return document
    rules: list[PolicyRule] = []
    for row in rows:
        condition = row.get("condition")
        if not isinstance(condition, Mapping):
            continue
        rules.append(
            PolicyRule(
                id=str(row["code"]),
                priority=int(str(row["priority"])),
                when=parse_condition(condition),
                outcome=Outcome(str(row["outcome"])),
                reason_code=str(row["reason_code"]),
            )
        )
    if not rules:
        return document
    return replace(document, rules=tuple(rules), content_hash="")
