"""Code-owned system catalogues loaded by the demo seed.

Permissions are defined once in the domain catalogue; roles, locales, providers and
translated labels are seed data. Migration ``0002`` already inserts most rows, so the
loader must upsert, never blind-insert.
"""

from __future__ import annotations

from dataclasses import dataclass

from staffloop.domain.administration.catalogue import PERMISSION_DEFINITIONS
from staffloop.domain.administration.role import RoleScopeKind
from staffloop.domain.platform.reference import DEFAULT_LOCALE

SEED_VERSION = "2.2.0"
DEMO_CLOCK = "2026-06-15T09:00:00+03:00"

LOCALES: tuple[dict[str, object], ...] = (
    {
        "code": "ru",
        "bcp47": "ru",
        "is_default": True,
        "fallback_code": "en",
        "sort_order": 10,
        "is_active": True,
    },
    {
        "code": "ro",
        "bcp47": "ro",
        "is_default": False,
        "fallback_code": "en",
        "sort_order": 20,
        "is_active": True,
    },
    {
        "code": DEFAULT_LOCALE,
        "bcp47": DEFAULT_LOCALE,
        "is_default": False,
        "fallback_code": None,
        "sort_order": 30,
        "is_active": True,
    },
)

AUTH_PROVIDERS: tuple[dict[str, object], ...] = (
    {"code": "local", "kind": "local", "sort_order": 10, "is_active": True},
    {"code": "oidc", "kind": "external", "sort_order": 20, "is_active": True},
    {"code": "saml", "kind": "external", "sort_order": 30, "is_active": True},
    {"code": "ldap", "kind": "external", "sort_order": 40, "is_active": True},
)

# Migration 0002 creates the other namespaces. These are the ones the seed labels.
REFERENCE_NAMESPACES: tuple[dict[str, object], ...] = (
    {"code": "user_status", "is_extensible": False, "description": "Account status"},
    {"code": "auth_provider", "is_extensible": False, "description": "Authentication provider"},
    {"code": "role", "is_extensible": True, "description": "Role label"},
    {"code": "role_scope_kind", "is_extensible": False, "description": "Role scope kind"},
    {"code": "assignment_scope", "is_extensible": False, "description": "Assignment scope"},
    {"code": "agent_scope", "is_extensible": False, "description": "Agent token scope"},
    {"code": "delegation_scope", "is_extensible": False, "description": "Delegation scope"},
    {"code": "delegation_reason", "is_extensible": False, "description": "Delegation reason"},
)


@dataclass(frozen=True, slots=True)
class RoleSeed:
    """One system role and its baseline permission set."""

    code: str
    scope_kind: RoleScopeKind
    rank: int
    permission_codes: frozenset[str]


_EMPLOYEE = frozenset(
    {
        "employee.self.read",
        "leave.request.create",
        "leave.request.read_own",
        "absence.read",
        "balance.read",
        "calendar.read_team",
        "document.read",
        "document.download",
    }
)
_MANAGER = _EMPLOYEE | {
    "employee.read",
    "leave.request.read_team",
    "leave.request.decide",
    "leave.request.veto",
    "hiring.scorecard.submit",
    "offboarding.task.complete",
}
_DIRECTOR = _MANAGER | {
    "calendar.read_company",
    "hiring.requisition.manage",
    "hiring.candidate.read",
    "hiring.candidate.manage",
    "hiring.interview.manage",
    "hiring.offer.manage",
    "offboarding.initiate",
    "offboarding.read",
    "offboarding.access.revoke",
    "policy.read",
    "policy.manage",
    "document.generate",
    "dossier.download",
}
_HR = frozenset(
    {
        "employee.read",
        "hiring.requisition.manage",
        "hiring.candidate.read",
        "hiring.candidate.manage",
        "hiring.interview.manage",
        "hiring.scorecard.submit",
        "hiring.offer.manage",
        "offboarding.initiate",
        "offboarding.read",
        "offboarding.task.complete",
        "offboarding.access.revoke",
        "document.generate",
        "document.read",
        "document.download",
        "dossier.download",
        "absence.read_medical",
        "policy.read",
        "calendar.read_company",
    }
)
_ACCOUNTANT = frozenset(
    {
        "employee.read",
        "absence.read",
        "payroll.read",
        "payroll.export",
        "calendar.read_company",
    }
)
_OWNER = frozenset(
    {
        "audit.read",
        "audit.verify",
        "policy.read",
        "policy.override",
        "employee.read",
        "leave.request.decide",
        "dossier.download",
    }
)

ROLE_SEEDS: tuple[RoleSeed, ...] = (
    RoleSeed("employee", RoleScopeKind.SELF, 10, _EMPLOYEE),
    RoleSeed("manager", RoleScopeKind.ORG_UNIT_SUBTREE, 20, _MANAGER),
    RoleSeed("director", RoleScopeKind.COMPANY, 30, _DIRECTOR),
    RoleSeed("hr", RoleScopeKind.COMPANY, 30, _HR),
    RoleSeed("accountant", RoleScopeKind.FINANCE, 20, _ACCOUNTANT),
    RoleSeed("owner", RoleScopeKind.COMPANY, 60, _OWNER),
)

# (namespace, item, ru, ro, en)
LABELS: tuple[tuple[str, str, str, str, str], ...] = (
    ("user_status", "invited", "Приглашён", "Invitat", "Invited"),
    ("user_status", "active", "Активен", "Activ", "Active"),
    ("user_status", "suspended", "Приостановлен", "Suspendat", "Suspended"),
    ("user_status", "disabled", "Отключён", "Dezactivat", "Disabled"),
    ("auth_provider", "local", "Локальный", "Local", "Local"),
    ("auth_provider", "oidc", "OIDC", "OIDC", "OIDC"),
    ("auth_provider", "saml", "SAML", "SAML", "SAML"),
    ("auth_provider", "ldap", "LDAP", "LDAP", "LDAP"),
    ("role", "employee", "Сотрудник", "Salariat", "Employee"),
    ("role", "manager", "Руководитель", "Manager", "Manager"),
    ("role", "director", "Директор", "Director", "Director"),
    ("role", "hr", "HR-специалист", "Specialist resurse umane", "HR specialist"),
    ("role", "accountant", "Бухгалтер", "Contabil", "Accountant"),
    ("role", "owner", "Собственник", "Proprietar", "Owner"),
    ("role_scope_kind", "self", "Свои данные", "Date proprii", "Own data"),
    (
        "role_scope_kind",
        "org_unit_subtree",
        "Подразделение",
        "Subdiviziune",
        "Org unit subtree",
    ),
    ("role_scope_kind", "company", "Компания", "Companie", "Company"),
    ("role_scope_kind", "finance", "Финансы", "Finanțe", "Finance"),
    ("role_scope_kind", "assignment", "Назначение", "Atribuire", "Assignment"),
    ("assignment_scope", "self", "Свои данные", "Date proprii", "Own data"),
    ("assignment_scope", "org_unit", "Подразделение", "Subdiviziune", "Org unit"),
    ("assignment_scope", "company", "Компания", "Companie", "Company"),
    ("agent_scope", "employee", "Сотрудник", "Salariat", "Employee"),
    ("agent_scope", "manager", "Руководитель", "Manager", "Manager"),
    ("agent_scope", "director", "Директор", "Director", "Director"),
    (
        "agent_scope",
        "hr",
        "HR-специалист",
        "Specialist resurse umane",
        "HR specialist",
    ),
    ("agent_scope", "interviewer", "Интервьюер", "Intervievator", "Interviewer"),
    (
        "agent_scope",
        "candidate_token",
        "Токен кандидата",
        "Token candidat",
        "Candidate token",
    ),
    ("agent_scope", "accountant", "Бухгалтер", "Contabil", "Accountant"),
    (
        "agent_scope",
        "task_owner",
        "Ответственный за задачу",
        "Responsabil de sarcină",
        "Task owner",
    ),
    ("delegation_scope", "all", "Все полномочия", "Toate atribuțiile", "All"),
    ("delegation_scope", "leave", "Отпуска", "Concedii", "Leave"),
    ("delegation_scope", "sick", "Больничные", "Concedii medicale", "Sick leave"),
    ("delegation_scope", "hiring", "Найм", "Angajare", "Hiring"),
    ("delegation_scope", "offboarding", "Увольнение", "Offboarding", "Offboarding"),
    ("delegation_scope", "documents", "Документы", "Documente", "Documents"),
    ("delegation_scope", "policies", "Политики", "Politici", "Policies"),
    (
        "delegation_reason",
        "maternity_leave",
        "Отпуск по беременности и родам",
        "Concediu de maternitate",
        "Maternity leave",
    ),
    (
        "delegation_reason",
        "parental_leave",
        "Отпуск по уходу за ребёнком",
        "Concediu parental",
        "Parental leave",
    ),
    ("delegation_reason", "vacation", "Отпуск", "Concediu", "Vacation"),
    ("delegation_reason", "sick_leave", "Больничный", "Concediu medical", "Sick leave"),
    ("delegation_reason", "business_trip", "Командировка", "Deplasare", "Business trip"),
    ("delegation_reason", "other", "Другое", "Altele", "Other"),
)

# Align the permission rows with the domain catalogue; the seed adds no new codes.
PERMISSIONS = tuple(
    {"code": code, "resource": resource, "action": action, "is_system": True}
    for code, resource, action in PERMISSION_DEFINITIONS
)


def assert_catalogue_is_consistent() -> None:
    """Fail fast when the seed catalogue drifts from the code-owned catalogue."""
    catalogue = {row["code"] for row in PERMISSIONS}
    if len(catalogue) != 40:
        raise ValueError(f"expected 40 permissions, got {len(catalogue)}")
    for role in ROLE_SEEDS:
        unknown = role.permission_codes - catalogue
        if unknown:
            raise ValueError(f"role {role.code} references unknown permissions: {sorted(unknown)}")
    for namespace, item, ru, ro, en in LABELS:
        if not all((namespace, item, ru.strip(), ro.strip(), en.strip())):
            raise ValueError(f"incomplete label {namespace}.{item}")
