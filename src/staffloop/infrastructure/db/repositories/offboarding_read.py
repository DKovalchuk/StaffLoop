"""Read model for the offboarding board (T09 UI).

The board needs employee and assignee display names that the aggregate deliberately does not
carry. This query service returns only labels; it never exposes rows to templates.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from staffloop.infrastructure.db.tables.identity_access import people, users
from staffloop.infrastructure.db.tables.people import employees


class SqlOffboardingReadModel:
    """Display-name lookups for offboarding cases and their checklist owners."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def employee_names(self, employee_ids: Sequence[UUID]) -> dict[UUID, str]:
        ids = tuple(dict.fromkeys(employee_ids))
        if not ids:
            return {}
        rows = self._session.execute(
            select(employees.c.id, people.c.first_name, people.c.last_name)
            .join(people, people.c.id == employees.c.person_id)
            .where(employees.c.id.in_(ids))
        ).all()
        return {row.id: _name(row.first_name, row.last_name) for row in rows}

    def user_names(self, user_ids: Sequence[UUID]) -> dict[UUID, str]:
        ids = tuple(dict.fromkeys(user_ids))
        if not ids:
            return {}
        rows = self._session.execute(
            select(users.c.id, people.c.first_name, people.c.last_name)
            .join(people, people.c.id == users.c.person_id)
            .where(users.c.id.in_(ids))
        ).all()
        return {row.id: _name(row.first_name, row.last_name) for row in rows}


def _name(first_name: str, last_name: str) -> str:
    return f"{first_name} {last_name}".strip()
