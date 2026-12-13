"""SQL demo roster read model (T07)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.administration.demo_ports import DemoPersona


class SqlDemoReadModel:
    """The seeded personas with their primary role; used by the demo switcher."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def personas(self, *, now: datetime) -> tuple[DemoPersona, ...]:
        rows = self._session.execute(
            text(
                """
                SELECT u.id, u.status, p.first_name, p.last_name,
                       COALESCE(ai.email_at_provider, p.email) AS email,
                       role.code AS role_code
                FROM users u
                JOIN people p ON p.id = u.person_id
                LEFT JOIN auth_identities ai
                    ON ai.user_id = u.id AND ai.provider = 'local'
                LEFT JOIN LATERAL (
                    SELECT r.code
                    FROM user_role_assignments a
                    JOIN roles r ON r.id = a.role_id
                    WHERE a.user_id = u.id
                      AND a.valid_from <= :now
                      AND (a.valid_to IS NULL OR :now < a.valid_to)
                    ORDER BY r.rank DESC, r.code
                    LIMIT 1
                ) role ON true
                ORDER BY (u.status = 'active') DESC, role.code, p.last_name, p.first_name
                """
            ),
            {"now": now},
        ).all()
        return tuple(
            DemoPersona(
                user_id=row.id,
                display_name=f"{row.first_name} {row.last_name}".strip(),
                email=row.email or "",
                role_code=row.role_code,
                active=row.status == "active",
            )
            for row in rows
        )
