"""Ordered scorecard criteria and the blind-scorecard content hash.

The five criteria are the Tier-0 interview form (SPEC/05_UI F-12: five competency ratings).
The four keys used by the demo seed are canonical; ``problem_solving`` completes the required
five-criterion shape of ``SPEC/04_API.yaml`` ``InterviewContext.criteria``. The list is
code-owned, not configurable in Tier-0, so a scorecard key cannot drift silently.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal

from staffloop.domain.shared.errors import InvariantViolation


@dataclass(frozen=True, slots=True)
class ScorecardCriterion:
    key: str
    label_key: str
    max_score: int = 5
    weight: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        if self.max_score != 5:
            raise InvariantViolation("scorecard.criterion.max_score.invalid")

    def to_payload(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label_key": self.label_key,
            "max_score": self.max_score,
            "weight": float(self.weight) if self.weight != Decimal("1") else 1,
        }


SCORECARD_CRITERIA: tuple[ScorecardCriterion, ...] = (
    ScorecardCriterion("dossier_accuracy", "hiring.scorecard.criterion.dossier_accuracy"),
    ScorecardCriterion("client_communication", "hiring.scorecard.criterion.client_communication"),
    ScorecardCriterion("tooling", "hiring.scorecard.criterion.tooling"),
    ScorecardCriterion("autonomy", "hiring.scorecard.criterion.autonomy"),
    ScorecardCriterion("problem_solving", "hiring.scorecard.criterion.problem_solving"),
)
CRITERION_KEYS = frozenset(criterion.key for criterion in SCORECARD_CRITERIA)


def criteria_payload() -> list[dict[str, object]]:
    return [criterion.to_payload() for criterion in SCORECARD_CRITERIA]


def scorecard_content_hash(
    *,
    interview_id: object,
    interviewer_user_id: object,
    recommendation: str,
    ratings: dict[str, int],
    strengths: str | None,
    concerns: str | None,
    summary: str,
) -> str:
    """SHA-256 over the canonical submitted content (stable across replays)."""
    material = {
        "interview_id": str(interview_id),
        "interviewer_user_id": str(interviewer_user_id),
        "recommendation": recommendation,
        "ratings": {key: values for key, values in sorted(ratings.items())},
        "strengths": strengths,
        "concerns": concerns,
        "summary": summary,
    }
    canonical = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
