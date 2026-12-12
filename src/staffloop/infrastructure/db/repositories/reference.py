"""Read repository for locales, namespaces, and translated labels."""

from __future__ import annotations

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from staffloop.domain.platform.reference import (
    LocaleCatalog,
    ReferenceCatalog,
    ReferenceLabel,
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

    def list_labels(self, namespace_code: str | None = None) -> tuple[ReferenceLabel, ...]:
        statement = select(reference_labels).order_by(
            reference_labels.c.namespace_code,
            reference_labels.c.item_code,
            reference_labels.c.locale_code,
        )
        if namespace_code is not None:
            statement = statement.where(reference_labels.c.namespace_code == namespace_code)
        return tuple(label_to_domain(row) for row in self._session.execute(statement).all())

    def namespace_is_extensible(self, code: str) -> bool | None:
        return self._session.execute(
            select(reference_namespaces.c.is_extensible).where(reference_namespaces.c.code == code)
        ).scalar_one_or_none()

    def locale_exists(self, code: str) -> bool:
        return (
            self._session.execute(
                select(locales.c.code).where(locales.c.code == code)
            ).scalar_one_or_none()
            is not None
        )

    def item_exists(self, namespace_code: str, item_code: str) -> bool:
        return (
            self._session.execute(
                select(reference_labels.c.item_code)
                .where(
                    reference_labels.c.namespace_code == namespace_code,
                    reference_labels.c.item_code == item_code,
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )

    def upsert_label(self, label: ReferenceLabel) -> None:
        existing = self._session.execute(
            select(reference_labels).where(
                reference_labels.c.namespace_code == label.namespace_code,
                reference_labels.c.item_code == label.item_code,
                reference_labels.c.locale_code == label.locale_code,
            )
        ).one_or_none()
        if existing is None:
            self._session.execute(
                insert(reference_labels).values(
                    namespace_code=label.namespace_code,
                    item_code=label.item_code,
                    locale_code=label.locale_code,
                    label=label.label,
                    description=label.description,
                )
            )
        else:
            self._session.execute(
                update(reference_labels)
                .where(
                    reference_labels.c.namespace_code == label.namespace_code,
                    reference_labels.c.item_code == label.item_code,
                    reference_labels.c.locale_code == label.locale_code,
                )
                .values(label=label.label, description=label.description)
            )
        self._session.flush()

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
