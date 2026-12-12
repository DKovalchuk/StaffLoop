"""Effective-dated policy catalogue and version selection.

SPEC/15_POLICY_ENGINE.md section 11: ``effective_from`` is inclusive, ``effective_to`` is
exclusive, and a request uses the highest version effective at its submission instant in
Europe/Chisinau. Publishing a later version shadows an earlier open-ended version without
mutating the immutable earlier row (the supersession clarification in section 11.1).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

from staffloop.domain.policy.document import PolicyDocument, PolicyStatus
from staffloop.domain.policy.errors import PolicyVersionError

CHISINAU: ZoneInfo = ZoneInfo("Europe/Chisinau")


def local_selection_date(submitted_at: datetime) -> date:
    """Return the org-timezone local date used for effective dating."""
    if not isinstance(submitted_at, datetime):
        raise PolicyVersionError(
            "POLICY_SUBMISSION_INVALID", details={"submitted_at": repr(submitted_at)}
        )
    if submitted_at.tzinfo is None or submitted_at.utcoffset() is None:
        raise PolicyVersionError("POLICY_TIMEZONE_NAIVE")
    return submitted_at.astimezone(CHISINAU).date()


def _matches(
    document: PolicyDocument,
    *,
    day: date,
    absence_type: str,
    org_unit_path: Sequence[str],
) -> bool:
    return (
        document.status is not PolicyStatus.RETIRED
        and document.effective_on(day)
        and document.scope.covers(absence_type, org_unit_path)
    )


def select_policy(
    documents: Sequence[PolicyDocument],
    *,
    submitted_at: datetime,
    absence_type: str,
    org_unit_path: Sequence[str] = (),
) -> PolicyDocument:
    """Select exactly one effective version, or fail with a stable version error."""
    day = local_selection_date(submitted_at)
    candidates = [
        document
        for document in documents
        if _matches(
            document,
            day=day,
            absence_type=absence_type,
            org_unit_path=org_unit_path,
        )
    ]
    if not candidates:
        raise PolicyVersionError(
            "POLICY_VERSION_NOT_FOUND",
            details={
                "as_of": day.isoformat(),
                "absence_type": absence_type,
                "org_unit_path": list(org_unit_path),
            },
        )

    by_policy: dict[str, list[PolicyDocument]] = {}
    for document in candidates:
        by_policy.setdefault(document.policy_id, []).append(document)

    best: list[PolicyDocument] = []
    for policy_id, group in by_policy.items():
        versions = {document.version for document in group}
        if len(versions) != len(group):
            raise PolicyVersionError(
                "POLICY_VERSION_AMBIGUOUS",
                details={"policy_id": policy_id, "as_of": day.isoformat()},
            )
        best.append(max(group, key=lambda document: document.version))

    if len(best) == 1:
        return best[0]
    specificity = max(document.scope.specificity for document in best)
    most_specific = [document for document in best if document.scope.specificity == specificity]
    if len(most_specific) != 1:
        raise PolicyVersionError(
            "POLICY_VERSION_AMBIGUOUS",
            details={
                "as_of": day.isoformat(),
                "policy_ids": sorted(document.policy_id for document in most_specific),
            },
        )
    return most_specific[0]


def find_version(
    documents: Sequence[PolicyDocument], *, policy_id: str, version: int
) -> PolicyDocument:
    """Load one immutable version for replay; never selects by the current date."""
    for document in documents:
        if document.policy_id == policy_id and document.version == version:
            return document
    raise PolicyVersionError(
        "POLICY_VERSION_NOT_FOUND",
        details={"policy_id": policy_id, "version": version},
    )


def validate_catalogue(documents: Sequence[PolicyDocument]) -> None:
    """Validate version uniqueness and explicit effective-range overlap."""
    seen: set[tuple[str, int]] = set()
    by_policy: dict[str, list[PolicyDocument]] = {}
    for document in documents:
        key = (document.policy_id, document.version)
        if key in seen:
            raise PolicyVersionError(
                "POLICY_VERSION_AMBIGUOUS",
                details={"policy_id": document.policy_id, "version": document.version},
            )
        seen.add(key)
        by_policy.setdefault(document.policy_id, []).append(document)

    for policy_id, group in by_policy.items():
        ordered = sorted(group, key=lambda document: document.version)
        previous: PolicyDocument | None = None
        for document in ordered:
            if previous is not None:
                if document.effective_from < previous.effective_from:
                    raise PolicyVersionError(
                        "POLICY_VERSION_AMBIGUOUS",
                        details={
                            "policy_id": policy_id,
                            "reason": "effective_from decreases with version",
                        },
                    )
                if (
                    previous.effective_to is not None
                    and document.effective_from < previous.effective_to
                ):
                    raise PolicyVersionError(
                        "POLICY_VERSION_AMBIGUOUS",
                        details={
                            "policy_id": policy_id,
                            "reason": "explicit effective ranges overlap",
                            "previous_version": previous.version,
                            "version": document.version,
                        },
                    )
            previous = document
