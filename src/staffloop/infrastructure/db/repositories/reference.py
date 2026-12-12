"""Read repository for locales, namespaces, and translated labels."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from staffloop.domain.platform.reference import (
    LocaleCatalog,
    ReferenceCatalog,
    ReferenceNamespace,
)
from staffloop.infrastructure.db.mappers.reference import (
    label_to_domain,
    locale_to_domain,
    namespace_to_domain,
)
from staffloop.infrastructure.db.tables.administration import (
    locales,
    reference_labels,
    reference_namespaces,
)


class SqlReferenceRepository:
    """Load validated reference catalogues for the seed and admin read paths."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def locales(self) -> LocaleCatalog:
        rows = self._session.execute(
            select(locales).order_by(locales.c.sort_order, locales.c.code)
        ).all()
        return LocaleCatalog.build([locale_to_domain(row) for row in rows])

    def namespaces(self) -> tuple[ReferenceNamespace, ...]:
        rows = self._session.execute(
            select(reference_namespaces).order_by(reference_namespaces.c.code)
        ).all()
        return tuple(namespace_to_domain(row) for row in rows)

    def labels(self, namespace_code: str | None = None) -> ReferenceCatalog:
        statement = select(reference_labels).order_by(
            reference_labels.c.namespace_code,
            reference_labels.c.item_code,
            reference_labels.c.locale_code,
        )
        if namespace_code is not None:
            statement = statement.where(reference_labels.c.namespace_code == namespace_code)
        rows = self._session.execute(statement).all()
        return ReferenceCatalog.from_labels([label_to_domain(row) for row in rows])
