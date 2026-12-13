# Feature checkpoint — T10 documents

- **Date:** 2026-12-13
- **Scope:** T10a–T10p: render pipeline, document aggregate, template registry/storage,
  generation, API download, dossier ZIP, CSV exports, offer/CIM hiring wiring, AC-11 acceptance
- **Level:** L3 (renderer + filesystem + database + HTTP + hiring flow)
- **Status:** implemented on the stacked PR chain #60→#79; the stack is not merged into `main`
  in this session (the lead owns merges).

## Delivered

- deterministic DOCX renderer on `docxtpl` with a Jinja2 sandbox, fixed ZIP metadata, frozen
  `docProps/core.xml`, SHA-256 of artifact and template;
- `Document` aggregate with INV-DOC-01/02, numeric suffix allocation, gap-free numbering and
  optimistic locking; `document.generated`/`document.voided` events and audit;
- template registry: 12 `.docx` artifacts, manifest with hashes/fields, `make documents-hash`,
  `make documents-seed`, single-active-version repository rule;
- immutable `LocalDocumentStorage` (`var` root, `O_EXCL`, fsync, `0440`, conflict on different
  bytes, 5 MB limit);
- `GenerateDocument` use case (template → number → render → immutable write → row → audit →
  event in one transaction);
- `GET /api/v1/documents/{id}`, `GET /api/v1/employees/{id}/dossier` (self/HR/director, 404 on
  denial, `X-Dossier-SHA256`);
- dossier ZIP with `metadata.json`, `audit.csv` and sorted `documents/*.docx`; stable manifest
  digest excluding volatile fields;
- `GET /api/v1/exports/{pontaj|borderou}` with BOM/`;`/CRLF, stable 50/15-column contracts,
  pay codes and `X-Export-SHA256`;
- offer document on `CreateOffer` (when sent) and CIM on `AcceptOffer`, surfaced as
  `OfferView.document` / `OfferAcceptResponse.documents`;
- AC-11 acceptance: 12 family×locale documents, translation notice, dossier manifest.

## Evidence (run on the stack tip)

- `make test-unit` → 1160 passed (last full run before the checkpoint PR).
- `pytest tests/acceptance/test_ac11_documents.py` → 3 passed.
- `pytest tests/integration/test_hiring_documents.py` → 1 passed (offer + CIM in responses).
- `pytest tests/integration/test_documents_api.py` → 4 passed.
- `pytest tests/integration/test_payroll_exports.py tests/integration/test_exports_api.py` → 2 passed.
- `make lint`, `make type`, `make spec`, `make i18n`, `lint-imports`, `check_clock` green.
- Changed-line coverage was measured per slice (92–100%); CI full coverage was green on the
  earlier stack tip (overall 89%, domain 91%).

## Decisions

- `documents.template_id` is the UUID FK from SPEC/02/SPEC/11, not the derived text described in
  SPEC/16 §2/§8; the domain/DDL win and the SPEC/16 wording still needs a patch.
- Numbering parses the numeric suffix instead of comparing strings; this is safe for the
  three-digit legacy seed and the canonical four-digit form.
- The storage root is `var`, because the canonical storage key already starts with `documents/`.
- Offer/CIM generation runs after the hiring transaction commits; it is not atomic with the
  offer/employee row. A missing template is tolerated (no document) so the demo hiring flow does
  not break before `documents-seed`; render/storage failures propagate.
- `docxtpl` is LGPL-2.1-only and is a declared dependency, not vendored.

## Open items

1. **Seeded ORD artifact file** — `ORD-2026-0041` (renamed by PR #79) still has no file in
   `var/documents`; the dossier fails loudly for that employee. Generate it at demo-seed time or
   remove/repoint the seeded row and its absence FK.
2. **Idempotent replay of offer acceptance** — the stored response body predates document
   generation, so a replay returns empty `documents`. Writing the completed body back to the
   idempotency store is a follow-up.
3. **SPEC/16 `template_id` wording** — patch §2/§8 to the UUID FK used by SPEC/02/§11.
4. **UI** — document download/dossier/export links are API-only; T14/T17 own the UI evidence.
5. **Native Romanian legal review** — templates are structural drafts (DOC-P2).
6. **Merge order** — #60 → #61 → … → #79; CI `coverage` needs the main `fix(ci)` commit (full
   history) once the stack is rebased.

## Rollback

Revert the T10 stack in reverse order. No database migration is introduced by T10; generated
files under `var/documents` remain immutable on disk and are ignored by git. The renderer and
storage adapters are isolated behind ports, so the hiring wiring can be reverted without
touching the document tables.
