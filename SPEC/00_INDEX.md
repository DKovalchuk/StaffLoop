# StaffLoop — Specification Index

**SPEC_VERSION:** 1.10.0 (Phase 1, 2026-12-18)
**Status:** Phase 1 active — T01 scaffold, T02 (domain, schema v2, audit chain, virtual clock,
demo seed through hiring), T03 (authentication, sessions, RBAC/ABAC, SoD, delegation, admin
API) and the T04 availability engine are complete; T04's AC-02/AC-03/AC-13/AC-16 acceptance
evidence is verified at the API boundary by T16 (F-T04 checkpoint); T05 policy engine is
complete at the domain and API boundaries (T16); T08 hiring is complete at the application/API boundary
(AC-01), the hiring UI and P13 accept page are complete (T17), and T19 records the AC-01
hire-evidence interpretation (D-55); T18 seeds
the Technology unit and the Backend Developer position used by the AC-01 acceptance; T06
request/approval/outbox is complete at the request/API boundary (AC-02/03/04/09/14) and T16
re-verifies the API-bound leave evidence (F-T04 checkpoint); T09 offboarding is complete at the
application/API boundary (AC-05, offboarding half of AC-06) with T07 owning the UI path and
T10 the termination documents; T11a adds the agent-token/admin API and schema v7; T21a adds the one-time payroll export-token store and schema v8; T11 is delivered
(15/15 tools, LLM/offline/resilience layer) and its AC-07/AC-12 evidence plus the F-T11
feature checkpoint are verified by T22; T14 completes the browser e2e, release evidence and
R-0.1.0 checkpoint; T23–T25 add the cross-project
correlation/tracing rollout defined in SPEC/20; business flows follow T05+.
T26 adds the time-boxed Azure Container Apps demo with ephemeral PostgreSQL and a
static waiting page (ADR-0018). ADR-0019 moves the supported runtime to Python 3.15,
with the runtime, lockfile, Docker, CI, and documentation aligned. ADR-0020 makes the
product version single-source and defines the canonical `/version` payload and image
build identity.
**Normative language:** English. Human summaries may be Russian.
**Source of truth:** this `SPEC/` tree. Code must conform; deviations require a spec patch
or ADR.

## 1. Product in one sentence

Build a demo-complete HR lifecycle app (`candidate → employee → absences → offboarding`)
that keeps running while the HR specialist is on maternity leave, shows the boundary between
automated work and human decisions, and runs locally via Docker without LLM keys.

## 2. Locked decisions

- **Runtime:** Python 3.15, FastAPI, synchronous SQLAlchemy 2, Alembic, Pydantic v2,
  PostgreSQL 16, psycopg3.
- **UI:** Jinja2 + HTMX + Tailwind/daisyUI, server-rendered, minimal Alpine. Assets vendored;
  no CDN; CSS built into the image.
- **Architecture:** DDD-lite modular monolith; bounded contexts and aggregates (incl. `administration`); domain events;
  ports & adapters; no CQRS, event sourcing, or microservices.
- **Spec flow:** spec-first; executable Gherkin in `specs/features/`; pytest-bdd binds steps
  to application/API level; Playwright covers UI e2e.
- **i18n:** RU/RO/EN, fallback EN; JSON catalogs + Babel plural categories; exact legal glossary.
- **Documents:** DOCX via docxtpl; 4 template families × 3 locales; immutable files with
  SHA-256; employee dossier ZIP. PDF is Tier-1.
- **LLM:** provider-agnostic OpenAI-compatible adapter; structured outputs; offline-first;
  LLM never evaluates approval, balance, notice, compensation, or eligibility rules.
- **Time:** all date math through `staffloop.core.clock.Clock.now()`; virtual clock in `demo_state`;
  timezone `Europe/Chisinau`.
- **Jobs:** APScheduler in-process + transactional outbox; no Redis.
- **Auth:** local email+password (Argon2id PHC) plus signed server-side session, demo role switcher; SSO
  (OIDC/SAML/LDAP) is schema-ready but not implemented in Tier-0; scoped agent tokens; mutations
  are two-phase (`dry_run → preview → confirm`) with idempotency keys.
- **Delivery:** public GitHub repo under PolyForm Noncommercial 1.0.0; Docker Compose
  (app + Postgres + migrate); local production-like harness; no permanent public demo
  and no real staging. T26/ADR-0018 adds a time-boxed synthetic Azure demo with
  scale-to-zero containers and an ephemeral database.
- **Quality gates:** domain 90% branch, overall 80%, changed lines 85%, all AC covered; qualitative
  test matrix (happy/negative/boundary/side effects) is normative;
  ruff, mypy, pytest, pytest-bdd, Playwright, gitleaks, bandit, semgrep, trivy, SBOM.
- **License/IP:** owner retains copyright; PolyForm Noncommercial 1.0.0 (source-available, not OSI open source); commercial use needs written permission; no open-source claim.

## 3. File map

| File | Contents |
|---|---|
| `00_INDEX.md` | this index, locked decisions, invariants |
| `01_PRD.yaml` | goal, personas, scope tiers, KPIs, constraints, success criteria |
| `02_DOMAIN.yaml` | entities, fields, relationships, state machines, invariants, domain events |
| `03_POLICIES.yaml` | absence types, legal defaults, fact vocabulary, condition DSL, approval policy v1 |
| `04_API.yaml` | REST surface, request/response schemas, errors, auth, idempotency |
| `05_UI.md` | pages, routes, HTMX partials, demo panel, trace viewer, states |
| `06_SEED.yaml` | synthetic organisation, 12+ personas, HR on maternity, requests, hiring seed |
| `07_I18N.yaml` | locales, key naming, plural categories, glossary, lint rules |
| `08_NFR.yaml` | run profiles, offline guard, security, reliability, observability, delivery |
| `09_TASKS.yaml` | ordered Phase 1 backlog T01–T25 with deps, estimates, DoD, AC refs |
| `10_ACCEPTANCE.md` | AC-01…AC-16 criteria and executable feature links |
| `11_DATA_MODEL.sql` | PostgreSQL 16 DDL for all tables, including identity, RBAC and reference labels |
| `12_AGENT_TOOLS.yaml` | 15 agent tools, JSON schemas, two-phase protocol, scopes |
| `13_RBAC_MATRIX.md` | roles × actions × scopes, ABAC, delegation, SoD |
| `14_AVAILABILITY.md` | schedules, holidays, coverage, leave conflicts, interview slots |
| `15_POLICY_ENGINE.md` | typed AST, facts, trace, veto, alternatives, calculators, effective dating |
| `16_DOCUMENTS.md` | DOCX templates, fields, numbering, hashes, dossier, CSV exports |
| `17_DEMO_SCRIPT.md` | ≤115 s storyboard, shots, overlays, recording checklist |
| `18_TEST_PLAN.md` | test pyramid, coverage gates, AC mapping, fault injection, e2e |
| `19_DELIVERY_SECURITY.md` | public repo/license/access, AGENT_RUN, compose prod, offline, GHCR, threat model |
| `20_TRACING.md` | request/correlation/causation ids, propagation, persistence, agent/LLM tracing |

Supporting artifacts:

- `specs/features/AC-*.feature` — executable acceptance scenarios.
- `docs/engineering/*` — DDD, spec flow, testing, versioning, branching, CI/CD, reliability,
  observability, prod harness, rules.
- `docs/legal/*` — labour-code notes, sources, IP status.
- `config/` — 2026 holiday calendar, approval policy v1, i18n glossary.
- `docs/adr/*` — architecture decisions.
- `tools/spec_lint.py` — cross-reference and format checks.

## 4. Core architectural invariant

One employee lifecycle, one event bus, one availability engine, one audit trail.
Hiring creates the employee; absences consume balance and coverage; offboarding closes the
cycle with compensation, revocation, and handover. Documents are first-class.

```
candidate → interview → offer → employee → absences → leaving → terminated → alumni
```

## 5. Acceptance anchor

> HR goes on maternity leave → her account is disabled → all Tier-0 flows still complete
> through delegation.

This is the product thesis, not a nice-to-have. It is enforced by `AC-06` and by the seed
(`hr_user_active: false`, delegation to director, HR absence of 126 calendar days).

## 6. Legal note

Legal parameters are configuration with sources and a verification date, not legal advice.
Verified against the Codul muncii al Republicii Moldova (editorial version 2026-10-28) on
2026-12-11: annual leave 28 calendar days excluding holidays; sick pay first 5 days/episode
by employer, max 15 days/year, then CNAS; resignation notice 14 calendar days (1 month for
heads/deputies/chief accountant); all unused annual leave compensated; maternity 126/140/182;
probation max 6 months; unpaid leave up to 120 days. The 2028 reform (22 working days) is a
government-approved draft, not current law. Details: `docs/legal/md-labor-code-notes.md`.

## 7. Non-negotiables

- Offline-first demo: every Tier-0 flow works with the LLM disabled.
- Deterministic rule core; LLM only at the edges.
- Human decision for hire, fire, and discipline; no auto-reject of candidates; no auto-termination.
- Documents first-class; every generated file has a template version and SHA-256.
- Every decision writes a `DecisionTrace`; every state change writes an `Event`; audit is
  hash-chained.
- Legal parameters are configurable and cited; no hardcoded legal truth.
- No secrets in the repo; no telemetry; no outbound calls except the configured LLM provider
  when AI mode is enabled.
- Public repo under PolyForm Noncommercial 1.0.0, local delivery, synthetic data.

## 8. Change control

- Spec changes: PR + spec patch; architectural changes need an ADR.
- Policy changes: new version with `effective_from`; traces store the version.
- Template changes: new template version; old documents remain immutable.
- API changes: `/api/v1` until a breaking change; OpenAPI snapshot is committed in Phase 1.
- Acceptance changes: update `10_ACCEPTANCE.md`, the corresponding `.feature`, and the task
  mapping in the same PR.
