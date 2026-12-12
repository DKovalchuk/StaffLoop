"""Pre-rule SoD and delegation resolver (SPEC/15 section 8).

The resolver is a fixed, non-recursive walk over the fallback chain
``manager → manager.manager → director → owner``. It never lets the requester approve their
own request, substitutes an effective delegate for an inactive or absent approver, and fails
closed when no non-self approver exists. It is pure data in, facts out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Final

from staffloop.domain.policy.errors import PolicyValidationError

_MAX_DELEGATION_DEPTH: Final = 2


class ResolvedBy(StrEnum):
    DIRECT = "direct"
    DELEGATION = "delegation"
    FALLBACK = "fallback"


@dataclass(frozen=True, slots=True)
class Person:
    """An approver projection: employee (or owner user) with role and manager link."""

    id: str
    role: str
    manager_id: str | None = None
    active: bool = True
    on_leave: bool = False

    def __post_init__(self) -> None:
        if not self.id:
            raise PolicyValidationError("approval.person.invalid_id")
        if self.role not in {"employee", "manager", "director", "hr", "accountant", "owner"}:
            raise PolicyValidationError("approval.person.invalid_role", details={"role": self.role})

    @property
    def available(self) -> bool:
        return self.active and not self.on_leave


@dataclass(frozen=True, slots=True)
class Delegation:
    """An effective-dated delegation scope."""

    from_id: str
    to_id: str
    effective_from: date
    absence_types: frozenset[str] = field(default_factory=frozenset)
    effective_to: date | None = None
    active: bool = True
    roles: frozenset[str] = field(default_factory=frozenset)
    org_unit_ids: frozenset[str] = field(default_factory=frozenset)
    reason_code: str | None = None

    def covers(
        self,
        *,
        on_date: date,
        absence_type: str,
        role: str,
        org_unit_id: str,
    ) -> bool:
        if not self.active:
            return False
        if on_date < self.effective_from:
            return False
        if self.effective_to is not None and on_date >= self.effective_to:
            return False
        if (
            self.absence_types
            and "*" not in self.absence_types
            and absence_type not in self.absence_types
        ):
            return False
        if self.roles and role not in self.roles:
            return False
        return not (self.org_unit_ids and org_unit_id not in self.org_unit_ids)


@dataclass(frozen=True, slots=True)
class Requester:
    employee_id: str
    role: str
    manager_id: str | None = None
    org_unit_id: str = ""

    def __post_init__(self) -> None:
        if self.role not in {"employee", "manager", "director", "hr", "accountant", "owner"}:
            raise PolicyValidationError(
                "approval.requester.invalid_role", details={"role": self.role}
            )


@dataclass(frozen=True, slots=True)
class ChainLink:
    employee_id: str
    role: str
    delegated_from: str | None = None


@dataclass(frozen=True, slots=True)
class DelegationFacts:
    active: bool = False
    to_employee_id: str | None = None
    depth: int = 0


@dataclass(frozen=True, slots=True)
class ApprovalChain:
    links: tuple[ChainLink, ...]
    resolved_by: ResolvedBy
    delegation: DelegationFacts
    is_self: bool = False

    @property
    def employee_ids(self) -> tuple[str, ...]:
        return tuple(link.employee_id for link in self.links)

    @property
    def current_approver_id(self) -> str | None:
        return self.links[0].employee_id if self.links else None

    def __post_init__(self) -> None:
        if not self.links:
            raise PolicyValidationError("approval.chain.empty")
        identifiers = self.employee_ids
        if len(set(identifiers)) != len(identifiers):
            raise PolicyValidationError("approval.chain.duplicate")
        if self.delegation.depth > _MAX_DELEGATION_DEPTH:
            raise PolicyValidationError("approval.chain.depth_exceeded")


class ApprovalResolutionError(PolicyValidationError):
    """No non-self approver could be resolved; the engine rejects the request."""

    code = "NO_NON_SELF_APPROVER"


def _effective_delegation(
    delegations: Sequence[Delegation],
    *,
    from_id: str,
    on_date: date,
    absence_type: str,
    role: str,
    org_unit_id: str,
) -> Delegation | None:
    eligible = [
        delegation
        for delegation in delegations
        if delegation.from_id == from_id
        and delegation.covers(
            on_date=on_date,
            absence_type=absence_type,
            role=role,
            org_unit_id=org_unit_id,
        )
    ]
    if not eligible:
        return None
    targets = {delegation.to_id for delegation in eligible}
    if len(targets) > 1:
        raise ApprovalResolutionError(
            "DELEGATION_AMBIGUOUS",
            details={"from": from_id, "targets": sorted(targets)},
        )
    return max(eligible, key=lambda delegation: delegation.effective_from)


def _resolve_target(
    target: Person,
    *,
    requester_id: str,
    people: Mapping[str, Person],
    delegations: Sequence[Delegation],
    on_date: date,
    absence_type: str,
    org_unit_id: str,
) -> tuple[Person | None, int, str | None]:
    """Follow at most two delegation hops for an unavailable approver."""
    current = target
    depth = 0
    delegated_from: str | None = None
    while not current.available:
        delegation = _effective_delegation(
            delegations,
            from_id=current.id,
            on_date=on_date,
            absence_type=absence_type,
            role=current.role,
            org_unit_id=org_unit_id,
        )
        if delegation is None or depth >= _MAX_DELEGATION_DEPTH:
            return None, depth, delegated_from
        replacement = people.get(delegation.to_id)
        if replacement is None or replacement.id == requester_id:
            return None, depth, delegated_from
        delegated_from = delegated_from or current.id
        current = replacement
        depth += 1
    return current, depth, delegated_from


def resolve_approval_chain(
    requester: Requester,
    *,
    absence_type: str,
    on_date: date,
    people: Mapping[str, Person],
    delegations: Sequence[Delegation] = (),
    director_id: str | None = None,
    owner_id: str | None = None,
) -> ApprovalChain:
    """Resolve the ordered non-self approver chain before policy rules run."""
    if requester.role == "owner":
        # The owner is the top of the fallback chain: no non-self approver exists.
        raise ApprovalResolutionError(
            "NO_NON_SELF_APPROVER",
            details={"requester": requester.employee_id, "absence_type": absence_type},
        )

    candidates: list[str] = []
    if requester.role in {"employee", "manager"} and requester.manager_id:
        manager = people.get(requester.manager_id)
        candidates.append(requester.manager_id)
        if manager is not None and manager.manager_id:
            candidates.append(manager.manager_id)
    if director_id:
        candidates.append(director_id)
    if owner_id:
        candidates.append(owner_id)

    links: list[ChainLink] = []
    used: set[str] = set()
    delegation_used = False
    fallback_used = False
    delegation_depth = 0
    delegation_target: str | None = None

    for candidate_id in candidates:
        if candidate_id == requester.employee_id or candidate_id in used:
            continue
        person = people.get(candidate_id)
        if person is None:
            fallback_used = True
            continue
        selected: Person | None = person
        delegated_from: str | None = None
        if not person.available:
            selected, depth, delegated_from = _resolve_target(
                person,
                requester_id=requester.employee_id,
                people=people,
                delegations=delegations,
                on_date=on_date,
                absence_type=absence_type,
                org_unit_id=requester.org_unit_id,
            )
            if selected is None:
                fallback_used = True
                continue
            delegation_used = True
            delegation_depth = max(delegation_depth, depth)
            delegation_target = selected.id
        if selected is None:  # pragma: no cover - keeps the flow analysis explicit
            fallback_used = True
            continue
        if selected.id == requester.employee_id or selected.id in used:
            continue
        used.add(selected.id)
        links.append(
            ChainLink(
                employee_id=selected.id,
                role=selected.role,
                delegated_from=delegated_from,
            )
        )

    if not links:
        raise ApprovalResolutionError(
            "NO_NON_SELF_APPROVER",
            details={"requester": requester.employee_id, "absence_type": absence_type},
        )
    if delegation_used:
        resolved_by = ResolvedBy.DELEGATION
    elif fallback_used:
        resolved_by = ResolvedBy.FALLBACK
    else:
        resolved_by = ResolvedBy.DIRECT
    return ApprovalChain(
        links=tuple(links),
        resolved_by=resolved_by,
        delegation=DelegationFacts(
            active=delegation_used,
            to_employee_id=delegation_target,
            depth=delegation_depth,
        ),
        is_self=False,
    )


def default_required_role(requester: Requester) -> str:
    """Default approval level from the requester's position (SPEC/15 section 8.5)."""
    if requester.role in {"hr"}:
        return "director"
    if requester.role in {"director", "owner"}:
        return "owner"
    return "manager"


def select_approver(chain: ApprovalChain, required_role: str) -> str | None:
    """Walk the chain to the level required by the policy outcome."""
    if required_role == "none":
        return None
    if required_role == "manager":
        return chain.links[0].employee_id
    for link in chain.links:
        if link.role == required_role:
            return link.employee_id
    if required_role == "director":
        # A director-level decision without an available director falls back to the owner.
        for link in chain.links:
            if link.role == "owner":
                return link.employee_id
    return None
