"""Immutable policy catalogue backed by the versioned YAML files."""

from __future__ import annotations

from staffloop.domain.policy.document import PolicyDocument
from staffloop.infrastructure.policy.files import load_policy_documents


class FilePolicyCatalogue:
    """The config files are the executable source of truth; load them once per process."""

    def __init__(self, documents: tuple[PolicyDocument, ...] | None = None) -> None:
        self._documents = documents if documents is not None else load_policy_documents()

    def documents(self) -> tuple[PolicyDocument, ...]:
        return self._documents
