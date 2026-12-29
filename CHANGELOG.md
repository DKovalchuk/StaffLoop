# Changelog

All notable changes to StaffLoop are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Versioning (ADR-0020): the product version has one source in `[project].version`;
  Commitizen uses the PEP 621 provider with pre-1.0 SemVer, runtime code reads
  `importlib.metadata`, and `APP_VERSION` is removed from compose, environment examples
  and settings. A stale `.env` can no longer override the version reported by `/version`,
  logs, health or the UI footer.
- Release tooling (ADR-0020): `make release-prep VERSION=X.Y.Z` rolls the curated
  `Unreleased` changelog, bumps `[project].version`, refreshes `uv.lock` and commits on
  `chore/release-X.Y.Z`; `cz bump --changelog` is no longer used.
- Version identity (ADR-0020): `/version` now returns the canonical `VersionResponse` with
  `name`, `version`, `spec_version`, `api_version`, `git_sha`, `build_time`, `environment`,
  `schema_version`, `offline` and `ai` (the old `env` field is replaced by `environment`).
  The image CI build passes `VERSION`, `GIT_SHA` and `BUILD_TIME` and writes OCI labels;
  `SPEC_VERSION` is 1.10.1 and `schema_version` is read from `alembic_version`.
- Release tag guard (ADR-0020): `release.yml` validates the tag before promoting an image:
  it must be annotated, match `v` plus `[project].version`, resolve to a commit reachable
  from `origin/main`, and have a matching dated released section in `CHANGELOG.md`. The
  `workflow_dispatch` tag input is passed through the environment instead of being
  interpolated into a shell command.

### Removed

- Azure cost guard (T26): removed `.github/workflows/azure-cost-guard.yml` and
  `scripts/azure/cost_guard.sh` after the time-boxed Azure demo was deleted. The demo
  stack is still deployed and destroyed manually through `cd-azure.yml`; the
  `scripts/azure/bootstrap.sh` $2 budget alert remains when the demo is recreated.
  `SPEC_VERSION` 1.10.1.

## [0.2.0] - 2026-12-18

### Added

- Russian user guide (`docs/user/`) and operations documentation (`docs/operations/`):
  role-based scenarios for hiring, requests, approvals, offboarding and demo actions, plus
  configuration, first-run instructions and troubleshooting.
- Agent onboarding map (`docs/agents/PROJECT_CONTEXT.md`) and a copy-ready task prompt
  (`docs/agents/TASK_PROMPT.md`): repository structure, architecture, entry points, test
  commands and the difference between persisted workflows and demo-only screens.
- Remote Azure demo (T26/ADR-0018): one manual-triggered scale-to-zero Azure Container Apps
  deployment with an application container and ephemeral PostgreSQL sidecar, a cold-start
  status API and always-available static waiting page (ru/ro/en), public digest-pinned GHCR
  image, OIDC CD, and a $2 resource-group budget with a best-effort cost guard. The local
  production harness and manual release contract are unchanged.
- Hire e2e (T14e): the S02/AC-01 browser flow from the pending blind scorecard through the
  two-step F-13 offer wizard and one-time accept link to the P13 document page, including the
  metadata/DOCX/accept form, anonymous validation/404 and repeated-accept 409 negatives, the
  active employee in the accepted offer response, and the hired candidate on the staff board.
- Agent tools (T22): AC-07 and AC-12 acceptance suites at the offline and agent-tool API
  boundaries — two-phase exactly-once, expired/consumed confirm tokens, fact re-validation,
  revoked and scope denials, registry parity against the 15 `SPEC/12` tools, offline Tier-0
  flows, degraded NL intake/CV parse and the blocked outbound guard (F-T11 checkpoint).

### Changed

- Runtime (ADR-0019): the supported runtime is now Python 3.15 — `requires-python`,
  `.python-version`, `uv.lock`, `python:3.15-slim`, all CI workflows and the SPEC/tooling
  references are aligned; `uv` is pinned to 0.14.0 (`SPEC_VERSION` 1.9.0). The lead performs
  the corresponding minor product release (`0.2.0`).
- Local Docker Compose starts now apply migrations and seed an empty database before the app:
  `docker compose up -d --build --wait` produces a ready demo without host Python, `uv` or
  `.env`. Repeat starts skip seeding and preserve data; the seed CLI gains `--if-empty`.
- README quick starts use the single-command Compose flow and link to the launch, user and
  agent guides. The production-harness environment example is aligned with the committed
  `.env.prod.example`.
- UI/UX pass: the page stack now owns section rhythm; the authenticated shell has a native
  grouped mobile menu; `/me/requests` separates history from focused leave/sick/resignation
  views; `/hr/requisitions` and `/hr/candidates` separate list/create/detail views and stack
  candidate stages; `/hr/offboarding` focuses a selected case and discloses one actionable
  task form; Tier-1 demo actions are no longer rendered as dead controls; demo indicators are
  consolidated. New allow-listed `view` presentation state is recorded in `SPEC/05_UI.md`
  (`SPEC_VERSION` 1.8.17).
- Release evidence (T14f): `make verify-full` from a clean checkout is recorded in the
  `R-0.1.0` release checkpoint; CP5 is closed, T14/T17 are marked complete and the SPEC/00
  and SPEC/09 notes match the merged slices. The release tag and publication remain with the
  lead.
- Agent tools (T22): a denied tool call (`scope_insufficient`) now writes an audit row per
  `SPEC/12` `audit: every_call` and `SPEC/13` §11; `SPEC/12` `check_availability` matches the
  implementation (`employee_ids` max 20, `include_alternatives` default true,
  `coverage_by_unit` reserved) — `SPEC_VERSION` 1.8.14.

### Fixed

- Offer acceptance (T14e): P13 keeps `data-msg-*` on the accept form so its success/409/422
  messages render; the runtime image creates a writable `/app/var` for generated offer DOCX,
  and `make e2e-prepare`/the e2e workflow seed document templates and the demo document.
- Offers (T21b): `/hr/offers` now generates the offer DOCX in the requested locale; a
  `send=false` draft still gets its document per SPEC/04. Fixed-term `end_date` and
  schedule/FTE, salary-range and requisition-open checks are shared by preview and confirm;
  the agent tool reloads the immutable artifact on an idempotent replay.
- Production harness (T13): the prod and staging app ports bind to `127.0.0.1` only;
  `make prod-restore` now verifies the matching documents archive and the append-only audit
  hash chain in the restored database before dropping the check database. The harness docs
  match the implemented restore and smoke behaviour.
- Exports (T21a): the role-only CSV route now also admits the `hr` role as specified in
  `SPEC/13_RBAC_MATRIX.md` rows 24–25 (previously only accountant/director were allowed).
- Offboarding (T09): the resignation response and case view now report the actual number of
  pending non-resignation requests instead of a hardcoded `0`.
- Offboarding (T10): `CompleteOffboardingTask` now checks that a document evidence id exists
  and is readable by the caller (HR/director or the subject employee), matching the document
  download policy; a missing/foreign document is 404 and an unauthorized one is 403.
- Spec alignment (T17, SPEC_VERSION 1.8.10): SPEC/05 §5.8 and the F-10 row now name the merged
  manual CV profile route `POST /hr/candidates/{id}/profile` (HTML form, CSRF, idempotency,
  303, citation-free profile) instead of the non-existent `POST /hr/candidates` update; the
  interview row records the web slot/create page routes and the Tier-0 `location` limitation.

### Added

- Release documentation (T14): root `AGENT_RUN.md` is the reviewer runbook (pinned
  identity, harness start/seed/smoke, offline proof, token rules, evidence, limitations), and
  `release.yml` now attaches `sbom.cdx.json`, `SHA256SUMS`, `image-digest.txt`,
  `compose.prod.yaml` and `AGENT_RUN.md` to the GitHub Release after promoting the tested
  digest. Provenance is the Buildx `mode=max` attestation; cosign is not claimed.
- Hiring agent tool (T21c): `accept_offer` accepts the one-time offer token as a bearer
  credential, previews the employee/onboarding result without writes, then atomically creates
  the employee, contract, onboarding checklist and CIM and returns their identifiers. The
  confirm token is bound to the offer token hash, the audit records `public_token=true` with
  the offer id, and replay returns the same employee.
- Browser e2e for offboarding and the HR-disabled anchor (T14d): P03 resignation form/result
  (notice, last working day, compensation, no withdrawal button), P09 director full board and
  checklist completion, scoped manager task view without compensation, and the AC-06 director
  acting under delegation while HR is disabled. The scoped board keeps a case visible after its
  owner completes the last task, and shows completed own tasks; no business rule changed.
- i18n (T12): the onboarding checklist task titles
  `hiring.onboarding.task.{cim_signed,account_created,payroll_registered}` are translated in
  ru, ro and en using the glossary forms for CIM and payroll. SPEC/07 documents the keys and
  namespace; SPEC_VERSION `1.8.9`.
- Hiring agent tool (T21b): `make_offer` is HR-scoped (director through an active HR
  delegation), previews the server-computed offer terms, active template version and checks,
  then confirms through `CreateOffer` and returns the immutable offer DOCX metadata. The
  confirm audit carries `document_hash`; replay returns the stored document metadata.
- Production harness (T13): the operator runbook `docs/runbook.md`, the read-only
  `prod_smoke` test pack used by `make prod-smoke`, and an explicit `make demo-seed` target
  that seeds the composed production database instead of relying on the developer database.
- Payroll export agent tool (T21a): `export_payroll` is accountant-only, regenerates the
  deterministic pontaj/borderou CSV, returns the row count/SHA-256 and issues the 300-second
  one-time download token. The gateway audit records export id, period, kind, row count and
  SHA-256; no medical metadata, notes or dossier data is exposed.
- Payroll export download route (T21a): `GET /exports/{kind}` accepts the one-time
  `download_token`, generates the deterministic CSV, consumes the token atomically and writes
  `read_access_export` with export id, period, kind, row count, SHA-256 and agent token id.
- Payroll export download tokens (T21a): a new `export_tokens` store (schema v8) keeps only
  the SHA-256 of a 300-second single-use token bound to the principal, issuing agent token,
  month and export kind; consumption is an atomic version-checked transition.
- Structured logging (T13): structlog is configured with the JSON renderer by default
  (`LOG_FORMAT=pretty` is an explicit local opt-in), a clock-derived UTC timestamp, build
  identity (`version`, `git_sha`) and service/environment fields. One request log per call
  carries `request_id`, `correlation_id`, `trace_id`, `actor_id`, `action`, `outcome`,
  `duration_ms`, `error_code`, method, route template and status; a startup log reports the
  offline/AI mode, policy versions, `alembic_version` head and scheduler state. Uvicorn's
  text/access log is replaced by `python -m staffloop`, which keeps stdout JSON-only and
  never logs bodies, query strings, cookies, credentials, e-mail or raw offer tokens.
- Offboarding agent tool (T20a): `get_offboarding_status` serves the employee self, the
  HR/director board and the assigned task owner (only their tasks, no compensation, D-54)
  over the T09 read use cases and the existing scoped gateway.
- Offboarding agent tool (T20b): `initiate_resignation` previews the server-computed notice,
  last working day, access-revocation date, unused-leave compensation and checklist through
  `SubmitResignation`, then confirms the case/checklist/`leaving` transition exactly once.
- Offboarding agent tool (T20c): `complete_task` completes only the task assigned to the token
  subject, re-checks the expected version, blocked state and evidence document access on both
  phases, and cannot revoke access before the T09 date-X processor.
- Documents end to end (T10): deterministic DOCX rendering, `Document` aggregate and gap-free
  numbering, 12 templates and registry, immutable `var/documents` storage, authorized download,
  employee dossier ZIP with manifest/audit, pontaj/borderou CSV exports, and offer/CIM documents
  in the hiring responses. AC-11 acceptance covers all four families × three locales, the
  translation notice and the dossier manifest. The seeded `ORD-2026-0041` artifact file and the
  idempotency replay body remain follow-ups.
- Documents (T10): 12 DOCX templates (offer/cim/ordin/adeverinta × ro/ru/en) with the
  field-map contract, deterministic ZIP packaging, a manifest with artifact SHA-256 values and
  `make documents-hash`. The seeded `ordin`/`ro` template hash now matches the real artifact;
  `SPEC/06_SEED.yaml` and `SPEC_VERSION` are updated. Native Romanian review of the legal text
  remains open (DOC-P2).
- Hiring agent tools (T11d, first slice): `schedule_interview` previews the server-ranked
  slots through the deterministic slot engine and confirms through the existing
  `CreateInterview` use case; `submit_scorecard` previews the scoped interview context and
  confirms the blind scorecard for the assigned interviewer. The gateway now accepts
  assignment scopes (`interviewer`, `task_owner`, `candidate_token`) and the tool re-checks
  the concrete assignment. `make_offer`/`accept_offer` remain in T21 until T10 provides the
  offer/CIM documents. The app clock is exposed to tool use cases through a facade so a test
  or demo clock override is honoured after the factory has built the registry.
- AI layer (T11e): a provider-agnostic OpenAI-compatible adapter with JSON-schema
  structured outputs, an offline guard that blocks before any HTTP call, retry with full
  jitter, a five-failure/30-second circuit breaker with one half-open probe, the four-call
  LLM bulkhead and typed failures. `POST /api/v1/me/requests/assist` returns a validated
  natural-language leave draft or a `200 degraded` structured-form fallback; deterministic
  `DecisionTrace` explanations state the facts and policy version without an LLM.
  `/version` exposes `offline` and `ai`. `httpx` and `jsonschema` are runtime dependencies;
  a golden fixture and fake adapter keep CI free of live provider calls.
- Offboarding UI (T09): the P09 board at `/hr/offboarding` with the case timeline,
  notice/compensation facts, owner-grouped checklist, overdue flags and F-14 task completion;
  HR/director see the full board and an assigned owner sees only their tasks. P03 adds the F-05
  resignation form and a server-computed result (notice, last working day, unused-leave days,
  seven-day withdrawal window) without a withdrawal button.
- Offboarding (T09, AC-05/AC-06): the `OffboardingCase` aggregate with its six-task
  handover/access/payroll checklist, the pure SPEC/15 §16 notice/last-working-day and §17
  unused-leave calculators, and the resignation, case-list and checklist-completion API
  (`POST /me/resignation`, `GET /hr/offboarding`,
  `POST /hr/offboarding/{id}/tasks/{task}/complete`). Submission creates the resignation
  inbox row, the case, the checklist and the employee `leaving` transition in one unit of
  work with idempotent replay. The scheduled processor revokes sessions and agent tokens,
  disables the account, cancels/releases pending leave requests, completes the access
  revocation task, terminates the case and later archives the employee as alumni. The
  seeded `OFF-2026-001` case, five notice rules and two compensation rules are loaded; the
  director acts through the disabled HR account's maternity delegation and the audit row
  records `delegation_id` and `on_behalf_of_user_id`.
- Schema v6 / SPEC_VERSION `1.7.0`: a resignation withdrawn on or before the art. 85
  seven-day deadline moves the case to the additive `cancelled` status (new
  `offboarding_cases.cancelled_at`); the employee returns `leaving → active`. The Tier-0 UI
  keeps the window read-only and exposes no withdrawal route.
- Two-phase leave/sick agent tools (T11c): `propose_leave`, `report_sick` and
  `decide_request` now use the same deterministic evaluation as the human API for their
  dry-run preview (facts snapshot, policy trace, balance/coverage effect), re-validate it on
  confirm and reject a changed preview with `409 preview_stale`. The confirm path is
  idempotent through the transactional use case: a replay with the same key returns the
  stored result, a different key after consumption returns `409 confirm_token_consumed`, and
  the gateway writes the `actor=agent` audit row for preview/confirm/replay.
- Agent layer foundation (T11a/T11b): scoped agent tokens with an admin issue/list/revoke
  API (`admin.agent_token.manage`, SHA-256 at rest, raw value returned once, revocation in
  the same transaction as user disable), and the `POST /api/v1/agent/tools/{tool}` gateway
  with the SPEC/12 envelope, bearer authentication, scope intersection, per-token rate
  limits, the single-use `agent_confirm_tokens` store, gateway-level `actor=agent`
  audit rows with `correlation_id`, and the four read-only tools `list_requests`,
  `get_balance`, `check_availability` and `suggest_alternatives`. The canonical
  `agent_tokens.scopes text[]` migration is `0007`.
- Offboarding test surface: notice golden vectors (14 calendar days, one calendar month,
  weekend/holiday walk-back, art. 85(2) `notice_rule_missing`, withdrawal deadline),
  compensation vectors, every allowed/forbidden case transition, API integration,
  migration 0006, seed-spec alignment, AC-05 and the offboarding half of AC-06 acceptance.
- UI shell (T07): the server-rendered Jinja2 shell, role-aware navigation, locale switcher,
  demo role switcher, demo panel and offline/delegation banners; P01 sign-in (password and
  demo personas, disabled HR visible but not selectable), P02 cabinet (identity, balances,
  upcoming absences, request summary, quick actions, document empty state), P03 request list
  with leave and sick forms and a server-verdict result panel, P04/P06 calendars (month grid,
  holidays/hram legend, team heatmap and below-coverage text), P05 manager inbox with
  reasons, delegated-from badge and ranked alternatives, P15 trace viewer, P16 automation/
  human ledger and demo clock/reset/user-toggle controls. HTML mutations enforce CSRF and
  idempotency; the page set exposes HTMX fragment endpoints for lists, calendars, the inbox,
  the trace and the demo panel, with month navigation enhanced by HTMX and a plain-link
  fallback.
- i18n runtime (T07): `ru`/`ro`/`en` catalogs with Babel plural categories, date/number/money
  formatting, strict missing-key mode and catalog lint (parity, placeholders, plural
  categories, key grammar, glossary locks). The T07 page set renders in all three locales
  under `STRICT_I18N=1`.
- Demo virtual clock (T07): a `DemoClock` reads the seeded `demo_state` instant with a system
  fallback, so clock changes affect cabinet, requests, calendars and the trace without a
  restart.
- Browser e2e pack (T07): 133 Playwright tests covering auth/shell, rich workspace, profile,
  directory/employee detail, payroll, growth, schedule, company events, team/HR/finance/
  company desks, requests, both calendars, manager inbox, trace, demo ledger/clock/reset,
  ru/ro/en, language persistence, light/dark theme, accessibility, responsive/mobile,
  HTMX/no-JS and the 403/404/422/429 contracts. `make e2e-prepare` migrates and seeds the
  demo; CI seeds before the suite and uploads screenshots/traces on failure.
- Rich demo workspace (T07b): UI-only mock modules for people/contacts, profiles, compensation
  and payslips, growth goals/reviews/learning, weekly schedules, company events/announcements/
  birthdays and role-specific manager, HR, finance and company desks. Every mock card carries
  a demo chip; mutating actions are disabled and never reach the backend.
- Instant language switch and persistence (T07b): changing the locale immediately reloads the
  page in the selected language, stores the preference in `users.preferred_locale` for
  authenticated users and in `localStorage` for the browser, and keeps the no-JS GET fallback.
- Dark theme (T07b): a pre-paint theme script, persisted `staffloop.theme`, a header/login
  toggle with `aria-pressed`, and a paired dark token palette for all workspace surfaces.
- Calendar UX (T07b): localized holiday names and absence-type labels in day cells, distinct
  colors and a full legend, focusable day links with arrow-key navigation, a day-detail panel
  with the reason and a "create request" action, and a Today shortcut.
- UI deviation recorded for the lead: the repository has no Node build, so T07 ships a local
  design-token stylesheet with daisyUI-like semantic classes instead of a generated Tailwind
  bundle; no CDN, fonts or runtime build are added.
- Requests and approvals (T06): the `Request` aggregate owns the canonical Tier-0 state
  machine (submitted, auto-approved, pending manager/director, needs-doc, recorded, approved,
  rejected, materialized, closed, cancelled, vetoed), including `attach_document`, `escalate`
  and `delegate_approval`; leave submission assembles the SPEC/15 fact snapshot, selects the
  effective policy, resolves the non-self approver chain and records the DecisionTrace,
  approval, planned absence, balance reservation/consumption, audit, events and outbox rows in
  one unit of work. Manager decisions and veto restore or release the balance and cancel the
  absence. Sick leave is recorded without approval with the employer/CNAS split, coverage
  alert and `payroll_export_rows` split by payer and calendar year. API:
  `POST/GET /me/requests`, `POST /me/sick`, `GET /manager/inbox`,
  `POST /manager/requests/{id}/decide`, `GET /requests/{id}/trace` with server-side RBAC,
  CSRF, idempotency and SPEC/04-shaped serializers, including approving a ranked alternative
  by its API UUID. Request/API acceptance covers AC-02, AC-04, AC-09, AC-14 and the
  conflict/alternatives part of AC-03; T16 re-verifies the API-bound leave evidence.
- Transactional outbox (T06): dispatcher claims with `FOR UPDATE SKIP LOCKED`, retries
  transient handler failures with deterministic full-jitter backoff, dead-letters permanent
  failures immediately and transient ones after five attempts, and delivers in-app
  notifications plus the offline e-mail stub through `staffloop outbox dispatch`.
- Policy/trace persistence (T06): the seed stores `leave_approval@1` rules in `policy_rules`;
  DecisionTraces are append-only and replay rehydrates the rule catalogue from the database by
  `code + version`, keeping constants/veto/alternatives in the immutable config (D-38).
- Spec `1.6.1` (T06): SPEC/04 adds `selected_alternative` to the decision response and
  `alternatives`/`trace_id` to the inbox item; SPEC/09 records the T06 boundary; D-38–D-40
  record policy replay, guard-trace encoding and alternative-selection evidence.
- Hiring track (T08): requisitions, candidates, interviews, blind scorecards and offers with
  the `/api/v1/hr/*` routes and the one-time `/api/v1/offers/{token}/accept` endpoint. CV
  profiles carry per-field citations; the offline/manual fallback returns a degraded profile
  instead of inventing one, and `force_llm` fails 503 while no provider adapter exists (T11).
  Interview slots come from the deterministic SPEC/14 §10 engine (three ranked slots, buffer,
  lunch/DST handling). Two blind scorecards close the interview into `decision` and expose
  dissent without auto-rejecting. Offer acceptance creates the Employee, EmploymentContract,
  schedule, probation clause, accrual start, onboarding checklist and person in one unit of
  work, with idempotent replay and `409 offer_already_accepted` on a different key.
- Backlog: T08 follow-ups created and owned — T17 hiring UI (P08 + P13 accept page), T18 seed
  alignment for the AC-01 Technology unit/Backend Developer position, T19 hire decision
  evidence; T10 absorbs offer/CIM document wiring, T12 the onboarding i18n keys and T14 the
  public offer-token rate limit. SPEC_VERSION `1.6.0`.
- Schema v5 / SPEC_VERSION `1.5.0`: `requisitions.target_start_date` (the API carried it with
  no column) and `offers.end_date` + `offers.work_schedule_id` (a fixed-term offer needs the
  contract end date and the schedule that becomes the employee schedule). SPEC/04 relaxes
  `OfferView.document` to null until the T10 DOCX pipeline exists, allows a null
  `position_id` on `RequisitionView`/`EmployeeSummary` (the seed has requisitions without a
  position), and corrects `EmployeeSummary.fte` to the 1.5 FTE bound. The hiring UI (T07) and
  DOCX generation (T10) remain their owners' scope.
- Privacy: the public repository and its rewritten history no longer include the real client
  name, legal entity or client-site URLs; the demo tenant is synthetic (`Acme Demo`). No
  functional change.
- License/IP: Q-02 resolved — the repository is public, copyright remains with Dmitry
  Kovalchuk, and the code/docs/templates/demo assets are licensed under PolyForm
  Noncommercial 1.0.0 (source-available, not OSI open source); ADR-0017 supersedes ADR-0006.
- Docs: Phase 1 roadmap updated after T03 (three stacked PRs) and T04 (conditional); the
  Phase 1 open questions Q-01…Q-10 are resolved from the spec, and SPEC/13 §14.2/§14.6 now
  record the accepted delegation-management gap and the administrator-bootstrap decision.
- Policy alternatives (T05c): coverage/blackout/notice-aware alternative-window generation
  with the SPEC/14 §9.9 unit vector, the deterministic slack/balance/distance ranking, strict
  blackout and balance-shortfall shortened windows; the engine attaches alternatives only for
  outcomes whose rule requires or triggers them; AC-02 auto-approve/veto and AC-03 conflict
  acceptance are bound at the policy boundary. Spec clarifications: sick document gate uses
  `needs_documents` before recording, and `alternatives.reason_code` carries
  `NO_VALID_ALTERNATIVE` (SPEC_VERSION `1.3.3`).
- Policy evaluation (T05b): pre-rule SoD/delegation resolver with the §8.7 golden chains,
  deterministic first-match evaluator with `G_FACTS_COMPLETE`/`G_SOD` guards and fail-closed
  `EVALUATION_ERROR`, the full DecisionTrace v1 payload reproducing the §9.5 golden facts hash
  and veto window, trace replay with `REPLAY_OK`/`TRACE_TAMPERED`/`POLICY_MISMATCH`/
  `REPLAY_ENGINE_MISMATCH`/`REPLAY_DIFF`, the veto authorization vectors, and the per-day sick
  pay-split calculator with the cross-year vectors.
- Policy catalogue foundation (T05a): closed fact vocabulary with canonical SHA-256
  snapshots, typed `all`/`any`/`not` condition AST with compile-time null guards, depth/leaf
  limits and fail-closed evaluation; policy document compiler with unique rule IDs and
  priorities, declared-outcome and fallback-totality checks, immutable content hashes; the
  executable v1 catalogue plus the 2028 `leave_approval@2` fixture (22 working days, split
  rule disabled) and Europe/Chisinau effective-dated selection. SPEC/15 clarifies decimal
  canonicalisation, unit inheritance and later-version supersession (SPEC_VERSION `1.3.1`).- Spec v1.3.0 (T04): `coverage_requirements` now records `applies_on`, `days_of_week` and
  `includes_holidays` (SPEC/02, SPEC/11, migration 0003); SPEC/14 documents the
  working-days/all-days semantics, the 16/192 rotation pattern versus the 15/180 calendar-
  adjusted charge, the §5.3 transfer vectors (2/8 charged days), the paid-hours rule for
  breaks, the 1.5 FTE bound and the single-year calendar contract. T16 tracks AC-02/AC-03
  and the API-bound AC-13/AC-16 verification after T05/T06/T14.
- Availability engine (T04): calendar-day, working-day and hours arithmetic with computed
  Orthodox Easter, configurable local hram and rest-day transfers; weekly, rotation 2/2 and
  hourly schedules with FTE; coverage over an organisation subtree and role with headcount
  and FTE margins; blackout matching; ranked conflict classification; and the cumulative
  annual accrual calculator with the six-month gate.
- T03 authentication and sessions: Argon2id password login with PHC verification, rehash on
  login, lockout counters, signed server-side `sl_session` cookies with derived CSRF tokens,
  demo role switcher gated by `DEMO_MODE`, session revocation on logout and disable, and an
  identity-provider port with a local adapter (OIDC/SAML/LDAP remain schema-ready).
- T03 RBAC/ABAC/SoD/delegation: code-owned permission checks, company/finance/self and
  manager org-unit-subtree scopes, SoD-01…SoD-06, approval routing with the
  `manager.manager → director → owner` fallback, a delegation aggregate with windows and
  revocation, and delegated HR authority resolution for the disabled-HR anchor (the
  end-to-end anchor completes with T09).
- T03 administration API: `GET /admin/roles`, `PUT /admin/roles/{code}/permissions`,
  `GET, POST /admin/assignments`, `POST /admin/assignments/{id}/revoke`,
  `GET /admin/reference-labels`, and `PUT /admin/reference-labels/{namespace}/{item}/{locale}`
  with `admin.*` authorization, optimistic locking, audit, and role/assignment/reference
  events. No separate super-admin screen in Tier-0.
- Audit actor context (migration `0004`): `actor_role`, `on_behalf_of_user_id`,
  `delegation_id`, `outcome`, and `error_code`; the hash payload stays backward compatible so
  a pre-T03 chain still verifies. Denials now record the actor and the stable error code.
- T03 hardening: per-IP/per-account password login rate limiting with `429 rate_limited`
  (demo role switches exempt), an idempotency guard for the admin mutations
  (`Idempotency-Replayed`, key-reuse 409, TTL reclaim), read auditing for `/me` and admin
  lists, request ids and target ids on denial audits, company-scoped `admin.*`
  enforcement, the accountant data-minimization veto on the effective set, and a
  production `SECRET_KEY` startup check.
- Tests for the T03 allow/deny matrix: auth/session, ABAC subtree, assignment scope and
  finance scope, SoD, delegation expiry, disabled users, admin API authorization and
  idempotency, and the Argon2id verify/rehash/lockout paths.
- CI/CD promotion model (ADR-0015): trunk-based `main` with optional `release/x.y`, build-once
  GHCR image with SBOM/provenance, digest promotion on release, gated `cd-staging`/`rollback`
  workflows, `compose.staging.yaml` on `:8001`, pinned local prod image, and ADR/docs updates.
- Checkpoint protocol (`docs/engineering/CHECKPOINTS.md`): scaled L0–L3 verification and
  analysis after every significant step, with dimensions, severity/decision rules, feature and
  release checkpoints, PR template section, CI artifact, `make checkpoint`, and the
  `tools/checkpoint.py` classifier. AGENTS.md v1.4, RULES.md non-negotiable #18 and DoD,
  TEST_QUALITY/TESTING links, and the agent playbook in `docs/agents/skills/checkpoint.md`.
- Absences domain and AC-16 validity (T02b-3): canonical absence-type presets, leave
  balances, absence lifecycle, six-month annual rule, 14-day split rule, 120-day unpaid cap,
  maternity 126/140/182 and policy-only `time_off`; the contradictory 13+15 split scenario is
  corrected and SPEC_VERSION is `1.2.8`.
- Absence seed (T02b-3): seven canonical absence types, three accrual rules (annual 2026,
  annual 2028 fixture, unpaid cap), and the HR→director maternity delegation anchor; seed
  version `2.1.0`, SPEC_VERSION `1.2.9`.
- Employment seed (T02b-4a): three canonical work schedules (`weekly`, `rotation_2_2`,
  `hourly`), thirteen budgeted positions, and natural-key resolution for both catalogues.
- Employment seed (T02b-4a2): thirteen employees with current contracts, the fixed-term
  Document Specialist contract, and deferred `current_contract_id`/`manager_employee_id`
  pointers resolved after all rows exist.
- Leave and availability seed (T02b-4b): fifteen leave balances (annual, maternity 126,
  unpaid cap 120), four coverage requirements and two blackout windows, resolved by natural
  key and covered by full-column SPEC/06 tests.
- Request seed (T02b-4c): the leave-approval policy version row, eleven demo requests
  (materialized, pending, recorded, needs-doc, cancelled, vetoed, draft) and four approval
  steps including the HR maternity director approval and the delegated HR request.
- Absence seed (T02b-4d): five absences including the 126-day HR maternity absence, the
  sick pay split, coverage snapshots, and the minimal maternity order document/template
  required by the absence FK.
- Hiring seed (T02b-4e): three candidate persons, the fixed-term requisition, three
  candidates, one interview with ranked slots and two blind scorecards.
- T02 seed closure (T02b-4f): seed version `2.2.0` with the full employment, leave, request,
  absence and hiring fixture; `seed_slice` now
  `identity_rbac_employment_absences_hiring`; SPEC_VERSION `1.2.10`.
- Identity/RBAC/reference slice of T02: `User`/`AuthIdentity`/`LocalCredential`/`UserSession`
  domain and persistence, code-owned 40-permission catalogue, six configurable system roles,
  scoped assignments, locale/label catalogues, and the idempotent demo seed (`make seed`,
  `make demo-reset`) with 14 synthetic personas and ru/ro/en labels.
- Schema v2 (migration `0002`): identity vs account separation (`auth_identities`,
  `local_credentials` with Argon2id PHC, `user_sessions`), DB-backed RBAC (`roles`,
  `permissions`, `role_permissions`, `user_role_assignments`, `agent_token_scopes`),
  reference labels (`locales`, `reference_namespaces`, `reference_labels`), delegation/
  document/pay-code dictionaries, and query-driven indexes.
- Business CHECK constraints removed from the schema; policy and state transitions are now
  owned by the domain. Technical/structural checks remain.
- Owner decisions: demo local email+password with SSO schema-only, no separate admin screen,
  statutory absence types release-only.

- Data-model review (`docs/architecture/DATA_MODEL_REVIEW.md`) and ADR-0011…0014: identity
  vs account separation, DB-backed RBAC, reference labels in the database, query-driven
  indexes.
- Qualitative test-quality contract (`docs/engineering/TEST_QUALITY.md`), agent playbooks
  under `docs/agents/skills/`, and the `tools/check_test_quality.py` + `tools/check_clock.py`
  guards wired into `make verify` and CI.
- Normative architecture and code pattern guide (`docs/engineering/PATTERNS.md`); AGENTS.md,
  RULES.md, and DDD.md updated to reference it (D-22).
- Canonical PostgreSQL schema applied by the first Alembic revision (`0001`), generated
  verbatim from `SPEC/11_DATA_MODEL.sql`; 41 tables, append-only guards, deferred FKs.
- Domain kernel: typed errors, entities/aggregate roots, immutable domain events.
- Hash-chained audit trail with canonical JSON and a PostgreSQL adapter using an advisory
  transaction lock; verification reports the first broken entry.
- Domain event store adapter and a virtual clock backed by `demo_state`.
- PostgreSQL migration tests on an isolated schema and architecture tests for domain purity.
- T01 scaffold: Python 3.12/uv project, FastAPI app factory, health/version/metrics
  endpoints, DDD package layout, settings, clock, domain id helper, Alembic skeleton,
  tests, Docker dev/prod compose skeletons, Makefile, CI workflows, pre-commit and
  commitizen configuration.

- Correlation foundation (T23): every HTTP response now carries `X-Request-ID` and
  `X-Correlation-ID`; the middleware validates both headers, derives a UUID from the request
  id when the client omits it, binds both to the request state and the structlog context, and
  returns `400 validation_failed` with pointer `X-Correlation-ID` for a malformed value.
  Problem details include `request_id` and `correlation_id`. SPEC/04 now documents the
  `Problem.correlation_id` field and the transport-level 400 exception; SPEC_VERSION
  `1.8.3`.
- Hiring UI (T17 P08a): the `/hr/requisitions` board with the requisition table (organizational
  unit, position, openings, term, status, age, candidate count) and the F-08 two-step wizard
  with server-side validation on both steps, idempotency replay, inline 403/409/422 errors and
  CSRF on every mutation. The read model extends `ListRequisitions` without changing the
  `/api/v1/hr/requisitions` JSON response. P08b candidates and P13 remain in T17.
- Hiring candidates UI (T17 slice B1): the `/hr/candidates` P08b board with the canonical
  pipeline columns and a separate rejected tray, per-status counters, the `candidates.board`
  fragment and the blind scorecard state (`0/2`, `1/2 sealed`) without exposing scorecard
  content; a candidate whose requisition is closed renders read-only with the reason. The read
  model extends `ListCandidates` without changing the `/api/v1/hr/candidates` JSON response.
  F-09 candidate creation and the CV profile land in the follow-up T17 slices.
- Hiring candidate creation (T17 slice B2): F-09 on `/hr/candidates` with first name, last
  name, email, source, an open requisition and an optional phone (the locale comes from the
  session). The form validates server-side, checks CSRF and the idempotency key, calls
  `CreateCandidate` directly and redirects to a localized success flash; the board's empty
  columns link to the form. The read model exposes the open requisitions for the select.
- Hiring CV profile (T17 slice C): a candidate card opens the CV profile panel with the parser
  citations as page chips or an explicit manual marker, the offline notice instead of
  "Parse CV", the F-10 manual form (current role, years, skills, notes) backed by the new
  `AttachManualProfile` use case, and the degraded parse path. The panel is read-only once the
  candidate leaves screening.
- Hiring interviews UI (T17 slice D1): the candidate page shows the scheduled interview state
  (slot, mode, panel, sealed scorecard counts) and the F-11 wizard — three ranked slots from the
  server-side availability engine as radio cards, a 2–3 interviewer multi-select and
  `onsite`/`video` — creating the interview through the existing `CreateInterview` use case
  with CSRF and idempotency. The Tier-0 form omits `location` until the API persists it.
  The blind scorecard forms (F-12) are the next slice.
- Hiring blind scorecards (T17 slice D2, D-57): the assigned interviewer gets a scoped
  `/hr/candidates?candidate_id=...` page with exactly one candidate and the F-12 form (five
  competency ratings, recommendation, summary); submit uses `SubmitScorecard` with CSRF and an
  idempotency key and seals the card. HR/director see `0/2`, `1/2 sealed`, `2/2` and the dissent
  flag but never another interviewer's content. The scoped page is authorized by the existing
  interviewer read path; unassigned or unknown candidates return 404.

- Hiring offer wizard (T17 slice E1, F-13): a decision-stage candidate card links to the
  two-step F-13 wizard on `/hr/candidates/{id}/offer` — position, start date, salary within
  the requisition range and probation first; work schedule (server-filtered by the requisition
  FTE), expiry and send next, with the conditional contract end date. The result panel shows
  the one-time acceptance link with a copy action. `POST /hr/offers` now answers
  `OfferCreateResponse` = `OfferView` + `accept_token` (raw, exactly once) + `accept_link`;
  a replay returns null for both, and no GET re-exposes the token (SPEC/16 §13.1,
  SPEC_VERSION 1.8.13).

- P13 offer document page (T17 slice E2, F-19): `GET /documents/{id}` now serves the tokenized
  candidate view (`?offer_token=<raw>`, stateless, 404 on wrong/foreign/expired tokens without
  an existence oracle, `read_access_sensitive` audit with `public_token: true`) alongside the
  existing session rules for staff. The page renders the metadata block (family, locale,
  template version, truncated SHA-256 with copy, generated at, subject, numbering, status,
  immutability notice), the DOCX field map as HTML from the same builder, a `?format=docx`
  download (ETag + `X-Template-Version`) and the F-19 accept form: full name + consent posted
  to `POST /offers/{token}/accept` with 201/409/410/422/429 handling and the existing
  `Retry-After` limiter. SPEC/04 documents_read, SPEC/13 row 26 and SPEC/05 §5.13 record the
  tokenized access (SPEC_VERSION 1.8.15).

### Changed

- Project documentation (T14): README.md, README.ru.md and `docs/PROJECT.md` describe the
  actual Phase 1 state (three flows, 15 agent tools, docs, correlation, i18n, prod harness),
  the real quick start and gates; `SECURITY.md` no longer claims pre-commit gitleaks or
  semgrep/trivy in CI; `docs/ROADMAP.md` is actualized to `main` `2e4b910` and
  `docs/engineering/VERSIONING.md` matches the promote-by-digest release flow.
- Leave acceptance evidence (T16b): AC-02/AC-03 and AC-13/AC-16 acceptance scenarios now run
  at the request API boundary (auto-approve/trace/veto/balance and ranked alternatives;
  holidays/hram/transfer; split, unpaid 120/121, maternity, time-off quota and balance
  consumption). The conditional T04/T05/T06 completion notes are removed and the feature
  evidence is recorded in `docs/checkpoints/F-T04-availability-2026-12-14.md`. SPEC_VERSION
  `1.8.11`; no migration.
- i18n (T12): `tests/unit/test_i18n_usage.py` statically scans Jinja `t("...")` and
  Python `translator.t("...")` calls and fails when a literal key is missing from any of the
  three catalogs; dynamic keys are explicit allowlists with their producers documented, and a
  separate test pins the onboarding checklist keys. The existing plural, glossary and DOCX
  label tests remain green.
- Annual accrual gate (T16a, D-56): the request path reads the active effective-dated
  `accrual_rules` rule and derives `annual.first_year_eligible`, `annual.entitlement_days`
  and the annual `balance.remaining_amount` from `calculate_annual_accrual`; the per-year
  ledger caps the cumulative result, so a five-month employee sees `0.00` and a six-month
  employee `14.00` for the 28-day rule. A 15-day request at six months is rejected with
  `BALANCE_INSUFFICIENT`; `is_active` keeps the 2028 fixture out of 2026. SPEC/15 §14/§15,
  SPEC/09 T16 `depends_on [T05, T06]` and SPEC_VERSION `1.8.8` are updated; no migration.
- Hire decision evidence (T19, D-55): AC-01 fixes the hire evidence as the existing
  hash-chained audit pair `offer.accept` (`entity_type=offer`) / `hire.accepted`
  (`entity_type=candidate`) with the shared `decision_evidence` payload (`offer_no`,
  `candidate_id`, `employee_id`, `contract_id`, `scorecards[]`, `dissent_detected`) plus the
  offer/candidate/employee domain events. Hiring has no policy `DecisionTrace` because the
  policy engine is absence-only, and no table, API or migration is added. SPEC_VERSION `1.8.5`.
- Correlation agent/LLM rollout (T25): agent preview, confirm and read audit rows now carry
  `correlation_id` and a per-call `agent_call_id`; a confirm uses the correlation stored in
  its single-use token, so preview/replay/consumed/expired calls keep the preview correlation.
  LLM logs carry `correlation_id`/`request_id` and `LOG_LLM` 0/1/2 controls metadata and
  local prompt logging; the assist audit row carries the request correlation. SPEC/12 and
  SPEC/08 document the new audit/log fields; SPEC_VERSION `1.8.4`.
- Correlation persistence (T24): one correlation id now joins the request/approval audit
  rows, `DomainEvent` (`correlation_id`/`causation_id`), `DecisionTrace` and outbox headers,
  including notification outbox rows; the dispatcher binds the event correlation and a
  `job_run_id`. No migration is needed — `audit_logs.correlation_id` already exists from
  migration `0007`.
- Demo hiring seed (T18): SPEC/06 seeds the Technology department (`TECH`,
  `02000000-0000-4000-8000-000000000005`) under Management and the Backend Developer
  position (`POS-014`, `03000000-0000-4000-8000-000000000014`, role family `engineering`).
  The AC-01 acceptance creates its requisition and offer against the seeded Technology
  unit/position instead of DOCS/POS-004, matching the feature. SPEC/02 adds the `engineering`
  position role family, seed version is `2.3.0`, SPEC_VERSION `1.8.2`.
- Backlog and roadmap: T11 is split into vertical slices T11a–T11e (token lifecycle, tool
  gateway/two-phase/read-only tools, leave/sick tools, hiring tools, LLM/offline/evals)
  because the original 4 h estimate cannot fit the 400-line PR rule. The tools that need
  T09/T10 are owned by T20 (offboarding tools) and T21 (payroll export and offer/CIM
  document fields); T22 re-verifies AC-07/AC-12 at the agent-tool API boundary. T11 stays
  conditionally complete until T20/T21/T22. SPEC_VERSION `1.7.0`.
- T11 design decisions (D-41–D-51) are recorded: agent tokens are issued, listed and revoked
  through the admin API with the new `admin.agent_token.manage` permission; `agent_tokens`
  uses the canonical `scopes text[]`; a new `agent_confirm_tokens` table stores only the
  SHA-256 of a single-use 600-second confirmation token; dry-run previews are extracted from
  the T06/T08 use cases and re-validated at confirm; the agent gateway writes the
  `actor=agent` audit row; agent idempotency keeps the use case as the transactional owner
  with a derived internal key; `accept_offer` accepts the offer token as its bearer; NL
  intake gets `POST /api/v1/me/requests/assist` with a deterministic offline fallback.
- Cross-project correlation/tracing is now normative in SPEC/20 (request, correlation,
  causation, agent-call and job-run ids; transport, propagation, persistence, privacy) with
  the rollout tasks T23–T25. SPEC/11 adds the nullable `audit_logs.correlation_id` column
  and the `agent_confirm_tokens` table; SPEC/04 adds the admin agent-token routes, the
  assist route, the `X-Correlation-ID` contract and the one-time issue semantics; SPEC/13
  adds `admin.agent_token.manage` and the token-management rules; the seed permission
  catalogue grows from 40 to 41 codes.

### Security

- Public offer acceptance (T14a): `POST /offers/{token}/accept` is limited to 10
  attempts/minute per offer token and 10/minute per client IP. The limiter is process-local,
  clock-driven and keyed by SHA-256 of the token, so the raw token is never stored. A limited
  attempt returns 429 `rate_limited` with `Retry-After`, writes no audit row, changes no state
  and consumes no token. SPEC/04 x-rate-limits documents the public limit; SPEC_VERSION
  `1.8.6`.
- Private repository; no secrets committed; offline demo remains the default.

### Fixed

- T07 UI/UX hardening found by the Playwright pack: demo clock jumps no longer expire the
  operator session (session lifetime follows real time in demo mode while business time stays
  virtual); HTMX form validation responses are swapped and the error summary receives focus;
  owner cabinets no longer show dead self-service links; request filters and tables stay
  inside the mobile viewport; demo clock audit rows use virtual time so the ledger is
  consistent; e2e preparation/seed is part of `make e2e-prepare` and CI.
- T05 review fixes: replay now reproduces `G_FACTS_COMPLETE` and `G_SOD` guard traces; the
  engine rejects a forged/requester-containing chain and a `balance.unit` mismatch; policy
  documents verify their content hash, declared-fact closure, director owner role and trace
  size; `scope`/`metadata`, veto and alternatives configuration blocks are loaded as policy
  data; delegation role/org scope and ambiguity are enforced; sick split requires the start
  year; alternatives carry `NO_VALID_ALTERNATIVE`/`BALANCE_INSUFFICIENT` reasons and a
  dimension-tested ranking. SPEC_VERSION `1.3.4`.
