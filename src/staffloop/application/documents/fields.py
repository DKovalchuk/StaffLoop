"""Required render-context fields per document family (SPEC/16_DOCUMENTS.md §4).

The template contract test compares this map with the placeholders actually present in each
`.docx` template in both directions. Fields are render-context paths, not ORM columns.
"""

from __future__ import annotations

from staffloop.domain.documents_notifications.document import DocumentFamily

COMMON_FIELDS = (
    "doc.number",
    "doc.date",
    "doc.locale",
    "doc.template_version",
    "org.legal_name",
    "org.fiscal_code",
    "signature.employer",
    "signature.employee",
    "signature.date",
)

DOCUMENT_FIELDS: dict[DocumentFamily, tuple[str, ...]] = {
    DocumentFamily.OFFER: COMMON_FIELDS
    + (
        "candidate.full_name",
        "candidate.email",
        "position.title",
        "org_unit.name",
        "offer.offer_no",
        "offer.salary",
        "offer.term_type",
        "offer.start_date",
        "offer.probation_end_date",
        "offer.work_schedule",
        "offer.weekly_hours",
        "offer.reporting_to",
        "offer.valid_until",
        "offer.accept_reference",
    ),
    DocumentFamily.CIM: COMMON_FIELDS
    + (
        "employee.full_name",
        "employee.national_id",
        "employee.birth_date",
        "employee.address",
        "employee.employee_no",
        "contract.contract_no",
        "contract.date",
        "contract.term_type",
        "contract.start_date",
        "contract.end_date",
        "position.title",
        "org_unit.name",
        "schedule.kind",
        "schedule.weekly_hours",
        "contract.fte",
        "contract.gross_salary",
        "contract.probation_months",
        "contract.annual_leave_days",
        "contract.weekly_hours",
    ),
    DocumentFamily.ORDIN: COMMON_FIELDS
    + (
        "order.number",
        "order.date",
        "order.type",
        "employee.full_name",
        "employee.employee_no",
        "position.title",
        "org_unit.name",
        "legal_basis",
        "leave.type",
        "leave.start_date",
        "leave.end_date",
        "leave.days",
        "leave.working_days",
        "leave.balance_before",
        "leave.balance_after",
        "leave.request_no",
        "leave.policy_version",
        "termination.ground",
        "termination.ground_article",
        "termination.last_working_day",
        "termination.notice_start",
        "termination.notice_days",
        "termination.unused_days",
        "termination.compensation_amount",
        "termination.access_revocation_date",
        "termination.handover_owner",
        "maternity.certificate_no",
        "maternity.certificate_date",
        "maternity.start_date",
        "maternity.end_date",
        "maternity.calendar_days",
        "maternity.basis",
    ),
    DocumentFamily.ADEVERINTA: COMMON_FIELDS
    + (
        "certificate.number",
        "certificate.date",
        "employee.full_name",
        "employee.national_id",
        "position.title",
        "org_unit.name",
        "employment.hire_date",
        "employment.term_type",
        "employment.status",
        "employment.current_salary",
        "certificate.purpose",
        "certificate.issued_to",
    ),
}
