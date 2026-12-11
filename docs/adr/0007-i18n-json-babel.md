# ADR-0007: i18n with JSON catalogs and Babel plural categories

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The UI and documents must work in RU, RO, and EN. Romanian and Russian plural rules are
non-trivial (`1 zi / 2 zile / 20 de zile`; `1 день / 2 дня / 5 дней`). Legal terminology must
be exact. Fluent was considered, but adds a runtime/tooling dependency; gettext adds a compile
step and is awkward for HTML-bearing messages.

## Decision

Use JSON catalogs keyed by dot notation, with plural forms selected by Babel’s CLDR plural
categories (`one`, `few`, `many`, `other`). Provide a single `t(key, locale, **params)` API
for Jinja, API messages, and DOCX labels. Locales: `ru`, `ro`, `en`; fallback `en`. Maintain a
machine-readable glossary and a CI lint that rejects missing keys and forbidden RO synonyms.
Dates are ISO in the API and locale-formatted in the UI; timezone is Europe/Chisinau; week
starts Monday.

## Consequences

- No `.ftl` compile/runtime; catalogs are simple JSON and easy to diff.
- Plural tests use values 1, 2, 5, 19, 20, 101.
- The `t()` API hides the implementation; Fluent/ICU can replace it later if needed.
- Legal terms are governed by the glossary, not free LLM translation.
- DOCX templates use the same keys where possible; some legal wording stays in templates.

## Alternatives considered

- **Fluent (.ftl):** rejected for extra runtime/tooling risk within the deadline; not ruled out
  for a later version.
- **gettext/.po:** rejected for the compile step and HTML message friction.
- **ICU MessageFormat:** rejected as heavier than needed for three locales.

## References

- `SPEC/07_I18N.yaml`, `config/i18n/glossary.yaml`, `SPEC/10_ACCEPTANCE.md` AC-08
