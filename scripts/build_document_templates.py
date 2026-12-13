"""Build the 12 reviewed-template placeholders and their manifest (SPEC/16 §2, §4).

The templates are generated deterministically: every family/locale contains a fixed intro and
legal sentences, one labelled paragraph per required field, the signature block and the
translation notice in the footer. `make documents-hash` rewrites `templates/documents/manifest.json`
with the SHA-256 of every artifact; the registry seed and the contract test consume it.
"""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from docx import Document

from staffloop.application.documents.fields import COMMON_FIELDS, DOCUMENT_FIELDS
from staffloop.domain.documents_notifications.document import (
    TRANSLATION_LOCALES,
    TRANSLATION_NOTICE,
    DocumentFamily,
)
from staffloop.infrastructure.documents.docx import _normalize_package

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "templates" / "documents"
MANIFEST = TARGET / "manifest.json"
TEMPLATE_VERSION = 1
FIXED_AT = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
LOCALES = ("ro", "ru", "en")

INTRO = {
    DocumentFamily.OFFER: {
        "ro": "Ofertă de angajare. Angajarea începe numai după semnarea contractului individual de muncă.",
        "ru": "Предложение о работе. Трудовые отношения начинаются только после подписания трудового договора.",
        "en": "Offer of employment. Employment starts only after the individual employment contract is signed.",
    },
    DocumentFamily.CIM: {
        "ro": "Contract individual de muncă încheiat în temeiul Codului muncii al Republicii Moldova.",
        "ru": "Индивидуальный трудовой договор, заключённый в соответствии с Трудовым кодексом Республики Молдова.",
        "en": "Individual employment contract concluded under the Labour Code of the Republic of Moldova.",
    },
    DocumentFamily.ORDIN: {
        "ro": "Ordin al angajatorului emis în temeiul legislației muncii.",
        "ru": "Приказ работодателя, изданный в соответствии с трудовым законодательством.",
        "en": "Employer order issued under labour legislation.",
    },
    DocumentFamily.ADEVERINTA: {
        "ro": "Adeverință eliberată de angajator la cererea salariatului.",
        "ru": "Справка, выданная работодателем по запросу работника.",
        "en": "Employment certificate issued by the employer on the employee's request.",
    },
}

LEGAL = {
    DocumentFamily.OFFER: {
        "ro": "Salariul este brut. Concediul anual este de 28 de zile calendaristice (art. 113).",
        "ru": "Заработная плата указана до вычета налогов. Ежегодный отпуск — 28 календарных дней (ст. 113).",
        "en": "Salary is gross. Annual leave is 28 calendar days (art. 113).",
    },
    DocumentFamily.CIM: {
        "ro": "Drepturile și obligațiile părților decurg din Codul muncii; contractul poate fi modificat doar prin acord scris.",
        "ru": "Права и обязанности сторон определяются Трудовым кодексом; договор изменяется только письменным соглашением.",
        "en": "The parties' rights and obligations follow the Labour Code; the contract changes only by written agreement.",
    },
    DocumentFamily.ORDIN: {
        "ro": "Temeiul legal: {{ legal_basis }}. Ordinul se aduce la cunoștință salariatului.",
        "ru": "Правовое основание: {{ legal_basis }}. Приказ доводится до сведения работника.",
        "en": "Legal basis: {{ legal_basis }}. The order is communicated to the employee.",
    },
    DocumentFamily.ADEVERINTA: {
        "ro": "Adeverința se eliberează pentru scopul indicat; nu constituie adeverință medicală.",
        "ru": "Справка выдаётся для указанной цели; медицинской справкой не является.",
        "en": "The certificate is issued for the stated purpose; it is not a medical certificate.",
    },
}

SIGNATURE = {
    "ro": ("Angajator", "Salariat", "Data", "Semnătură demonstrativă"),
    "ru": ("Работодатель", "Сотрудник", "Дата", "Демонстрационная подпись"),
    "en": ("Employer", "Employee", "Date", "Demo signature"),
}

COMMON_PROSE = {
    "ro": "Documentul nr. {number} din {date}. Versiunea șablonului: {version}; limba: {locale}.",
    "ru": "Документ № {number} от {date}. Версия шаблона: {version}; язык: {locale}.",
    "en": "Document No. {number} dated {date}. Template version: {version}; locale: {locale}.",
}


def _field_label(field: str) -> str:
    return field.replace(".", " · ").replace("_", " ")


def build_template(family: DocumentFamily, locale: str) -> bytes:
    document = Document()
    document.add_paragraph(INTRO[family][locale])
    document.add_paragraph(
        COMMON_PROSE[locale].format(
            number="{{ doc.number }}",
            date="{{ doc.date }}",
            version="{{ doc.template_version }}",
            locale="{{ doc.locale }}",
        )
    )
    document.add_paragraph("{{ org.legal_name }} · {{ org.fiscal_code }}")
    for field in DOCUMENT_FIELDS[family]:
        if field in COMMON_FIELDS or field.startswith("signature."):
            continue
        document.add_paragraph(f"{_field_label(field)}: {{{{ {field} }}}}")
    document.add_paragraph(LEGAL[family][locale])
    employer, employee, date, caption = SIGNATURE[locale]
    document.add_paragraph(f"{employer}: {{{{ signature.employer }}}}")
    document.add_paragraph(f"{employee}: {{{{ signature.employee }}}}")
    document.add_paragraph(f"{date}: {{{{ signature.date }}}}")
    document.add_paragraph(caption)
    footer = document.sections[0].footer.paragraphs[0]
    footer.text = (
        f"{TRANSLATION_NOTICE[locale]} " if locale in TRANSLATION_LOCALES else ""
    ) + f"StaffLoop · {family.value} · {locale} · v{TEMPLATE_VERSION}"
    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_package(buffer.getvalue(), FIXED_AT)


def main() -> None:
    entries: list[dict[str, object]] = []
    for family in DocumentFamily:
        for locale in LOCALES:
            data = build_template(family, locale)
            relative = Path(f"{family.value}/{locale}/v{TEMPLATE_VERSION}.docx")
            path = TARGET / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            entries.append(
                {
                    "family": family.value,
                    "locale": locale,
                    "template_version": TEMPLATE_VERSION,
                    "storage_key": f"templates/documents/{relative.as_posix()}",
                    "file_name": relative.name,
                    "sha256": sha256(data).hexdigest(),
                    "fields": {"required": list(DOCUMENT_FIELDS[family])},
                }
            )
    MANIFEST.write_text(
        json.dumps({"templates": entries}, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"documents-hash: {len(entries)} templates, manifest at {MANIFEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
