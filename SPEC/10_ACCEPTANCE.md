# StaffLoop — Acceptance Criteria (Tier-0)

Normative source for AC IDs. Executable scenarios live in
[`specs/features/`](../specs/features/). If this file and a `.feature` disagree, the feature
is authoritative for execution, but the change must be reflected here in the same PR.

## Traceability

| AC | Capability | Feature file | Primary tasks | Test level |
|---|---|---|---|---|
| AC-01 | Hire end-to-end | `AC-01-hire.feature` | T08, T10, T14, T14a, T17, T18, T19 | acceptance + e2e |
| AC-02 | Leave auto-approve | `AC-02-leave-auto-approve.feature` | T04, T05, T06, T07, T14, T16 | acceptance + e2e |
| AC-03 | Leave conflict alternatives | `AC-03-leave-conflict.feature` | T04, T05, T06, T07, T14, T16 | acceptance + e2e |
| AC-04 | Sick record | `AC-04-sick.feature` | T06, T10, T14 | acceptance |
| AC-05 | Offboarding | `AC-05-offboarding.feature` | T09, T10, T14 | acceptance + e2e |
| AC-06 | HR disabled anchor | `AC-06-hr-disabled.feature` | T03, T07, T09, T14 | acceptance + e2e |
| AC-07 | Offline demo | `AC-07-offline.feature` | T11, T13, T14, T17 | integration + e2e |
| AC-08 | i18n | `AC-08-i18n.feature` | T07, T12, T14, T17 | integration + e2e |
| AC-09 | RBAC / SoD / delegation | `AC-09-rbac.feature` | T03, T06, T14 | integration |
| AC-10 | Audit replay | `AC-10-audit-replay.feature` | T02, T05, T14 | integration |
| AC-11 | Documents | `AC-11-documents.feature` | T10, T14 | integration + contract |
| AC-12 | Agent tools | `AC-12-agent-tools.feature` | T11, T14 | integration + contract |
| AC-13 | Holidays / calendar | `AC-13-holidays.feature` | T04, T14, T16 | unit + acceptance |
| AC-14 | Sick split cap | `AC-14-sick-cap.feature` | T06, T14 | unit + acceptance |
| AC-15 | Effective-dated policy | `AC-15-policy-version.feature` | T05, T14 | unit + acceptance |
| AC-16 | Leave validity | `AC-16-leave-validity.feature` | T02, T04, T05, T14, T16 | unit + acceptance |

T04/T05/T06 evidence: T05 delivers the policy-engine, trace/replay, veto and alternatives
acceptance at the domain and API boundaries for AC-02/AC-03/AC-10/AC-15/AC-16. T06 delivers
the request/approval workflow, policy header + rule persistence and append-only DecisionTrace
persistence; demo-seed DecisionTrace regeneration is re-scoped to T07 with the trace viewer
(D-38). T16 rebinds AC-02/AC-03/AC-13/AC-16 acceptance to the request API and records the
result in `docs/checkpoints/F-T04-availability-2026-12-14.md`; T04 coverage/blackout/conflict
facts are consumed unchanged. T09 delivers AC-05 and the offboarding half of AC-06 at the
application/API boundary, including the scheduled date-X revocation; the UI path for
offboarding is T07 and the dossier/order documents are T10.

## AC-01 — Hire end-to-end

Given a seeded requisition and a synthetic candidate, when the CV is parsed (LLM or manual
fallback), three interview slots are proposed, two scorecards are submitted, and the offer is
accepted, then an Employee + EmploymentContract + schedule + probation + accrual start +
onboarding checklist are created, and the employee appears in the company calendar.

Key assertions: no auto-reject; CV profile statements have citations when LLM is enabled;
scorecards are blind until both are submitted; offer acceptance is one-time and idempotent;
employee creation is atomic with contract and onboarding tasks.

**Decision evidence (T19 / D-55).** The hire is evidenced by the existing append-only,
hash-chained audit pair plus the domain events, not by a dedicated decision aggregate. The
pair is `offer.accept` (`entity_type=offer`, `entity_id=offer.id`) and `hire.accepted`
(`entity_type=candidate`, `entity_id=candidate.id`); both rows carry the same
`after_state = decision_evidence` with `offer_no`, `candidate_id`, `employee_id`,
`contract_id`, `scorecards[]` and `dissent_detected`. The offer, candidate and employee
domain events are published in the same unit of work. No separate hiring decision table,
API or migration is added. Hiring has no policy `DecisionTrace`: the policy engine is
absence-only (T05/T06), so the AC-01 "decision trace" wording is satisfied by this evidence
pair and the chain, not by a trace that does not exist; AC-10 verifies the audit hash chain.

## AC-02 — Leave auto-approve

Given an employee with sufficient balance and covered team, when a ≤3-day annual leave request
is submitted, then the request is `auto_approved` with a `DecisionTrace`, the balance is
reserved/consumed, the absence is materialized, the manager receives a veto window, and the
calendar/notification/order draft are updated.

Key assertions: holidays excluded; `is_self_approval` false; blackout false; trace stores
policy version and facts snapshot; veto within the window reverses the absence and restores
the balance with an audit event.

## AC-03 — Leave conflict + alternatives

Given a request that breaks coverage or exceeds the auto threshold, when submitted, then it
routes to the responsible manager (or delegate) with three ranked alternative windows,
each satisfying balance, coverage, blackout, and duration constraints; the manager can approve,
reject, or pick an alternative; the decision is audited.

Key assertions: alternatives are deterministic and ranked by coverage slack, balance impact,
distance, and preference; no human ping-pong; sick leave during annual leave is handled as a
separate edge case.

## AC-04 — Sick record

Given a sick report with a medical certificate reference, when recorded, then no approval is
required, the pay split is computed (first 5 calendar days per episode by employer, max 15
calendar days/year, then CNAS), a coverage alert fires, and a payroll row appears in
`borderou`.

Key assertions: no diagnosis stored; medical details restricted to HR/director; overlapping
work period uses salary, not indemnity (documented assumption); certificate required for the
recorded state.

## AC-05 — Offboarding

Given a resignation, when initiated, then notice and last working day are computed according
to the role/contract rules (14 calendar days general; 1 month for head/deputy/chief accountant;
special grounds per art. 85(2)), unused annual leave compensation is computed for all unused
days, an offboarding checklist is created with owners and deadlines, and at date X access and
agent tokens are revoked, pending requests are cancelled or reassigned, and an alumni record
is written.

Key assertions: probation-fail uses an order before expiry with no statutory notice; “leave
with subsequent termination” is supported; a resignation withdrawn on or before the art. 85
seven-day deadline cancels the offboarding case and keeps the employee active; no
auto-termination without a human decision.

## AC-06 — HR disabled anchor

Given HR is on maternity leave (126 calendar days), her user account is disabled, and her
approval rights are delegated to the director, when any Tier-0 flow runs, then it completes
without the HR account, and the audit trail shows the delegated actor and the delegation rule.

Key assertions: delegation is explicit with dates and scope; fallback chain works; no orphaned
approvals; HR’s own request is visible and routed correctly before the account is disabled.

## AC-07 — Offline demo

Given `OFFLINE=1` and no LLM keys, when the full demo scenario runs, then all three flows and
AC-06 pass, AI features degrade gracefully (form fallback, banner), and no outbound network
call is made.

Key assertions: offline guard blocks at the HTTP client layer; CV parsing falls back to manual
profile; NL intake falls back to structured form; summaries/templates are deterministic; the
deterministic policy core is unaffected.

## AC-08 — i18n

Given any page or generated document, when the locale is `ru`, `ro`, or `en`, then all strings
resolve (fallback `en`), plurals are correct for 1/2/5/19/20/101, and glossary terms are exact
(no forbidden RO synonyms).

Key assertions: missing-key CI test; glossary lint; DOCX labels localized; dates ISO in API,
localized in UI; week starts Monday; timezone Europe/Chisinau.

## AC-09 — RBAC / SoD / delegation

Given roles and scopes, then users see only permitted data, no user can approve their own
request, director requests route to `owner`, HR requests route to the director, and an absent
approver is delegated or falls back `manager.manager → director → owner`.

Key assertions: every endpoint has an authorization test; managers are limited to their
org-unit subtree; accountants cannot read medical details; agent tokens are scoped and cannot
escalate.

## AC-10 — Audit replay

Given any decided request, then the stored `DecisionTrace` (policy version + facts snapshot +
rules evaluated) reproduces the same outcome when replayed, and the audit hash chain verifies.

Key assertions: frozen facts snapshot; policy version immutable; replay command/test available;
tampering breaks the chain.

## AC-11 — Documents

Given a lifecycle event, then a DOCX is generated per locale (offer, CIM, ordin, adeverință),
stored immutably with template version and SHA-256, and the employee dossier ZIP is
downloadable with `metadata.json`, documents, and an audit manifest.

Key assertions: no PDF in Tier-0; legal text comes from templates, not free LLM generation;
numbering is stable; CSV exports have stable columns and pay codes.

## AC-12 — Agent tools

Given a scoped agent token, when a mutating tool is called, then `dry_run` returns a
policy trace and preview plus a single-use confirm token, the confirmed call executes with an
`Idempotency-Key`, a duplicate call does not duplicate the effect, and every call is audited
with actor `agent on_behalf_of user`.

Key assertions: server re-validates all facts and never trusts agent claims; token expiry and
revocation; scopes enforced; read-only tools do not mutate.

## AC-13 — Holidays / calendar

Given a leave request spanning Moldovan non-working holidays, when days are computed, then
holidays are excluded from the 28 calendar-day annual entitlement, Orthodox Easter and the
Monday after Easter are computed correctly for the test years, local hram and rest-day
transfers are configurable, and no holiday is double-counted.

Key assertions: 2026 fixed list; computed Easter test vectors; transfer overrides; timezone.

**API evidence (T16b).** Annual requests through the request API charge calendar days
excluding the 2026 public holidays, including Easter Sunday, Easter Monday and the memorial
Monday; the trace exposes `request.calendar_days`, `request.charged_amount`,
`request.working_days` and `calendar.holiday_dates`. The local-hram and transferred-Saturday
scenario runs at the same API boundary with a test calendar fixture; the production 2026
calendar intentionally has no hram/transfer overrides (SPEC/14).

## AC-14 — Sick split cap

Given sick episodes across a calendar year, when pay split is computed, then the first 5
calendar days of each episode are employer-paid, the employer-paid total is capped at 15
calendar days per year, and all further days are CNAS; no approval is created; coverage alert
and payroll rows are produced.

Key assertions: cap resets yearly; episode boundaries; overlapping annual leave edge case;
medical data minimization.

## AC-15 — Effective-dated policy

Given the 2028 leave reform fixture is effective, when the same leave request is evaluated,
then the policy uses 22 working days instead of 28 calendar days, the `DecisionTrace` records
the new policy version, and no code change is required to switch back.

Key assertions: `effective_from`/`effective_to`; version selection by virtual date; replay with
the historical policy; pending reform is not applied in 2026.

## AC-16 — Leave validity

Given an employee, when a leave request is validated, then first-year leave is unavailable
before 6 months except for allowed categories; any split has at least one segment ≥14 calendar
days; unpaid leave does not exceed 120 calendar days without explicit policy; maternity is
126/140/182 according to the case.

Key assertions: balance affects eligibility; FTE/schedule; probation; document requirements;
clear rejection reasons. The split rule requires at least one part of at least 14 calendar days,
not every part: 13+15 is valid and 10+10+8 is rejected (Codul muncii art. 115(5)).

**API evidence (T16a/T16b / D-56).** The request API reads the active effective-dated
`accrual_rules` rule; at five completed months an annual request is rejected with
`FIRST_YEAR_NOT_ELIGIBLE` and a zero accrual balance, at six months it is eligible with
`14.00` available for the 28-day rule, and a 15-day request is rejected with
`BALANCE_INSUFFICIENT`. The per-year ledger caps the cumulative calculator at the leave-year
entitlement; `is_active` keeps the 2028 fixture out of 2026. T16b adds the request-API
evidence for split, unpaid 120/121, maternity entitlement, time-off quota and balance
consumption; the T04 feature checkpoint records the complete flow.

## Non-functional acceptance (Phase 1 DoD)

- `make verify` is green from a clean checkout: lint, typecheck, unit, integration, acceptance,
  coverage gates, spec lint, i18n lint, security scans.
- E2E Playwright covers AC-01, AC-02/03, AC-05, AC-06 and runs in CI.
- `compose.prod` starts, migrates, seeds (explicit demo seed), passes smoke and backup/restore.
- No secrets in repo; no telemetry; private GHCR image pinned by digest; SBOM generated.
- Branch protection and required checks are active; no direct pushes to `main`.
- README/README.ru, AGENT_RUN, SECURITY, and the video link are present.
