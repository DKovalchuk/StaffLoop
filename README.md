# StaffLoop

**HR lifecycle automation for a company that must keep running while HR is away.**

StaffLoop covers one employee lifecycle end-to-end:

```
candidate → interview → offer → employee → absences → leaving → terminated → alumni
```

The demo thesis: the HR specialist goes on maternity leave, her account is disabled, and
hiring, leave management, and offboarding continue through policy, delegation, and audit.

> **Status:** Phase 1 — the three lifecycle flows (hiring, absences, offboarding) work at the
> application/API boundary over PostgreSQL 16, with generated DOCX documents, all 15 agent
> tools, hash-chained audit, correlation IDs, ru/ro/en UI and a local production-like harness.
> The hiring UI (T17) and the Playwright browser e2e (T14) are complete; the demo video (T15)
> is not recorded. Public repository under the PolyForm Noncommercial 1.0.0 license
> (source-available, not OSI open source).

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

## Architecture

- Python 3.15, FastAPI, synchronous SQLAlchemy 2, Alembic, PostgreSQL 16.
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
| [`AGENT_RUN.md`](AGENT_RUN.md) | reviewer runbook: pinned image, harness, flows, token rules, known limitations |
| [`docs/runbook.md`](docs/runbook.md) | operator runbook for the prod harness |
| [`SECURITY.md`](SECURITY.md) | vulnerability reporting, scope and security controls |
| [`docs/engineering/`](docs/engineering/) | DDD, spec flow, testing, versioning, branching, CI/CD, reliability, observability, prod harness |
| [`docs/agents/`](docs/agents/) | agent onboarding map, task prompt, and TDD/DDD/review playbooks |
| [`docs/operations/`](docs/operations/) | launch, configuration and troubleshooting |
| [`docs/user/`](docs/user/) | end-user guide (RU) |
| [`docs/legal/`](docs/legal/) | Moldovan labour-code notes and sources |
| [`docs/adr/`](docs/adr/) | architecture decision records |
| [`config/`](config/) | 2026 holiday calendar, approval policy v1, i18n glossary |

## Quick start

```bash
docker compose up -d --build --wait
```

The command builds the image, starts PostgreSQL, applies migrations, seeds an empty database
and waits until the app is healthy. Open <http://127.0.0.1:8000> and use the demo persona
switcher (no passwords are stored). **Maria Ionescu** is the HR specialist whose account is
disabled during maternity leave; her rights are delegated to the director **Andrei Rusu**.
**Cristina Borta** is the employee persona for requests, calendar and documents.

No `.env`, Python, or LLM key is needed for the local demo. Subsequent starts use
`docker compose up -d --wait`; stop with `docker compose down`. Full instructions,
configuration and troubleshooting are in the [launch guide](docs/operations/launch.md);
the end-user guide is in Russian: [docs/user/README.md](docs/user/README.md).

Production-like harness (digest-pinned image, one-shot migrate, loopback only):

```bash
make prod-up        # db + migrate + app on 127.0.0.1:8000
make demo-seed      # explicit synthetic seed
make prod-smoke     # health/ready/version/metrics/login
make prod-down
```

Host-side development and verification use the repository's `Makefile`. Run `make setup`
once for host dependencies and `.env`; keep PostgreSQL on `localhost:5432`. `make verify`
runs coverage:

```bash
make verify         # lint, type, test-quality, coverage 80/90/85, spec, i18n
make security       # bandit, pip-audit, CycloneDX SBOM (gitleaks runs in CI)
make test-unit | make test-integration | make test-acceptance
make test-e2e       # Playwright against a running app
make verify-full    # verify + integration + e2e + security
```

CI runs the same gates on every PR and on `main`; the current tree collects **1,218 unit**,
**386 integration**, **209 acceptance** and **148 e2e** tests. Demo mode requires no LLM keys (`OFFLINE=1` is the
default); AI mode uses an OpenAI-compatible provider configured in local `.env`, and the
model never evaluates approval, balance, notice, compensation, or eligibility rules.

## Assigning tasks to agents

The repository includes a non-normative project map and a copy-ready task prompt for coding
agents:

- [`docs/agents/PROJECT_CONTEXT.md`](docs/agents/PROJECT_CONTEXT.md) explains what exists,
  how the layers are wired, where to look for each kind of task, and how to run and verify
  changes;
- [`docs/agents/TASK_PROMPT.md`](docs/agents/TASK_PROMPT.md) is the prompt template with
  placeholders for the task, expected result and mode (implement or research only).

To give a task to an agent, copy the prompt block from `TASK_PROMPT.md`, fill in those
fields and send it as the first message. The agent is instructed to read the project map,
`AGENTS.md`, `SPEC/00_INDEX.md`, the matching task/AC/feature and the relevant tests before
editing. If a canonical name, status, legal value or AC is missing, it should stop and list
the gap instead of inventing one. Keep secrets and real personal data out of the prompt.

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
permission. Third-party dependencies keep their own licenses; see `uv.lock`. The CycloneDX
SBOM (`sbom.cdx.json`) is generated by CI and attached to the release.

The private GHCR images are separate from the source: pull access still needs a
`read:packages` token when the package is private.

## Documentation language

Normative specs are in English. Human-facing project docs and legal notes are in Russian,
with English summaries where useful. Code, identifiers, and commit messages are in English.
