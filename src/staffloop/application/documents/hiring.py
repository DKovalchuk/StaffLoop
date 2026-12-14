"""Assemble offer/CIM render contexts from the hiring read model (SPEC/16 §4.1–§4.2)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from staffloop.application.documents.generation import GenerateDocument, _render_context
from staffloop.domain.documents_notifications.document import Document, DocumentFamily


class HiringDocumentReadModel(Protocol):
    def offer(self, offer_id: UUID) -> Mapping[str, Any] | None: ...

    def cim(self, employee_id: UUID) -> Mapping[str, Any] | None: ...


class HiringDocumentUnitOfWork(Protocol):
    hiring_document_read: HiringDocumentReadModel

    def __enter__(self) -> HiringDocumentUnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...


class GenerateHiringDocument:
    """Generate the offer and CIM artifacts; returns None when the source row is missing."""

    def __init__(
        self,
        uow_factory: Callable[[], HiringDocumentUnitOfWork],
        *,
        generator: GenerateDocument,
    ) -> None:
        self._uow_factory = uow_factory
        self._generator = generator

    def offer(
        self, *, actor_user_id: UUID, organization_id: UUID, offer_id: UUID, locale: str = "ro"
    ) -> Document | None:
        with self._uow_factory() as uow:
            payload = uow.hiring_document_read.offer(offer_id)
        if payload is None:
            return None
        return self._generator.execute(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            family=DocumentFamily.OFFER,
            locale=locale,
            issued_on=payload["start_date"],
            context=_offer_context(payload),
            offer_id=offer_id,
            candidate_id=payload.get("candidate_id"),
        )

    def cim(
        self,
        *,
        actor_user_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        locale: str = "ro",
    ) -> Document | None:
        with self._uow_factory() as uow:
            payload = uow.hiring_document_read.cim(employee_id)
        if payload is None:
            return None
        return self._generator.execute(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            family=DocumentFamily.CIM,
            locale=locale,
            issued_on=payload["start_date"],
            context=_cim_context(payload),
            employee_id=employee_id,
        )


def _date(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def _money(amount: object, currency: str) -> str:
    value = Decimal(str(amount))
    formatted = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{formatted} {currency}"


def _decimal(value: object) -> str:
    return f"{Decimal(str(value)):.1f}".replace(".", ",")


def _name(first: str, last: str, middle: str | None = None) -> str:
    return " ".join(part for part in (last, first, middle) if part)


def _base(payload: Mapping[str, Any], *, signer: str) -> dict[str, Any]:
    return {
        "doc": {"date": _date(payload["start_date"])},
        "org": {"legal_name": payload["legal_name"], "fiscal_code": payload["idno"]},
        "signature": {
            "employer": payload["legal_name"],
            "employee": signer,
            "date": _date(payload["start_date"]),
        },
    }


def offer_body_context(payload: Mapping[str, Any], *, document: Document) -> dict[str, Any]:
    """The frozen field map the offer DOCX renders, mirrored as HTML on P13 (DOC-05).

    The page and the file come from the same builder, so the UI can never promise content
    the document does not contain.
    """
    return _render_context(
        _offer_context(payload),
        number=document.doc_number,
        locale=document.locale,
        template_version=document.template_version,
        fallback_date=document.issued_on,
    )


def _offer_context(payload: Mapping[str, Any]) -> dict[str, Any]:
    signer = _name(payload["first_name"], payload["last_name"])
    context = _base(payload, signer=signer)
    manager = _name(payload["manager_first"] or "", payload["manager_last"] or "")
    context.update(
        {
            "candidate": {"full_name": signer, "email": payload["email"]},
            "position": {"title": payload["position"] or ""},
            "org_unit": {"name": payload["org_unit"]},
            "offer": {
                "offer_no": payload["offer_no"],
                "salary": _money(payload["salary_amount"], payload["currency"]),
                "term_type": payload["term_type"],
                "start_date": _date(payload["start_date"]),
                "probation_end_date": _date(payload["probation_end_date"]),
                "work_schedule": payload["schedule_name"] or payload["schedule_kind"],
                "weekly_hours": _decimal(payload["weekly_hours"]),
                "reporting_to": manager,
                "valid_until": _date(payload["expires_at"].date()),
                "accept_reference": payload["offer_no"],
            },
        }
    )
    return context


def _cim_context(payload: Mapping[str, Any]) -> dict[str, Any]:
    signer = _name(payload["first_name"], payload["last_name"], payload["middle_name"])
    context = _base(payload, signer=signer)
    context.update(
        {
            "employee": {
                "full_name": signer,
                "national_id": payload["national_id"] or "",
                "birth_date": _date(payload["birth_date"]),
                "address": payload["address"] or "",
                "employee_no": payload["employee_no"],
            },
            "contract": {
                "contract_no": payload["contract_no"],
                "date": _date(payload["start_date"]),
                "term_type": payload["term_type"],
                "start_date": _date(payload["start_date"]),
                "end_date": _date(payload["end_date"]),
                "fte": _decimal(payload["fte"]),
                "gross_salary": _money(payload["gross_salary"], payload["currency"]),
                "probation_months": str(int(payload["probation_months"] or 0)),
                "annual_leave_days": "28",
                "weekly_hours": _decimal(payload["weekly_hours"]),
            },
            "position": {"title": payload["position"] or ""},
            "org_unit": {"name": payload["org_unit"]},
            "schedule": {
                "kind": payload["schedule_kind"],
                "weekly_hours": _decimal(payload["schedule_weekly_hours"]),
            },
        }
    )
    return context
