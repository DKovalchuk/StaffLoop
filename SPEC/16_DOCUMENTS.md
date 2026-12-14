# SPEC/16 — Documents, templates, dossier, exports

**SPEC_VERSION:** 1.1.0 (Phase 0, 2026-12-11)
**Status:** normative
**Owner:** W5 (UX/docs)
**Depends on:** `02_DOMAIN.yaml` (entities/fields), `11_DATA_MODEL.sql` (tables), `07_I18N.yaml`
(locales, glossary, document locale rules), `03_POLICIES.yaml` (legal parameters and sources),
`04_API.yaml` (routes), `10_ACCEPTANCE.md` (AC-11)
**Referenced by:** T10 (documents/dossier/exports), T14 (contract tests), T15 (video artifact)

---

## 1. Scope and principles

Tier-0 produces 12 DOCX templates (4 families × 3 locales), immutable stored files with
template version and SHA-256, an employee dossier ZIP, and two CSV exports (`pontaj`,
`borderou`). PDF, real e-signature, WeasyPrint and any template editor are Tier-1.

Non-goals: payroll calculation (amounts are never computed here), CIM registration with the
state authorities, stamp images, real CNAS submission, document OCR.

**DOC-01 — Legal text is fixed.** Every legal sentence lives in the template. The render
context supplies values only. No LLM, no catalog sentence assembly, no free-form legal text
generation (ADR-0005; AC-11).
**DOC-02 — Immutable after generation.** Bytes are written once; corrections create a new
document and void the old one. A stored hash is never recomputed in place.
**DOC-03 — Every file is traceable.** The `documents` row carries `template_id`,
`template_version`, `template_sha256`, `sha256`, `doc_number`, `generated_at`, and the subject
link; `generated_by`, `policy_version`, `context_digest` and the reissue chain are written to the
`document.generated` audit event (immutable, hash-chained).
**DOC-04 — RO is binding.** Romanian is the legal language; RU and EN are marked translations
(`07_I18N.yaml` §8).
**DOC-05 — The UI never promises a file that is not produced.** The dossier manifest preview on
P14 is rendered from the real manifest builder (`05_UI.md` §5.14).

---

## 2. Template registry

Template id format: `{family}.{locale}.v{template_version}`. Path:
`templates/documents/{family}/{locale}/v{template_version}.docx`. One template per locale (no
per-locale conditionals inside one file) so that each language is reviewed as a whole.

| template_id (derived) | family | locale | template_version | is_active | published_at | sha256 |
|---|---|---|---|---|---|---|
| `offer.ro.v1` | offer | ro | 1 | true | 2026-12-11 | recorded at build (T10) |
| `offer.ru.v1` | offer | ru | 1 | true | 2026-12-11 | recorded at build (T10) |
| `offer.en.v1` | offer | en | 1 | true | 2026-12-11 | recorded at build (T10) |
| `cim.ro.v1` | cim | ro | 1 | true | 2026-12-11 | recorded at build (T10) |
| `cim.ru.v1` | cim | ru | 1 | true | 2026-12-11 | recorded at build (T10) |
| `cim.en.v1` | cim | en | 1 | true | 2026-12-11 | recorded at build (T10) |
| `ordin.ro.v1` | ordin | ro | 1 | true | 2026-12-11 | recorded at build (T10) |
| `ordin.ru.v1` | ordin | ru | 1 | true | 2026-12-11 | recorded at build (T10) |
| `ordin.en.v1` | ordin | en | 1 | true | 2026-12-11 | recorded at build (T10) |
| `adeverinta.ro.v1` | adeverinta | ro | 1 | true | 2026-12-11 | recorded at build (T10) |
| `adeverinta.ru.v1` | adeverinta | ru | 1 | true | 2026-12-11 | recorded at build (T10) |
| `adeverinta.en.v1` | adeverinta | en | 1 | true | 2026-12-11 | recorded at build (T10) |

`sha256` is computed by `make documents-hash` from the template binaries produced in T10.
Phase 0 deliberately contains no fake hashes and no `.docx` binaries: the brief forbids
generating them here. The column is part of the contract; the values are build artifacts.

`document_templates` (columns per `02_DOMAIN.yaml`):

| column | type | notes |
|---|---|---|
| `id` | uuid | PK |
| `organization_id` | uuid | FK |
| `family` | text + CHECK | `offer`, `cim`, `ordin`, `adeverinta` |
| `locale` | text + CHECK | `ro`, `ru`, `en` |
| `template_version` | integer | monotonic per (organization, family, locale) |
| `storage_key` | text | immutable template location |
| `file_name` | text | e.g. `offer_ro_v1.docx` |
| `sha256` | text | hex, 64 chars |
| `fields` | jsonb | placeholder manifest; the contract test compares it with §4 |
| `is_active` | boolean | exactly one active row per (organization, family, locale) |
| `published_at` | timestamptz | first usable instant |
| `retired_at` | timestamptz | set when superseded |
| `created_at`, `updated_at`, `version` | | standard |

`document_templates` has no `template_id` column: the id is derived from
`(family, locale, template_version)` and used in logs, tests and the UI; `documents.template_id`
stores that derived value. Superseded versions stay readable and are used to verify historical
documents.

### 2.1 Family semantics

| family | trigger | subject | signature block | notes |
|---|---|---|---|---|
| `offer` | offer sent to candidate | offer | HR + director; candidate acceptance block | not a CIM; states that employment starts only after the CIM is signed |
| `cim` | offer accepted → employee created | employment_contract | employer + employee | fixed legal sections; annexes list |
| `ordin` | leave approved, termination dated, maternity recorded | request / offboarding_case | employer (director or delegate) | parameterized by `order_type` |
| `adeverinta` | employee request (or self-service) | employee | employer | purpose code is a fixed enum, never free text |

`order_type` is a mandatory parameter of the `ordin` family: `leave`, `termination`,
`maternity`, `other` (`02_DOMAIN.yaml` `enums.supporting.document_order_type`). Each value
selects a **template section** and a **field subset**; it never selects free text. `other` is
restricted to operational orders (`schedule_change`, `delegation`, `salary_change`) and must be
rejected for leave/termination/maternity events by the generator.

## 3. Numbering

Format: `{PREFIX}-{YYYY}-{NNNN}`, allocated per organization, family and calendar year.
`NNNN` is zero-padded, starts at 1, is gap-free and is never reused, including after voiding.

| family | prefix | example | display line in the document |
|---|---|---|---|
| offer | `OF` | `OF-2026-0007` | `Nr. OF-2026-0007 din 08.03.2026` |
| cim | `CIM` | `CIM-2026-0007` | `Nr. CIM-2026-0007 din 08.03.2026` |
| ordin | `ORD` | `ORD-2026-0045` | `Nr. ORD-2026-0045 din 08.03.2026` |
| adeverinta | `ADE` | `ADE-2026-0012` | `Nr. ADE-2026-0012 din 08.03.2026` |

Rules:

- Allocation happens inside the generation transaction: `SELECT ... FOR UPDATE` on the
  `(organization_id, family, year)` sequence row, or a transaction-scoped advisory lock with the
  same key; `UNIQUE (organization_id, family, year, seq)` is the backstop.
- Number and document row are committed together. A rollback releases the number only if the
  transaction rolled back before commit; after commit the number is burned even if the file
  write is retried (the retry reuses the same document row and number).
- Idempotency: a repeated `Idempotency-Key` returns the original document, never a new number.
- The numbering year is the virtual clock year (`Clock.today()`), not the wall clock.
- Offer acceptance does not renumber; the CIM gets its own number.
- A reinstated document (new version after void) gets a new number and references the voided
  one in the `document.reissued` audit event (`replaces_doc_number`).

---

## 4. Field maps

Field keys are render-context paths; the source is the canonical field in `02_DOMAIN.yaml`
(SPEC v1.1.0). If a column is renamed, this map and the templates change together. The
employer fields used by the legal documents are now present in the domain: `organizations.idno`
(canonical identifier), `organizations.fiscal_code` (generated alias of `idno`), `address`,
`bank_name`, and `bank_iban`. The generator never invents a value; missing optional values are
recorded as `document_context_incomplete` in the audit event.

Common context (all families):

| field | source | type | format | required |
|---|---|---|---|---|
| `org.legal_name` | `organizations.legal_name` | string | as registered | yes |
| `org.fiscal_code` | `organizations.fiscal_code` (alias of `idno`) | string | 13 digits (synthetic in demo) | yes |
| `org.address` | `organizations.address` | string | locale format | conditional |
| `org.bank_iban`, `org.bank_name` | `organizations.bank_iban`, `organizations.bank_name` | string | only for `cim` | cim only |
| `doc.number`, `doc.date` | allocated number, `Clock.today()` | string, date | `nr` + `dd.MM.y` in body | yes |
| `doc.locale` | render request | enum | `ro`, `ru`, `en` | yes |
| `doc.template_version` | `document_templates.template_version` | integer | footer only | yes |
| `signature.*` | `SignaturePort` | object | §11 | yes |

### 4.1 `offer` — Offer letter

| field | source | format | required |
|---|---|---|---|
| `candidate.full_name` | `candidates.first_name` + `last_name` | `Last First` (locale order) | yes |
| `candidate.address` | `people.address` when `candidates.person_id` is set, else the candidate profile address | free text | yes |
| `candidate.email` | `candidates.email` | as stored | yes |
| `position.title` | `positions.title` | as stored | yes |
| `org_unit.name` | `org_units.name` | as stored | yes |
| `offer.offer_no` | `offers.offer_no` | `OF-YYYY-NNNN` | yes |
| `offer.salary` | `offers.salary_amount` + `offers.currency` | money §7 | yes |
| `offer.term_type` | `offers.term_type` | `indefinite` / `fixed_term` → localized `docs.term.*` | yes |
| `offer.start_date` | `offers.start_date` | date long | yes |
| `offer.probation_end_date` | `offers.probation_end_date` | date long | yes (blank when no probation) |
| `offer.work_schedule` | `work_schedules.name` (+ `kind`) | label from `docs.schedule.*` | yes |
| `offer.weekly_hours` | `work_schedules.weekly_hours` | number + unit | yes |
| `offer.reporting_to` | manager person name via `employees.manager_employee_id` | as stored | yes |
| `offer.valid_until` | `offers.expires_at` | date long | yes |
| `offer.accept_reference` | `offers.acceptance_token_hash` (never printed) | QR + short reference | yes |

Fixed template sentences: the offer is not the CIM; employment starts after the CIM is signed;
the salary is gross; the probation clause cites art. 60; annual leave is 28 calendar days
(art. 113). No other legal claim is allowed.

### 4.2 `cim` — Individual employment contract

| field | source | format | required |
|---|---|---|---|
| `employee.full_name` | `people.first_name` + `last_name` (+ `middle_name`) | `Last First` | yes |
| `employee.national_id` | `people.national_id` (IDNP) | 13 digits, full (synthetic) | yes |
| `employee.birth_date` | `people.birth_date` | date long | yes |
| `employee.address` | `people.address` | free text | yes |
| `contract.contract_no`, `contract.date` | `employment_contracts.contract_no`, allocated date | §3 | yes |
| `contract.term_type` | `employment_contracts.term_type` | `indefinite` / `fixed_term` | yes |
| `contract.start_date` | `employment_contracts.start_date` | date long | yes |
| `contract.end_date` | `employment_contracts.end_date` | date long | fixed-term only |
| `position.title` | `positions.title` | as stored | yes |
| `org_unit.name` | `org_units.name` | as stored | yes |
| `schedule.kind`, `schedule.weekly_hours` | `work_schedules.kind`, `weekly_hours` | localized label + number | yes |
| `contract.fte` | `employment_contracts.fte` | `1,0` / `0,5` | yes |
| `contract.gross_salary` | `employment_contracts.gross_salary` + `currency` | money | yes |
| `contract.probation_months` | `employment_contracts.probation_months` | integer 0..6 | yes (0 = no clause) |
| `contract.annual_leave_days` | config (28) + policy version | integer | yes |
| `contract.weekly_hours` | `employment_contracts.weekly_hours` | number | yes |
| `employee.employee_no` | `employees.employee_no` | string | yes |

Fixed sections: parties, object of the contract, rights and obligations, working time and rest,
remuneration, probation (conditional), liability, termination, final clauses, signatures,
annexes. Each section's legal wording is part of the template; only the fields above are
injected.

### 4.3 `ordin` — Employer order (`order_type`)

Shared: `order.number`, `order.date`, `order.type`, `organization`, `employee.full_name`,
`employee.employee_no`, `position.title`, `org_unit.name`, `signature.*`, `legal_basis`.

**`order_type: leave`**

| field | source | required |
|---|---|---|
| `leave.type` | `absence_types.code` → localized `absence_type.*` | yes |
| `leave.start_date`, `leave.end_date` | `absences.starts_on`, `absences.ends_on` | yes |
| `leave.days` | `absences.days_count` (unit from `absences.unit`) | yes |
| `leave.working_days` | `absences.working_days_count` | yes |
| `leave.balance_before`, `leave.balance_after` | `leave_balances` snapshot in the trace | yes |
| `leave.request_no` | `requests.request_no` | yes |
| `leave.policy_version` | `decision_traces.policy_version` | yes |
| `leave.legal_basis` | `docs.basis.leave` (fixed phrase, art. 113/115) | yes |

**`order_type: termination`**

| field | source | required |
|---|---|---|
| `termination.ground` | `offboarding_cases.reason` → localized `docs.ground.*` | yes |
| `termination.ground_article` | `offboarding_cases.notice_basis` (85(1), 85(2), 63(2), fixed-term) | yes |
| `termination.last_working_day` | `offboarding_cases.last_working_day` | yes |
| `termination.notice_start` | `offboarding_cases.notice_start_date` | yes |
| `termination.notice_days` | `offboarding_cases.notice_days` | yes |
| `termination.unused_days` | `offboarding_cases.unused_leave_days` | yes |
| `termination.compensation_amount` | `offboarding_cases.compensation_amount` + `currency` | yes |
| `termination.access_revocation_date` | `offboarding_cases.termination_date` | yes |
| `termination.handover_owner` | employee/manager full name | yes |
| `termination.withdrawal_deadline` | `offboarding_cases.withdrawal_deadline` (art. 85) | conditional |

**`order_type: maternity`**

| field | source | required |
|---|---|---|
| `maternity.certificate_no`, `maternity.certificate_date` | medical certificate reference on the request | yes |
| `maternity.start_date`, `maternity.end_date` | `absences.starts_on`, `absences.ends_on` | yes |
| `maternity.calendar_days` | `absences.days_count` (126, 140 or 182) | yes |
| `maternity.basis` | `docs.basis.maternity` (art. 124) | yes |

**`order_type: other`** — operational only. `order.subtype` ∈ `schedule_change`,
`delegation`, `salary_change`; plus `order.effective_date` and `order.note` (≤120 characters,
never legal wording). The generator rejects `other` for leave/termination/maternity events.

### 4.4 `adeverinta` — Employment certificate

| field | source | format | required |
|---|---|---|---|
| `certificate.number`, `certificate.date` | allocated | §3 | yes |
| `employee.full_name`, `employee.national_id` | `people.*` | as stored | yes |
| `position.title`, `org_unit.name` | as stored | yes |
| `employment.hire_date` | `employees.hire_date` | date long | yes |
| `employment.term_type` | `employment_contracts.term_type` | localized | yes |
| `employment.status` | `employees.status` | localized | yes |
| `employment.current_salary` | `employment_contracts.gross_salary` | money, only when `include_salary=true` | conditional |
| `certificate.purpose` | `purpose_code` enum → `docs.purpose.*` | fixed phrase | yes |
| `certificate.issued_to` | `self` / `authority` | label | yes |

`purpose_code` ∈ `bank`, `visa`, `embassy`, `notary`, `other_institution`. Free-text purpose is
rejected: the phrase "se eliberează pentru …" must not be composable by the user, or the
document could state a purpose it does not support.

## 5. Render pipeline

```
event/request
  -> authorize (04_API, 13_RBAC)
  -> assemble context (application read models; no lazy ORM in templates)
  -> freeze snapshot: policy_version, calendar_version, template_id, facts_snapshot
  -> validate context (§5.1)
  -> render docxtpl in a SandboxedEnvironment
  -> validate output (§5.2)
  -> deterministic package (§6)
  -> compute hashes (§7)
  -> write immutable bytes (§8)
  -> insert documents row + Event + AuditLog (same UoW)
  -> emit outbox notification
```

### 5.1 Context validation (before render)

- Required fields present and non-empty; dates in the correct order; `salary > 0`;
  `idnp` is 13 digits; `probation_months` in 0..6; `calendar_days` in 1..366.
- Locale is one of `ro`, `ru`, `en`; template exists and is `active` (or explicitly pinned for
  a historical re-render).
- `order_type` is present for `ordin` and consistent with the trigger.
- The renderer refuses a context that contains any object outside the allow-list (no ORM
  entities, no arbitrary objects) — a JSON round-trip is mandatory.
- Failure returns 422 `document_context_invalid` with field list; nothing is stored.

### 5.2 Output validation (after render)

- No unresolved placeholders: scan for `{{`, `{%`, `${`, `<<`; if found → 500
  `document_render_error`, nothing stored, alert log line (no PII).
- Required sections present per family (e.g. CIM has 10 sections) — a structural check on the
  document XML, not on the visible text.
- The translation notice is present in every ru/en document.
- The template version and document number appear in the footer/header block.
- Empty tables where a table is mandatory (e.g. annex list with zero rows) are allowed only if
  the family allows it; `cim` allows no annexes.

### 5.3 Rendering environment

- `docxtpl` + Jinja2 `SandboxedEnvironment`; allowed: variable substitution, `{% if %}`
  on boolean flags, `{% for %}` over pre-shaped lists. Forbidden: filters beyond
  `|trim`, attribute calls, method calls, macros, includes, `{% set %}` of computed values.
- No network, no filesystem, no clock inside the template; all values are pre-formatted strings
  or numbers.
- Numbers and dates are formatted by the application formatter (`07_I18N.yaml` §7), not by
  Jinja filters, so the document and the UI cannot disagree.

---

## 6. Deterministic package and reproducibility

Goal: the same template + the same frozen context produce byte-identical DOCX, so the stored
SHA-256 is verifiable and AC-11 hash assertions are meaningful.

- ZIP entry order is fixed: `[Content_Types].xml`, `_rels/.rels`, `word/document.xml`, then the
  remaining parts in lexicographic order.
- All ZIP entries use the fixed timestamp `1980-01-01T00:00:00Z`, `external_attr` `0o644`, and
  `ZIP_DEFLATED` level 9.
- `docProps/core.xml`: `creator` = `StaffLoop`, `lastModifiedBy` = `StaffLoop`, `created` and
  `modified` = the document's `generated_at` truncated to seconds (part of the frozen context,
  therefore stable for a given document).
- No random ids in the package; `docProps/app.xml` is removed if the renderer adds volatile data.
- The generated file name is `StaffLoop_{FAMILY}_{doc_number}_{locale}.docx`.

Determinism is tested by rendering the same context twice and comparing bytes and hashes.

---

## 7. Hashes

| hash | input | stored in | purpose |
|---|---|---|---|
| `template_sha256` | template `.docx` bytes | `document_templates.sha256`, copied to `documents.template_sha256` | prove which template produced the file |
| `sha256` | generated `.docx` bytes | `documents.sha256` | immutability and delivery integrity |
| `context_digest` | canonical JSON of the frozen render context (sorted keys, UTF-8, no whitespace) | `audit_logs.after_json` of the `document.generated` event | audit replay / regeneration |
| `manifest_digest` | canonical JSON projection of the dossier manifest (excluding volatile fields) | audit event, `X-Dossier-SHA256` | stable dossier identity |

Algorithms: SHA-256 only, lowercase hex, no truncation in storage. The UI shows a truncated
value with a copy action (`05_UI.md` §5.13); CSV/ZIP manifests carry the full value.

The `documents` table stores the three columns the brief requires (`template_version`,
`template_sha256`, `sha256`) plus the template identity. `context_digest`, the generating actor
and the policy version are not columns of `documents`; they are written into the
`document.generated` audit event, which is immutable and hash-chained. A reissue chain is also
an audit relation, not a column.

Verification: `make documents-verify` recomputes `sha256` for every row and reports mismatches;
the same logic backs `GET /employees/{id}/dossier` manifest generation. A mismatch is a
`document.integrity_failed` audit event and a failed health check, never a silent repair.

## 8. Immutable storage

Port: `DocumentStorage`
- `put_immutable(key: str, data: bytes) -> StoredObject(sha256, size_bytes)`
- `get(key) -> bytes`
- `exists(key) -> bool`
- no `update`, no `delete` in Tier-0 (retention is out of scope; a documented `purge` job is
  Tier-1 and must be audited)

Key: `documents/{organization_id}/{yyyy}/{mm}/{document_id}/{sha256}.docx`

Local adapter (Tier-0): `var/documents/...`, relative to the app volume (`.gitignore`d).
- Create with `O_CREAT | O_EXCL | O_WRONLY`; `EEXIST` is success only if the bytes hash to the
  same value, otherwise `document_storage_conflict`.
- `fsync` the file, then `fsync` the directory.
- `chmod 0440` after write; the process user owns it and the file is never opened for write
  again.
- Max document size 5 MB; max ZIP 200 MB.

Ordering with the database: write bytes first (idempotent by key), then insert the row and
commit. If the commit fails, the file is orphaned but harmless; the reconciliation job logs
`document.orphan` and never deletes automatically. If the write succeeds and the DB row is later
voided, bytes stay.

`documents` (columns per `02_DOMAIN.yaml`):

| column | type | notes |
|---|---|---|
| `id` | uuid | PK |
| `organization_id` | uuid | FK |
| `family` | text + CHECK | §2 |
| `order_type` | text + CHECK, nullable | required for `ordin` |
| `locale` | text + CHECK | `ro`, `ru`, `en` |
| `template_id` | text | derived `{family}.{locale}.v{template_version}`; stored for traceability |
| `template_version` | integer | |
| `template_sha256` | text | §7 |
| `status` | text + CHECK | `draft`, `generated`, `voided` |
| `doc_number` | text | §3, unique per organization |
| `issued_on` | date | document date used in the body |
| `employee_id`, `candidate_id`, `offer_id`, `request_id`, `offboarding_case_id` | uuid, nullable | subject links (no generic subject_type/subject_id) |
| `file_name` | text | download name |
| `storage_key` | text | §8 key |
| `mime_type` | text | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `size_bytes` | integer | |
| `sha256` | text | 64 hex |
| `generated_at` | timestamptz | |
| `voided_at`, `voided_reason` | timestamptz, text | set only on void |
| `created_at`, `updated_at`, `version` | | standard |

Immutability rules: no `UPDATE` of `sha256`, `storage_key`, `template_*`, `doc_number`; only
`status`, `voided_*`, `version` may change. Enforced by a repository guard or a DB trigger
(W2 decides the mechanism; the constraint is normative). `generated_by`, `policy_version`,
`context_digest` and `replaces_doc_number` live in the audit event (§7), so no extra columns are
required.

## 9. Employee dossier ZIP

Route: `GET /employees/{id}/dossier?format=zip` (HTML page without `format`). Generated on
demand from immutable documents; no ZIP is persisted in Tier-0.

Structure (exact, no extra entries):

```
StaffLoop_dossier_{employee_no}_{yyyyMMdd}.zip
  metadata.json
  audit.csv
  documents/{family}_{doc_number}_{locale}.docx
```

- `documents/` entries are sorted by `(family, doc_number, locale)`; the path is the same
  naming rule as the generated file name.
- Only `status = generated` (and historically `voided` when `include_voided=true`) is included;
  `include_voided` defaults to false. The manifest lists what is included, including voided
  files, with their status.
- ZIP determinism: fixed entry timestamp `1980-01-01`, `ZIP_DEFLATED` level 9, `external_attr`
  `0o644`, no directory entries, entries ordered `metadata.json`, `audit.csv`, `documents/*`.
- `X-Dossier-SHA256` response header carries `manifest_digest` (§7); the ZIP file hash is not
  promised stable because the archive is generated from a mutable document set (a new document
  legitimately changes it).

### 9.1 `metadata.json` (schema `manifest_version: "1.0"`)

The example below abbreviates hashes and ids with `…` for readability. A real manifest contains
full 64-hex hashes and UUIDs; the contract test validates types and lengths.

```json
{
  "manifest_version": "1.0",
  "generated_at": "2026-12-11T10:15:00+02:00",
  "generated_by": {"user_id": "…", "role": "hr"},
  "organization": {"legal_name": "…", "idno": "…"},
  "employee": {
    "employee_no": "E-0007",
    "full_name": "…",
    "idnp": "…",
    "hire_date": "2025-02-03",
    "status": "active",
    "termination_date": null
  },
  "counts": {"documents": 3, "audit_entries": 41, "absences": 2},
  "documents": [
    {
      "family": "cim",
      "doc_number": "CIM-2025-0007",
      "locale": "ro",
      "template_id": "cim.ro.v1",
      "template_version": 1,
      "template_sha256": "…",
      "sha256": "…",
      "size_bytes": 51234,
      "generated_at": "2025-02-03T09:00:00+02:00",
      "status": "generated",
      "file": "documents/cim_CIM-2025-0007_ro.docx"
    }
  ],
  "audit": {"entries": 41, "file": "audit.csv", "first_hash": "…", "last_hash": "…"},
  "disclaimer": "Synthetic demo data. No legal effect."
}
```

`idnp` is included in full because the dossier is a legal artifact; it is synthetic in the demo
and the route is access-controlled (`05_UI.md` §5.14). The UI masks it; the ZIP does not.

`manifest_digest` = SHA-256 over the canonical JSON of `{manifest_version, organization.idno,
employee.employee_no, employee.full_name, documents[].{sha256, template_id, template_version},
audit.last_hash}` with sorted keys — volatile fields (`generated_at`, `generated_by`, counts)
are excluded so the digest identifies the document set, not the download.

### 9.2 `audit.csv`

| column | type | notes |
|---|---|---|
| `seq` | integer | audit chain sequence |
| `occurred_at` | ISO-8601 | UTC with offset |
| `actor_id` | uuid | no names |
| `actor_role` | text | role at the time |
| `action` | text | e.g. `document.generated`, `request.approved` |
| `entity_type` | text | canonical entity name |
| `entity_id` | uuid | |
| `outcome` | text | `ok`, `denied`, `failed` |
| `trace_id` | text | nullable |
| `prev_hash` | text | 64 hex |
| `hash` | text | 64 hex |

The CSV is UTF-8 (no BOM, machine artifact), `,` separator, LF line endings, RFC 4180 quoting,
header row exactly as above. No PII beyond identifiers.

---

## 10. CSV exports

Both exports are generated from `payroll_export_rows` and the `absences` / `holiday_calendars`
data; they are read-only, idempotent and safe to retry. The route returns the file with
`X-Export-SHA256` (`04_API.yaml`).

`payroll_export_rows` (columns per `02_DOMAIN.yaml`):
`id, organization_id, employee_id, absence_id, export_kind, period_month, pay_code,
absence_type_code, days, hours, amount, currency, description, export_batch_id, generated_at,
created_at, updated_at, version`.

- `export_kind` ∈ `pontaj` | `borderou` (defined here; not a statutory value).
- `period_month` is the first day of the month; the CSV renders it as `YYYY-MM`.
- `amount` and `currency` exist in the domain but are **not exported**: payroll calculation is a
  non-goal. The pay code is the interface to the payroll system.
- A row is per employee × absence × pay code; the sick split produces `SICK_ER` and
  `SICK_CNAS` rows. The split is written once, at recording time (`AC-14`), and never recomputed
  in the export layer.

### 10.1 Encoding and format rules (both files)

- UTF-8 **with BOM** (Excel on a Romanian/Russian Windows locale reads UTF-8 without BOM
  incorrectly).
- Separator `;` because the decimal separator is `,`.
- CRLF line endings, one header row, no totals row, no blank lines (the header row is the only
  row of an empty period).
- Dates `dd.MM.y`; numbers with decimal comma; no thousands separators.
- Quoting: RFC 4180, only when a field contains `;`, `"` or a newline.
- File name: `pontaj_{YYYY-MM}.csv`, `borderou_{YYYY-MM}.csv`; `Content-Disposition:
  attachment`, `Content-Type: text/csv; charset=utf-8`.
- Missing period → 422 `period_required`; future period → 422 `period_in_future`.
- Stable column order; adding a column is a breaking change and needs a spec patch
  (`09_TASKS.yaml`, CSV contract test).
- CSV headers are machine identifiers, not UI strings: they are exempt from the i18n catalog
  (`07_I18N.yaml` §6a) and covered by the CSV contract test instead.

### 10.2 `pontaj` — monthly timesheet grid

One row per employee per period (`export_kind = 'pontaj'`). Day cells are computed at export
time from absences and the holiday calendar (they are not stored per day), and contain a pay
code (§10.4) or are empty for a non-working day.

| # | column | example | notes |
|---|---|---|---|
| 1 | `employee_no` | `E-0007` | |
| 2 | `employee_name` | `Popescu Ana` | `Last First` |
| 3 | `org_unit` | `Operațiuni` | localized |
| 4 | `position` | `Specialist` | localized |
| 5 | `period` | `2026-03` | from `period_month` |
| 6 | `term_type` | `fixed_term` | `employment_contracts.term_type` |
| 7 | `fte` | `1,0` | decimal comma |
| 8 | `work_schedule` | `weekly` | `work_schedules.kind` |
| 9–39 | `day_01` … `day_31` | `BASE` | empty when the day does not exist or is non-working |
| 40 | `days_worked` | `18` | integer |
| 41 | `days_annual_leave` | `2` | |
| 42 | `days_sick_employer` | `3` | |
| 43 | `days_sick_cnas` | `2` | |
| 44 | `days_unpaid` | `0` | |
| 45 | `days_maternity` | `0` | |
| 46 | `days_parental` | `0` | |
| 47 | `days_time_off` | `0` | |
| 48 | `days_absent` | `0` | unexcused |
| 49 | `total_paid_days` | `23` | worked + paid leave + employer sick + holiday |
| 50 | `total_unpaid_days` | `2` | unpaid + unexcused |

Day cells never contain a diagnosis, a document number or free text. Holidays use `HOL`; a
non-working weekend day is empty (the schedule defines it), not `HOL`.

### 10.3 `borderou` — leave and absence statement

One row per employee × absence type × pay code × period (`export_kind = 'borderou'`); sick
appears as up to two rows because of the employer/CNAS split. Columns 9–14 are joined from
`absences`, `requests` and `documents`; the rest come from `payroll_export_rows`.

| # | column | example | source |
|---|---|---|---|
| 1 | `employee_no` | `E-0007` | `employees.employee_no` |
| 2 | `employee_name` | `Popescu Ana` | `people.first_name/last_name` |
| 3 | `org_unit` | `Operațiuni` | `org_units.name` |
| 4 | `period` | `2026-03` | `period_month` |
| 5 | `absence_type` | `sick` | `absence_type_code` |
| 6 | `pay_code` | `SICK_ER` | `pay_code` |
| 7 | `days` | `5` | `days` |
| 8 | `unit` | `calendar_days` | `absence_types.unit` |
| 9 | `start_date` | `02.03.2026` | `absences.starts_on` (empty for non-absence rows) |
| 10 | `end_date` | `06.03.2026` | `absences.ends_on` |
| 11 | `payer` | `employer` | derived from the pay-code table (§10.4) |
| 12 | `request_no` | `REQ-2026-0031` | `requests.request_no` via the absence |
| 13 | `order_doc_number` | `ORD-2026-0045` | `documents.doc_number` via the absence |
| 14 | `source_absence_id` | uuid | `absence_id` |
| 15 | `description` | `cap: 15 days/year, 3 used before` | `description`, no medical data |

`description` is generated from the sick-cap state (`AC-14`) and never contains a diagnosis, a
certificate number or a document scan reference.

### 10.4 Pay codes

Internal payroll interface codes. They are not statutory values and must be confirmed with the
client's payroll provider before production use; shipping them in the demo is an explicit
assumption, not a legal claim.

| code | ru label | ro label | en label | absence types / source | payer | used in |
|---|---|---|---|---|---|---|
| `BASE` | Отработано | Zile lucrate | Worked | worked day | employer | pontaj day cell |
| `HOL` | Нерабочий праздничный день | Zi de sărbătoare nelucrătoare | Public holiday | `holiday_calendars` | employer | pontaj day cell |
| `ANN` | Ежегодный отпуск | Concediu de odihnă anual | Annual leave | `annual` | employer | pontaj, borderou |
| `SICK_ER` | Больничный (работодатель) | Concediu medical (angajator) | Sick leave (employer) | `sick`, first 5 days/episode, max 15/year | employer | pontaj, borderou |
| `SICK_CNAS` | Больничный (CNAS) | Concediu medical (CNAS) | Sick leave (CNAS) | `sick`, beyond the employer cap | cnas | pontaj, borderou |
| `UNPAID` | Отпуск без сохранения заработной платы | Concediu neplătit | Unpaid leave | `unpaid` | none | pontaj, borderou |
| `MAT` | Беременность и роды | Concediu de maternitate | Maternity leave | `maternity` | cnas | pontaj, borderou |
| `PAR_PAID` | Отпуск по уходу за ребёнком (частично оплачиваемый) | Concediu parțial plătit pentru îngrijirea copilului | Paid parental leave | `parental_paid` | cnas | pontaj, borderou |
| `PAR_UNPAID` | Отпуск по уходу за ребёнком (без оплаты) | Concediu suplimentar neplătit | Unpaid parental leave | `parental_unpaid` | none | pontaj, borderou |
| `TIMEOFF` | Отгул (по внутренней политике) | Zi liberă acordată de angajator | Time off (policy) | `time_off` | employer | pontaj, borderou |
| `ABS` | Прогул | Absență nemotivată | Unexcused absence | derived from missing coverage, not an absence type | none | pontaj day cell |

Mapping rules:

- `annual → ANN`, `unpaid → UNPAID`, `maternity → MAT`, `parental_paid → PAR_PAID`,
  `parental_unpaid → PAR_UNPAID`, `time_off → TIMEOFF`.
- `sick` is split by the policy engine into `SICK_ER` / `SICK_CNAS` day counts. The split is
  never recomputed in the export layer: `payroll_export_rows` already holds the split produced
  at recording time (`AC-14`).
- `ABS` exists only in `pontaj` and never in `borderou`, because it is not a leave.
- Unknown absence type → the export fails with 500 `pay_code_unmapped` and an alert; it never
  writes a row with an empty code.
- Pay codes are stable English identifiers; their labels are localized per `07_I18N.yaml`
  (`accountant.pay_code.<lowercased code>`, e.g. `accountant.pay_code.sick_er`), but the CSV
  always exports the code, not the label. The label table above and the catalog are compared by
  a contract test.

## 11. Signature abstraction (mock)

Tier-0 has no real e-signature. The UI and the documents must not imply otherwise.

Port: `SignaturePort`
- `prepare(document, signers: list[Signer]) -> SignatureRequest`
- `apply(document, signature: Signature) -> SignatureRecord`
- `verify(document, record) -> bool`

Adapters: `mock` (Tier-0), `esign_real` (Tier-1). `SIGNATURE_MODE=mock` is the only accepted
value in Tier-0; any other value aborts start-up with `unsupported_signature_mode`.

`SignatureRecord`: `document_id`, `document_sha256`, `signer_id`, `signer_role`,
`signer_name`, `signed_at`, `method = "mock"`, `record_hash` (SHA-256 over the record fields).
Stored in `documents` metadata JSON and the audit log; no PKI, no timestamp authority, no claim
of qualified signature.

Document rendering: the signature block has `Angajator / Salariat / Data` (localized per
`07_I18N.yaml` §8) and a caption that comes from the template: "Semnătură demonstrativă" /
"Демонстрационная подпись" / "Demo signature". The mock adapter only fills the name, role, date
and the caption; it never draws an image or a fake stamp.

Offer acceptance is an acceptance record (token hash, timestamp, IP-free), not a signature:
`Offer.status = accepted`, `accepted_at`, `acceptance_idempotency_key`. The CIM is signed later
by the mock port.

---

## 12. Locale and legal-language rules

- RO is the binding language. RU and EN documents carry the translation notice from
  `07_I18N.yaml` §8 in the footer, above the signature block.
- The locale of a document is fixed at generation and never changed; requesting another locale
  produces a new document with its own number and hash.
- Labels come from the glossary (`config/i18n/glossary.yaml`): `ro` uses `ro_doc`/`ro`, `ru`
  and `en` use their glossary forms. `ro_forbidden_doc` values are rejected by the i18n lint on
  `docs.*` keys and by the document contract test on rendered text.
- `CNAS` and `CIM` are expanded on first use in a document; the abbreviation is used afterwards.
- Dates: long form in body text, `dd.MM.y` in tables and numbering. Money: `1.234,50 MDL`, two
  decimals. No number is formatted by the template.
- The `ordin` legal basis line is a fixed phrase per `order_type` (art. 113/115 for leave,
  art. 85 / 63(2) for termination, art. 124 for maternity) — the article is a field, the
  sentence is in the template.

---

## 13. Security, privacy, and limits

- Access: `GET /documents/{id}` and the dossier route follow `13_RBAC_MATRIX.md`; the accountant
  role can reach exports, never documents with medical content. Documents of other employees
  return 404, not 403 (`04_API.yaml`, `05_UI.md` §10).
- No PII in logs. The document render logs the document id, family, locale, hash; never the
  name, IDNP or salary. `LOG_LLM=0` is irrelevant here because no LLM is in the render path.
- Templates are code: changes go through PR review, produce a new version, and never edit an
  existing version in place.
- Stored files are not served from a public static path; a controller streams them after an
  authorization check with `Content-Disposition` and `X-Content-Type-Options: nosniff`.
- Limits: 5 MB per document, 200 MB per dossier ZIP, 500 documents per dossier; exceeding a
  limit returns 413 `dossier_too_large` with the counts.
- The demo seed uses synthetic names, IDNP and IBAN that are visibly fake; no real person or
  company data (PHASE0_BRIEF Q-03).

### 13.1 One-time acceptance link delivery

- `POST /hr/offers` is the only surface that returns the raw acceptance token: the response is
  `OfferCreateResponse` = `OfferView` + `accept_token` (raw, exactly once) + `accept_link`
  (`/documents/{id}?offer_token=<raw>` for the generated offer document). An idempotent replay
  returns `null` for both fields.
- No GET route, list, log line or audit row contains the raw token; `offers` stores only
  `acceptance_token_hash` (SHA-256). The wizard result panel shows the link once with a copy
  action and never renders it again on reload.
- The candidate opens the link on P13 (`05_UI.md` §5.13); a wrong, foreign or expired token
  returns 404 without an existence oracle, and acceptance stays single-use and time-bound
  (`04_API.yaml` `offer_accept`).

---

## 14. Tests and acceptance (AC-11)

Contract tests (T10):

- Field map ↔ template placeholders, both directions, for all 12 templates: no placeholder
  without a field, no required field without a placeholder.
- Render every family × locale from a golden context; assert no placeholder leaks, the
  translation notice is present in ru/en, and the signature caption is present.
- Determinism: same context rendered twice → identical bytes and `sha256`.
- Template version immutability: rendering a document pinned to `v1` after `v2` exists still
  uses `v1`.
- Numbering: concurrent generation of N documents yields N distinct, gap-free numbers; a retried
  idempotent request yields the original number.
- Storage: `put_immutable` twice with the same key and bytes succeeds; different bytes fail;
  no overwrite; verification detects a tampered byte.
- Dossier: ZIP entries exactly as §9; `metadata.json` validates against the schema; `audit.csv`
  header and hash chain; `manifest_digest` is stable when `generated_at` changes.
- CSV: exact header order for both exports; BOM present; CRLF; `;` separator; decimal comma;
  dates `dd.MM.y`; every absence/pay-code pair covered; no medical details; `pay_code_unmapped`
  on an unknown type.
- Glossary: every `docs.*` label equals the glossary form in all three locales.

Acceptance mapping:

| AC-11 assertion | Evidence |
|---|---|
| DOCX per locale for all 4 families | 12 templates + contract tests |
| stored immutably with template version and SHA-256 | §7, §8, verification command |
| dossier ZIP with metadata/documents/audit manifest | §9, schema + hash tests |
| no PDF in Tier-0 | `templates/` contains only `.docx`; PDF is Tier-1 (`docs/adr/0005`) |
| legal text from templates, not free LLM generation | DOC-01, sandboxed render, no LLM in the path |
| numbering stable | §3 concurrency test |
| CSV stable columns and pay codes | §10 contract test |

---

## 15. Cross-file dependencies and open items

1. **W2 (`02_DOMAIN.yaml`, `11_DATA_MODEL.sql`)** owns the table and column names; §4, §8 and
   §10 are written against SPEC v1.1.0. The employer fields used by legal documents
   (`organizations.idno`, `fiscal_code`, `address`, `bank_iban`, `bank_name`) are present in
   the domain and DDL; `fiscal_code` is a generated alias of `idno`. If a value is absent at
   runtime, the generator records `document_context_incomplete` and never invents it.
2. **W1 (`03_POLICIES.yaml`)** supplies the legal basis strings, the compensation calculator
   contract used in `ordin.termination`, and the sick split written to `payroll_export_rows`.
3. **W3 (`04_API.yaml`)** must expose `GET /documents/{id}?format=docx`,
   `GET /employees/{id}/dossier?format=zip`, and the `format=csv` variants of the two export
   routes, plus `X-Dossier-SHA256`.
4. **W7 (spec lint)** should check: 12 template ids in this file, 4 families, `order_type`
   values, the pay-code table, and the `document_templates`/`documents` columns in
   `11_DATA_MODEL.sql`.
5. **W6 (demo script)** uses the generated CIM/ordin as a visible artifact; the video must show
   the immutable metadata (template version + SHA-256) on P13.
6. **Open item DOC-P1:** template binaries and their SHA-256 are produced in T10; Phase 0 ships
   the contract only (the brief forbids generating `.docx` here).
7. **Open item DOC-P2:** native Romanian review of the four RO templates (Q-05); until then the
   legal phrases are template drafts, not reviewed legal text.
8. **Open item DOC-P3:** pay codes are an internal mapping pending confirmation with the
   client's payroll provider; they are not statutory codes.
9. **Open item DOC-P4:** the offer letter's legal effect is described in product words only
   ("employment starts after the CIM is signed"); no legal advice is given.
10. **Resolved DOC-P5:** `organizations.idno`, `fiscal_code`, `address`, `bank_iban`, and
    `bank_name` are present in `02_DOMAIN.yaml` and `11_DATA_MODEL.sql`; the templates use
    them, and optional missing values are recorded as `document_context_incomplete`.
11. **Open item DOC-P6:** the candidate address on the offer comes from `people.address` when
    `candidates.person_id` exists, otherwise from the candidate profile; `candidates` has no
    address column. The offer template treats the address as optional and prints the email
    instead when it is absent.
