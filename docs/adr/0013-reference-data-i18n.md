# ADR-0013: Reference data and translations in the database; UI messages in catalogs

- **Status:** Accepted (owner approved 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** product owner, project lead
- **Owner decision:** statutory absence types stay code/policy-owned; admins edit labels and policy parameters only.
- **Related:** `docs/architecture/DATA_MODEL_REVIEW.md` §4; `SPEC/07_I18N.yaml`; ADR-0007

## Context

StaffLoop speaks ru/ro/en. The initial schema sometimes stores a `name_key` resolved from code
catalogues, sometimes a `name`, and relies on CHECK constraints for vocabularies. The product
needs an admin panel where reference labels (absence types, roles, permissions, pay codes) are
editable without a release, while UI strings and legal document text must stay reviewable and
immutable.

## Decision

Use three storage strategies by content type:

1. **UI messages** (buttons, errors, plurals) stay in `config/i18n/{ru,ro,en}.json`, versioned
   with code, checked by `i18n-lint` and glossary rules. They are not editable at runtime.
2. **Reference labels** live in `reference_labels(namespace_code, item_code, locale_code,
   label, description)`, keyed by natural keys, with `locales` and `reference_namespaces`.
   This is not a polymorphic entity-translation table: business tables keep their own typed
   columns; the label registry only translates dictionary items.
3. **Document content** stays in per-locale DOCX templates with version + SHA-256; generated
   documents are immutable.

Additional rules:

- No `name_ru/name_ro/name_en` columns. Adding a locale must not require DDL.
- `locales` has a fallback chain; resolution is requested locale → `en` → code. Missing labels
  are a seed/lint error, never an empty string.
- Status vocabularies are code enums; their labels are translatable, but new statuses cannot be
  created in the admin panel (`is_extensible = false`) because that would break state machines.
- Configurable sets (absence types, roles, pay codes, document families) are typed tables whose
  labels come from `reference_labels`. Statutory absence types are not user-extensible; only
  policy parameters and translations are editable.
- Reference data is cached with a version; changes emit `reference.updated` through the outbox.
- Admin responses return all locales; user-facing responses return `code` + localized `label`.
- **Ownership:** the `platform` context owns `locales`, `reference_namespaces`,
  `reference_labels` and their read model; the `administration` context owns the T03
  mutation use cases, authorization, audit and cache invalidation. This keeps the shared
  read model independent of the admin API while preserving one writer.

## Consequences

- Translating a label is a data change; adding a locale is a data change, not a migration.
- Seeds must ship all three locales; a completeness test and a lint enforce it.
- The UI needs a label lookup with caching, not a compile-time key for every dictionary item.
- Reference data remains small and joins stay indexed by `(namespace, item, locale)`.
- DOCX and UI text keep their existing immutability/review guarantees.

## Alternatives considered

- **Three columns per table:** rejected; NULLs, DDL per locale, no fallback, violates 3NF.
- **Generic `translations(entity_type, entity_id, field, locale, value)`:** rejected; no FK to
  the entity, EAV semantics, hard to query and validate.
- **Everything in DB, including UI strings:** rejected; runtime edits bypass review and i18n
  lint, and plural rules belong to the catalogue format.
- **Everything in JSON, including dictionary labels:** rejected; admins cannot rename or
  translate reference data without a release, which contradicts the admin requirement.
