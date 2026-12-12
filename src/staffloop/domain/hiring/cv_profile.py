"""Cited candidate CV profile (SPEC/02 Candidate.cv_parsed, SPEC/04 CvProfile).

The profile is a draft: every extracted field may carry a citation into the source CV
document, and the profile always requires human review. A profile without citations is the
manual/offline fallback and is stored as-is; the domain never fabricates a citation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from staffloop.domain.shared.errors import InvariantViolation

_FIELD_PATH = re.compile(r"^[a-z][a-z0-9_]*(\[[0-9]+\])?(\.[a-z][a-z0-9_]*(\[[0-9]+\])?)*$")


def _confidence(value: object) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise InvariantViolation("cv_profile.citation.confidence.invalid") from error
    if not parsed.is_finite() or parsed < 0 or parsed > 1:
        raise InvariantViolation("cv_profile.citation.confidence.invalid")
    return parsed


@dataclass(frozen=True, slots=True, kw_only=True)
class Citation:
    """One statement-to-source link inside the CV document."""

    field: str
    quote: str
    page: int | None = None
    confidence: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        if not isinstance(self.field, str) or not _FIELD_PATH.match(self.field):
            raise InvariantViolation(
                "cv_profile.citation.field.invalid", details={"field": str(self.field)}
            )
        if not isinstance(self.quote, str) or not self.quote.strip():
            raise InvariantViolation("cv_profile.citation.quote.required")
        if len(self.quote) > 500:
            raise InvariantViolation("cv_profile.citation.quote.too_long")
        if self.page is not None and (not isinstance(self.page, int) or self.page < 1):
            raise InvariantViolation("cv_profile.citation.page.invalid")
        object.__setattr__(self, "confidence", _confidence(self.confidence))

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "field": self.field,
            "quote": self.quote,
            "confidence": float(self.confidence),
        }
        if self.page is not None:
            payload["page"] = self.page
        return payload


@dataclass(frozen=True, slots=True, kw_only=True)
class CvProfile:
    """Structured candidate profile; ``requires_human_review`` is always true."""

    summary: str = ""
    skills: tuple[str, ...] = ()
    experience: tuple[dict[str, Any], ...] = ()
    education: tuple[dict[str, Any], ...] = ()
    languages: tuple[str, ...] = ()
    citations: tuple[Citation, ...] = ()
    requires_human_review: bool = True

    def __post_init__(self) -> None:
        if len(self.summary) > 3000:
            raise InvariantViolation("cv_profile.summary.too_long")
        if not self.requires_human_review:
            raise InvariantViolation("cv_profile.human_review.required")
        if any(not skill.strip() for skill in self.skills):
            raise InvariantViolation("cv_profile.skills.empty")
        seen: set[tuple[str, int | None]] = set()
        for citation in self.citations:
            key = (citation.field, citation.page)
            if key in seen:
                raise InvariantViolation(
                    "cv_profile.citation.duplicate", details={"field": citation.field}
                )
            seen.add(key)
        # Defensive copies: a frozen value object must not expose mutable mappings it owns.
        object.__setattr__(self, "experience", tuple(dict(item) for item in self.experience))
        object.__setattr__(self, "education", tuple(dict(item) for item in self.education))

    @property
    def is_manual(self) -> bool:
        """True when the profile was entered without a parser and has no citations."""
        return not self.citations

    @property
    def cited_fields(self) -> tuple[str, ...]:
        return tuple(citation.field for citation in self.citations)

    def to_payload(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "skills": list(self.skills),
            "experience": [dict(item) for item in self.experience],
            "education": [dict(item) for item in self.education],
            "languages": list(self.languages),
            "citations": [citation.to_payload() for citation in self.citations],
            "requires_human_review": True,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> CvProfile:
        """Rebuild a profile from stored JSON; unknown keys are rejected by validation."""
        if not isinstance(payload, dict):
            raise InvariantViolation("cv_profile.payload.invalid")
        citations = tuple(
            Citation(
                field=str(item["field"]),
                quote=str(item["quote"]),
                page=item.get("page"),
                confidence=item.get("confidence", Decimal("1")),
            )
            for item in payload.get("citations", ())
            if isinstance(item, dict) and item.get("field") and item.get("quote")
        )
        return cls(
            summary=str(payload.get("summary", "")),
            skills=tuple(str(item) for item in payload.get("skills", ())),
            experience=tuple(
                dict(item) for item in payload.get("experience", ()) if isinstance(item, dict)
            ),
            education=tuple(
                dict(item) for item in payload.get("education", ()) if isinstance(item, dict)
            ),
            languages=tuple(str(item) for item in payload.get("languages", ())),
            citations=citations,
            requires_human_review=True,
        )
