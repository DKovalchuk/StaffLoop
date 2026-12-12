"""Idempotent demo seed and demo reset.

The seed is a bootstrap fixture, not a business use case: it writes reference rows and
personas through table definitions, never through repositories, and it does not emit domain
events or audit entries. Business operations still go through aggregates and use cases.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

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
from staffloop.bootstrap.seed.personas import (
    ASSIGNMENTS,
    AUTH_IDENTITIES,
    DEMO_STATE,
    ORG_UNITS,
    ORGANIZATION,
    PEOPLE_ROWS,
    ROLE_IDS,
    USERS,
    USERS_ROWS,
    person_id,
)
from staffloop.bootstrap.settings import Settings
from staffloop.infrastructure.db.tables.administration import (
    locales,
    permissions,
    reference_labels,
    reference_namespaces,
    role_permissions,
    roles,
    user_role_assignments,
)
from staffloop.infrastructure.db.tables.identity_access import (
    auth_identities,
    auth_providers,
    org_units,
    organizations,
    people,
    users,
)
from staffloop.infrastructure.db.tables.platform import demo_state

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
class SeedReport:
    """Rows written by one seed run; counts are deterministic constants."""

    version: str
    organizations: int
    org_units: int
    people: int
    users: int
    auth_identities: int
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


def _seed_organization(connection: Connection) -> None:
    _upsert(connection, organizations, [ORGANIZATION], ["id"])
    _upsert(connection, org_units, list(ORG_UNITS), ["id"])
    _upsert(connection, people, list(PEOPLE_ROWS), ["id"])


def _seed_roles(connection: Connection) -> dict[str, sa.Uuid]:
    existing = {
        row.code: row.id
        for row in connection.execute(
            select(roles.c.id, roles.c.code).where(roles.c.organization_id == ORGANIZATION["id"])
        )
    }
    role_ids = {role.code: existing.get(role.code, ROLE_IDS[role.code]) for role in ROLE_SEEDS}
    role_rows = [
        {
            "id": role_ids[role.code],
            "organization_id": ORGANIZATION["id"],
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


def _seed_accounts(connection: Connection, role_ids: dict[str, sa.Uuid]) -> dict[int, sa.Uuid]:
    existing_users = {
        row.person_id: row.id
        for row in connection.execute(
            select(users.c.id, users.c.person_id).where(
                users.c.organization_id == ORGANIZATION["id"]
            )
        )
    }
    user_ids = {
        user.index: existing_users.get(person_id(user.index), user.identifier) for user in USERS
    }
    user_rows = [{**row, "id": user_ids[index]} for index, row in enumerate(USERS_ROWS, start=1)]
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
            "user_id": user_ids[index],
        }
        for index, row in enumerate(AUTH_IDENTITIES, start=1)
    ]
    _upsert(connection, auth_identities, identity_rows, ["id"])

    assignment_rows = [
        {**row, "user_id": user_ids[index], "role_id": role_ids[USERS[index - 1].role_code]}
        for index, row in enumerate(ASSIGNMENTS, start=1)
    ]
    connection.execute(
        delete(user_role_assignments).where(
            user_role_assignments.c.user_id.in_(user_ids.values()),
            user_role_assignments.c.role_id.in_(role_ids.values()),
        )
    )
    _upsert(connection, user_role_assignments, assignment_rows, ["id"])
    return user_ids


def _seed_demo_state(connection: Connection, user_ids: dict[int, sa.Uuid]) -> None:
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


def seed_all(engine: Engine) -> SeedReport:
    """Upsert the complete T02b-2 fixture. Safe to run repeatedly."""
    assert_catalogue_is_consistent()
    with engine.begin() as connection:
        _seed_reference_catalogue(connection)
        _seed_organization(connection)
        role_ids = _seed_roles(connection)
        _seed_labels(connection)
        user_ids = _seed_accounts(connection, role_ids)
        _seed_demo_state(connection, user_ids)
    return SeedReport(
        version=SEED_VERSION,
        organizations=1,
        org_units=len(ORG_UNITS),
        people=len(PEOPLE_ROWS),
        users=len(USERS_ROWS),
        auth_identities=len(AUTH_IDENTITIES),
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
