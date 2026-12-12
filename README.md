# StaffLoop

**HR lifecycle automation for a company that must keep running while HR is away.**

StaffLoop covers one employee lifecycle end-to-end:

```
candidate → interview → offer → employee → absences → leaving → terminated → alumni
```

The demo thesis: the HR specialist goes on maternity leave, her account is disabled, and
hiring, leave management, and offboarding continue through policy, delegation, and audit.

> **Status:** Phase 1 — T01–T04 merged (scaffold, domain/schema/seed, auth/RBAC/SoD/delegation,
> availability engine). Business flows follow in T05/T06. Public repository under the
> PolyForm Noncommercial 1.0.0 license (source-available, not OSI open source).

## What it demonstrates

- **Hiring:** requisition → candidate → CV profile with citations → interview slots →
  blind scorecards → offer → accepted offer creates an employee, contract, schedule,
  probation, accrual, and onboarding checklist.
- **Absences:** annual, sick, unpaid, maternity, parental; natural-language or form intake;
  deterministic checks for balance, holidays, schedule/FTE, coverage, blackout, notice, and
  documents; policy routing (auto / manager / director); three ranked alternatives;
  orders, calendar, and payroll mapping. Sick leave requires no approval.
- **Offboarding:** resignation and other triggers; notice and last working day; unused-leave
  compensation; checklist; handover; access/token revocation at date X; pending requests
  cancelled or reassigned; alumni record.
- **Automation boundary:** the machine validates, calculates, drafts, and reminds; humans
  decide and sign. The LLM is used only at the edges. The UI shows what was automated and
  what a human did.

## Architecture (planned)

- Python 3.12, FastAPI, synchronous SQLAlchemy 2, Alembic, PostgreSQL 16.
- Jinja2 + HTMX + Tailwind/daisyUI; server-rendered, no SPA.
- DDD-lite modular monolith: bounded contexts, aggregates, domain events, ports & adapters.
- Policy-as-data with a typed condition AST and replayable `DecisionTrace`.
- Virtual clock for the demo; offline-first mode without LLM keys.
- Documents: DOCX templates × RU/RO/EN, SHA-256, employee dossier ZIP.
- Reliability: idempotency keys, retries only for transient errors, circuit breaker for
  LLM/HTTP, transactional outbox, dead-letter handling.
- Observability: JSON logs with request/trace IDs, `/metrics`, `/healthz`, `/readyz`,
  `/version`, hash-chained audit log.
- Local production-like harness via Docker Compose.

## Repository map

| Path | Contents |
|---|---|
| [`SPEC/00_INDEX.md`](SPEC/00_INDEX.md) | normative specification index |
| [`SPEC/01_PRD.yaml`](SPEC/01_PRD.yaml) | product requirements, scope, KPIs |
| [`SPEC/02_DOMAIN.yaml`](SPEC/02_DOMAIN.yaml) | domain model and state machines |
| [`SPEC/11_DATA_MODEL.sql`](SPEC/11_DATA_MODEL.sql) | PostgreSQL DDL |
| [`SPEC/04_API.yaml`](SPEC/04_API.yaml) | REST surface |
| [`SPEC/12_AGENT_TOOLS.yaml`](SPEC/12_AGENT_TOOLS.yaml) | agent tool contract |
| [`SPEC/13_RBAC_MATRIX.md`](SPEC/13_RBAC_MATRIX.md) | roles, scopes, SoD, delegation |
| [`specs/features/`](specs/features/) | executable Gherkin acceptance scenarios |
| [`docs/PROJECT.md`](docs/PROJECT.md) | product brief (RU) |
| [`docs/engineering/`](docs/engineering/) | DDD, spec flow, testing, versioning, branching, CI/CD, reliability, observability, prod harness |
| [`docs/legal/`](docs/legal/) | Moldovan labour-code notes and sources |
| [`docs/adr/`](docs/adr/) | architecture decision records |
| [`config/`](config/) | 2026 holiday calendar, approval policy v1, i18n glossary |

## Quick start

T01 provides the scaffold and local harness. Business flows are added by T02+.

```bash
make setup          # uv sync, .env from .env.example
make dev            # app + postgres
make seed           # synthetic demo data
make demo-reset     # reset and reseed the demo
make verify         # lint, typecheck, tests, coverage, spec lint, security
make staging-up     # prod-like staging on :8001 (local image)
make staging-smoke  # health/ready/version on :8001
make prod-up        # production-like compose on :8000
make prod-smoke     # smoke test against the running app
```

Demo mode requires no LLM keys. AI mode uses an OpenAI-compatible provider configured in
local `.env`; the model never evaluates approval, balance, notice, compensation, or
eligibility rules.

## Legal note

Legal parameters are configuration with sources and a verification date, not legal advice.
Verified against the Moldovan Labour Code (editorial version 2026-10-28) on 2026-12-11:
annual leave 28 calendar days excluding holidays; sick pay 5 days/episode by the employer,
max 15 days/year, then CNAS; resignation notice 14 calendar days (1 month for heads/deputies/
chief accountants); all unused annual leave compensated; maternity 126/140/182; probation max
6 months; unpaid leave up to 120 days. The 2028 reform (22 working days) is a government-
approved draft, not current law. See [`docs/legal/md-labor-code-notes.md`](docs/legal/md-labor-code-notes.md).

## License and access

Public repository. The code, specifications, documentation, templates, and demo assets are
copyright © 2026 Dmitry Kovalchuk and licensed under the
[PolyForm Noncommercial 1.0.0](LICENSE) license: source-available, **noncommercial use only**,
not OSI open source. Commercial use, sublicensing, or transfer needs separate written
permission. Third-party dependencies keep their own licenses; see `uv.lock` and
`sbom.cdx.json`.

The private GHCR images are separate from the source: pull access still needs a
`read:packages` token when the package is private.

## Documentation language

Normative specs are in English. Human-facing project docs and legal notes are in Russian,
with English summaries where useful. Code, identifiers, and commit messages are in English.
