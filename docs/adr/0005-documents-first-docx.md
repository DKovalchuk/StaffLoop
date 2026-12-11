# ADR-0005: Documents first-class with DOCX and immutable hashes

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

Each HR lifecycle event produces paperwork: offer, employment contract (CIM), orders (ordin),
employment certificates (adeverință). The client context is dossier-oriented. The demo must
show real artifacts, localized in RU/RO/EN, without overpromising a payroll or e-sign system.

## Decision

Use `docxtpl` to render DOCX from versioned templates. Four template families × three locales:
`offer`, `cim`, `ordin` (parameterized by `order_type`), `adeverinta`. Every generated document
stores its template version and SHA-256 in immutable storage. The employee dossier is a ZIP
containing `metadata.json`, documents, and an audit manifest. Legal wording comes from templates,
not free LLM generation. PDF via WeasyPrint is Tier-1.

## Consequences

- Realistic artifacts for the video and reviewer.
- Template changes require new versions; old documents stay valid.
- DOCX field maps and locale labels become contract-tested.
- Signature support is an abstraction with a mock provider; no claim of a real e-sign API.
- Binary documents are excluded from domain logic and stored behind a port.

## Alternatives considered

- **PDF-first:** rejected; DOCX is the HR-native artifact and easier to template.
- **HTML-to-PDF only:** deferred; PDF is Tier-1.
- **LLM-generated legal text:** rejected; legal wording must be controlled.

## References

- `SPEC/16_DOCUMENTS.md`, `SPEC/07_I18N.yaml`, `SPEC/10_ACCEPTANCE.md` AC-11
