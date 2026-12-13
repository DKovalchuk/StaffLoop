"""Generate one immutable DOCX document (SPEC/16 §5 pipeline, AC-11).

The use case resolves the active template, allocates the gap-free number, renders the frozen
context, writes the bytes once and inserts the `Document` row, audit record and domain event in
one transaction. It owns no HTTP or RBAC concern; the API slice wraps it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date
from hashlib import sha256
from typing import Protocol
from uuid import UUID, uuid4

from staffloop.application.documents.errors import DocumentStorageConflict
from staffloop.application.documents.ports import DocumentRenderer, RenderRequest
from staffloop.application.documents.storage import DocumentStorage
from staffloop.application.ports.identity import ApplicationError
from staffloop.application.ports.platform import AuditLog, EventLog
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.document import (
    Document,
    DocumentFamily,
    DocumentTemplate,
    OrderType,
)
from staffloop.domain.platform.audit import AuditRecord


class DocumentRepository(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, document_id: UUID) -> Document | None: ...

    def next_number(self, *, organization_id: UUID, family: DocumentFamily, year: int) -> str: ...


class DocumentTemplateRepository(Protocol):
    def active(
        self, *, organization_id: UUID, family: DocumentFamily, locale: str
    ) -> DocumentTemplate | None: ...


class DocumentUnitOfWork(Protocol):
    documents: DocumentRepository
    document_templates: DocumentTemplateRepository
    audit: AuditLog
    events: EventLog

    def __enter__(self) -> DocumentUnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...

    def commit(self) -> None: ...


class TemplateSource(Protocol):
    def get(self, storage_key: str) -> bytes: ...


class GenerateDocument:
    def __init__(
        self,
        uow_factory: Callable[[], DocumentUnitOfWork],
        *,
        renderer: DocumentRenderer,
        storage: DocumentStorage,
        templates: TemplateSource,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._renderer = renderer
        self._storage = storage
        self._templates = templates
        self._clock = clock

    def execute(
        self,
        *,
        actor_user_id: UUID,
        organization_id: UUID,
        family: DocumentFamily,
        locale: str,
        issued_on: date,
        context: Mapping[str, object],
        employee_id: UUID | None = None,
        candidate_id: UUID | None = None,
        offer_id: UUID | None = None,
        request_id: UUID | None = None,
        offboarding_case_id: UUID | None = None,
        order_type: OrderType | None = None,
        request_id_header: str | None = None,
    ) -> Document:
        now = self._clock.now()
        with self._uow_factory() as uow:
            template = uow.document_templates.active(
                organization_id=organization_id, family=family, locale=locale
            )
            if template is None:
                raise ApplicationError("document_template_not_found", status=422)
            number = uow.documents.next_number(
                organization_id=organization_id, family=family, year=issued_on.year
            )
            document_id = uuid4()
            render_context = _render_context(
                context,
                number=number,
                locale=locale,
                template_version=template.template_version,
                fallback_date=issued_on,
            )
            rendered = self._renderer.render(
                RenderRequest(
                    family=family,
                    locale=locale,
                    doc_number=number,
                    template=self._templates.get(template.storage_key),
                    context=render_context,
                    generated_at=now,
                )
            )
            document = Document.generate(
                id=document_id,
                organization_id=organization_id,
                family=family,
                locale=locale,
                template_id=template.id,
                template_version=template.template_version,
                template_sha256=template.sha256,
                doc_number=number,
                issued_on=issued_on,
                generated_at=now,
                created_at=now,
                updated_at=now,
                file_name=rendered.file_name,
                storage_key=f"documents/{organization_id}/{issued_on.year:04d}/"
                f"{issued_on.month:02d}/{document_id}/{rendered.sha256}.docx",
                size_bytes=rendered.size_bytes,
                sha256=rendered.sha256,
                employee_id=employee_id,
                candidate_id=candidate_id,
                offer_id=offer_id,
                request_id=request_id,
                offboarding_case_id=offboarding_case_id,
                order_type=order_type,
            )
            stored = self._storage.put_immutable(document.storage_key, rendered.content)
            if stored.sha256 != rendered.sha256 or stored.sha256 != document.sha256:
                raise DocumentStorageConflict()
            uow.documents.add(document)
            context_digest = sha256(
                json.dumps(
                    render_context,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest()
            uow.audit.append(
                AuditRecord(
                    organization_id=organization_id,
                    action="document.generated",
                    entity_type="document",
                    entity_id=document.id,
                    actor_type="user",
                    actor_user_id=actor_user_id,
                    occurred_at=now,
                    after_state={
                        "family": family.value,
                        "locale": locale,
                        "template_id": str(template.id),
                        "template_version": template.template_version,
                        "template_sha256": template.sha256,
                        "doc_number": number,
                        "sha256": document.sha256,
                        "context_digest": context_digest,
                    },
                    request_id=request_id_header,
                )
            )
            for event in document.pull_events():
                uow.events.append(event, organization_id=organization_id)
            uow.commit()
        return document


def _render_context(
    context: Mapping[str, object],
    *,
    number: str,
    locale: str,
    template_version: int,
    fallback_date: date,
) -> dict[str, object]:
    enriched = dict(context)
    raw_doc = enriched.get("doc")
    doc: dict[str, object] = dict(raw_doc) if isinstance(raw_doc, Mapping) else {}
    doc.update(
        {
            "number": number,
            "locale": locale,
            "template_version": template_version,
        }
    )
    if not doc.get("date"):
        doc["date"] = fallback_date.isoformat()
    enriched["doc"] = doc
    return enriched
