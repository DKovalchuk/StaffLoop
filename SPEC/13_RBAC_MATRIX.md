# StaffLoop — RBAC / ABAC / SoD matrix

**SPEC_VERSION:** 1.2.1 (Phase 1, 2026-12-12)
**Status:** normative
**Companion files:** `SPEC/04_API.yaml` (transport, errors, auth), `SPEC/12_AGENT_TOOLS.yaml`
(tool scopes and trust rules), `SPEC/02_DOMAIN.yaml` (state machines), `SPEC/08_NFR.yaml`
(security and reliability).
**Acceptance:** AC-06, AC-09, AC-12; Phase 1 task T03.

This document is the authority for authorization. It covers 42 operations across 38
canonical paths and 15 agent tools. A route or action that is not listed here is denied by
default. The `x-rbac` annotations in `04_API.yaml` are a machine-readable duplicate; this
file wins on conflict.

## 1. Principles

1. **Deny by default.** A principal gets only what its role, active delegation, explicit
   assignment, and token scopes allow.
2. **Server-side only.** UI hiding is not authorization. Every operation repeats RBAC, ABAC,
   and SoD checks on the server.
3. **Least privilege.** A token, delegation, or assignment can only narrow the actor's
   effective rights, never widen them beyond the actor.
4. **SoD is not a permission.** No role, delegation, or token can waive separation of duties.
   SoD is checked after permission resolution.
5. **No existence leak.** Out-of-scope resource identifiers return `404 not_found`; an
   authenticated but insufficient action on a known resource returns `403 forbidden`.
6. **Auditable delegation.** Acting through delegation records `actor`, `on_behalf_of`,
   `delegation_id`, and the SoD rule in the audit row.
7. **One organisation.** Phase 0 is single-tenant; no cross-organisation access exists.
8. **Disabled means disabled.** A disabled user cannot authenticate, use an existing session,
   or use an agent token. Delegation created before the disable remains valid if its own
   window is active and the delegate is active.

## 2. Principals and authentication

| Principal | Credential | Notes |
|---|---|---|
| Human user | signed `sl_session` cookie + `X-CSRF-Token` on unsafe methods | 8 h absolute, 30 min idle, rotated on login |
| Demo role switcher | `auth_login` with `mode=demo`, `user_id`, only when `DEMO_MODE=1` | no password; disabled users cannot be selected |
| Agent | `Authorization: Bearer sl_agent_<id>.<secret>` | scoped, expiring, revocable; audited as `agent on_behalf_of user` |
| Candidate | one-time offer token in `offer_accept` | no session, no enumeration, single offer only |
| Export downloader | one-time `download_token` issued by `export_payroll` | 300 s TTL, bound to principal + period + export kind |
| Internal scraper | network policy for the `metrics` operation | no end-user RBAC; loopback/compose network only |

Authentication failures are `401`; authenticated authorization failures are `403`; CSRF
failures are `403 csrf_failed`; disabled users are `403 user_disabled`.

## 3. Roles

Roles are **configuration data**, not a CHECK constraint: `roles`, `role_permissions`, and
`user_role_assignments` in `SPEC/11_DATA_MODEL.sql`. The six roles below are seeded system
roles (`is_system = true`); an administrator may add custom roles and change the
permission matrix, but code owns the permission catalogue. See ADR-0012.

| Role | Purpose | Default scope |
|---|---|---|
| `employee` | Own data, own requests, sick report, resignation, own documents and calendar | self |
| `manager` | Team inbox, decisions, team calendar, scorecards, own employee functions | org-unit subtree |
| `director` | Exceptions, batch signing, policies, company calendar, hire/fire approvals, compensation | company-wide |
| `hr` | Requisitions, candidates, interviews, scorecards when assigned as interviewer, offers, offboarding, employee dossier, documents, policy read | company-wide |
| `accountant` | Pontaj and borderou exports, payroll rows, absence categories only | company-wide finance, no medical details |
| `owner` | Approves director/HR-originated requests, verifies audit, policy override; no day-to-day operations | company-wide governance |

`owner` is not a super-user. It does not get HR operations, hiring, dossiers, or employee
self-service in Phase 0. The only operational write granted to `owner` by role is the
approval of escalated requests and policy override; demo endpoints are separately gated by
`DEMO_MODE=1`.

### 3.1 Permission catalogue

`permissions.code` is `resource.action[.qualifier]`. The catalogue is seeded by code and is
the single source of truth; an administrator assigns permissions to roles, but cannot invent a
permission that no code path checks. New codes are added only together with the check and a
test.

| Group | Permissions |
|---|---|
| Employee | `employee.self.read`, `employee.read`, `employee.read_compensation`, `employee.manage` |
| Leave | `leave.request.create`, `leave.request.read_own`, `leave.request.read_team`, `leave.request.decide`, `leave.request.veto` |
| Absence | `absence.read`, `absence.read_medical`, `balance.read` |
| Calendar | `calendar.read_team`, `calendar.read_company` |
| Hiring | `hiring.requisition.manage`, `hiring.candidate.read`, `hiring.candidate.manage`, `hiring.interview.manage`, `hiring.scorecard.submit`, `hiring.offer.manage` |
| Offboarding | `offboarding.initiate`, `offboarding.read`, `offboarding.task.complete`, `offboarding.access.revoke` |
| Documents | `document.generate`, `document.read`, `document.download`, `dossier.download` |
| Payroll | `payroll.read`, `payroll.export` |
| Policy | `policy.read`, `policy.manage`, `policy.override` |
| Audit | `audit.read`, `audit.verify` |
| Administration | `admin.role.manage`, `admin.assignment.manage`, `admin.reference.manage`, `admin.calendar.manage`, `admin.agent_token.manage` |
| Demo | `demo.control` |

Role → permission baseline (seed; the admin matrix is authoritative at runtime):

| Role | Baseline permissions |
|---|---|
| `employee` | `employee.self.read`, `leave.request.create`, `leave.request.read_own`, `absence.read`, `balance.read`, `calendar.read_team`, `document.read`, `document.download` (own records only) |
| `manager` | employee baseline + `employee.read`, `leave.request.read_team`, `leave.request.decide`, `leave.request.veto`, `calendar.read_team`, `hiring.scorecard.submit` (assigned), `offboarding.task.complete` (assigned) |
| `director` | manager baseline + `calendar.read_company`, `hiring.requisition.manage`, `hiring.candidate.read`, `hiring.candidate.manage`, `hiring.interview.manage`, `hiring.offer.manage`, `offboarding.initiate`, `offboarding.read`, `offboarding.access.revoke`, `policy.read`, `policy.manage`, `document.generate`, `dossier.download` |
| `hr` | `employee.read`, `hiring.*`, `offboarding.*`, `document.*`, `dossier.download`, `absence.read_medical`, `policy.read`, `calendar.read_company` |
| `accountant` | `employee.read` (finance fields only), `absence.read`, `payroll.read`, `payroll.export`, `calendar.read_company` |
| `owner` | `audit.read`, `audit.verify`, `policy.read`, `policy.override`, `employee.read`, `leave.request.decide` (escalated only), `dossier.download` (audit only) |

Scoped and assignment permissions are still filtered by ABAC: a permission does not widen
scope. `admin.*` is not granted to `owner` by default; administration is a separate role and
is audited.

### 3.2 Administration

The `administration` context owns the mutation use cases for `roles`, `permissions`,
`role_permissions`, `user_role_assignments`, `reference_labels`, `locales`, and the
configurable dictionaries (`delegation_scopes`, `delegation_reasons`, `document_families`,
`document_order_types`, `export_kinds`, `pay_codes`). The platform context owns their
storage and read models (see ADR-0013). The admin API is T03; the UI is T07. There is no
separate "super-admin" screen in Tier-0. Every mutation is authorized by `admin.*`, written
with an idempotency key, optimistic locking, an audit entry, and a `role.updated` /
`reference.updated` event that invalidates the permission cache. The canonical routes are
`GET /admin/roles`, `PUT /admin/roles/{code}/permissions`, `GET, POST /admin/assignments`,
`POST /admin/assignments/{id}/revoke`, `GET /admin/reference-labels`,
`PUT /admin/reference-labels/{namespace}/{item}/{locale}`, `GET, POST /admin/agent-tokens`, and
`POST /admin/agent-tokens/{id}/revoke` (endpoint map rows 39–47).

No seeded system role carries `admin.*`: administration is a separate, custom role with an
explicit company-scoped assignment, audited like any other grant. A narrowed (`self` or
`org_unit`) assignment of an `admin.*` role is rejected by the admin API and fails closed at
authorization time with `403 forbidden`. Bootstrapping that first administrator is an
operational step (seed or migration), not an implicit owner permission.

## 4. Scopes

Scopes in this section are the eight agent-token capability bundles. Delegation uses a
separate `delegation_scope` vocabulary (`all`, `leave`, `sick`, `hiring`, `offboarding`,
`documents`, `policies`) because a delegation is a business authority grant, not an agent
token. A role grants agent scopes; a delegation grants a business scope; an agent token may
carry a subset of the actor's agent scopes. At call time the server intersects all of them.

| Scope | Grants | Explicit limits |
|---|---|---|
| `employee` | Self-service on the subject's own records | subject only; no other employee |
| `manager` | Team approvals and reads inside the caller's org-unit subtree | never self-approval; subtree only |
| `director` | Company-wide approvals, exceptions, policies, hire/fire decisions | SoD director→owner still applies |
| `hr` | HR operations, candidates, offers, offboarding, dossier, policy read | no payroll export tool; medical data minimization |
| `interviewer` | Assigned interview scorecard only | blind until both submit; no other interview |
| `candidate_token` | One offer acceptance | one offer; no session; single-use |
| `accountant` | Payroll exports and finance fields | no medical certificate metadata, notes, dossier, or trace |
| `task_owner` | One assigned lifecycle task | assigned task only; no early access revocation |

### 4.1 Role → scope grants

| Role | `employee` | `manager` | `director` | `hr` | `interviewer` | `candidate_token` | `accountant` | `task_owner` |
|---|---|---|---|---|---|---|---|---|
| `employee` | yes | — | — | — | assignment | — | — | assignment |
| `manager` | yes | yes | — | — | assignment | — | — | assignment |
| `director` | yes | yes | yes | delegation | assignment | — | — | assignment |
| `hr` | yes | — | — | yes | assignment | — | — | assignment |
| `accountant` | yes | — | — | — | assignment | — | yes | assignment |
| `owner` | — | — | yes (approval/audit only) | delegation | — | — | — | — |

Key:

- **assignment** — the scope is granted only for a specific interview or task, not globally.
- **delegation** — the `hr` agent scope is effective for the delegate only while an active
  `DelegationRule` with a business scope covering HR operations (`all` or the relevant
  domain scope) exists. This is the AC-06 anchor path: HR is disabled, delegation to the
  director remains active, and the director can complete HR-originated work with
  `on_behalf_of=hr`.
- `candidate_token` is never a role scope; it exists only in the offer-token context.

## 5. Permission resolution

For every request the server resolves permissions in this order:

1. Authenticate the principal (session, agent token, offer token, or export token).
2. Reject disabled or expired principals.
3. Load roles and role scopes.
4. Load the active delegation scope (`delegation_rules` where `starts_at <= now < ends_at`,
   `revoked_at IS NULL`, `is_active`, delegate is active).
5. Add explicit assignments (`interviewer` for an interview; `task_owner` for a task).
6. For an agent call, intersect with the token's fixed `scopes` from `agent_tokens.scopes`.
7. Apply ABAC scope filters (self, subtree, company, finance, assignment).
8. Apply SoD checks (section 7).
9. Execute or deny with the specific error code.

A delegated actor never inherits the delegator's SoD exemptions, if any; SoD is recalculated
for the actor and the requester.

## 6. ABAC rules

### 6.1 Self

`employee` scope and the `/me/*` routes are limited to the authenticated user's own
`employee_id`. An `employee_id` supplied by the client must equal the token subject or the
request returns `403 forbidden`; another employee's identifier returns `404 not_found`.

### 6.2 Manager subtree

A manager may read and decide only for employees whose `org_units` are in the manager's
org-unit subtree (recursive descendants, including the manager's own unit). A manager may
not decide their own request, even inside the subtree. A manager's `team` scope in
`list_requests` means exactly this subtree.

### 6.3 Company-wide

`hr`, `director`, and `owner` governance reads are company-wide, subject to medical and
document minimization. `accountant` is company-wide only for finance exports and the
absence categories needed for payroll; it never receives dossier, documents, trace, or
certificate metadata.

### 6.4 Medical data minimization

| Data | employee self | manager (subtree) | hr | director | accountant | owner |
|---|---|---|---|---|---|---|
| Sick category and dates | own | team | yes | yes | yes (payroll) | no |
| Certificate number/issuer | own submission | no | yes | yes | no | no |
| Diagnosis | never stored | never stored | never stored | never stored | never stored | never stored |
| Sick pay split | own | no | yes | yes | yes | no |
| Notes on sick report | own | no | yes | yes | no | no |
| Dossier ZIP | own | no | yes | yes | no | yes (audit) |
| Decision trace | own requests | subtree | yes | yes | no | yes (governance) |

Company and team calendars expose `category_only`; certificate metadata is never serialized
into calendar responses. A delegation to an accountant cannot widen this rule: the access
resolver strips `absence.read_medical`, `dossier.download`, `document.*`, `audit.read`, and
`audit.verify` from the delegated set so the accountant role's data minimization always
wins. The veto is applied to the effective set: an administrator cannot grant those
permissions to the accountant role through the API and thereby widen it.

### 6.5 Assignment scopes

- `interviewer`: only the assigned interview and candidate; scorecards are blind until all
  assigned interviewers submit; a submitted scorecard is immutable.
- Interviewer read path: the canonical `GET /hr/candidates` endpoint serves the assigned
  candidate when called with `interview_id`/`candidate_id` (`assigned_to_me=true` is an
  optional hint); the response includes `interview_context` (interview, scorecard state, five criteria, own
  scorecard state). An unfiltered candidate query is denied for an interviewer, and neither
  the candidate list nor the context ever exposes another interviewer's scorecard. The
  `submit_scorecard` dry_run preview returns the same scoped context for the agent path, so
  no new route or tool is required and the blind rule is unchanged.
- `task_owner`: only the assigned lifecycle task; completion requires evidence and the
  current task version; HR cannot bypass assignment through the agent tool.
- `candidate_token`: one offer; no list, no read of candidate profile beyond the offer
  preview, no other offer.

## 7. Separation of duties

SoD applies after all permissions are resolved. It cannot be waived by `owner`, delegation,
agent scope, or a demo role switch.

| ID | Scenario | Rule | Enforcement point | Error |
|---|---|---|---|---|
| SoD-01 | Self-approval | Requester and approver must be different users | `manager_request_decide`, `decide_request` | `403 sod_self_approval` |
| SoD-02 | Manager's own request | Skip self; route to `manager.manager`, then `director`, then `owner` | policy routing + approval decision | `403 sod_self_approval` if forced |
| SoD-03 | Director-originated request | Decided by `owner` | approver resolution | `403 sod_owner_required` |
| SoD-04 | HR-originated request | Decided by `director`; never by HR | approver resolution | `403 sod_route_mismatch` |
| SoD-05 | Delegate approves delegator's request | Forbidden; delegation does not create self-approval | `decide_request` | `403 sod_self_approval` |
| SoD-06 | Manager veto of own auto-approved request | Forbidden; another approver must veto | `decide_request` | `403 sod_self_approval` |
| SoD-07 | Batch sign | Every item is SoD-checked independently; the batch cannot mask a denial | `director_batch_sign` | `403` or per-item `failed` |
| SoD-08 | Owner's own request | No approver above owner is defined in Phase 0 | not exposed in the seed; ADR required | `409 approver_unavailable` (never auto-approve) |
| SoD-09 | HR disabled anchor | Disabled HR cannot act; delegation to director remains valid | login, session, agent token, delegation | `403 user_disabled`; delegated path allowed |
| SoD-10 | Self-disable through demo | A demo operator cannot disable their own user | `demo_toggle_user` | `403 forbidden` |

Veto is not an approval bypass: per `SPEC/03_POLICIES.yaml` it is available to `manager` or
`director` only, only while the request is `auto_approved` or `materialized`, only before the
absence starts, with a reason, inside the 24-hour window, and with a balance-release side
effect. The requester cannot veto their own request.

### 7.1 Routing order

For a request with requester `R`:

1. If `R` is the `owner` → no route is defined; do not auto-approve (open issue, section 11).
2. If `R` has role `director` → `owner`.
3. If `R` has role `hr` → `director`.
4. If `R` is a `manager` → `manager.manager`; if absent, `director`; then `owner`.
5. Otherwise → `R`'s manager; if absent, `manager.manager`; then `director`; then `owner`.

"Absent" means the user is inactive/disabled, or has an active absence covering the decision
date and no active delegation. If an active delegation exists, the delegate is the approver.
If no approver in the chain is active, the request stays pending and `approver_unavailable` is
reported; it is never auto-approved.

## 8. Delegation

`delegation_rules` is the canonical table. A delegation is valid only when all of the
following hold:

- `delegator_user_id != delegate_user_id`;
- `starts_at <= now < ends_at`;
- `is_active = true` and `revoked_at IS NULL`;
- the delegate (`delegate_user_id`) is active;
- the delegator is the source of the delegated scope (the rule was created while the
  delegator held it; a disabled delegator does not invalidate an existing rule — this is the
  AC-06 anchor);
- `scope` is one of `all`, `leave`, `sick`, `hiring`, `offboarding`, `documents`, `policies`
  and does not exceed the delegator's authority at creation time;
- `reason_code` is one of `maternity_leave`, `parental_leave`, `vacation`, `sick_leave`,
  `business_trip`, `other`;
- the rule is not transitive: a delegate cannot re-delegate beyond the rule's explicit scope;
- SoD is still enforced for the delegate.

The seed contains `HR → director` with `scope=all` and an active date window. The audit row
for a delegated action records `actor_user_id=director`, `on_behalf_of_user_id=hr`,
`delegation_id`, and `actor_role=director`.

Delegation management is not exposed by a canonical Tier-0 route; it is seeded and managed
by the demo/admin data layer in Phase 1. A future UI/API for delegation must add a spec patch
(this is an explicit gap, not an implicit permission).

## 9. Endpoint map

Every canonical path appears exactly once. Methods sharing a path are shown together; where
their permissions differ, they are separated inside the cell. "Auth" means any authenticated
operational role unless the cell says otherwise.

| # | Route | Allowed principals / roles | ABAC / scope | Idempotency | Audit | Notes |
|---|---|---|---|---|---|---|
| 1 | `POST /auth/login` | public | credentials or demo mode | exempt | login | disabled user denied; rate limited |
| 2 | `POST /auth/logout` | authenticated | session | exempt | logout | CSRF required |
| 3 | `GET /me` | authenticated | self | n/a | read | returns role, scopes, delegation, CSRF |
| 4 | `GET, POST /me/requests` | `employee`, `manager`, `director`, `hr`, `accountant` | self only | POST required | read / mutation | owner has no self-service in Phase 0 |
| 5 | `POST /me/sick` | `employee`, `manager`, `director`, `hr`, `accountant` | self only | required | mutation | no approval; certificate required |
| 6 | `POST /me/resignation` | `employee`, `manager`, `director`, `hr`, `accountant` | self only | required | mutation | creates offboarding case |
| 7 | `GET /me/calendar` | `employee`, `manager`, `director`, `hr`, `accountant` | self only | n/a | read | own absences only |
| 8 | `GET /manager/inbox` | `manager`, `director` | subtree; delegated approvals visible | n/a | read | director sees own manager inbox |
| 9 | `POST /manager/requests/{id}/decide` | `manager`, `director`, `owner` | current approver or active delegate; SoD | required | mutation + SoD | single decision endpoint for all approvers |
| 10 | `GET /manager/team-calendar` | `manager`, `director` | subtree | n/a | read | category-only medical data |
| 11 | `GET /director/exceptions` | `director`, `owner` | company-wide | n/a | read | owner for escalated governance |
| 12 | `POST /director/batch-sign` | `director`, `owner` | company-wide; SoD per item | required | mutation + SoD | max 50 items; per-item results |
| 13 | `GET, PUT /admin/policies` | GET: `hr`, `director`, `owner`; PUT: `director`, `owner` | policy read / policy write + owner override | PUT required | read / mutation | new version only; no history rewrite |
| 14 | `GET, POST /hr/requisitions` | GET: `hr`, `director`; POST: `hr` | company-wide; director only with active HR delegation | POST required | read / mutation | hiring |
| 15 | `GET, POST /hr/candidates` | GET: `hr`, `director`, assigned interviewer (`employee`, `manager`, `director`); POST: `hr` | GET: company-wide for HR/director; assigned interviewer only with `interview_id`/`candidate_id`; POST: company-wide, director only with active HR delegation | POST required | read / mutation | no auto-reject; interviewer read is assignment-scoped and returns `interview_context` |
| 16 | `POST /hr/candidates/{id}/parse-cv` | `hr` | company-wide; director only with active HR delegation | required | mutation (AI assist) | offline returns degraded 200 |
| 17 | `POST /hr/interviews` | `hr` | company-wide; director only with active HR delegation | required | mutation | 3 slots; availability engine |
| 18 | `POST /hr/scorecards` | assigned interviewer (`employee`, `manager`, `director`, `hr`) | interviewer assignment only | required | mutation | blind; immutable after submit |
| 19 | `POST /hr/offers` | `hr` | company-wide; director only with active HR delegation | required | mutation | generated DOCX hash |
| 20 | `POST /offers/{token}/accept` | public offer token | one candidate, one offer | required | mutation (public token) | single-use; 410 on expiry |
| 21 | `GET /hr/offboarding` | `hr`, `director` | company-wide; director only with active HR delegation | n/a | read | no medical details |
| 22 | `POST /hr/offboarding/{id}/tasks/{task}/complete` | any role with an assigned task (`employee`, `manager`, `director`, `hr`, `accountant`) | assigned task owner only | required | mutation | task version required |
| 23 | `GET /calendar/company` | `employee`, `manager`, `director`, `hr`, `accountant` | company-wide; category-only medical data | n/a | read | owner has no daily calendar access |
| 24 | `GET /exports/pontaj` | `accountant`, `hr`, `director` | finance export; or one-time export token | n/a | read (export) | CSV; SHA-256 header |
| 25 | `GET /exports/borderou` | `accountant`, `hr`, `director` | finance export; or one-time export token | n/a | read (export) | CSV; SHA-256 header |
| 26 | `GET /documents/{id}` | `employee` (own), `hr`, `director`, `owner`; candidate token (`offer_token`) for the offer family | document owner or company-wide; the offer document's own unexpired token | n/a | read (sensitive) | ETag = SHA-256; no manager/accountant; token mismatch or expiry is 404 |
| 27 | `GET /employees/{id}/dossier` | `employee` (own), `hr`, `director`, `owner` | self or company-wide | n/a | read (sensitive) | ZIP; no manager/accountant |
| 28 | `GET /requests/{id}/trace` | `employee` (own), `manager` (subtree), `hr`, `director`, `owner` | requester/subtree/company | n/a | read | accountant denied |
| 29 | `GET /admin/audit/verify` | `owner` | governance only | n/a | read (audit) | hash-chain verification |
| 30 | `POST /agent/tools/{tool}` | scoped agent token | per-tool scopes + ABAC + SoD | confirm only | every call | see section 10 |
| 31 | `POST /demo/reset` | `owner`, `director` | `DEMO_MODE=1` only | required | mutation (demo) | no effect outside demo DB |
| 32 | `POST /demo/clock` | `owner`, `director` | `DEMO_MODE=1` only | required | mutation (demo) | runs due jobs |
| 33 | `POST /demo/toggle-user/{id}` | `owner`, `director` | `DEMO_MODE=1` only | required | mutation (demo) | cannot self-disable |
| 34 | `GET /demo/ledger` | `owner`, `director` | `DEMO_MODE=1` only | n/a | read (demo) | automation/human counters |
| 35 | `GET /healthz` | public | none | exempt | none | liveness |
| 36 | `GET /readyz` | public | none | exempt | none | readiness |
| 37 | `GET /metrics` | internal network | none | exempt | none | Prometheus |
| 38 | `GET /version` | public | none | exempt | none | build metadata |
| 39 | `GET /admin/roles` | any role holding `admin.role.manage` | company | n/a | read | permission matrix, no UI |
| 40 | `PUT /admin/roles/{code}/permissions` | any role holding `admin.role.manage` | company | required | mutation + event | catalogue codes only; optimistic lock |
| 41 | `GET /admin/assignments` | any role holding `admin.assignment.manage` | company | n/a | read | filter by `user_id` |
| 42 | `POST /admin/assignments` | any role holding `admin.assignment.manage` | company | required | mutation + event | scope + validity window |
| 43 | `POST /admin/assignments/{id}/revoke` | any role holding `admin.assignment.manage` | company | required | mutation + event | closes `valid_to`; history kept |
| 44 | `GET, PUT /admin/reference-labels` | any role holding `admin.reference.manage` | company | PUT required | read / mutation + event | namespace, item, locale; validated |
| 45 | `GET /admin/agent-tokens` | any role holding `admin.agent_token.manage` | company | n/a | read | metadata only; no raw secret |
| 46 | `POST /admin/agent-tokens` | any role holding `admin.agent_token.manage` | company | exempt | mutation + audit | raw token returned once; SHA-256 at rest; retry issues a new token |
| 47 | `POST /admin/agent-tokens/{id}/revoke` | any role holding `admin.agent_token.manage` | company | required | mutation + audit | optimistic lock; immediate revocation |
| 48 | `POST /me/requests/assist` | `employee`, `manager`, `director`, `hr`, `accountant` | self only | not applicable | read | NL draft only; never writes; offline form fallback |

### 9.1 Action summary

| Action | `employee` | `manager` | `director` | `hr` | `accountant` | `owner` |
|---|---|---|---|---|---|---|
| Create own leave/sick/resignation | yes | yes | yes | yes | yes | no |
| Read own data | yes | yes | yes | yes | yes | no |
| Decide team request | no | yes (subtree) | yes | no | no | yes (escalated) |
| Veto auto-approved request | no | yes (subtree) | yes | no | no | yes (escalated) |
| Batch sign | no | no | yes | no | no | yes (escalated) |
| Read policy | no | no | yes | yes | no | yes |
| Write policy | no | no | yes | no | no | yes (override) |
| HR operations | no | no | delegation only | yes | no | no |
| Submit scorecard | assignment | assignment | assignment | no | assignment | no |
| Complete offboarding task | assignment | assignment | assignment | yes (assigned) | assignment | no |
| Read dossier/documents | own | no | yes | yes | no | yes |
| Read decision trace | own | subtree | yes | yes | no | yes |
| Export payroll CSV | no | no | yes (API) | yes (API) | yes | no |
| Export payroll agent tool | no | no | no | no | yes | no |
| Verify audit chain | no | no | no | no | no | yes |
| Demo controls | no | no | yes | no | no | yes |

## 10. Agent tool matrix

All mutating tools are two-phase and require `Idempotency-Key` on confirm. Read-only tools
run directly and are never two-phase. The scope is enforced together with ABAC and SoD.

| # | Tool | Two-phase | Allowed scopes | Principal binding | SoD / limit | Rate |
|---|---|---|---|---|---|---|
| 1 | `propose_leave` | yes | `employee` | self | no other employee; no approver selection | 30/min |
| 2 | `decide_request` | yes | `manager`, `director` | current approver or active delegate | self-approval denied; director→owner; HR→director; fallback chain | 60/min |
| 3 | `report_sick` | yes | `employee` | self | no approval; certificate required | 30/min |
| 4 | `schedule_interview` | yes | `hr` | HR scope | slots recomputed; interviewer conflicts checked | 30/min |
| 5 | `submit_scorecard` | yes | `interviewer` | assigned interviewer | blind; immutable; no HR scoring; dry_run returns assigned candidate/interview/criteria only | 30/min |
| 6 | `make_offer` | yes | `hr` | HR scope | probation ≤ 6 months; generated DOCX only | 20/min |
| 7 | `accept_offer` | yes | `candidate_token` | one offer token | one employee; single-use; 410 on expiry | 10/min |
| 8 | `initiate_resignation` | yes | `employee` | self | no termination; notice computed server-side | 10/min |
| 9 | `complete_task` | yes | `task_owner` | assigned task owner | assignment only; no early revocation | 60/min |
| 10 | `check_availability` | no | `employee`, `manager`, `hr`, `director` | self/team/company | no mutation, no reservation | 120/min |
| 11 | `get_balance` | no | `employee`, `manager`, `hr`, `director` | self/team/company | no other employee outside scope | 120/min |
| 12 | `list_requests` | no | `employee`, `manager`, `hr`, `director` | self/team/company | scope cannot be widened by argument | 120/min |
| 13 | `suggest_alternatives` | no | `employee`, `manager`, `hr` | self/team/HR | deterministic; no booking | 60/min |
| 14 | `get_offboarding_status` | no | `employee`, `hr`, `director`, `task_owner` | self/HR/task | task owner sees only own tasks | 60/min |
| 15 | `export_payroll` | no | `accountant` | accountant | one-time download token; no medical details | 10/h |

### 10.1 Token management (T11a)

Tokens are managed only through the admin API, never minted by a CLI or a demo endpoint.
`POST /admin/agent-tokens` requires `admin.agent_token.manage` on a company-scoped grant,
CSRF and an audit row `agent_token.issue`; the raw `sl_agent_<id>.<secret>` is returned once
and only its SHA-256 is stored. The issue call is exempt from idempotency replay: storing the
raw secret for replay would violate the token model, so a retry issues a second token and the
operator revokes the unused one. `GET /admin/agent-tokens` lists metadata only.
`POST /admin/agent-tokens/{id}/revoke` is idempotency-keyed and optimistic-locked; a revoked
token is rejected immediately. Disabling a user revokes all their active tokens in the same
transaction (SoD-09).

Token checks: status active, unexpired, subject active, required scope present in
`agent_tokens.scopes`, ABAC scope from the actor's role/delegation/assignment, then SoD. A
disabled subject invalidates all tokens in the same transaction. A delegated user's token
does not gain the delegator's scopes automatically.

## 11. Error semantics and audit

| Situation | Status | Code |
|---|---|---|
| No or invalid session/token | 401 | `authentication_required`, `token_invalid`, `token_expired`, `token_revoked` |
| Disabled user | 403 | `user_disabled` |
| Missing CSRF on session mutation | 403 | `csrf_failed` |
| Role/ABAC denial on a known resource | 403 | `forbidden` |
| Out-of-scope resource id | 404 | `not_found` |
| Agent token lacks a scope | 403 | `scope_insufficient` |
| Self-approval | 403 | `sod_self_approval` |
| Not the current approver | 403 | `sod_route_mismatch` |
| Director request requires owner | 403 | `sod_owner_required` |
| Invalid/expired delegation | 403 | `delegation_invalid` |
| No approver and no fallback | 409 | `approver_unavailable` |
| Stale version | 409 | `version_mismatch` |
| Wrong task owner | 403 | `task_not_assigned` |
| Demo endpoint outside demo mode | 404 | `demo_mode_disabled` |

Every denial is audited with `actor`, `action`, `entity`, `outcome=denied`, `error_code`, and
`request_id`. Sensitive reads (documents, dossier, trace, exports) are audited as
`read_access` even when allowed. Medical data is never written to audit payloads.

## 12. Minimum authorization test obligations (AC-09)

Every protected row of sections 9 and 10 requires at least one allow test and one deny test
at the integration level; the public rows 35–36 and 38 are tested for unauthenticated access
and for not leaking non-public data. The following high-risk cases are mandatory for every endpoint family and
must be present in `specs/features/AC-09-rbac.feature` and the integration suite:

1. `employee` cannot read another employee's requests, calendar, documents, dossier, or
   trace (404).
2. `manager` cannot read or decide an employee outside the org-unit subtree (404/403).
3. `manager` cannot approve their own request; routing reaches the skip-level manager.
4. `director` request routes to `owner`; a manager/director decision returns
   `sod_owner_required`.
5. HR request routes to `director`; HR cannot decide it (`sod_route_mismatch`).
6. Delegation: active HR→director allows HR work with `on_behalf_of=hr`; expired/revoked
   delegation returns `delegation_invalid`.
7. `accountant` cannot read medical certificate metadata, notes, dossier, documents, or
   trace; exports contain category and pay code only.
8. Agent token with an insufficient scope returns `scope_insufficient`; a revoked or expired
   token returns `401`; token scopes cannot exceed the actor.
9. Disabled HR user cannot log in, use an old session, or use an agent token; delegated
   director path still works (AC-06).
10. Demo controls are hidden (404 `demo_mode_disabled`) when `DEMO_MODE=0`; a demo operator
    cannot self-disable.
11. Batch sign enforces SoD per item and cannot be used to bypass a single-item denial.
12. Scorecard is visible to the other interviewer only after both submit; an unassigned HR
    user cannot submit a scorecard, while an HR user with an active interviewer assignment
    can.
13. An assigned interviewer can read only the assigned candidate/interview context through
    `GET /hr/candidates?interview_id=...` and through the `submit_scorecard` dry_run
    preview; an unfiltered query or another interview returns 403/404, and the other
    scorecard stays sealed.
14. Candidate token can accept only its own offer; a second key returns
    `offer_already_accepted`; an expired token returns `offer_expired`.
15. Export token is single-use, expires in 300 seconds, and is bound to period/kind/principal.
16. Admin API: a user without `admin.*` receives `403 forbidden` on every admin route and the
    denial is audited with actor and role; `admin.*` is valid only on a company-scoped
    assignment. An administrator can read and change the role matrix, grant/revoke a scoped
    assignment with optimistic locking and idempotency, and upsert a reference label. `owner`
    does not gain `admin.*` by role.

## 13. Traceability

| Requirement | Where enforced | Evidence |
|---|---|---|
| AC-06 HR-disabled anchor | delegation, disabled principal, audit actor/on_behalf_of | role matrix §7, endpoint map rows 8–9, 14–22 |
| AC-09 RBAC/SoD/delegation | all endpoint rows, SoD table, test obligations | this file §6–§12 |
| AC-12 agent tools | 15 tool rows, scopes, two-phase | this file §10; `12_AGENT_TOOLS.yaml` |
| AC-04 medical minimization | ABAC table §6.4, exports and calendar rows | this file §6.4, §9 rows 23–25 |
| AC-10 audit replay | audit reads/verification | row 29; `04_API.yaml` `x-audit` |
| T03 auth/RBAC/admin API | Phase 1 implementation | `09_TASKS.yaml` T03; endpoint map rows 1–3, 8–9, 39–44 |

## 14. Open issues and assumptions for the lead

1. **Owner self-service.** No approver above `owner` is defined. Owner is a governance
   principal and is excluded from `/me/*` in Phase 0; if owner leave is needed, add an ADR and
   route (do not invent a silent auto-approval).
2. **Delegation management route — accepted gap.** Delegation is seeded and audited; no
   canonical Tier-0 route creates/revokes `delegation_rules`. Administration of delegations is
   an operator/seed action; a UI/API needs a spec patch and a task, not a silent route.
3. **HR vs director read access.** Director HR-operation access is written as “delegation
   only” for write paths and company-wide read for policy/offboarding. If the lead wants
   director to read all HR lists without delegation, this matrix must change in one place.
4. **HR export API vs agent tool.** The REST export endpoints allow `hr` and `director`, while
   the `export_payroll` agent tool is accountant-only. This is intentional least privilege for
   the tool surface; if parity is required, change both SPEC files together.
5. **Manager medical visibility.** Managers see sick category and dates but not certificate
   metadata; this is stricter than “HR/director” in AC-04 and is the privacy default.
6. **Administrator bootstrap — resolved (2026-12-12).** No system role has `admin.*`. The first
   administrator is a custom company-scoped role provisioned by the seed or an operator
   migration; the admin API never bootstraps itself. Adding an `admin` system role would change
   the six-role baseline and is out of scope; T07 may add an admin UI only if its scope justifies
   it (D-28).
