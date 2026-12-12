"""Replay rehydrates the immutable rule catalogue from persisted rows."""

from __future__ import annotations

import pytest

from staffloop.application.absences.policy_replay import document_with_persisted_rules
from staffloop.domain.policy.ast import to_mapping
from staffloop.infrastructure.policy.files import load_policy_documents

pytestmark = pytest.mark.unit

V1 = next(document for document in load_policy_documents() if document.version == 1)


def rows() -> list[dict[str, object]]:
    return [
        {
            "code": rule.id,
            "priority": rule.priority,
            "condition": to_mapping(rule.when) if rule.when is not None else {},
            "outcome": rule.outcome.value,
            "reason_code": rule.reason_code,
            "is_fallback": rule.is_fallback,
        }
        for rule in V1.rules_by_priority
    ]


def test_persisted_rows_replace_the_config_catalogue() -> None:
    document = document_with_persisted_rules(V1, rows())
    assert [rule.id for rule in document.rules_by_priority] == [
        rule.id for rule in V1.rules_by_priority
    ]
    assert document.constants == V1.constants


def test_empty_rows_keep_the_config_catalogue() -> None:
    assert document_with_persisted_rules(V1, ()) is V1
