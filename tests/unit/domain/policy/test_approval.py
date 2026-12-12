"""SoD and delegation approver resolution (SPEC/15 section 8, §8.7 golden vectors)."""

from __future__ import annotations

from datetime import date

import pytest

from staffloop.domain.policy.approval import (
    ApprovalResolutionError,
    Delegation,
    Person,
    Requester,
    ResolvedBy,
    default_required_role,
    resolve_approval_chain,
    select_approver,
)

pytestmark = pytest.mark.unit

ON_DATE = date(2026, 3, 16)

PEOPLE = {
    "EMP-0001": Person(id="EMP-0001", role="director"),
    "EMP-0002": Person(id="EMP-0002", role="hr", manager_id="EMP-0001"),
    "EMP-0003": Person(id="EMP-0003", role="manager", manager_id="EMP-0001"),
    "EMP-0004": Person(id="EMP-0004", role="manager", manager_id="EMP-0001"),
    "EMP-0005": Person(id="EMP-0005", role="employee", manager_id="EMP-0004"),
    "OWNER": Person(id="OWNER", role="owner"),
}

DIRECTOR_ID = "EMP-0001"
OWNER_ID = "OWNER"


def _requester(
    employee_id: str,
    *,
    manager_id: str | None = None,
    org_unit_id: str = "DOCS",
) -> Requester:
    person = PEOPLE[employee_id]
    return Requester(
        employee_id=employee_id,
        role=person.role,
        manager_id=manager_id if manager_id is not None else person.manager_id,
        org_unit_id=org_unit_id,
    )


def _resolve(
    employee_id: str,
    *,
    absence_type: str = "annual",
    on_date: date = ON_DATE,
    people: dict[str, Person] | None = None,
    delegations: tuple[Delegation, ...] = (),
    org_unit_id: str = "DOCS",
):
    return resolve_approval_chain(
        _requester(employee_id, org_unit_id=org_unit_id),
        absence_type=absence_type,
        on_date=on_date,
        people=people or PEOPLE,
        delegations=delegations,
        director_id=DIRECTOR_ID,
        owner_id=OWNER_ID,
    )


def test_regular_employee_chain_is_manager_then_director_then_owner() -> None:
    chain = _resolve("EMP-0005")

    assert chain.employee_ids == ("EMP-0004", "EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DIRECT
    assert chain.is_self is False
    assert chain.delegation.active is False


def test_a_managers_own_request_starts_at_the_director() -> None:
    chain = _resolve("EMP-0004")

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DIRECT


def test_a_directors_own_request_routes_to_the_owner() -> None:
    chain = _resolve("EMP-0001")

    assert chain.employee_ids == ("OWNER",)
    assert chain.resolved_by is ResolvedBy.DIRECT


def test_an_hr_request_routes_to_the_director() -> None:
    chain = _resolve("EMP-0002")

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DIRECT


def test_an_absent_manager_is_replaced_by_the_effective_delegate() -> None:
    people = dict(PEOPLE)
    people["EMP-0004"] = Person(id="EMP-0004", role="manager", manager_id="EMP-0001", on_leave=True)
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )

    chain = _resolve("EMP-0005", people=people, delegations=(delegation,))

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DELEGATION
    assert chain.delegation.active is True
    assert chain.delegation.to_employee_id == "EMP-0001"
    assert chain.delegation.depth == 1
    assert chain.links[0].delegated_from == "EMP-0004"


def test_a_disabled_director_falls_back_to_the_owner() -> None:
    people = dict(PEOPLE)
    people["EMP-0001"] = Person(id="EMP-0001", role="director", active=False)

    chain = _resolve("EMP-0005", people=people)

    assert chain.employee_ids == ("EMP-0004", "OWNER")
    assert chain.resolved_by is ResolvedBy.FALLBACK


def test_an_expired_or_out_of_scope_delegation_is_not_used() -> None:
    people = dict(PEOPLE)
    people["EMP-0004"] = Person(id="EMP-0004", role="manager", manager_id="EMP-0001", active=False)
    expired = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2025, 1, 1),
        effective_to=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )
    wrong_type = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"sick"}),
    )

    chain = _resolve("EMP-0005", people=people, delegations=(expired, wrong_type))

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.FALLBACK


def test_a_delegate_cannot_be_the_requester() -> None:
    people = dict(PEOPLE)
    people["EMP-0004"] = Person(id="EMP-0004", role="manager", manager_id="EMP-0001", active=False)
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0005",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )

    chain = _resolve("EMP-0005", people=people, delegations=(delegation,))

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.FALLBACK


def test_no_non_self_approver_is_rejected() -> None:
    requester = Requester(employee_id="OWNER", role="owner")

    with pytest.raises(ApprovalResolutionError) as error:
        resolve_approval_chain(
            requester,
            absence_type="annual",
            on_date=ON_DATE,
            people=PEOPLE,
            director_id=DIRECTOR_ID,
            owner_id=OWNER_ID,
        )

    assert error.value.code == "NO_NON_SELF_APPROVER"


def test_delegation_chain_depth_is_bounded() -> None:
    people = dict(PEOPLE)
    people["EMP-0004"] = Person(id="EMP-0004", role="manager", manager_id="EMP-0001", active=False)
    people["EMP-0006"] = Person(id="EMP-0006", role="manager", active=False)
    people["EMP-0007"] = Person(id="EMP-0007", role="manager", active=False)
    first = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0006",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )
    second = Delegation(
        from_id="EMP-0006",
        to_id="EMP-0007",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )
    third = Delegation(
        from_id="EMP-0007",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )

    chain = _resolve("EMP-0005", people=people, delegations=(first, second, third))

    # Two hops are followed; the third is beyond the depth limit, so the manager link is
    # skipped and the fallback chain (director, owner) is used.
    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.delegation.depth == 0
    assert chain.resolved_by is ResolvedBy.FALLBACK


@pytest.mark.parametrize(
    ("required_role", "expected"),
    [
        ("none", None),
        ("manager", "EMP-0004"),
        ("director", "EMP-0001"),
        ("owner", "OWNER"),
    ],
)
def test_select_approver_walks_to_the_outcome_level(
    required_role: str, expected: str | None
) -> None:
    chain = _resolve("EMP-0005")

    assert select_approver(chain, required_role) == expected


def test_a_director_level_decision_falls_back_to_the_last_link() -> None:
    people = dict(PEOPLE)
    people["EMP-0001"] = Person(id="EMP-0001", role="director", active=False)
    chain = _resolve("EMP-0005", people=people)

    assert select_approver(chain, "director") == "OWNER"


@pytest.mark.parametrize(
    ("role", "expected"),
    [("employee", "manager"), ("manager", "manager"), ("hr", "director"), ("director", "owner")],
)
def test_default_required_role_follows_the_position(role: str, expected: str) -> None:
    requester = Requester(employee_id="EMP-0009", role=role)

    assert default_required_role(requester) == expected


def _absent_manager_people() -> dict[str, Person]:
    people = dict(PEOPLE)
    people["EMP-0004"] = Person(id="EMP-0004", role="manager", manager_id="EMP-0001", active=False)
    return people


def test_a_delegation_outside_its_role_scope_is_not_used() -> None:
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
        roles=frozenset({"director"}),
    )

    chain = _resolve("EMP-0005", people=_absent_manager_people(), delegations=(delegation,))

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.FALLBACK


def test_a_delegation_outside_its_org_unit_scope_is_not_used() -> None:
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
        org_unit_ids=frozenset({"HRADM"}),
    )

    chain = _resolve(
        "EMP-0005",
        people=_absent_manager_people(),
        delegations=(delegation,),
        org_unit_id="DOCS",
    )

    assert chain.resolved_by is ResolvedBy.FALLBACK


def test_a_delegation_inside_its_role_and_org_scope_is_used() -> None:
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
        roles=frozenset({"manager"}),
        org_unit_ids=frozenset({"DOCS"}),
    )

    chain = _resolve(
        "EMP-0005",
        people=_absent_manager_people(),
        delegations=(delegation,),
        org_unit_id="DOCS",
    )

    assert chain.employee_ids == ("EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DELEGATION


def test_two_delegations_to_different_targets_are_ambiguous() -> None:
    first = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )
    second = Delegation(
        from_id="EMP-0004",
        to_id="OWNER",
        effective_from=date(2026, 2, 1),
        absence_types=frozenset({"annual"}),
    )

    with pytest.raises(ApprovalResolutionError) as error:
        _resolve(
            "EMP-0005",
            people=_absent_manager_people(),
            delegations=(first, second),
        )

    assert error.value.code == "DELEGATION_AMBIGUOUS"


def test_an_available_approver_approves_directly_despite_a_delegation() -> None:
    delegation = Delegation(
        from_id="EMP-0004",
        to_id="EMP-0001",
        effective_from=date(2026, 1, 1),
        absence_types=frozenset({"annual"}),
    )

    chain = _resolve("EMP-0005", delegations=(delegation,))

    assert chain.employee_ids == ("EMP-0004", "EMP-0001", "OWNER")
    assert chain.resolved_by is ResolvedBy.DIRECT


def test_an_owner_level_decision_without_an_owner_returns_none() -> None:
    from staffloop.domain.policy.approval import (
        ApprovalChain,
        ChainLink,
        DelegationFacts,
    )

    chain = ApprovalChain(
        links=(
            ChainLink(employee_id="EMP-0004", role="manager"),
            ChainLink(employee_id="EMP-0001", role="director"),
        ),
        resolved_by=ResolvedBy.DIRECT,
        delegation=DelegationFacts(),
    )

    assert select_approver(chain, "owner") is None
