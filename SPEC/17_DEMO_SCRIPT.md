# 17 — Demo Script (Tier-0, ≤115 s)

**Status:** Phase 0 specification. No video has been recorded. This document is normative for
the Tier-0 demo and the Tier-1 director's cut.
**SPEC_VERSION:** 1.1.0
**Owner:** W6 (QA/delivery). Recording owner in Phase 1: T15.
**Related:** `00_INDEX.md`, `01_PRD.yaml` (KPI, constraints), `04_API.yaml` (routes),
`05_UI.md` (screens, demo panel, role switcher), `06_SEED.yaml` (personas, fixture state),
`07_I18N.yaml` (glossary), `10_ACCEPTANCE.md`, `16_DOCUMENTS.md`, `19_DELIVERY_SECURITY.md`.

---

## 1. Deliverables and hard constraints

| ID | Deliverable | Format / constraint | Tier |
|---|---|---|---|
| D-17.1 | Tier-0 master `staffloop-demo-v0.1.0.mp4` | 1920×1080, 30 fps, H.264 High, AAC 48 kHz stereo, ≤115 s planned (108 s), hard cap 115 s; official video cap is 120 s (`08_NFR.yaml`) | 0 |
| D-17.2 | Voiceover script | Russian, one voice, timed to the master | 0 |
| D-17.3 | Subtitles `17_subtitles.ru.srt`, `.ro.srt`, `.en.srt` | UTF-8, SRT, 3 tracks, glossary-exact RO | 0 |
| D-17.4 | Raw takes + `manifest.json` | One clip per scene, SHA-256, commit/digest/seed hash, counter snapshots | 0 |
| D-17.5 | Director's cut `staffloop-directors-cut.mp4` | 3–4 min, separate file, not the submission video | 1 |
| D-17.6 | Recording log and QA sheet | Per-scene take number, result, evidence paths | 0 |

Rules:

- The Tier-0 master must not exceed **115 s**. The planned cut is **108.000 s**, leaving
  7.000 s of timing reserve. No scene may grow the total above 115 s; recut or use a disclosed
  speed ramp (allowed by `08_NFR.yaml`), never a fabricated action.
- Real UI only. The product is shown through the running application, not mockups, slides,
  Figma frames, generated images, or composited screens (see §2).
- Synthetic data only. No real CVs, names, e-mails, medical data, or customer data.
- Local delivery only. The video must not imply a public URL, a cloud deployment, or a
  production service. It may show that the package runs locally via Docker.
- RU voiceover + RU/RO/EN subtitles are Tier-0. A second voiceover (RO) is Tier-1
  (open question Q-06). The subtitles are independent of the voiceover language.
- The master, raw takes, subtitles, and manifest are stored with the release bundle; raw
  takes are not published. No secrets, tokens, `.env` values, or LLM keys may appear in any
  frame, including the browser UI and terminal.

---

## 2. Integrity rules — “real UI only”

### 2.1 Allowed

| Allowed treatment | Constraint |
|---|---|
| Hard cuts between real takes | Cuts may remove idle time; they may not splice different app states into one impossible action |
| Crop / zoom / pan | Max 125% of the original frame; no content may be added or removed inside the UI |
| Cursor highlight, click ripple | Position must come from the real pointer log of the recorded take; no invented clicks |
| Lower thirds, callouts, arrows, dimming | Annotate an element that is visible at that moment; text must be substantiated by the UI or by the ledger |
| Subtitles | Derived from the approved voiceover/caption text; no new claims |
| Speed change | Allowed for idle or repetitive actions (0.5×–2.0×, no reverse, no loop); a speed-ramped frame must still show real UI. Do not speed-ramp counters, legal values, trace evidence, or a failure |
| Blurring | Only to remove incidental non-demo content; never to hide an app error or a failed assertion |
| UI locale switch | Real application locale switch; no injected translations |

### 2.2 Forbidden

- Mockups, static screenshots presented as interaction, Figma/Illustrator frames, stock
  footage, AI-generated or AI-inpainted frames, fake cursor, fake typing, fake loading.
- Hand-typed, hardcoded, or edited counters. Every number on screen must be rendered by the
  application from the current database/ledger (see §5).
- Overlays that claim a result that is not visible on screen at that moment (for example,
  “all flows complete” while the ledger is not shown).
- Compositing two app states into one frame, or recording one commit and claiming another.
- Hiding a failed action. If an action fails, the take is invalid and must be re-recorded;
  a failure may only remain in the master if the recovery is shown and the claim is adjusted.
- A speed ramp that hides a failure, reverses time, loops an action, or makes a non-existent
  state appear possible.
- Any claim of production deployment, real customer usage, real legal advice, certification,
  measured time savings, or measured accuracy.
- Secrets, tokens, API keys, `.env` contents, real personal data, browser bookmarks,
  password managers, notifications, or unrelated tabs.
- Music without a documented license. Tier-0 has no music.

### 2.3 Claim rules

1. **Every claim has a visible evidence frame.** The claim-to-evidence map is in §9.
2. **Every number has a source.** Product counters come from `GET /demo/ledger` or the UI
   that renders that ledger; legal values come from the displayed policy/calendar
   configuration; version data comes from `GET /version`.
3. **“Estimated” stays estimated.** The hours-saved figure is labelled as a model with
   assumptions, never as a measurement.
4. **No production language.** The closing frame says “local Docker”, “public repository”,
   “synthetic data”. It does not say “live”, “hosted”, “production”, or “SLA”.

---

## 3. Recording profile and reproducibility

| Parameter | Value |
|---|---|
| Build | Git tag `v0.1.0` (or the exact release commit), image pinned by digest |
| App | `compose.prod.yaml` local harness, `DEMO_MODE=1`, `OFFLINE` declared per profile |
| Seed | Deterministic reset from `SPEC/06_SEED.yaml`; seed hash recorded in the manifest |
| Browser | Playwright-pinned Chromium, 1920×1080 viewport, device scale factor 1, 100% zoom |
| Locale / timezone | RU UI for Tier-0; `Europe/Chisinau`; virtual clock from `demo_state`; seed `T0` = 2026-06-15T09:00+03:00 |
| Animations | Default; no injected CSS that changes layout or timing |
| Network | Offline profile: no outbound network. AI profile: only the configured LLM provider; no other egress |
| Audio | Separate voiceover track; no UI sound required; no music |
| Pre-roll | `POST /demo/reset`, then `POST /demo/clock` to seed `T0` (2026-06-15T09:00+03:00 per `06_SEED.yaml`), then baseline assertion |
| Scene isolation | Reset and clock reset before each scene; every scene is independently reproducible. S06 additionally requires its documented anchor setup (real application actions), because the seeded DB alone does not contain all three completed flows |

Two recording profiles are allowed. The master must declare which one was used in its
metadata and in the release notes:

| Profile | LLM keys | What changes on screen | Requirement |
|---|---|---|---|
| `DEMO_PROFILE=offline` | None (`OFFLINE=1`) | NL intake falls back to a form; CV profile is the seeded, citation-bearing profile; summaries use deterministic templates; the degradation banner is visible | Default; must always be recordable |
| `DEMO_PROFILE=ai` | Own keys, local env | Live CV parse with citations, live NL intake, LLM summary; **no key material on screen** | Optional; must degrade to offline if the provider fails |

The recording must not claim “live AI” unless the AI profile was actually used and the
visible UI shows the provider call/result. In the offline profile the overlay says
“seeded profile” or stays neutral (“CV profile with citations”). No secrets may be visible
in the browser or terminal; keys are injected through the environment, never typed.

Before recording, the operator asserts:

1. `GET /healthz` = 200, `GET /readyz` = 200, `GET /version` shows the intended tag/commit.
2. `GET /demo/ledger` baseline matches the seed expectation and is stored as JSON.
3. The HR user is disabled, the maternity absence exists, and the delegation is active
   (AC-06 baseline), regardless of which scene is recorded first.
4. The locale and virtual clock match the scene sheet.
5. Browser extensions are disabled; OS notifications are off; the window is clean.
6. No network panel, console, or terminal with secrets is visible.

---

## 4. Seed and fixture contract

Exact UUIDs, names, and dates come from `SPEC/06_SEED.yaml`; exact UI paths come from
`SPEC/05_UI.md`. This document binds **fixtures by selector**, never by hardcoded UUID, so a
seed rename does not silently invalidate the video. The recording harness resolves selectors
through the seeded scenario tags/roles and stores the resolved IDs in the manifest.

| Fixture selector | Required seeded fact | Scenes |
|---|---|---|
| `DEMO-SEED-HR-MAT` | HR user; employee on maternity absence of 126 calendar days; `hr_user_active: false`; delegation to director active | S01, S06 |
| `DEMO-SEED-DIR` | Director user; can view company calendar and act for HR by delegation | S01, S02, S05–S11 |
| `DEMO-SEED-MGR` | Manager with a team; team calendar and inbox | S03, S05 |
| `DEMO-SEED-EMP-LEAVE` | Employee with annual balance sufficient for the shown request; request window conflicts with coverage requirement | S03 |
| `DEMO-SEED-REQ-CONFLICT` | Seeded coverage-conflict request with source phrase stored (NL intake text) and policy facts | S03, S07 |
| `DEMO-SEED-EMP-SICK` | Employee 8 with one prior 5-day sick episode (2026-06-12..16, 5 employer-paid days counted); a new 7-day episode (2026-06-17..23) produces 5 employer-paid + 2 CNAS days (cumulative 10 of 15). The recording must use a window that breaches a seeded coverage requirement; if the seed has no such window, W2 adjusts the seed, not the UI. | S04 |
| `DEMO-SEED-EMP-EXIT` | Employee 9 with a seeded `notice_running` offboarding case (resignation, 14 calendar days), last working day 2026-06-22, 25 unused leave days, one pending request, onboarding documents | S05 |
| `DEMO-SEED-CAND` | Requisition, candidate, citation-bearing CV profile, two interviewers, three interview slots, offer template | S02 |
| `DEMO-SEED-ACC` | Accountant; payroll export access; no medical details | S04, S08 |
| `DEMO-SEED-OWN` | Owner; audit verification access | S07 |
| `DEMO-SEED-CAL` | 2026 holiday calendar and computed Orthodox Easter; transfers from config | S03, S05 |
| `DEMO-SEED-POL` | Approval policy v1 with effective date, used by traces | S03, S07 |
| `DEMO-SEED-LEDGER` | `demo_state` + audit/outbox state that yields the baseline ledger | all |

Fixture rules:

- The conflict request (`DEMO-SEED-REQ-CONFLICT`) already exists after reset. S03 opens it
  and shows its stored NL source phrase, deterministic validation, and three alternatives.
  The video does not need to re-type the phrase. Live NL intake is shown in the director's
  cut Tier-1.
- The sick episode is chosen so the 15-day annual cap is crossed: 10 days used + 5
  employer-paid = 15, the remaining 2 days go to CNAS. If the seed differs, the scene must
  use the seed values and the legal split must still be visible; the 10-day literal is a
  fixture requirement, not a legal constant.
- The offer is accepted through the one-time candidate link (`POST /offers/{token}/accept`)
  in a separate browser context; the candidate is not a staff role switch.
- No shot depends on a mutable UUID. If the resolved seed fact is missing, the take is
  blocked and the issue is fixed in the seed, not by editing the video.

---

## 5. Automation / human counters and KPI model

### 5.1 Definitions (aligned with `01_PRD.yaml`)

| Counter | Definition | Source |
|---|---|---|
| `automation_coverage_pct` | Share of Tier-0 requests decided **without a human approval step**: `100 × automation_decisions / (automation_decisions + human_decisions)`; each request is counted once by its final decision; zero denominator renders “n/a” | `GET /demo/ledger` counters `automation_decisions`, `human_decisions` (`04_API.yaml`); the percentage is derived by the app for the KPI strip |
| `human_touches` | Count of committed human UI actions in the demo | `GET /demo/ledger` counter `human_touches`; `05_UI.md` also shows `auto n / human m` in the demo bar |
| `estimated_hr_hours_saved` | Documented model, **not a measurement**; `04_API.yaml` exposes hours (3.75); `05_UI.md` may render minutes (225) | `GET /demo/ledger` counter `estimated_hr_hours_saved`; assumptions in §5.4 |

A **human touch** is one intentional commit action by a human: submit request, decide,
approve, sign, complete task, accept offer, initiate resignation, confirm agent proposal.
Not counted: login, role switch, navigation, filters, opening a record, typing/selecting
before submit. Machine validation, routing, calculation, document drafting, reminders, and
scheduled revocation are automation, not human touches.

### 5.2 Display rules

- Counters are rendered by the app as part of the UI (`data-testid="kpi-strip"`), never
  added in post-production. A zero denominator renders “n/a”, not 0% or 100%.
- `DemoLedgerResponse.counters` has exactly four fields (`automation_decisions`,
  `human_decisions`, `human_touches`, `estimated_hr_hours_saved`); it has no `documents`
  counter. S08 shows documents from their own records, not as a fifth KPI.
- Each scene that shows a counter must show the same value that the Playwright assertion
  read from `GET /demo/ledger` immediately before/after the take. The pair is stored in
  the take's evidence JSON.
- No count-up animation may end on a value different from the ledger. Prefer static chips.
- If a value is below a PRD target, the video must not present it as reaching the target.
  The overlay shows the actual value; the narrative says “what the machine did / what the
  human did”, not “target achieved”.
- The demo bar (`05_UI.md` §4.4) shows `auto n / human m` on every authenticated page, so the
  counters stay visible through S02–S11 without a separate mini strip. S10 shows the full
  ledger with `automation_decisions`, `human_decisions`, `human_touches`, and
  `estimated_hr_hours_saved`; it is the only place where the hours-saved model is shown.
- A per-flow human-touch breakdown is **not** a field of `DemoLedgerResponse`. For tests and
  the KPI report it is derived by grouping ledger entries by request ID; the video does not
  claim a per-flow field that the API does not expose.

### 5.3 Per-flow touch targets (from `01_PRD.yaml`)

| Flow | Target | Demo expectation (to be asserted, not hardcoded) |
|---|---|---|
| Hire | ≤6 | Seeded requisition/candidate; live actions: parse/confirm, schedule, two scorecards, offer, accept |
| Leave auto-approve | ≤2 | Submit + machine decision |
| Leave conflict | ≤3 | Submit + choose alternative + manager decision |
| Offboarding | ≤4 | Resign + sign + handover + revoke confirmation (scheduled) |

The video shows `human_touches` from the ledger; per-flow targets are asserted in the test
suite from entries grouped by request ID. If a count exceeds the target, do not hide it; either
adjust the scripted path before recording or state the actual number without a “target met”
claim.

### 5.4 Hours-saved model (documented assumptions, not measured)

| Assumption | Value | Source |
|---|---|---|
| Employees in the demo org | 60 | `01_PRD.yaml` |
| Absence requests per month | 25 | `01_PRD.yaml` |
| Manual handling per absence request | 6 min | `01_PRD.yaml` |
| Hires per month | 1 | Assumption for the model |
| HR paperwork per hire | 45 min | Assumption for the model |
| Exits per month | 1 | Assumption for the model |
| HR paperwork per exit | 30 min | Assumption for the model |

`25 × 6 + 1 × 45 + 1 × 30 = 225 min = 3.75 h/month.`

The overlay must say “модель, не измерение” / “model, not a measurement”. The number is
recomputed from the ledger configuration; if the configured volumes change, the displayed
value changes and the formula above is updated in the same spec patch. The assumptions are
documented here and in the README; they are not all rendered in the UI, so the video does not
show an invented inputs panel.

---

## 6. Storyboard summary

Total planned duration: **108.000 s** (hard cap 115.000 s). Timecode format `mm:ss.mmm`.

| Scene | Start–end | Dur (s) | Story beat | Role(s) / context | Primary canonical routes | AC evidence |
|---|---|---|---|---|---|---|
| S01 | 00:00.000–00:06.000 | 6.000 | One lifecycle, one calendar; synthetic data | Director | `GET /calendar/company` | — |
| S02 | 00:06.000–00:23.000 | 17.000 | Hire: citations, slots, blind scorecards, offer, acceptance | Director (delegated HR), candidate token | `/hr/requisitions`, `/hr/candidates`, `POST /hr/candidates/{id}/parse-cv`, `POST /hr/interviews`, `POST /hr/scorecards`, `POST /hr/offers`, `GET /documents/{id}` (tokenized offer), `POST /offers/{token}/accept` | AC-01 |
| S03 | 00:23.000–00:38.000 | 15.000 | Annual leave conflict: validation, 3 alternatives, manager decision, order | Employee → manager | `GET/POST /me/requests`, `GET /manager/inbox`, `POST /manager/requests/{id}/decide`, `GET /documents/{id}`, `GET /me/calendar` | AC-02, AC-03, AC-13, AC-16 |
| S04 | 00:38.000–00:48.000 | 10.000 | Sick record: no approval, 5/15 split, coverage alert, payroll row | Employee → accountant | `POST /me/sick`, `GET /exports/borderou` | AC-04, AC-14 |
| S05 | 00:48.000–01:01.000 | 13.000 | Seeded resignation case: notice, last day, compensation, checklist, revocation, alumni | Director (delegated HR) | `GET /hr/offboarding`, `POST /hr/offboarding/{id}/tasks/{task}/complete` | AC-05 |
| S06 | 01:01.000–01:12.000 | 11.000 | HR-disabled anchor: maternity, disabled account, delegation, all flows complete | HR (sign-in unavailable) → director | `GET /calendar/company`, `POST /auth/logout`, `GET /auth/login`, `/hr/candidates`, `GET /demo/ledger` | AC-06, AC-09 |
| S07 | 01:12.000–01:21.000 | 9.000 | Trace and audit: policy version, facts, audit hash chain | Director → owner | `GET /requests/{id}/trace`, `GET /admin/audit/verify` | AC-10 |
| S08 | 01:21.000–01:29.000 | 8.000 | Documents: template version + SHA-256, dossier manifest, pontaj/borderou | Director → accountant | `GET /documents/{id}`, `GET /employees/{id}/dossier`, `GET /exports/pontaj`, `GET /exports/borderou` | AC-11 |
| S09 | 01:29.000–01:36.000 | 7.000 | Offline: no LLM keys, form fallback, deterministic core unchanged | Employee | `GET /me/requests`, `POST /me/requests` | AC-07 |
| S10 | 01:36.000–01:43.000 | 7.000 | Counters: automation vs human, estimated hours (model) | Director | `GET /demo/ledger` | KPI (§5) |
| S11 | 01:43.000–01:48.000 | 5.000 | Close: version/commit, release digest, public repo + PolyForm NC, local Docker, synthetic data | Director | `GET /version`, release page | — |

Arithmetic check: `6 + 17 + 15 + 10 + 13 + 11 + 9 + 8 + 7 + 7 + 5 = 108 s`.

---

## 7. Scene sheets

Conventions: “Frame” describes what occupies the 16:9 frame. “Real action” is an action the
operator performs in the UI; it must be visible. Setup calls (`POST /demo/reset`,
`POST /demo/clock`, seeding) happen off-camera unless a scene explicitly shows the demo
panel. Overlay IDs are defined in §9.

### S01 — Cold open: one lifecycle (00:00.000–00:06.000)

- **Role:** director. **Locale:** RU. **Seed:** `DEMO-SEED-HR-MAT`, `DEMO-SEED-CAL`.
- **Intent:** establish the product and the anchor without a slideshow.
- **Exit state:** unchanged; navigation only.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S01-1 | 3.0 | Full-screen company calendar with the HR maternity absence and team absences | Open `GET /calendar/company`; hover the HR absence row | Absence type, date range, status | O-01, O-02 |
| S01-2 | 3.0 | Same calendar, slow 110% push toward “today” and the HR row | No click; real hover only | “Today” from virtual clock; HR row | O-03 |

**VO:** “HR уходит в декрет. Компания продолжает нанимать, оформлять отпуска и увольнять.”
**Exit check:** HR absence is visible; the UI clock equals seed `T0`.

### S02 — Hire end-to-end (00:06.000–00:23.000)

- **Roles:** director acting for HR (delegation badge visible); candidate token context.
- **Seed:** `DEMO-SEED-CAND`, `DEMO-SEED-DIR`.
- **Intent:** show the full hiring chain and the human decision boundary.
- **Exit state:** candidate `hired`; Employee created; CIM, schedule, probation (default 3
  months from seed), accrual start, onboarding checklist; offer `accepted`.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S02-1 | 3.0 | HR pipeline: requisition + candidate card | Open `/hr/candidates`; open candidate | Requisition, candidate status, delegated-HR badge | O-04 |
| S02-2 | 4.0 | CV profile with inline citations | Open profile; hover two citations | Claim text + source quote; “citation” affordance | O-05 |
| S02-3 | 2.0 | Three interview slots on the calendar | `POST /hr/interviews`; select the first real slot | 3 slots, interviewer names, no overlap | O-06 |
| S02-4 | 4.0 | Two scorecards, blind; summary shows dissent | Open scorecard A, then B (B was submitted before seeing A); open summary | “blind”, score values, dissent highlighted | O-07, O-08 |
| S02-5 | 4.0 | Offer → candidate accepts in a second context → Employee record | Create offer (`POST /hr/offers`); open the tokenized offer document (`GET /documents/{id}`); accept (`POST /offers/{token}/accept`); return to Employee | Offer status `accepted`; Employee `active`; CIM/probation/accrual/checklist | O-09 |

**VO:** “Найм: профиль кандидата с цитатами, три слота, две слепые оценки, оффер. Решение
о найме — за человеком.”
**Exit check:** no auto-reject; the hiring decision is a human action; scorecard B cannot see A.
**Fallback:** if live LLM parsing is unavailable, the seeded citation-bearing profile is used
and the overlay does not say “live”.

### S03 — Annual leave conflict and alternatives (00:23.000–00:38.000)

- **Roles:** employee → manager. **Seed:** `DEMO-SEED-EMP-LEAVE`, `DEMO-SEED-REQ-CONFLICT`,
  `DEMO-SEED-POL`, `DEMO-SEED-CAL`.
- **Intent:** deterministic validation, coverage conflict, three ranked alternatives,
  human decision, materialization.
- **Exit state:** request `approved` → `materialized`; absence `planned`; order generated;
  balance reserved; calendar updated.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S03-1 | 4.0 | Employee request detail with the stored NL phrase and validation facts | Open `/me/requests`; open the conflict request; expand facts | NL source text; balance, holidays, schedule/FTE, coverage, blackout facts | O-10, O-11 |
| S03-2 | 4.0 | Alternatives panel: three ranked windows with reasons | Open the alternatives panel rendered by the policy engine (read-only; no separate REST route is claimed) | Three windows, rank, reason, coverage delta | O-12 |
| S03-3 | 3.0 | Manager inbox: request + selected alternative | Switch to manager; open `/manager/inbox`; decide approve | Role, request, decision control, audit hint | O-13 |
| S03-4 | 4.0 | Order and calendar after materialization | Return to employee; open `GET /documents/{id}` (order); open `/me/calendar` | Order number, template version, absence on calendar | O-14 |

**VO:** “Отпуск: фраза на русском, проверка баланса, праздников и покрытия. Конфликт — три
альтернативы. Решает руководитель.”
**Legal guard:** the displayed entitlement is 28 calendar days, holidays excluded
(Codul muncii art. 113(1), 115(1)); the chosen window respects coverage. No legal value is
typed into an overlay; it comes from the policy/calendar UI.
**Exit check:** exactly 3 alternatives, deterministic order; approval is human; the order
has a template version.

### S04 — Sick leave: no approval, split, coverage, payroll (00:38.000–00:48.000)

- **Roles:** employee → accountant. **Seed:** `DEMO-SEED-EMP-SICK`, `DEMO-SEED-ACC`.
- **Intent:** show the sick exception and the privacy boundary.
- **Exit state:** absence `recorded` (no approval row); new episode 2026-06-17..23 with
  5 employer-paid + 2 CNAS days (cumulative 10 of 15 in 2026); coverage alert; payroll row;
  accountant sees no medical details.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S04-1 | 3.0 | Sick report form | Switch to employee; `POST /me/sick`; submit the 2026-06-17..23 episode | No approver field; document/medical-certificate field; dates | O-15 |
| S04-2 | 4.0 | Recorded sick card: split, cap, coverage alert | Open the recorded absence | “no approval”, 5/15 split, cumulative 10/15, 2 CNAS days, coverage alert | O-16 |
| S04-3 | 3.0 | Payroll row in accountant view | Switch to accountant; open `GET /exports/borderou` row | Payroll code; medical details absent | O-17 |

**VO:** “Больничный не согласуется. Машина фиксирует факт, считает оплату: пять дней за счёт
работодателя, не больше пятнадцати в год.”
**Legal guard:** first 5 calendar days per episode employer-paid, max 15 calendar days
cumulatively per calendar year, then CNAS; no approval. Seed arithmetic: 5 employer days
used before + 5 employer days from the new 7-day episode = 10 of 15; the remaining 2 days are
CNAS. The demo does not claim the cap is exhausted.
**Exit check:** no `Approval` record for the sick request; accountant view contains no
diagnosis/medical detail.

### S05 — Offboarding (00:48.000–01:01.000)

- **Role:** director (delegated HR). **Seed:** `DEMO-SEED-EMP-EXIT` (employee 9),
  `DEMO-SEED-MGR`, `DEMO-SEED-HR-MAT`.
- **Intent:** seeded resignation case → notice/last day/compensation/checklist/revocation/
  alumni in one chain.
- **Exit state:** offboarding case `terminated` → `archived`; employee `alumni`; tokens
  revoked; pending request cancelled/reassigned; compensation breakdown shown.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S05-1 | 4.0 | Seeded resignation case: notice, last day, withdrawal window | Switch to director; open `/hr/offboarding`; open the seeded case | Reason resignation; 14 calendar days notice; last working day 2026-06-22; 7-day withdrawal deadline | O-18 |
| S05-2 | 4.0 | Offboarding case: compensation, checklist, pending request | Open compensation and checklist; complete the director-assigned exit-interview task (`POST /hr/offboarding/{id}/tasks/{task}/complete`) | 25 unused days; compensation; checklist owners; task `done`; pending request action | O-19, O-20 |
| S05-3 | 5.0 | Demo clock after the last working day → terminated; token revoked; alumni | Advance clock via the demo panel to 2026-06-23; reload case | `terminated`/`alumni`; termination date 2026-06-22; token status; access revoked | O-21 |

**VO:** “Увольнение: срок предупреждения, последний день, компенсация всех неиспользованных
дней, чек-лист и отзыв доступов.”
**Legal guard:** 14 calendar days general notice (art. 85); all unused annual leave
compensated (art. 119(1)); no 2-year cap. The employee is a regular employee, so the general
term is used. Revocation happens at date X, not before.
**Exit check:** no auto-termination by a machine; employer order is human-signed; access
revoked at date X.

### S06 — HR-disabled anchor (01:01.000–01:12.000)

- **Roles:** HR (failed) → director. **Seed:** `DEMO-SEED-HR-MAT`, `DEMO-SEED-LEDGER`.
- **Intent:** the product thesis: the company runs without HR.
- **Anchor setup:** after reset, the harness completes one hire, one leave, and one
  offboarding under the director's delegated rights through real application calls/UI
  (off-camera), then S06 shows the resulting ledger. The setup is logged and reproducible;
  no row is hand-edited. A continuous S02–S06 story run is an equivalent alternative.
- **Exit state:** unchanged; HR remains disabled; all flows remain complete under delegated
  rights.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S06-1 | 4.0 | Company calendar with the HR maternity absence | Open `GET /calendar/company`; hover the HR absence row | Maternity absence 126 days; status | O-03 |
| S06-2 | 3.0 | Sign-in page: HR persona disabled, not selectable | Sign out (`POST /auth/logout`); open `GET /auth/login`; show the HR persona entry | Disabled/struck-through HR persona; “account disabled” label; no session | O-22, O-23 |
| S06-3 | 2.0 | Director session, delegated-HR badge, HR pipeline access | Log in as director; open `/hr/candidates` | “Acting as HR (delegated)” and access | O-24 |
| S06-4 | 2.0 | Ledger: hiring, leave, offboarding complete under delegated actor | Open `GET /demo/ledger`; filter by flow | Three flows complete; actor = director (delegated) | O-25 |

**VO:** “HR уже в декрете, её аккаунт отключён. Права делегированы директору — и все три
процесса завершаются.”
**Integrity:** the disabled account is the seeded state from reset, not a live toggle
performed mid-demo. The proof is the real disabled persona on the sign-in page/role switcher;
the maternity absence is on the company calendar; the delegation evidence is the session
badge/access plus audit actor fields. No invented delegation route and no demo-panel trick are
shown.
**Exit check:** HR cannot authenticate; the three flows are visible as complete; no flow
requires HR.

### S07 — Decision trace and audit (01:12.000–01:21.000)

- **Roles:** director → owner. **Seed:** `DEMO-SEED-REQ-CONFLICT`, `DEMO-SEED-POL`.
- **Intent:** explainability and tamper evidence.
- **Exit state:** unchanged; audit verification returns OK.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S07-1 | 5.0 | Trace viewer for the leave request | Open `GET /requests/{id}/trace`; expand facts and rules | Policy ID/version; facts snapshot; rules evaluated; outcome; alternatives; timestamps | O-26 |
| S07-2 | 4.0 | Audit verification | Switch to owner; `GET /admin/audit/verify` | Hash-chain status OK; event count; no tamper warning | O-27 |

**VO:** “Каждое решение — с трассировкой: версия политики, факты, сработавшие правила.
Аудит проверяется хеш-цепочкой.”
**Exit check:** replaying the stored policy version + facts reproduces the outcome (AC-10);
the trace is immutable/read-only.

### S08 — Documents and exports (01:21.000–01:29.000)

- **Roles:** director → accountant. **Seed:** `DEMO-SEED-ACC`, `DEMO-SEED-CAND`,
  `DEMO-SEED-EMP-EXIT`.
- **Intent:** documents are first-class, and payroll gets real CSV.
- **Exit state:** unchanged; file downloads are real.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S08-1 | 3.0 | Generated order/contract with template version and SHA-256 | Open `GET /documents/{id}`; open metadata | Template family/version, SHA-256, locale | O-28 |
| S08-2 | 2.0 | Dossier ZIP manifest | Open `GET /employees/{id}/dossier`; open manifest | `metadata.json`, documents, `audit.csv`; file count | O-29 |
| S08-3 | 3.0 | Pontaj and borderou CSV in accountant view | Switch to accountant; `GET /exports/pontaj`, `GET /exports/borderou` | Period, columns, leave days/pay codes; no medical details | O-30 |

**VO:** “Приказы и договоры — с версией шаблона и SHA-256. Табель и borderou — готовые CSV.
Личное дело — одним архивом.”
**Exit check:** downloaded files are real; SHA-256 matches; CSV has no formula-injection
prefix issue (tested in 18).
**Note:** PDF is Tier-1 and is not claimed.

### S09 — Offline degradation (01:29.000–01:36.000)

- **Roles:** employee. **Seed:** `DEMO-SEED-EMP-LEAVE`. **Profile:** `OFFLINE=1`, no keys.
- **Intent:** reproducibility for the reviewer; deterministic core unaffected.
- **Exit state:** one real request submitted through the fallback form; no outbound call.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S09-1 | 2.0 | Degradation banner on the cabinet | Open `GET /me/requests`; show the persistent banner | Offline/no-key banner; no chat input | O-31 |
| S09-2 | 2.0 | NL box replaced by the structured form | Open new request; show form | Form fields; explanation of fallback | O-32 |
| S09-3 | 3.0 | Validation and auto-decision still work | Submit the request; show result | Deterministic validation; auto/manual outcome; trace link | O-33 |

**VO:** “Без ключей LLM: формы вместо чата, баннер деградации. Детерминированное ядро
работает так же.”
**Integrity:** the master's metadata declares `DEMO_PROFILE=offline` if this profile was used
throughout; S09 may also be an inset in an AI-profile master, but then it must be a real
separate run and labelled as such.

### S10 — Automation/human counters (01:36.000–01:43.000)

- **Role:** director. **Seed:** `DEMO-SEED-LEDGER`.
- **Setup:** use the same real anchor setup as S06 (hire + leave + offboarding under the
  delegated actor) so the counters are non-zero; do not show a freshly reset ledger.
- **Intent:** make the automation boundary measurable and honest.
- **Exit state:** unchanged.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S10-1 | 4.0 | Ledger: automation decisions, human decisions, human touches | Open `GET /demo/ledger`; expand counters and entries | Actual values; formula labels; entry list | O-34 |
| S10-2 | 3.0 | Estimated-hours counter on the ledger page | Scroll to the `estimated_hr_hours_saved` counter | 3.75 h (or 225 min) and the “estimate, not measured” label | O-35 |

**VO:** “Счётчики показывают, что сделала машина, а что человек. Экономия часов — модель с
допущениями, не измерение.”
**Exit check:** values equal the Playwright-read ledger JSON; no hardcoded fallback.

### S11 — Close (01:43.000–01:48.000)

- **Role:** director. **Seed:** none.
- **Intent:** provenance and honest delivery.
- **Exit state:** end card.

| Shot | Dur | Frame | Real action | Must be visible | Overlay |
|---|---|---|---|---|---|
| S11-1 | 3.0 | `/version`: app version, commit; release page: image digest | Open `GET /version` and the release page | `v0.1.0`, short commit, digest | O-36 |
| S11-2 | 2.0 | Same UI, dimmed; closing lower third | No action | No fake UI; only dim + text | O-37 |

**VO:** “StaffLoop. Приватный репозиторий, локальный Docker, синтетические данные.”
**Exit check:** no “production”/“hosted” claim; version and digest match the manifest.

---

## 8. Role-switch matrix

Role switches are real session changes via the demo role switcher (`05_UI.md` §4.3); the
switcher authenticates with `POST /auth/login` and a demo persona, and sign-out uses
`POST /auth/logout`. Cuts may hide the switch itself; no “view as” overlay is used. The
candidate context is a one-time offer link (`GET /documents/{id}` tokenized), not a staff role.

| Time | From → to | Reason | Visible evidence |
|---|---|---|---|
| 00:23.0 | director → employee | Open the leave request | Cabinet header shows employee |
| 00:31.0 | employee → manager | Decide the request | Manager inbox header |
| 00:34.0 | manager → employee | View order/calendar | Cabinet |
| 00:45.0 | employee → accountant | Payroll row; medical details hidden | Accountant header; redacted card |
| 00:48.0 | accountant → director | Seeded offboarding case, delegated HR | Delegated-HR badge |
| 01:05.0 | director → sign-in page (HR persona disabled), then director | Anchor | Disabled HR persona; no session |
| 01:17.0 | director → owner | Audit verify | Owner header |
| 01:21.0 | owner → director | Documents | Director header |
| 01:26.0 | director → accountant | Exports | Accountant header |
| 01:29.0 | accountant → employee | Offline cabinet | Employee header (hidden by a cut) |
| 01:36.0 | employee → director | Counters | Director header |

Switch budget: 12 session transitions, some hidden by cuts; the candidate context in S02 is
a one-time offer link, not a staff session. Every switch is an auditable login event; the
recording log lists session IDs.

---

## 9. Overlay and claim map

Overlay text is bilingual-ready; the RU master uses the RU column. Each overlay is rendered
only while the evidence is on screen. Legal citations are shown only where the corresponding
value is visible.

| ID | RU text (master) | EN reference | Evidence on screen | Legal / product source |
|---|---|---|---|---|
| O-01 | StaffLoop — один жизненный цикл | One employee lifecycle | Calendar + HR row | `00_INDEX.md` |
| O-02 | Синтетические данные | Synthetic data | Calendar/seed | Brief §1 |
| O-03 | HR в декрете · 126 дней | HR on maternity leave · 126 days | HR absence | art. 124, 126 |
| O-04 | Найм: один процесс, не три модуля | Hiring: one flow, not three modules | Pipeline + employee creation | `01_PRD.yaml` |
| O-05 | Каждое утверждение — с цитатой | Every claim has a citation | CV profile citations | AC-01 |
| O-06 | 3 слота из одного availability engine | 3 slots from one availability engine | Slot picker | AC-01 |
| O-07 | 2 слепые оценки | 2 blind scorecards | Scorecards | AC-01 |
| O-08 | Расхождение видно, решение — человеку | Dissent visible; human decides | Summary dissent | Automation boundary |
| O-09 | Оффер принят → сотрудник, CIM, испытательный срок | Offer accepted → employee, CIM, probation | Employee record | AC-01 |
| O-10 | Проверка: баланс, праздники, график, покрытие | Checks: balance, holidays, schedule, coverage | Facts panel | AC-02/03/13 |
| O-11 | 28 календарных дней · праздники исключены | 28 calendar days · holidays excluded | Policy value | art. 113(1), 115(1) |
| O-12 | 3 ранжированные альтернативы | 3 ranked alternatives | Alternatives | AC-03 |
| O-13 | Машина проверяет — руководитель решает | Machine validates — manager decides | Decide button | Automation boundary |
| O-14 | Приказ + календарь + резерв баланса | Order + calendar + balance reservation | Order/calendar | AC-03 |
| O-15 | Больничный: без согласования | Sick leave: no approval | Sick form | AC-04/14 |
| O-16 | 5 дней/эпизод · максимум 15/год · далее CNAS | 5 days/episode · max 15/year · then CNAS | Split card | Sick-pay config/source |
| O-17 | Бухгалтер видит выплаты, не диагноз | Accountant sees pay, not diagnosis | Redacted accountant card | RBAC / PII |
| O-18 | 14 календарных дней preaviz | 14 calendar days notice | Computed notice | art. 85 |
| O-19 | Компенсация всех неиспользованных дней | All unused days compensated | Compensation | art. 119(1) |
| O-20 | Чек-лист: IT, финансы, HR, менеджер | Checklist: IT, finance, HR, manager | Checklist | AC-05 |
| O-21 | В дату X: terminated, доступы отозваны | At date X: terminated, access revoked | Status/token | AC-05 |
| O-22 | Аккаунт HR отключён; права — директору | HR account disabled; rights to director | Disabled persona + delegation badge | AC-06 |
| O-23 | HR: вход недоступен | HR: sign-in unavailable | Disabled persona | AC-06/09 |
| O-24 | Директор действует как HR (делегирование) | Director acts as HR (delegation) | Badge/access | AC-06/09 |
| O-25 | Все три процесса завершены | All three flows complete | Ledger | AC-06 |
| O-26 | Версия политики + снимок фактов | Policy version + facts snapshot | Trace | AC-10 |
| O-27 | Аудит: хеш-цепочка | Audit: hash chain | Audit verify | AC-10 |
| O-28 | Шаблон + версия + SHA-256 | Template + version + SHA-256 | Document metadata | AC-11 |
| O-29 | Личное дело: manifest + документы + audit.csv | Dossier: manifest + docs + audit.csv | Dossier | AC-11 |
| O-30 | Pontaj и borderou — реальные CSV | Pontaj and borderou are real CSV | Exports | AC-11 |
| O-31 | OFFLINE=1 · без LLM-ключей | OFFLINE=1 · no LLM keys | Cabinet banner | AC-07 |
| O-32 | Форма вместо чата | Form instead of chat | Form | AC-07 |
| O-33 | Детерминированное ядро без изменений | Deterministic core unchanged | Validation/trace | AC-07 |
| O-34 | Машина / человек — по факту ledger | Machine / human — from the ledger | Ledger | KPI |
| O-35 | 3,75 ч/мес — модель, не измерение | 3.75 h/month — model, not measurement | Model panel | §5.4 |
| O-36 | v0.1.0 · commit · digest | v0.1.0 · commit · digest | `/version`, release page | Release |
| O-37 | Публичный репозиторий (PolyForm NC) · локальный Docker · синтетика | Public repo (PolyForm NC) · local Docker · synthetic | Close card | Delivery |

Overlay rules:

- Maximum two lines per lower third; font size ≥28 px at 1080p; safe area 5%.
- No overlay covers the evidence element; use the lower third or a side callout.
- Legal citations appear in small text only when the value is displayed; they are not a
  substitute for the legal notes (`docs/legal/md-labor-code-notes.md`).
- Overlay text must match the subtitle track and the voiceover; discrepancies are defects.

---

## 10. Playwright recording hooks

Phase 0 defines the contract; the harness is built in T14/T15. The recording is a
pytest-playwright harness (Python, Chromium), not a manual screen capture. Every visible
action is a real Playwright action; setup-only API calls are allowed but never rendered as UI.

### 10.1 Files and commands (Phase 1, not created in Phase 0)

| Item | Value |
|---|---|
| Spec directory | `tests/e2e/demo/` (Phase 1) |
| Entry | `tests/e2e/demo/test_record_demo.py` with one pytest function per scene (`test_s01_cold_open` to `test_s11_close`) |
| Config | `pytest-playwright` (Chromium); viewport 1920×1080; per-scene `browser.new_context(record_video_dir="artifacts/demo/raw/Sxx", record_video_size={"width": 1920, "height": 1080})`; retries 0 |
| Command | `DEMO_RECORD=1 DEMO_PROFILE=offline DEMO_LOCALE=ru uv run pytest -m e2e tests/e2e/demo/test_record_demo.py` |
| Output | `artifacts/demo/raw/Sxx_<take>.webm`, `artifacts/demo/evidence/Sxx.json`, screenshots |
| Naming | Rename Playwright's random video name to `Sxx_takeNN.webm` after the test; record SHA-256 |
| Slate | 0.8 s of static UI before the first action and after the last assertion; trimmed in edit |

### 10.2 Locator and instrumentation contract

Prefer accessible roles and names. The UI must expose the following stable test IDs
(requirement to `05_UI.md`; if a name differs, update this table and the harness together):

| Test ID | Used by |
|---|---|
| `demo-role-switcher`, `demo-clock`, `demo-reset`, `demo-ledger` | Role switches, clock, reset, ledger |
| `kpi-strip`, `kpi-automation`, `kpi-human-touches`, `kpi-hours` | S10 |
| `request-row`, `request-status`, `request-source-nl` | S03 |
| `alternatives-panel`, `alternative-rank` | S03 |
| `sick-split`, `sick-cap`, `coverage-alert` | S04 |
| `offboarding-case`, `compensation-days`, `revocation-status` | S05 |
| `leader-delegation-badge` | S06 |
| `trace-policy-version`, `trace-facts`, `trace-outcome` | S07 |
| `audit-verify-status` | S07 |
| `doc-template-version`, `doc-sha256` | S08 |
| `dossier-manifest`, `export-pontaj`, `export-borderou` | S08 |
| `offline-banner`, `nl-fallback-form` | S09 |
| `version-digest`, `version-offline` | S09, S11 |
| `candidate-offer-accept` | S02 |

Hooks:

- Each scene starts with a setup block: reset, clock, role, locale; assertions from
  `GET /demo/ledger`; then `page.screenshot()` baseline.
- `page.request` may be used for setup/reset/clock and for reading `GET /demo/ledger`; it
  must not inject content into a visible page. No `page.route()` rewriting of visible data.
- The clock is changed through the real demo panel (`POST /demo/clock` via UI), not by
  overriding JS time; the UI must display the new date.
- Counter assertion: read the rendered `kpi-*` text and the ledger JSON; assert equality and
  persist both in `evidence/Sxx.json`.
- Scene markers: `test.step('S03')` and an invisible `performance.mark('scene:S03')`; the
  latter is used only for edit logs. No visible debug overlay.
- Cursor: Playwright video does not capture the OS cursor. Either (a) record a headed browser
  window with OBS at 1080p (real cursor), or (b) inject a read-only pointer log
  (`mousemove`/`click`), then add a cursor highlight in post at the logged coordinates.
  Option (b) is annotation, not fabricated interaction. If neither is available, ship
  without a cursor rather than a fake one.
- No `waitForTimeout` for synchronization; use visible-state assertions. A fixed 0.8 s pad
  is allowed only for the slate.
- If an assertion fails, the take is invalid. The harness must not retry to mask a failure;
  `retries: 0` for the demo project. CI e2e (not recording) may use the policy in
  `18_TEST_PLAN.md`.

### 10.3 Scene-to-hook map

| Scene | Setup calls | Key assertions | Raw file |
|---|---|---|---|
| S01 | reset; director; clock `T0` | HR absence visible; company calendar shows today | `S01_takeNN` |
| S02 | reset; director; candidate seeded | citations visible; 3 slots; blind scorecards; offer accepted; Employee active | `S02_takeNN` |
| S03 | reset; employee; conflict request seeded | 3 alternatives; manager decision; order; calendar | `S03_takeNN` |
| S04 | reset; clock 2026-06-17; employee 8; one prior 5-day sick episode | no approval; 5 employer/2 CNAS; cumulative 10/15; coverage; borderou row | `S04_takeNN` |
| S05 | reset; clock 2026-06-17; director; employee 9 seeded case | 14-day notice; last day 2026-06-22; compensation; checklist; clock to 2026-06-23 → alumni; token revoked | `S05_takeNN` |
| S06 | reset; real anchor setup completes hire/leave/offboarding; HR seeded disabled | HR persona disabled; director badge; ledger flows complete | `S06_takeNN` |
| S07 | reset; director; decided request | policy version/facts/outcome; audit OK | `S07_takeNN` |
| S08 | reset; director; accountant | template/SHA; dossier manifest; CSV columns | `S08_takeNN` |
| S09 | reset; `OFFLINE=1`; employee | banner; form; deterministic decision; no egress | `S09_takeNN` |
| S10 | anchor setup (same as S06); director | rendered counters equal ledger JSON; estimate label/value | `S10_takeNN` |
| S11 | reset; director | version/commit/digest match manifest | `S11_takeNN` |

---

## 11. Raw-scene checklist

The operator fills one row per take in the recording log; a take is usable only if every
“must” is true.

### 11.1 Global checklist

- [ ] Build: tag/commit and image digest recorded; `/version` matches.
- [ ] Seed: `POST /demo/reset` executed; seed hash and baseline ledger stored.
- [ ] HR anchor: HR disabled, maternity 126 days, delegation active.
- [ ] Clock: seed `T0` for the scene; timezone `Europe/Chisinau`.
- [ ] Locale: RU UI (Tier-0); RO/EN only if the scene explicitly tests them.
- [ ] Viewport 1920×1080, 100% zoom, device scale factor 1.
- [ ] Browser extensions off; OS notifications off; no personal tabs; no password manager.
- [ ] No secrets/keys/`.env` visible; no real PII; synthetic names only.
- [ ] No error toast, console error, broken asset, or stale “offline” banner unless the
      scene requires it.
- [ ] Network state matches the profile; no unexpected egress.
- [ ] Voiceover not recorded in the same take; audio is a separate approved track.
- [ ] Raw file has 0.8 s slate pads; no trim inside the take; SHA-256 recorded.
- [ ] Evidence JSON: counters before/after, request/absence IDs, policy/template versions.
- [ ] Operator and timestamp recorded; take number increments on every attempt.
- [ ] Failed takes are kept and marked `invalid`, never silently deleted.

### 11.2 Per-scene “must see” checklist

| Scene | Must see | Must not see | Evidence file |
|---|---|---|---|
| S01 | HR absence, 126 days, today | Mock calendar, unseeded absence | `S01.json` |
| S02 | citations, 3 slots, 2 blind scorecards, dissent, offer accepted, Employee/CIM/probation/accrual/checklist | Auto-reject, candidate PII beyond synthetic, fake cursor | `S02.json` |
| S03 | NL source, 5 fact groups, 3 ranked alternatives, manager decision, order, calendar | A fourth alternative, auto-approval of the conflict | `S03.json` |
| S04 | no approval, 5/15 split, cumulative 10/15, 2 CNAS days, coverage alert, payroll row, redacted accountant view | Diagnosis/medical detail for accountant, approval button | `S04.json` |
| S05 | seeded resignation, 14-day notice, last day 2026-06-22, compensation, checklist, token revoked, alumni | Termination before date X, hidden pending request | `S05.json` |
| S06 | HR disabled, disabled persona visible, delegation badge, 3 flows complete | HR session, toggle performed as a trick | `S06.json` |
| S07 | policy version, facts snapshot, rules, outcome, audit OK | Editable trace, fabricated hash | `S07.json` |
| S08 | template version, SHA-256, dossier manifest, CSV columns, no medical detail | PDF claim, mock CSV | `S08.json` |
| S09 | offline banner, form fallback, deterministic decision | Simulated “LLM”, key on screen | `S09.json` |
| S10 | ledger counters, entries, model inputs/result, “model” label | Hand-typed counters, “measured” claim | `S10.json` |
| S11 | version, commit, digest, private/local/synthetic text | “Production”, “hosted”, public URL | `S11.json` |

### 11.3 Manifest schema (planned)

`artifacts/demo/manifest.json` (not committed unless the lead requests it):

```json
{
  "spec_version": "1.1.0",
  "demo_version": "v0.1.0",
  "git_commit": "<40-hex>",
  "image_digest": "sha256:<64-hex>",
  "profile": "offline",
  "locale": "ru",
  "seed_hash": "sha256:<64-hex>",
  "clock_t0": "<ISO-8601 with Europe/Chisinau offset>",
  "scenes": [
    {
      "id": "S03",
      "start": "00:23.000",
      "end": "00:38.000",
      "raw_file": "S03_take02.webm",
      "raw_sha256": "sha256:<64-hex>",
      "ledger_snapshot": "evidence/S03.json",
      "result": "valid"
    }
  ],
  "subtitles": ["ru", "ro", "en"],
  "voiceover": "ru",
  "total_seconds": 108.0
}
```

No secret, token, key, or personal data is allowed in the manifest.

---

## 12. Voiceover and subtitles (Tier-0)

### 12.1 Voiceover

- One Russian voice, human or licensed TTS; no voice cloning; no unlicensed music.
- Pace ~2 words/s; pauses at scene cuts; no overlap with UI error sounds.
- The VO says “модель, не измерение” for the hours figure and never says “production”.
- Pronunciation: `CIM` as “чим” if spoken; `pontaj` as “понтáж”; `borderou` as “бордерóу”.
  Acronyms are avoided where possible.

### 12.2 Subtitle timing rules

- Three SRT tracks: `ru`, `ro`, `en`. UTF-8, LF, no BOM.
- Cue 1.0–7.0 s; ≤2 lines; ≤42 characters per line; 12–24 characters/s; no overlap.
- Cues follow scene boundaries; a cue may span a cut only if the sentence does.
- RO uses the exact glossary terms from `07_I18N.yaml`:
  `concediu de odihnă anual`, `concediu medical`, `certificat medical`, `demisie`, `preaviz`,
  `încetare`, `ordin`, `pontaj`, `borderou`, `adeverință`, `concediu de maternitate`,
  `concediu parțial plătit pentru îngrijirea copilului`,
  `concediu suplimentar neplătit pentru îngrijirea copilului în vârstă de la 3 la 4 ani`,
  `zi de sărbătoare nelucrătoare`.
- The subtitle text is the approved caption text below; the final SRT is split at sentence
  level without changing meaning.

### 12.3 Caption table

| Scene | RU voiceover / RU subtitle | RO subtitle | EN subtitle |
|---|---|---|---|
| S01 | HR уходит в декрет. Компания продолжает нанимать, оформлять отпуска и увольнять. | HR intră în concediu de maternitate. Compania continuă să angajeze, să aprobe concedii și să proceseze demisii. | HR goes on maternity leave. The company keeps hiring, approving leave, and processing resignations. |
| S02 | Найм: профиль кандидата с цитатами, три слота, две слепые оценки, оффер. Решение о найме — за человеком. | Angajare: profilul candidatului cu citate, trei intervale, două evaluări oarbe, ofertă. Decizia de angajare rămâne la om. | Hiring: a candidate profile with citations, three slots, two blind scorecards, an offer. The hiring decision stays human. |
| S03 | Отпуск: фраза на русском, проверка баланса, праздников и покрытия. Конфликт — три альтернативы. Решает руководитель. | Concediu de odihnă anual: o frază în rusă, verificarea soldului, a zilelor de sărbătoare nelucrătoare și a acoperirii. Conflict — trei alternative. Decide managerul. | Leave: a phrase in Russian, then balance, holidays, and coverage checks. A conflict — three alternatives. The manager decides. |
| S04 | Больничный не согласуется. Машина фиксирует факт, считает оплату: пять дней за счёт работодателя, не больше пятнадцати в год. | Concediul medical nu se aprobă. Mașina înregistrează faptul și calculează plata: cinci zile plătite de angajator, cel mult cincisprezece pe an. | Sick leave needs no approval. The machine records the fact and splits pay: five days from the employer, at most fifteen a year. |
| S05 | Увольнение: срок предупреждения, последний день, компенсация всех неиспользованных дней, чек-лист и отзыв доступов. | Demisie: preavizul, ultima zi, compensarea tuturor zilelor neutilizate, lista de verificare și revocarea accesului. | Resignation: notice, last working day, compensation for every unused day, a checklist, and access revocation. |
| S06 | HR уже в декрете, её аккаунт отключён. Права делегированы директору — и все три процесса завершаются. | HR este deja în concediu de maternitate, contul îi este dezactivat. Drepturile sunt delegate directorului — și toate cele trei procese se încheie. | HR is already on maternity leave; her account is disabled. Her rights are delegated to the director — all three flows still complete. |
| S07 | Каждое решение — с трассировкой: версия политики, факты, сработавшие правила. Аудит проверяется хеш-цепочкой. | Fiecare decizie are o urmă: versiunea politicii, faptele, regulile aplicate. Auditul este verificat printr-un lanț de hash-uri. | Every decision has a trace: policy version, facts, rules applied. Audit is verified by a hash chain. |
| S08 | Приказы и договоры — с версией шаблона и SHA-256. Табель и borderou — готовые CSV. Личное дело — одним архивом. | Ordine și contracte — cu versiunea șablonului și SHA-256. Pontajul și borderoul — CSV gata de folosit. Dosarul personal — o singură arhivă. | Orders and contracts carry a template version and SHA-256. Timesheet and borderou are ready CSV files. The personal dossier is one archive. |
| S09 | Без ключей LLM: формы вместо чата, баннер деградации. Детерминированное ядро работает так же. | Fără chei LLM: formulare în loc de chat, banner de degradare. Miezul determinist funcționează la fel. | No LLM keys: forms instead of chat, a degradation banner. The deterministic core works the same. |
| S10 | Счётчики показывают, что сделала машина, а что человек. Экономия часов — модель с допущениями, не измерение. | Contoarele arată ce a făcut mașina și ce a făcut omul. Economia de ore este un model cu ipoteze, nu o măsurătoare. | Counters show what the machine did and what the human did. Hours saved is a model with assumptions, not a measurement. |
| S11 | StaffLoop. Публичный репозиторий (PolyForm NC), локальный Docker, синтетические данные. | StaffLoop. Repozitoriu public (PolyForm NC), Docker local, date sintetice. | StaffLoop. Public repository (PolyForm NC), local Docker, synthetic data. |

### 12.4 Audio specs

- Voiceover: 48 kHz, 24-bit WAV master; integrated loudness −16 LUFS; true peak ≤ −1.5 dBTP.
- Master: AAC 192 kbps stereo; VO centered; optional subtle UI sound only if licensed and
  mixed under −24 LUFS; no music in Tier-0.
- No clipping; no noise gate artifacts; room tone consistent across scenes.
- Subtitles are sidecar files and may also be soft-muxed; burned-in RU is optional.

---

## 13. Director's cut (Tier-1)

Separate file, target **4:40 (280 s)**, not counted against the 115 s cap and not the
submission video. It must follow the same “real UI only” rules; diagrams are allowed only if
clearly labelled as diagrams (not as UI). All numbers still come from real artifacts.

| Chapter | Time | Content | Evidence |
|---|---|---|---|
| C1 Thesis | 00:00–00:20 | Lifecycle + HR anchor recap | Real calendar/ledger |
| C2 Hiring deep dive | 00:20–01:15 | Live NL/CV parse with citations (AI profile), blind scorecards, dissent, offer docs | HR pipeline, profile, scorecards |
| C3 Absence engine | 01:15–02:05 | NL intake RU/RO/EN, holidays, coverage, alternatives, policy trace | Cabinet, calendar, trace |
| C4 Sick + payroll privacy | 02:05–02:35 | 5/15 cap edge, CNAS split, accountant redaction, borderou | Sick card, exports |
| C5 Offboarding | 02:35–03:05 | Notice/last day, compensation, checklist, revocation at X, alumni | Case, clock, cabinet |
| C6 Agent tools | 03:05–03:35 | `dry_run` → preview/trace → confirm token; idempotent replay; audit actor | Tool UI/API evidence, audit |
| C7 Reliability & i18n | 03:35–04:05 | Offline/circuit breaker, plural values 1/2/5/19/20/101, locale switch | Banner, locale switch, tests? Real UI only |
| C8 Engineering evidence | 04:05–04:30 | Coverage/CI, SBOM/provenance, compose security, spec lint | Real terminal/CI/report captures, labelled |
| C9 Close | 04:30–04:40 | Version, digest, public repo, PolyForm NC license | `/version`, release page |

The chapter timings sum to 280 s. C2–C8 are trimmed to their strongest segments during the
edit, but the total must stay ≤280 s. The cut is Tier-1 and may be dropped by the cut-list;
the Tier-0 master never depends on it.

Director's-cut additions must not introduce claims that are absent from the Tier-0 evidence
map. The agent-tool chapter must show `dry_run` producing no mutation, a confirm token, and a
replay returning the same result/`409` on payload mismatch. The i18n chapter must show real
ru/ro/en UI and the plural forms, not a slide.

---

## 14. Post-production and QA gate

### 14.1 Edit checklist

- [ ] Timeline total ≤115.000 s; scene boundaries match §6; no scene overruns without a recut.
- [ ] Every shot maps to a canonical route in §6/§7 and a seed fixture in §4.
- [ ] Every overlay claim has the evidence frame in §9.
- [ ] Every number matches `evidence/Sxx.json` and `manifest.json`.
- [ ] No speed change on counter/legal/trace evidence frames; any speed ramp is gentle and
      does not hide a failure; cursor highlight (if used) matches the pointer log.
- [ ] No secrets/PII; no browser chrome with personal data; no notifications.
- [ ] RU voiceover mixed; RU/RO/EN SRT checked against the glossary; no overlap/CPS violations.
- [ ] Version/commit/digest on screen match the manifest.
- [ ] No “production”, “hosted”, “live”, “SLA”, “certified”, “measured” claims.
- [ ] Master metadata: spec version, commit, digest, profile, locale, subtitles, duration.
- [ ] Raw takes, evidence JSON, and manifest hashed and stored with the release bundle.

### 14.2 Phase 0 document-level verification (performed)

| Check | Result |
|---|---|
| Timecode sum ≤115 s | PASS: 108.000 s (§6) |
| Every scene has role, route, seed, shots, overlay | PASS at document level; all 29 route tokens resolve in `04_API.yaml`; seed selectors resolve to `06_SEED.yaml` facts (no UUID hardcoded) |
| Coverage of required beats: hire, leave, sick, offboarding, anchor, trace, counters, offline | PASS |
| 3 subtitles + 1 voiceover | PASS (ru/ro/en SRT; RU VO) |
| Director's cut Tier-1 | PASS (outline) |
| Real-UI integrity rules | PASS (rules + forbidden list) |
| Playwright (pytest-playwright) hooks + raw checklist | PASS (contract) |
| No production-deployment claim | PASS by construction; master not recorded |

### 14.3 Open dependencies (must be resolved before recording)

| Dependency | Owner | Impact |
|---|---|---|
| Concrete `data-testid` attributes | W5/T14 | `05_UI.md` provides page routes, `#demo-bar`, `#banner-stack`, ledger page; stable test IDs are a T14 requirement, scene tables use accessible names/canonical routes |
| Exact seed names/UUIDs/dates | W2 `06_SEED.yaml` | Present; selectors resolve at record time; no UUID is hardcoded in the storyboard |
| `/demo/ledger` response fields | W3 `04_API.yaml` / resolve in T14 | Present: `automation_decisions`, `human_decisions`, `human_touches`, `estimated_hr_hours_saved`; W5 rendering must expose them |
| Delegation display in director session | W3/W5 | S06 needs a visible delegation badge/access, not a new route |
| Notice counting convention / art. 85(2) | W1 (`03_POLICIES`, OQ-LEGAL-03/04; `15_POLICY_ENGINE` §15.2) | S05 uses the Tier-0 proposed counting default (`verify: true`); art. 85(2) is not shown; no hardcoded date in the storyboard |
| Voiceover language (Q-06) | Client | RU is assumed; RO re-record is Tier-1 |
| S04 coverage breach / S02 three slots | W2 seed / W4 engine | The sick window must breach a seeded coverage requirement; the hiring scene needs three proposed slots. Verify at record time; do not fabricate either. |
| LLM keys availability | Owner | Offline profile is the default; AI profile is optional |
| Release digest/tag | T14 | Manifest and S11 require the real digest |

---

## 15. Acceptance criteria for this document

1. The Tier-0 timeline sums to ≤115 s and the scene table arithmetic is consistent.
2. Every scene names the role(s), canonical route(s), seed fixture(s), shots, overlays, and
   acceptance evidence.
3. The HR-disabled anchor is shown as seeded state, with a denied login and delegated access,
   not as a fake toggle.
4. Counters are defined from the ledger, with formulas and an explicit model disclaimer.
5. Trace view and audit verification are shown with policy version/facts and hash-chain status.
6. Playwright recording hooks, raw-scene checklist, manifest, and failure rules are concrete.
7. Tier-0 has RU voiceover and RU/RO/EN subtitles; Tier-1 director's cut is separate.
8. Integrity rules exclude mockups, fake numbers, fake cursors, and production claims.
9. The document does not claim that the video, the deployment, or the release has been
   verified; all pending dependencies are listed.

---

## Appendix A — Timecode arithmetic

| Scene | Start | End | Duration |
|---|---|---|---|
| S01 | 00:00.000 | 00:06.000 | 6.000 |
| S02 | 00:06.000 | 00:23.000 | 17.000 |
| S03 | 00:23.000 | 00:38.000 | 15.000 |
| S04 | 00:38.000 | 00:48.000 | 10.000 |
| S05 | 00:48.000 | 01:01.000 | 13.000 |
| S06 | 01:01.000 | 01:12.000 | 11.000 |
| S07 | 01:12.000 | 01:21.000 | 9.000 |
| S08 | 01:21.000 | 01:29.000 | 8.000 |
| S09 | 01:29.000 | 01:36.000 | 7.000 |
| S10 | 01:36.000 | 01:43.000 | 7.000 |
| S11 | 01:43.000 | 01:48.000 | 5.000 |
| **Total** | | | **108.000** |

Reserve to cap: `115.000 − 108.000 = 7.000 s`. No scene may use the reserve without a
documented recut; the total is re-checked before export.

## Appendix B — Demo-state reset sequence (off-camera)

1. `POST /demo/reset` (demo admin session).
2. `POST /demo/clock` to seed `T0`; verify `/calendar/company` “today”.
3. If the seed does not already set HR disabled, `POST /demo/toggle-user/{hr}` to disabled;
   verify the maternity absence and delegation.
4. Read `GET /demo/ledger`; store baseline JSON; compare with `06_SEED.yaml` expectations.
5. Set locale `ru`; open the first scene.
6. After each scene: repeat 1–2; do not carry state between takes.

This sequence is setup, not story. Only S05 (clock advance) and S06 (state display) show the
demo panel on camera; the reset itself is never shown as a product feature.
