"""Idempotent demo seed and demo reset.

The seed is a bootstrap fixture, not a business use case: it writes reference rows and
personas through table definitions, never through repositories, and it does not emit domain
events or audit entries. Business operations still go through aggregates and use cases.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from staffloop.bootstrap.seed.absences import (
    ACCRUAL_RULE_TYPES,
    absence_type_rows,
    accrual_rule_rows,
    delegation_rule_rows,
)
from staffloop.bootstrap.seed.catalogues import (
    AUTH_PROVIDERS,
    LABELS,
    LOCALES,
    PERMISSIONS,
    REFERENCE_NAMESPACES,
    ROLE_SEEDS,
    SEED_VERSION,
    assert_catalogue_is_consistent,
)
from staffloop.bootstrap.seed.documents import (
    MATERNITY_DOCUMENT_ID,
    MATERNITY_TEMPLATE_ID,
    maternity_document_row,
    maternity_template_row,
)
from staffloop.bootstrap.seed.employment import (
    CONTRACTS,
    EMPLOYEES,
    POSITIONS,
    UNIT_MANAGERS,
    WORK_SCHEDULES,
    contract_id,
    contract_rows,
    employee_id,
    employee_rows,
    position_id,
    position_rows,
    work_schedule_id,
    work_schedule_rows,
)
from staffloop.bootstrap.seed.hiring import (
    REQUISITION_ID,
    candidate_id,
    candidate_rows,
    interview_id,
    interview_row,
    requisition_row,
    scorecard_id,
    scorecard_rows,
)
from staffloop.bootstrap.seed.leave import (
    blackout_period_rows,
    coverage_requirement_rows,
    leave_balance_rows,
)
from staffloop.bootstrap.seed.leave_absences import leave_absence_rows
from staffloop.bootstrap.seed.offboarding import (
    compensation_rule_rows,
    lifecycle_task_rows,
    notice_rule_rows,
    offboarding_case_row,
)
from staffloop.bootstrap.seed.personas import (
    ASSIGNMENTS,
    AUTH_IDENTITIES,
    DEMO_STATE,
    ORG_ID,
    ORG_UNITS,
    ORGANIZATION,
    PEOPLE_ROWS,
    ROLE_IDS,
    USERS,
    USERS_ROWS,
)
from staffloop.bootstrap.seed.requests import (
    approval_id,
    approval_rows,
    policy_row,
    policy_rule_rows,
    request_id,
    request_rows,
)
from staffloop.bootstrap.settings import Settings
from staffloop.infrastructure.db.tables.absences import (
    absence_types,
    absences,
    accrual_rules,
    leave_balances,
)
from staffloop.infrastructure.db.tables.administration import (
    locales,
    permissions,
    reference_labels,
    reference_namespaces,
    role_permissions,
    roles,
    user_role_assignments,
)
from staffloop.infrastructure.db.tables.documents import document_templates, documents
from staffloop.infrastructure.db.tables.hiring import (
    candidates,
    interviews,
    requisitions,
    scorecards,
)
from staffloop.infrastructure.db.tables.identity_access import (
    auth_identities,
    auth_providers,
    delegation_rules,
    org_units,
    organizations,
    people,
    users,
)
from staffloop.infrastructure.db.tables.lifecycle import (
    compensation_rules,
    lifecycle_tasks,
    notice_rules,
    offboarding_cases,
)
from staffloop.infrastructure.db.tables.people import (
    employees,
    employment_contracts,
    positions,
    work_schedules,
)
from staffloop.infrastructure.db.tables.platform import demo_state
from staffloop.infrastructure.db.tables.requests import (
    approval_policies,
    approvals,
    policy_rules,
    requests,
)
from staffloop.infrastructure.db.tables.scheduling import blackout_periods, coverage_requirements

# Migration 0002 owns these lookup/dictionary rows. Demo reset truncates demo data, not the
# schema's system catalogues; reseeding only the eight labelled namespaces would leave
# delegation, document and payroll lookups empty.
PRESERVED_SYSTEM_TABLES = frozenset(
    {
        "alembic_version",
        "locales",
        "auth_providers",
        "reference_namespaces",
        "delegation_scopes",
        "delegation_reasons",
        "document_families",
        "document_order_types",
        "export_kinds",
        "pay_codes",
    }
)


@dataclass(frozen=True, slots=True)
class SeedContext:
    """Resolved ids for a seed run: an upgraded database may not use the seed literals."""

    organization_id: UUID
    unit_ids: Mapping[str, UUID]
    unit_ids_by_id: Mapping[UUID, str]
    person_ids: Mapping[int, UUID]


@dataclass(frozen=True, slots=True)
class EmploymentContext:
    """Resolved employee ids consumed by the leave-balance slice."""

    employee_ids: Mapping[int, UUID]


@dataclass(frozen=True, slots=True)
class SeedReport:
    """Rows written by one seed run; counts are deterministic constants."""

    version: str
    organizations: int
    org_units: int
    work_schedules: int
    positions: int
    employees: int
    employment_contracts: int
    leave_balances: int
    coverage_requirements: int
    blackout_periods: int
    approval_policies: int
    requests: int
    approvals: int
    document_templates: int
    documents: int
    absences: int
    requisitions: int
    candidates: int
    interviews: int
    scorecards: int
    notice_rules: int
    compensation_rules: int
    offboarding_cases: int
    lifecycle_tasks: int
    people: int
    users: int
    auth_identities: int
    absence_types: int
    accrual_rules: int
    delegation_rules: int
    roles: int
    permissions: int
    role_permissions: int
    locales: int
    auth_providers: int
    reference_namespaces: int
    reference_labels: int
    assignments: int
    demo_state: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class DemoResetForbidden(RuntimeError):
    """Demo reset is only available in demo mode outside production."""


def ensure_demo_reset_allowed(settings: Settings) -> None:
    """Guard the destructive reset; callers must fail closed."""
    if not settings.demo_mode or settings.is_prod:
        raise DemoResetForbidden("demo reset requires DEMO_MODE=1 and a non-production env")


def _upsert(
    connection: Connection,
    table: sa.Table,
    rows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    key_columns: list[str],
) -> None:
    if not rows:
        return
    statement = pg_insert(table).values(list(rows))
    updatable = [
        column.name
        for column in table.columns
        if column.name not in key_columns and column.name != "created_at"
    ]
    if not updatable:
        connection.execute(statement.on_conflict_do_nothing(index_elements=key_columns))
        return
    values: dict[str, Any] = {name: getattr(statement.excluded, name) for name in updatable}
    if "updated_at" in table.c:
        values["updated_at"] = func.now()
    connection.execute(statement.on_conflict_do_update(index_elements=key_columns, set_=values))


def _seed_reference_catalogue(connection: Connection) -> None:
    _upsert(connection, locales, LOCALES, ["code"])
    _upsert(connection, auth_providers, AUTH_PROVIDERS, ["code"])
    _upsert(connection, reference_namespaces, REFERENCE_NAMESPACES, ["code"])
    _upsert(connection, permissions, PERMISSIONS, ["code"])


def _seed_organization(connection: Connection) -> SeedContext:
    existing_org = connection.execute(
        select(organizations.c.id).where(organizations.c.code == ORGANIZATION["code"])
    ).scalar_one_or_none()
    organization_id: UUID = existing_org if existing_org is not None else ORG_ID
    _upsert(
        connection,
        organizations,
        [{**ORGANIZATION, "id": organization_id}],
        ["id"],
    )

    existing_units = {
        row.code: row.id
        for row in connection.execute(
            select(org_units.c.id, org_units.c.code).where(
                org_units.c.organization_id == organization_id
            )
        )
    }
    unit_ids: dict[str, UUID] = {}
    unit_ids_by_id: dict[UUID, str] = {}
    for row in ORG_UNITS:
        code = str(row["code"])
        unit_id = cast(UUID, row["id"])
        unit_ids[code] = existing_units.get(code, unit_id)
        unit_ids_by_id[unit_id] = code

    paths: dict[str, str] = {}
    unit_rows: list[dict[str, Any]] = []
    for row in ORG_UNITS:
        code = str(row["code"])
        unit_id = unit_ids[code]
        parent_value = cast(UUID | None, row["parent_id"])
        parent_code = unit_ids_by_id.get(parent_value) if parent_value is not None else None
        parent_id = unit_ids[parent_code] if parent_code is not None else None
        path = f"/{unit_id}/" if parent_id is None else f"{paths[cast(str, parent_code)]}{unit_id}/"
        paths[code] = path
        unit_rows.append(
            {
                **row,
                "id": unit_id,
                "organization_id": organization_id,
                "parent_id": parent_id,
                "path": path,
            }
        )
    _upsert(connection, org_units, unit_rows, ["id"])

    existing_people = {
        str(row.email).lower(): row.id
        for row in connection.execute(
            select(people.c.id, people.c.email).where(
                people.c.organization_id == organization_id,
                people.c.email.is_not(None),
            )
        )
    }
    person_ids: dict[int, UUID] = {}
    for index, row in enumerate(PEOPLE_ROWS, start=1):
        email = str(row["email"]).lower()
        person_ids[index] = existing_people.get(email, cast(UUID, row["id"]))
    people_rows = [
        {**row, "id": person_ids[index], "organization_id": organization_id}
        for index, row in enumerate(PEOPLE_ROWS, start=1)
    ]
    _upsert(connection, people, people_rows, ["id"])
    return SeedContext(
        organization_id=organization_id,
        unit_ids=unit_ids,
        unit_ids_by_id=unit_ids_by_id,
        person_ids=person_ids,
    )


def _seed_absence_data(connection: Connection, context: SeedContext) -> dict[str, UUID]:
    existing_types = {
        row.code: row.id
        for row in connection.execute(
            select(absence_types.c.id, absence_types.c.code).where(
                absence_types.c.organization_id == context.organization_id
            )
        )
    }
    type_rows = absence_type_rows(context.organization_id)
    for row in type_rows:
        row["id"] = existing_types.get(str(row["code"]), row["id"])
    _upsert(connection, absence_types, type_rows, ["id"])

    existing_rules = {
        row.code: row.id
        for row in connection.execute(
            select(accrual_rules.c.id, accrual_rules.c.code).where(
                accrual_rules.c.organization_id == context.organization_id
            )
        )
    }
    rule_rows = accrual_rule_rows(context.organization_id)
    for row in rule_rows:
        row["id"] = existing_rules.get(str(row["code"]), row["id"])
    # Accrual rows reference deterministic type ids; remap to resolved type ids.
    type_id_by_code = {str(row["code"]): row["id"] for row in type_rows}
    for row in rule_rows:
        type_code = ACCRUAL_RULE_TYPES[str(row["code"])].value
        row["absence_type_id"] = type_id_by_code[type_code]
    _upsert(connection, accrual_rules, rule_rows, ["id"])
    return {str(row["code"]): row["id"] for row in type_rows}


def _seed_delegation(
    connection: Connection, context: SeedContext, user_ids: dict[int, sa.Uuid]
) -> None:
    _upsert(
        connection,
        delegation_rules,
        delegation_rule_rows(context.organization_id, cast(dict[int, UUID], user_ids)),
        ["id"],
    )


def _seed_work_schedules(connection: Connection, context: SeedContext) -> dict[int, UUID]:
    existing = {
        str(row.code): row.id
        for row in connection.execute(
            select(work_schedules.c.id, work_schedules.c.code).where(
                work_schedules.c.organization_id == context.organization_id
            )
        )
    }
    ids = {
        schedule.index: existing.get(schedule.code, work_schedule_id(schedule.index))
        for schedule in WORK_SCHEDULES
    }
    rows = work_schedule_rows(context.organization_id)
    by_code = {str(row["code"]): row for row in rows}
    for schedule in WORK_SCHEDULES:
        by_code[schedule.code]["id"] = ids[schedule.index]
    _upsert(connection, work_schedules, rows, ["id"])
    return ids


def _seed_positions(
    connection: Connection,
    context: SeedContext,
    schedule_ids: Mapping[int, UUID],
) -> dict[int, UUID]:
    existing = {
        str(row.code): row.id
        for row in connection.execute(
            select(positions.c.id, positions.c.code).where(
                positions.c.organization_id == context.organization_id
            )
        )
    }
    ids = {
        position.index: existing.get(position.code, position_id(position.index))
        for position in POSITIONS
    }
    rows = position_rows(
        context.organization_id,
        unit_ids=dict(context.unit_ids),
        schedule_ids=dict(schedule_ids),
    )
    by_code = {str(row["code"]): row for row in rows}
    for position in POSITIONS:
        by_code[position.code]["id"] = ids[position.index]
    _upsert(connection, positions, rows, ["id"])
    return ids


def _seed_employees(
    connection: Connection,
    context: SeedContext,
    schedule_ids: Mapping[int, UUID],
    position_ids: Mapping[int, UUID],
) -> dict[int, UUID]:
    existing = {
        str(row.employee_no): row.id
        for row in connection.execute(
            select(employees.c.id, employees.c.employee_no).where(
                employees.c.organization_id == context.organization_id
            )
        )
    }
    ids = {
        employee.index: existing.get(employee.employee_no, employee_id(employee.index))
        for employee in EMPLOYEES
    }
    rows = employee_rows(
        context.organization_id,
        person_ids=dict(context.person_ids),
        unit_ids=dict(context.unit_ids),
        position_ids=dict(position_ids),
        schedule_ids=dict(schedule_ids),
        employee_ids=dict(ids),
    )
    _upsert(connection, employees, rows, ["id"])
    return ids


def _seed_contracts(
    connection: Connection,
    context: SeedContext,
    employee_ids: Mapping[int, UUID],
) -> dict[int, UUID]:
    existing = {
        str(row.contract_no): row.id
        for row in connection.execute(
            select(employment_contracts.c.id, employment_contracts.c.contract_no).where(
                employment_contracts.c.organization_id == context.organization_id
            )
        )
    }
    ids = {
        contract.index: existing.get(contract.contract_no, contract_id(contract.index))
        for contract in CONTRACTS
    }
    rows = contract_rows(
        context.organization_id,
        employee_ids=dict(employee_ids),
    )
    by_no = {str(row["contract_no"]): row for row in rows}
    for contract in CONTRACTS:
        by_no[contract.contract_no]["id"] = ids[contract.index]
    _upsert(connection, employment_contracts, rows, ["id"])
    return ids


def _seed_employment_pointers(
    connection: Connection,
    context: SeedContext,
    employee_ids: Mapping[int, UUID],
    contract_ids: Mapping[int, UUID],
) -> None:
    current_contract_by_employee = {
        contract.employee_index: contract_ids[contract.index] for contract in CONTRACTS
    }
    for employee in EMPLOYEES:
        connection.execute(
            sa.update(employees)
            .where(employees.c.id == employee_ids[employee.index])
            .values(current_contract_id=current_contract_by_employee[employee.index])
        )
    for unit_code, manager_index in UNIT_MANAGERS.items():
        connection.execute(
            sa.update(org_units)
            .where(org_units.c.id == context.unit_ids[unit_code])
            .values(manager_employee_id=employee_ids[manager_index])
        )


def _seed_employment(connection: Connection, context: SeedContext) -> EmploymentContext:
    schedule_ids = _seed_work_schedules(connection, context)
    position_ids = _seed_positions(connection, context, schedule_ids)
    employee_ids = _seed_employees(connection, context, schedule_ids, position_ids)
    contract_ids = _seed_contracts(connection, context, employee_ids)
    _seed_employment_pointers(connection, context, employee_ids, contract_ids)
    return EmploymentContext(employee_ids=employee_ids)


def _seed_leave_data(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    absence_type_ids: Mapping[str, UUID],
    user_ids: dict[int, sa.Uuid],
) -> None:
    balance_rows = leave_balance_rows(
        context.organization_id,
        employee_ids=dict(employment.employee_ids),
        absence_type_ids=dict(absence_type_ids),
    )
    existing_balances = {
        (row.employee_id, row.absence_type_id, row.period_year): row.id
        for row in connection.execute(
            select(
                leave_balances.c.id,
                leave_balances.c.employee_id,
                leave_balances.c.absence_type_id,
                leave_balances.c.period_year,
            ).where(leave_balances.c.organization_id == context.organization_id)
        )
    }
    for row in balance_rows:
        key = (row["employee_id"], row["absence_type_id"], row["period_year"])
        row["id"] = existing_balances.get(key, row["id"])
    _upsert(connection, leave_balances, balance_rows, ["id"])

    coverage_rows = coverage_requirement_rows(
        context.organization_id,
        unit_ids=dict(context.unit_ids),
    )
    existing_coverage = {
        str(row.code): row.id
        for row in connection.execute(
            select(coverage_requirements.c.id, coverage_requirements.c.code).where(
                coverage_requirements.c.organization_id == context.organization_id
            )
        )
    }
    for row in coverage_rows:
        row["id"] = existing_coverage.get(str(row["code"]), row["id"])
    _upsert(connection, coverage_requirements, coverage_rows, ["id"])

    blackout_rows = blackout_period_rows(
        context.organization_id,
        unit_ids=dict(context.unit_ids),
        user_ids=cast(dict[int, UUID], user_ids),
    )
    existing_blackouts = {
        str(row.code): row.id
        for row in connection.execute(
            select(blackout_periods.c.id, blackout_periods.c.code).where(
                blackout_periods.c.organization_id == context.organization_id
            )
        )
    }
    for row in blackout_rows:
        row["id"] = existing_blackouts.get(str(row["code"]), row["id"])
    _upsert(connection, blackout_periods, blackout_rows, ["id"])


def _seed_requests(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    absence_type_ids: Mapping[str, UUID],
    user_ids: dict[int, sa.Uuid],
) -> dict[int, UUID]:
    existing_policies = {
        (str(row.code), row.version_no): row.id
        for row in connection.execute(
            select(
                approval_policies.c.id,
                approval_policies.c.code,
                approval_policies.c.version_no,
            ).where(approval_policies.c.organization_id == context.organization_id)
        )
    }
    policy = policy_row(context.organization_id)
    policy["id"] = existing_policies.get((policy["code"], policy["version_no"]), policy["id"])
    _upsert(connection, approval_policies, [policy], ["id"])
    _upsert(connection, policy_rules, policy_rule_rows(policy["id"]), ["id"])

    resolved_users = cast(dict[int, UUID], user_ids)
    request_rows_data = request_rows(
        context.organization_id,
        employee_ids=dict(employment.employee_ids),
        user_ids=resolved_users,
        unit_ids=dict(context.unit_ids),
        absence_type_ids=dict(absence_type_ids),
        policy_id=policy["id"],
    )
    existing_requests = {
        str(row.request_no): row.id
        for row in connection.execute(
            select(requests.c.id, requests.c.request_no).where(
                requests.c.organization_id == context.organization_id
            )
        )
    }
    request_ids: dict[int, UUID] = {}
    for index, row in enumerate(request_rows_data, start=1):
        row["id"] = existing_requests.get(str(row["request_no"]), request_id(index))
        request_ids[index] = row["id"]
    _upsert(connection, requests, request_rows_data, ["id"])

    approval_rows_data = approval_rows(resolved_users, request_ids)
    existing_approvals = {
        (row.request_id, row.step_no): row.id
        for row in connection.execute(
            select(approvals.c.id, approvals.c.request_id, approvals.c.step_no)
        )
    }
    for index, row in enumerate(approval_rows_data, start=1):
        row["id"] = existing_approvals.get((row["request_id"], row["step_no"]), approval_id(index))
    _upsert(connection, approvals, approval_rows_data, ["id"])
    return request_ids


def _seed_absences(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    absence_type_ids: Mapping[str, UUID],
    request_ids: dict[int, UUID],
    user_ids: dict[int, sa.Uuid],
    document_id: UUID,
) -> None:
    rows = leave_absence_rows(
        context.organization_id,
        employee_ids=dict(employment.employee_ids),
        absence_type_ids=dict(absence_type_ids),
        request_ids=request_ids,
        user_ids=cast(dict[int, UUID], user_ids),
        document_id=document_id,
    )
    existing = {
        (row.employee_id, row.absence_type_id, row.starts_on): row.id
        for row in connection.execute(
            select(
                absences.c.id,
                absences.c.employee_id,
                absences.c.absence_type_id,
                absences.c.starts_on,
            ).where(absences.c.organization_id == context.organization_id)
        )
    }
    for row in rows:
        key = (row["employee_id"], row["absence_type_id"], row["starts_on"])
        row["id"] = existing.get(key, row["id"])
    _upsert(connection, absences, rows, ["id"])


def _seed_documents(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    request_ids: dict[int, UUID],
) -> tuple[UUID, UUID]:
    template = maternity_template_row(context.organization_id)
    existing_template = connection.execute(
        select(document_templates.c.id).where(
            document_templates.c.organization_id == context.organization_id,
            document_templates.c.family == template["family"],
            document_templates.c.locale == template["locale"],
            document_templates.c.template_version == template["template_version"],
        )
    ).scalar_one_or_none()
    template["id"] = existing_template or MATERNITY_TEMPLATE_ID
    _upsert(connection, document_templates, [template], ["id"])
    template_id = cast(UUID, template["id"])

    document = maternity_document_row(
        context.organization_id,
        employee_id=employment.employee_ids[2],
        request_id=request_ids[6],
        template_id=template_id,
    )
    existing_document = connection.execute(
        select(documents.c.id).where(
            documents.c.organization_id == context.organization_id,
            documents.c.doc_number == document["doc_number"],
        )
    ).scalar_one_or_none()
    document["id"] = existing_document or MATERNITY_DOCUMENT_ID
    _upsert(connection, documents, [document], ["id"])
    return template_id, cast(UUID, document["id"])


def _seed_hiring(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    user_ids: dict[int, sa.Uuid],
) -> None:
    resolved_users = cast(dict[int, UUID], user_ids)
    requisition = requisition_row(
        context.organization_id,
        unit_ids=dict(context.unit_ids),
        employee_ids=dict(employment.employee_ids),
        user_ids=resolved_users,
    )
    existing_requisition = connection.execute(
        select(requisitions.c.id).where(
            requisitions.c.organization_id == context.organization_id,
            requisitions.c.code == requisition["code"],
        )
    ).scalar_one_or_none()
    requisition["id"] = existing_requisition or REQUISITION_ID
    _upsert(connection, requisitions, [requisition], ["id"])
    resolved_requisition_id = cast(UUID, requisition["id"])

    candidate_rows_data = candidate_rows(
        context.organization_id,
        person_ids=dict(context.person_ids),
        requisition_id=resolved_requisition_id,
    )
    existing_candidates = {
        str(row.email): row.id
        for row in connection.execute(
            select(candidates.c.id, candidates.c.email).where(
                candidates.c.organization_id == context.organization_id
            )
        )
    }
    resolved_candidate_ids: dict[int, UUID] = {}
    for index, row in enumerate(candidate_rows_data, start=1):
        row["id"] = existing_candidates.get(str(row["email"]), candidate_id(index))
        resolved_candidate_ids[index] = cast(UUID, row["id"])
    _upsert(connection, candidates, candidate_rows_data, ["id"])

    interview = interview_row(
        context.organization_id,
        employee_ids=dict(employment.employee_ids),
        candidate_id_value=resolved_candidate_ids[1],
        requisition_id=resolved_requisition_id,
    )
    existing_interview = connection.execute(
        select(interviews.c.id).where(
            interviews.c.organization_id == context.organization_id,
            interviews.c.candidate_id == resolved_candidate_ids[1],
            interviews.c.round == 1,
        )
    ).scalar_one_or_none()
    interview["id"] = existing_interview or interview_id(1)
    _upsert(connection, interviews, [interview], ["id"])
    resolved_interview_id = cast(UUID, interview["id"])

    scorecard_rows_data = scorecard_rows(
        context.organization_id,
        employee_ids=dict(employment.employee_ids),
        user_ids=resolved_users,
        interview_id_value=resolved_interview_id,
    )
    existing_scorecards = {
        (row.interview_id, row.interviewer_user_id): row.id
        for row in connection.execute(
            select(
                scorecards.c.id,
                scorecards.c.interview_id,
                scorecards.c.interviewer_user_id,
            ).where(scorecards.c.organization_id == context.organization_id)
        )
    }
    for index, row in enumerate(scorecard_rows_data, start=1):
        key = (row["interview_id"], row["interviewer_user_id"])
        row["id"] = existing_scorecards.get(key, scorecard_id(index))
    _upsert(connection, scorecards, scorecard_rows_data, ["id"])


def _seed_roles(connection: Connection, organization_id: UUID) -> dict[str, sa.Uuid]:
    existing = {
        row.code: row.id
        for row in connection.execute(
            select(roles.c.id, roles.c.code).where(roles.c.organization_id == organization_id)
        )
    }
    role_ids = {role.code: existing.get(role.code, ROLE_IDS[role.code]) for role in ROLE_SEEDS}
    role_rows = [
        {
            "id": role_ids[role.code],
            "organization_id": organization_id,
            "code": role.code,
            "scope_kind": role.scope_kind.value,
            "rank": role.rank,
            "is_system": True,
            "version": 0,
        }
        for role in ROLE_SEEDS
    ]
    _upsert(connection, roles, role_rows, ["id"])

    for role in ROLE_SEEDS:
        role_id = role_ids[role.code]
        codes = sorted(role.permission_codes)
        _upsert(
            connection,
            role_permissions,
            [{"role_id": role_id, "permission_code": code} for code in codes],
            ["role_id", "permission_code"],
        )
        # A seed rerun restores the documented baseline; stale links are removed.
        connection.execute(
            delete(role_permissions).where(
                role_permissions.c.role_id == role_id,
                role_permissions.c.permission_code.notin_(codes),
            )
        )
    return role_ids


def _seed_labels(connection: Connection) -> None:
    label_rows = [
        {
            "namespace_code": namespace,
            "item_code": item,
            "locale_code": locale,
            "label": label,
            "description": None,
        }
        for namespace, item, ru, ro, en in LABELS
        for locale, label in (("ru", ru), ("ro", ro), ("en", en))
    ]
    _upsert(
        connection, reference_labels, label_rows, ["namespace_code", "item_code", "locale_code"]
    )


def _seed_accounts(
    connection: Connection,
    context: SeedContext,
    role_ids: dict[str, sa.Uuid],
) -> dict[int, sa.Uuid]:
    existing_users = {
        row.person_id: row.id
        for row in connection.execute(
            select(users.c.id, users.c.person_id).where(
                users.c.organization_id == context.organization_id
            )
        )
    }
    user_ids = {
        user.index: existing_users.get(context.person_ids[user.index], user.identifier)
        for user in USERS
    }
    user_rows = [
        {
            **row,
            "id": user_ids[index],
            "organization_id": context.organization_id,
            "person_id": context.person_ids[index],
        }
        for index, row in enumerate(USERS_ROWS, start=1)
    ]
    _upsert(connection, users, user_rows, ["id"])

    existing_identities = {
        (row.user_id, row.provider, row.issuer): row.id
        for row in connection.execute(
            select(
                auth_identities.c.id,
                auth_identities.c.user_id,
                auth_identities.c.provider,
                auth_identities.c.issuer,
            ).where(auth_identities.c.user_id.in_(user_ids.values()))
        )
    }
    identity_rows = [
        {
            **row,
            "id": existing_identities.get(
                (user_ids[index], row["provider"], row["issuer"]), row["id"]
            ),
            "organization_id": context.organization_id,
            "user_id": user_ids[index],
        }
        for index, row in enumerate(AUTH_IDENTITIES, start=1)
    ]
    _upsert(connection, auth_identities, identity_rows, ["id"])

    assignment_rows: list[dict[str, Any]] = []
    for index, row in enumerate(ASSIGNMENTS, start=1):
        user = USERS[index - 1]
        scope_id = row["scope_id"]
        if user.scope_type == "org_unit" and scope_id is not None:
            unit_code = context.unit_ids_by_id[cast(UUID, scope_id)]
            scope_id = context.unit_ids[unit_code]
        assignment_rows.append(
            {
                **row,
                "user_id": user_ids[index],
                "role_id": role_ids[user.role_code],
                "scope_id": scope_id,
            }
        )
    connection.execute(
        delete(user_role_assignments).where(
            user_role_assignments.c.user_id.in_(user_ids.values()),
            user_role_assignments.c.role_id.in_(role_ids.values()),
        )
    )
    _upsert(connection, user_role_assignments, assignment_rows, ["id"])
    return user_ids


def _seed_demo_state(
    connection: Connection,
    context: SeedContext,
    user_ids: dict[int, sa.Uuid],
) -> None:
    base_anchor = DEMO_STATE["anchor"]
    if not isinstance(base_anchor, dict):
        raise TypeError("DEMO_STATE anchor must be a mapping")
    anchor = {
        **base_anchor,
        "hr_user_id": str(user_ids[2]),
        "delegate_user_id": str(user_ids[1]),
        "director_user_id": str(user_ids[1]),
        "owner_user_id": str(user_ids[14]),
    }
    state = dict(DEMO_STATE)
    state["organization_id"] = context.organization_id
    state["anchor"] = anchor
    statement = pg_insert(demo_state).values(**state)
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=["id"],
            set_={
                "seed_version": statement.excluded.seed_version,
                "anchor": statement.excluded.anchor,
                "timezone": statement.excluded.timezone,
                "updated_at": func.now(),
            },
        )
    )


def _seed_offboarding(
    connection: Connection,
    context: SeedContext,
    employment: EmploymentContext,
    absence_type_ids: Mapping[str, UUID],
    user_ids: dict[int, sa.Uuid],
) -> None:
    resolved_users = cast(dict[int, UUID], user_ids)
    resolved_employees = dict(employment.employee_ids)
    _upsert(connection, notice_rules, notice_rule_rows(context.organization_id), ["id"])
    _upsert(
        connection,
        compensation_rules,
        compensation_rule_rows(context.organization_id, absence_type_ids=dict(absence_type_ids)),
        ["id"],
    )
    _upsert(
        connection,
        offboarding_cases,
        [
            offboarding_case_row(
                context.organization_id,
                employee_ids=resolved_employees,
                user_ids=resolved_users,
            )
        ],
        ["id"],
    )
    _upsert(
        connection,
        lifecycle_tasks,
        lifecycle_task_rows(
            context.organization_id,
            employee_ids=resolved_employees,
            user_ids=resolved_users,
        ),
        ["id"],
    )


def database_is_empty(engine: Engine) -> bool:
    """Return True when the migrated schema has no organization rows yet."""
    with engine.connect() as connection:
        return connection.execute(text("SELECT 1 FROM organizations LIMIT 1")).first() is None


def seed_all(engine: Engine) -> SeedReport:
    """Upsert the current T02 seed fixture. Safe to run repeatedly."""
    assert_catalogue_is_consistent()
    with engine.begin() as connection:
        _seed_reference_catalogue(connection)
        context = _seed_organization(connection)
        absence_type_ids = _seed_absence_data(connection, context)
        role_ids = _seed_roles(connection, context.organization_id)
        _seed_labels(connection)
        user_ids = _seed_accounts(connection, context, role_ids)
        employment = _seed_employment(connection, context)
        _seed_leave_data(connection, context, employment, absence_type_ids, user_ids)
        _seed_delegation(connection, context, user_ids)
        request_ids = _seed_requests(connection, context, employment, absence_type_ids, user_ids)
        _, document_id = _seed_documents(connection, context, employment, request_ids)
        _seed_absences(
            connection,
            context,
            employment,
            absence_type_ids,
            request_ids,
            user_ids,
            document_id,
        )
        _seed_hiring(connection, context, employment, user_ids)
        _seed_offboarding(connection, context, employment, absence_type_ids, user_ids)
        _seed_demo_state(connection, context, user_ids)
    return SeedReport(
        version=SEED_VERSION,
        organizations=1,
        org_units=len(ORG_UNITS),
        work_schedules=len(WORK_SCHEDULES),
        positions=len(POSITIONS),
        employees=len(EMPLOYEES),
        employment_contracts=len(CONTRACTS),
        leave_balances=15,
        coverage_requirements=4,
        blackout_periods=2,
        approval_policies=1,
        requests=11,
        approvals=4,
        document_templates=1,
        documents=1,
        absences=5,
        requisitions=1,
        candidates=3,
        interviews=1,
        scorecards=2,
        notice_rules=5,
        compensation_rules=2,
        offboarding_cases=1,
        lifecycle_tasks=6,
        people=len(PEOPLE_ROWS),
        users=len(USERS_ROWS),
        auth_identities=len(AUTH_IDENTITIES),
        absence_types=len(absence_type_rows(context.organization_id)),
        accrual_rules=len(accrual_rule_rows(context.organization_id)),
        delegation_rules=1,
        roles=len(ROLE_SEEDS),
        permissions=len(PERMISSIONS),
        role_permissions=sum(len(role.permission_codes) for role in ROLE_SEEDS),
        locales=len(LOCALES),
        auth_providers=len(AUTH_PROVIDERS),
        reference_namespaces=len(REFERENCE_NAMESPACES),
        reference_labels=len(LABELS) * len(LOCALES),
        assignments=len(ASSIGNMENTS),
        demo_state=1,
    )


def _truncate_all(engine: Engine) -> None:
    with engine.begin() as connection:
        names: list[str] = list(
            connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = current_schema() "
                    "AND tablename != ALL(:preserved)"
                ),
                {"preserved": sorted(PRESERVED_SYSTEM_TABLES)},
            ).scalars()
        )
        if not names:
            return
        preparer = engine.dialect.identifier_preparer
        quoted = ", ".join(preparer.quote(name) for name in names)
        connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


def demo_reset(engine: Engine, *, allowed: bool = False) -> SeedReport:
    """Destructive demo reset: truncate every migrated table and reseed.

    The caller must pass ``allowed=True`` only after :func:`ensure_demo_reset_allowed`
    returned successfully. The default fails closed, so a forgotten check cannot wipe a
    production database. The schema (including ``alembic_version``) is preserved.
    """
    if not allowed:
        raise DemoResetForbidden("demo reset requires an explicit demo-mode authorization")
    _truncate_all(engine)
    return seed_all(engine)
