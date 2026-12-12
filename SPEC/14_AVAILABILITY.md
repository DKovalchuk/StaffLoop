# SPEC/14_AVAILABILITY.md — Availability, Calendar, Coverage and Interview Scheduling

**Status:** normative (Phase 0)
**Owner:** W4 — engine agent
**Version:** 1.1.0
**SPEC_VERSION:** 1.3.0
**Depends on:** `SPEC/00_INDEX.md` (locked decisions, legal note),
`SPEC/03_POLICIES.yaml`, `SPEC/02_DOMAIN.yaml`, `docs/legal/md-labor-code-notes.md`;
`SPEC/06_SEED.yaml`; `SPEC/11_DATA_MODEL.sql`.
**Acceptance:** AC-02, AC-03, AC-13, AC-16; task T04.
**Machine-readable companions:** `SPEC/03_POLICIES.yaml` (facts and policy rules),
`SPEC/06_SEED.yaml` (seed fixtures), `config/calendars/md-2026.yaml` (W1 holiday values).

This document is the single specification of the **availability engine**. One engine serves
leave validation, coverage, blackout, alternatives, and interview slot search. It is pure,
deterministic, and independent of HTTP, the database, and the LLM. All time-dependent input is
passed in as `today` / `now` from `staffloop.core.clock.Clock`; the engine never calls the system
clock directly.

The legal values referenced here are configuration defaults with sources, not legal advice.
Where a value is not fixed by the Phase 0 brief, it is marked `verify: true` and must be
confirmed by W1 before being treated as law.

---

## 1. Scope, non-goals, and invariants

### 1.1 In scope

- Work schedule patterns: weekly, rotation 2/2, hourly / 0.5 FTE.
- FTE and scheduled-hours semantics.
- Holiday calendars: fixed holidays, computed Orthodox Easter, Monday after Easter, local
  hram, rest-day transfers.
- Calendar-day and working-day arithmetic.
- Absence interval algebra used for conflicts and coverage.
- Coverage computation for an org-unit subtree and role, with the requester's projected
  absence included.
- Blackout matching.
- Leave conflict classification.
- Alternative-window generation and deterministic top-3 ranking.
- Interview slot search over panel schedules, absences, and existing interviews.
- Deterministic ranking rules shared by alternatives and interview slots.
- Golden test vectors for dates, coverage, and slots.

### 1.2 Out of scope

- Payroll money calculation, overtime premium, and tax. Hours and days may be exported;
  money is out of scope (brief §1 non-goals).
- UI rendering and wording. The engine emits stable reason codes and i18n keys; W5 owns
  wording.
- Legal interpretation. W1 owns `SPEC/03_POLICIES.yaml` and `config/calendars/md-2026.yaml`.
- Optimisation for production scale. The demo has ≤60 employees and ≤366 days per query;
  algorithms are chosen for determinism and clarity, with stated complexity.

### 1.3 Invariants

| ID | Invariant |
|---|---|
| AV-1 | Determinism: the same inputs, policy version, calendar version, and `today` produce byte-identical output. |
| AV-2 | No dynamic code execution. The engine is ordinary typed Python; policy conditions are interpreted by `15_POLICY_ENGINE.md`, never by a builtin code-evaluation primitive. |
| AV-3 | Date-only values are `date`; instants are `timestamptz` in UTC; local rendering uses `Europe/Chisinau`. |
| AV-4 | Date ranges are inclusive `[start_date, end_date]`. Instant ranges are half-open `[start_at, end_at)`. |
| AV-5 | A day is charged only once. Holidays are excluded from annual-leave charging; weekends are not. |
| AV-6 | FTE affects hours, pay, and coverage capacity, not the statutory annual-leave duration. The default `prorate_by_fte` is `false` (brief art. 113(1) states a minimum of 28 calendar days; the brief gives no part-time reduction rule). |
| AV-7 | Coverage is evaluated on every required day of the request, including the requester's projected absence. |
| AV-8 | Blackout is a routing signal, not a silent rejection. |
| AV-9 | All ranking keys are total orders; ties are broken by stable IDs, never by hash order, set order, or randomness. |
| AV-10 | The engine returns at most 3 alternatives and at most 3 interview slots. If fewer valid items exist, it returns fewer and sets `complete: false`. |
| AV-11 | No PII beyond opaque IDs is returned in coverage or slot results. Sick leave is exposed as category only. |
| AV-12 | `Decimal` is used for days/hours; binary floating point is not used for balances or coverage margins. |

---

## 2. Time, calendar, and rounding conventions

### 2.1 Timezone

- Canonical zone: `Europe/Chisinau` (IANA). It is UTC+2 in winter (EET) and UTC+3 in summer
  (EEST). All persisted instants are UTC. All local date arithmetic uses the zone.
- API date-only fields use ISO `YYYY-MM-DD`. API instants use ISO 8601 with an explicit
  offset; storage is `timestamptz`.
- A "day" is a local calendar date in `Europe/Chisinau`. Leave never crosses a timezone; an
  employee's schedule timezone is `Europe/Chisinau` in Tier-0.
- DST transitions in 2026:
  - Spring forward: 2026-03-29, 03:00 EET -> 04:00 EEST. Local times
    `03:00:00..03:59:59` do not exist and are skipped by slot generation.
  - Fall back: 2026-10-25, 04:00 EEST -> 03:00 EET. Local times
    `03:00:00..03:59:59` occur twice. The engine uses `fold=0` (the first occurrence, EEST,
    UTC+3) for deterministic generation; `fold=1` is never emitted.
- Conversion examples are in §13.8. The engine must never add 24 hours to a local time to
  advance one day; use date arithmetic and re-localise.

### 2.2 Date arithmetic

- `add_days(d, n)`: calendar-day addition; no DST effect.
- `add_months(d, n)`: calendar-month addition; the day is clamped to the last day of the
  target month. Example: 2026-01-31 + 1 month = 2026-02-28.
- `days_inclusive(start, end) = (end - start).days + 1`; both dates must satisfy
  `start <= end`, otherwise `INVALID_RANGE`.
- A range with zero working days is valid for some checks but cannot be a leave request;
  `INVALID_DURATION` is returned when `charged_amount <= 0`.

### 2.3 Rounding

- Balances and coverage margins are computed with `Decimal`, quantised to 4 decimal places
  with `ROUND_HALF_UP`; public responses and UI show 2 decimal places with `ROUND_HALF_UP`.
- Money is not computed in Tier-0.
- Slot times are integer minutes from local midnight; no floating point.

### 2.4 "Today" and evaluation time

- `today` is a `date` in `Europe/Chisinau` from the virtual clock.
- `now` is an aware UTC instant from the virtual clock.
- Alternative search uses `today`; policy effective dating uses `request.submitted_at`
  (see `15_POLICY_ENGINE.md` §11). The two are deliberately separate so a replay of a past
  request does not drift.

---

## 3. Reference data consumed by the engine

The engine consumes read-only DTOs mapped from the canonical tables in `11_DATA_MODEL.sql`.
It does not write them.

### 3.1 WorkSchedule

| Field | Type | Meaning |
|---|---|---|
| `id` | UUID | schedule id |
| `code` | text | stable code, e.g. `SCH-STD-5-2` |
| `kind` | enum | `weekly`, `rotation_2_2`, `hourly` |
| `timezone` | text | `Europe/Chisinau` |
| `effective_from`, `effective_to` | date / date null | half-open schedule-version range |
| `weekly_hours` | Decimal | contractual weekly hours; 40 for 1.0 FTE |
| `hours_per_day` | Decimal | daily scheduled hours for weekly/hourly patterns |
| `workdays` | list[int] | ISO weekdays 1=Mon .. 7=Sun |
| `rotation_on_days` | int | on-days per cycle (rotation only) |
| `rotation_off_days` | int | off-days per cycle (rotation only) |
| `rotation_anchor` | date | an on-day; cycle index 0 (rotation only) |
| `shift_start` | time | local shift start (rotation only) |
| `shift_hours` | Decimal | shift length (rotation only) |
| `work_windows` | list[time pair] | local availability windows for interviews |
| `break_minutes` | int | unpaid break inside a shift |
| `holiday_calendar_id` | UUID | calendar used by the schedule |
| `fte` | Decimal | contractual FTE stored on the contract, repeated here for convenience |

The authoritative FTE is `employment_contracts.fte`, not the schedule row. A schedule change
creates a new schedule version; the contract points at the applicable version.

### 3.2 EmploymentContract

Fields used: `employee_id`, `org_unit_id`, `position_role`, `schedule_id`, `fte`,
`start_date`, `end_date`, `probation_end_date`, `status`. `probation_active` is derived from
`today <= probation_end_date` and the contract not terminated.

### 3.3 HolidayCalendar

Fields: `id`, `country`, `year`, `calendar_version`, `fixed_holidays`, `computed_rules`,
`hram`, `transfers`, `working_day_overrides`, `is_partial`, `source`, `verify`.

W2 seed uses `calendar_version: md-2026.1` with `is_partial: true`: local hram and rest-day
transfers are owned by W1 and are not seeded. The engine must treat a partial calendar as
valid for the seed, but a production policy may require `is_partial: false`.

### 3.4 CoverageRequirement

The engine consumes a normalised requirement DTO. W1 and W2 agreed on W2's canonical
entity/seed/DDL spellings; the engine DTO uses short aliases in the last column.

| Normalised field | Type | Meaning | Canonical source spelling |
|---|---|---|---|
| `id` | UUID | requirement id | `id` |
| `org_unit_id` | UUID | subtree root | `org_unit_id` |
| `role` | text null | exact position role; null = any role | `applies_to_role` (alias `role`) |
| `required_staff` | int | headcount floor; 0 disables the headcount check | `minimum_staff` |
| `required_fte` | Decimal | FTE floor; 0 disables the FTE check | `minimum_fte` |
| `applies_on` | enum | `working_days` (default) or `all_days` | `applies_on` |
| `days_of_week` | list[int] | optional ISO weekday override; empty derives from `applies_on`: Mon-Fri for `working_days`, every weekday for `all_days` | `days_of_week` |
| `includes_holidays` | bool | default false; a non-working holiday is required only when true | `includes_holidays` |
| `severity` | enum | `hard` or `soft`; both are computed, policy decides routing | `severity` |
| `effective_from`, `effective_to` | date / date null | half-open effective range: `from <= d < to` | same |

`working_days` means Monday-Friday by default and excludes public holidays unless
`includes_holidays` is true. `all_days` requires every day and relies on the employee's
scheduled hours; a weekly employee contributes nothing at the weekend and an on-duty rotation
employee does. When `days_of_week` is present it replaces the default weekday set.

For `working_days` + `includes_holidays=true`, the holiday is a required date but the
employee is in scope only when `is_working_day(d, schedule, calendar)` is true. A weekly
employee is therefore excluded on the holiday and the requirement reports a shortfall;
this is the literal §7.2 rule. Use `all_days` for a continuous-operation requirement where
pattern-scheduled staff must count on holidays.

`hours_window` and `priority` were part of the Phase 0 DTO sketch but are not persisted or
implemented in Tier-0: multiple applicable requirements are all evaluated (priority does not
short-circuit), and hourly coverage windows are explicitly out of scope until a follow-up
task adds the persisted columns, the migration and the hourly evaluator. They are intentionally
absent from `SPEC/11_DATA_MODEL.sql` and the engine DTO; T05/T07 must not assume them.

W2 seed: `required_staff` is the hard constraint; `required_fte = 0` for all seed
requirements. The engine still computes FTE margins and records them in the coverage detail
for audit. `coverage.requirement_configured` is false when no requirement applies; then
`coverage.ok` is true and the trace records the absence of a requirement.

The DTO field names follow the canonical DDL where it exists: `daily_hours`,
`rotation_cycle_days`, `rotation_anchor_date`. `hours_per_day`, `rotation_off_days`,
`rotation_anchor`, `shift_start`, `shift_hours`, `work_windows` and `holiday_calendar_id` are
either derived from these values or added by the interview-slot consumer (T08); they are not
separate persisted columns in v1. `work_windows` must be present before T08 can generate
slots.

### 3.5 BlackoutPeriod

Fields: `id`, `org_unit_id`, `absence_types`, `starts_on`, `ends_on`,
`blocks_auto_approve`, `allows_exception`, `reason_code`, `source`.

### 3.6 Absence projection

The engine receives existing absences as `AbsenceInterval`:

| Field | Type |
|---|---|
| `absence_id` | UUID |
| `employee_id` | UUID |
| `absence_type` | enum |
| `starts_on`, `ends_on` | date |
| `unit` | `calendar_days`, `working_days`, `hours` |
| `daily_hours` | map[date, Decimal] for hourly absences; null for full-day |
| `status` | `planned`, `active`, `completed`, `cancelled` |

Only `planned`, `active`, and `completed` intervals count for coverage and conflicts.
`cancelled` never counts. `pending` requests are not absences and do not count, except the
candidate request being evaluated.

### 3.7 Interview busy interval

Fields: `employee_id`, `starts_at`, `ends_at`, `kind` (`interview`, `absence`, `other`),
`subject_id`. Instants are UTC. In Tier-0, `absence` busy intervals are expanded from the
employee's absence on the local date.

---

## 4. Schedule patterns and FTE

### 4.1 `weekly`

- Default `SCH-STD-5-2`: Mon-Fri, 8 h/day, 40 h/week, 60 min break, FTE 1.0.
- `hours_per_day = weekly_hours / len(workdays)` for full days.
- Work window for interviews: 09:00-13:00 and 14:00-18:00 local (8 h with 1 h break).
- A weekly schedule may be part-time (e.g. 0.5 FTE) by using `weekly_hours = 20` and
  `hours_per_day = 4`; the work window is 09:00-13:00.

### 4.2 `rotation_2_2`

- Default `SCH-ROT-2-2`: 12 h shifts, 2 on-days, 2 off-days, cycle length 4, anchor
  2026-01-05 = on-day, `weekly_hours = 42`, contractual FTE 1.0, timezone
  `Europe/Chisinau`.
- On-duty rule:
  `on_duty(d) = ((d - anchor).days mod 4) in {0, 1}`. Python modulo is floor modulo; dates
  before the anchor must produce a non-negative cycle index.
- On-days include weekends: the pattern is a continuous 24/7 rota, not a Mon-Fri week.
- A 12 h shift contributes a coverage capacity of `12 / 8 = 1.5` FTE on duty days and 0 on
  off-days. Headcount contribution is 1 on duty days and 0 on off-days.
- `weekly_hours = 42` is the average of the 4-day cycle (168 h / 4 weeks), not a statutory
  40-hour week. Overtime premium is out of scope (payroll calculation is a non-goal); the
  hours are exported for payroll.
- Work window for interviews: 08:00-20:00 local, minus configured breaks.

### 4.3 `hourly` / 0.5 FTE

- Default `SCH-PT-0-5`: Mon-Fri, 4 h/day, 20 h/week, FTE 0.5, work window 09:00-13:00.
- Leave in `hours` is measured against scheduled hours. A full-day `time_off` on a 0.5 FTE
  schedule is 4 h, not 8 h.
- Annual leave remains 28 calendar days; FTE does not reduce the statutory count. Pay is
  pro-rated by payroll, out of scope (AV-6).

### 4.4 FTE rules

- `fte` is `Decimal` in `(0, 1.5]`, matching SPEC/02 and the shared `Fte` value object;
  a schedule above 1.0 models a contractual combined role, not overtime premium.
- For `weekly` and `hourly`, `weekly_hours = 40 * fte` and
  `hours_per_day = weekly_hours / len(workdays)`.
- For `rotation_2_2`, `fte` is contractual (1.0 in seed); `weekly_hours` may differ from
  `40 * fte` because of the rota. The engine never derives FTE from rotation hours.
- `prorate_by_fte` defaults to `false`. If W1 later sets it to `true`, the accrual calculator
  multiplies the entitlement by FTE; the availability engine itself does not change. The
  seed has `prorate_by_fte: false` (W2 confirmed).
- Coverage capacity uses scheduled hours, not contractual FTE: `presence_fte =
  remaining_scheduled_hours_on_day / 8`. A 12 h shift can contribute 1.5.

### 4.5 Schedule resolution

For an employee and date `d`, choose the contract's schedule version with
`effective_from <= d < effective_to` (null end = open). If none, return
`SCHEDULE_NOT_EFFECTIVE`. If more than one matches, that is a data integrity error; do not
pick arbitrarily.

### 4.6 Working day

`is_working_day(d, schedule, calendar)` is:

1. If `d` is in `calendar.working_day_overrides`, return `true`.
2. If `d` is a non-working holiday per §5, return `false`.
3. If `schedule.kind == weekly` or `hourly`, return `d.isoweekday() in schedule.workdays`.
4. If `schedule.kind == rotation_2_2`, return `on_duty(d)`.
5. If the schedule has a custom weekly pattern, use its `workdays`.

The precedence in step 1 is deliberate: a transferred working Saturday is a working day.

---

## 5. Holiday calendar

### 5.1 Fixed holidays (2026, art. 111(1))

The brief fixes: 1 Jan; 7-8 Jan; 8 Mar; Easter days 1-2; Monday one week after Easter;
1 May; 9 May; 1 Jun; 27 Aug; 31 Aug; 25 Dec; local hram. W2 seed uses exactly these dates,
with Orthodox Easter computed and local hram omitted (`is_partial: true`). W1 owns the final
production values in `config/calendars/md-2026.yaml`.

2026 dates in the W2 fixture:

| Date | Reason |
|---|---|
| 2026-01-01 | New Year |
| 2026-01-07, 2026-01-08 | Christmas (old style) |
| 2026-03-08 | International Women's Day |
| 2026-04-12, 2026-04-13 | Orthodox Easter days 1-2 (computed) |
| 2026-04-20 | Monday one week after Easter (computed) |
| 2026-05-01 | Labour Day |
| 2026-05-09 | Victory Day / Europe Day |
| 2026-06-01 | Children's Day |
| 2026-08-27 | Independence Day |
| 2026-08-31 | National Language Day |
| 2026-12-25 | Christmas (new style) |
| local hram | W1 placeholder; not in the W2 seed |

### 5.2 Orthodox Easter

The engine computes Orthodox Easter with the Meeus/Anonymous Julian algorithm and converts
the Julian date to Gregorian by adding 13 days for 1900-2099. The conversion offset is a
calendar fact for the supported range; the engine must not hardcode 13 for other centuries.

Pseudocode:

```text
function orthodox_easter(year):
    a = year mod 4
    b = year mod 7
    c = year mod 19
    d = (19*c + 15) mod 30
    e = (2*a + 4*b - d + 34) mod 7
    month = (d + e + 114) div 31
    day = ((d + e + 114) mod 31) + 1
    julian = date(year, month, day)
    return julian + 13 days          # Gregorian conversion for 1900-2099
```

Complexity: O(1). The result is validated against the golden vectors in §13.

### 5.3 Transfers and overrides

A calendar may define:

- `transfers`: list of `{moved_from: date, moved_to: date}`. `moved_from` stops being a
  non-working holiday; `moved_to` becomes non-working. This models art. 111(5) rest-day
  transfers.
- `working_day_overrides`: dates that are working even if the schedule says weekend. This is
  used for transferred working Saturdays.

`is_non_working(d)`:

```text
base = d in fixed_holidays
     or d in easter_days
     or d == monday_after_easter
     or (hram is configured and d == hram)
if d in transferred_from: base = false
if d in transferred_to:   base = true
if d in working_overrides: return false
return base
```

If a date is both `transferred_to` and `working_override`, the calendar is invalid
(`CALENDAR_CONFLICT`); do not resolve silently.

The W2 seed has no transfers and no hram. A separate **test fixture**
`CAL-TRANSFER-TEST` in §13.4 exercises the mechanism with `2026-03-08 -> 2026-03-09` and
`2026-05-09 -> 2026-05-11`. This fixture is not a legal claim about the 2026 production
calendar; W1 owns those values.

### 5.4 Charged days for annual leave

Annual leave is 28 **calendar days**; non-working holidays are excluded. Weekends are
counted. For a request `[start, end]`:

```text
charged_days = count(d in [start, end] where not is_non_working(d))
```

If the active policy basis is `working_days` (the 2028 fixture), the charged amount is:

```text
charged_working_days = count(d in [start, end] where is_working_day(d, schedule, calendar))
```

The engine never mixes the two bases in one balance bucket. `request.charged_unit` says
which basis was used.

### 5.5 Working days

`working_days(start, end, schedule, calendar)` counts dates satisfying
`is_working_day`. It is used for:

- the informational `request.working_days` fact;
- `working_days`-unit leave (if enabled);
- notice adjustments to the last working day;
- coverage on `working_days` requirements;
- interview slot day generation.

Complexity: O(days) per range; ranges are bounded to 366 days in the API. Cache per
`(calendar_id, calendar_version, schedule_id, date)` in the request scope.

---

## 6. Absence intervals and conflicts

### 6.1 Interval normalisation

- All date intervals are inclusive.
- Two intervals overlap iff `a.start <= b.end and b.start <= a.end`.
- Adjacent intervals (end + 1 day = start) do **not** overlap for conflict purposes. For sick
  episode construction they are contiguous (see `15_POLICY_ENGINE.md` §13.3).
- Absences with status `cancelled` are removed before any computation.
- For coverage, an absence contributes on every date in its interval, including holidays;
  the coverage day loop decides whether the day is required.
- For hourly absences, `daily_hours[d]` is the absent hours on date `d`; if absent, it is
  clamped to the scheduled hours on that date.

### 6.2 Conflict classification

The availability engine returns a list of `Conflict` records. The policy engine maps them to
facts and rules; the engine does not decide approval.

| Code | Severity | Meaning | Policy fact |
|---|---|---|---|
| `INVALID_RANGE` | hard | start > end or range outside allowed bounds | evaluation error |
| `INVALID_DURATION` | hard | charged amount <= 0 | evaluation error |
| `OVERLAP_EXISTING_ABSENCE` | hard | same employee already has a planned/active absence on an overlapping date | domain validation failure (`VALIDATION_ERROR`), not a policy fact |
| `SCHEDULE_NOT_EFFECTIVE` | hard | no schedule version covers the range | `schedule.compatible = false` |
| `SCHEDULE_CAPACITY` | hard | requested hours exceed scheduled capacity on at least one day | `schedule.compatible = false` |
| `BALANCE_SHORTFALL` | hard | balance does not cover the request | `balance.covers_request = false` |
| `FIRST_YEAR_GATE` | hard | annual leave before the 6-month gate | `annual.first_year_eligible = false` |
| `SPLIT_PART` | hard | annual split has no part >= 14 calendar days | `annual.split_plan_valid = false` |
| `UNPAID_OVER_LIMIT` | hard | unpaid leave would exceed 120 calendar days | `request.calendar_days > 120` in policy |
| `MATERNITY_VARIANT` | hard | maternity entitlement is not 126/140/182 | `maternity.within_entitlement = false` |
| `COVERAGE_SHORTFALL` | soft | a coverage requirement is not met on at least one day | `coverage.ok = false` |
| `BLACKOUT` | soft | the request intersects an applicable blackout | `blackout.active = true` |
| `NOTICE_SHORTFALL` | soft | the request misses the configured advance-notice window | `notice.satisfied = false` |
| `RETROACTIVE` | soft | the request was submitted after `starts_on` | `request.is_retroactive = true` |
| `DOCUMENT_MISSING` | gate | required document is not present | `document.present = false` |

"Hard" means the policy rule for that code returns `reject`; "soft" means it routes to a
human with alternatives; "gate" means `needs_documents` (a document checklist, no approval
row). Same-employee overlap
is a domain validation failure in `evaluation_pipeline.E2_DOMAIN_VALIDATE`: it rejects before
policy rules and is not mapped to `schedule.compatible`. This mapping is normative for the
v1 policy; W1's rule order in `03_POLICIES.yaml` is authoritative.

### 6.3 `schedule.compatible`

`schedule.compatible` is true iff:

1. a schedule version covers every date in the range; and
2. for a `working_days`-unit request, at least one date in the range is a working day; and
3. for an `hours`-unit request, requested hours on each date do not exceed the scheduled
   hours on that date minus other same-day absences; and
4. the charged amount is representable in the schedule's unit and FTE (no negative or
   fractional-day mismatch); and
5. for `rotation_2_2`, only on-duty days count as working days.

For an `hours` request, `requested_hours` must be a complete finite non-negative map over
every date of the inclusive range and its total must equal `requested.charged_amount`;
otherwise the request is invalid with `conflict.hours.invalid` (fail closed). The classifier
also requires the holiday calendar for an `hours` request so a transferred working day can
supply capacity; without it the classifier raises `conflict.calendar_required`.

Same-employee overlap is **not** part of this fact; it is rejected earlier by
`E2_DOMAIN_VALIDATE` (`OVERLAP_EXISTING_ABSENCE`). Rule `730 conflict_schedule` therefore
means schedule/FTE/capacity incompatibility, not an overlap.

Some hard conditions are raised at the value-object boundary before a `Conflict` record can
exist: an inverted range is `date_range.invalid`, an ambiguous schedule version is
`schedule.ambiguous`, a contradictory calendar is `calendar.conflict`, and a range outside the
single-year calendar is `calendar.scope.invalid`. `schedule.not_effective` is raised when a
schedule version does not cover a range. T05/T06 map these typed domain errors to the uppercase
codes `INVALID_RANGE`, `SCHEDULE_AMBIGUOUS`, `CALENDAR_CONFLICT` and `SCHEDULE_NOT_EFFECTIVE`
before policy evaluation; the engine never invents a conflict record for an input it cannot
construct.

A range that crosses 31 December must be split by the caller/API into one request per calendar
year before evaluation; Tier-0 does not accept a list of calendars in one call. The engine
fails closed with `calendar.scope.invalid` rather than silently using the wrong year's holidays.

### 6.4 Sick during annual leave

If a sick interval overlaps an approved annual absence:

- the sick interval is recorded as its own absence and is **not** rejected for overlap;
- the annual leave charge for the overlapping dates is restored (the annual absence is
  reduced or split around the sick dates);
- a `LifecycleTask` is created for HR to confirm the split;
- coverage uses the sick absence for those dates;
- the annual split rule is re-evaluated on the remaining parts.

This is an operational assumption for the demo, marked `verify: true`; W1 must confirm the
legal treatment in `03_POLICIES.yaml`. The engine must never silently double-charge the same
day.

---

## 7. Coverage computation

### 7.1 Inputs

- `org_unit_id` (subtree root);
- `requirement` (one or more CoverageRequirement rows effective on the date);
- `range` `[start, end]`;
- existing absences;
- candidate request (projected absence), or null;
- `today` for status/contract checks;
- holiday calendar.

### 7.2 Population

An employee is in scope on date `d` iff:

1. `employee.status in {active, leaving}`; `on_leave` is excluded from the present
   population but its absence is already in the absence set; `terminated`/`alumni` excluded;
2. employment contract covers `d` (`start_date <= d` and `end_date` null or `d <= end_date`);
3. for `leaving`, `d <= last_working_day` inclusive;
4. `employee.org_unit_id` is the requirement unit or a descendant of it;
5. `requirement.applies_to_role` is null or equals the employee's position role;
6. `is_working_day(d, schedule, calendar)` is true, or
   `requirement.applies_on == all_days`.

Step 6 is independent of `includes_holidays`: that flag changes whether a holiday is a
required date, not whether a `working_days` employee is in scope. A weekly employee is
therefore excluded on a holiday even when `includes_holidays=true`, and the requirement
reports a shortfall; `all_days` is the continuous-operations variant that keeps pattern-
scheduled employees in scope.

`last_working_day` comes from the offboarding case; it is a date, not an instant. The
`leaving` employee is counted through that date, then excluded.

### 7.3 Presence

For each in-scope employee on date `d`:

```text
scheduled_hours = schedule_hours_on(d)          # 8, 4, 12, or 0
# on a working_day_override date the daily pattern hours apply even if the
# weekday is outside the schedule's workdays
absent_hours = sum over absences overlapping d of daily_hours[d]
remaining_hours = max(0, scheduled_hours - absent_hours)
presence_fte = remaining_hours / 8
present = remaining_hours > 0
```

- `present_staff` counts employees with `present = true` (headcount).
- `present_fte` is the sum of `presence_fte`.
- A full-day absence gives `remaining_hours = 0`, so the employee is absent.
- A 2 h absence on an 8 h day gives `presence_fte = 0.75` and still counts as present for
  headcount. This is deliberate: headcount answers "is someone there?", FTE answers "how
  much capacity?".

### 7.4 Candidate projection

When evaluating a request, the requester is projected absent for the request dates:

- Full-day request: remove the requester from `present_staff` and set `presence_fte = 0`.
- Hourly request: subtract the requested hours from the requester's remaining hours.
- If the requester is not scheduled on a date, the request has no effect on that date.

The caller passes the candidate's own `period` when the coverage evaluation range is wider
than the request; a projection without a period applies to every evaluated date for backwards
compatibility. T05/T06 must set the period for a request-scoped evaluation.

This is equivalent to W2's "exclude the requester" rule and is applied uniformly.

### 7.5 Per-day check

For each requirement and each required date:

```text
required_staff = requirement.required_staff
required_fte   = requirement.required_fte
shortfall_staff = max(0, required_staff - present_staff)
shortfall_fte   = max(0, required_fte - present_fte)
ok = (required_staff == 0 or shortfall_staff == 0)
     and (required_fte == 0 or shortfall_fte == 0)
```

If multiple requirements apply to the same unit/role, **all** must be satisfied. The summary
facts exposed to the policy engine are:

- `coverage.requirement_configured` = at least one hard or soft requirement applies in the
  range;
- `coverage.ok` = all per-day checks pass for all hard requirements; true when no requirement
  applies;
- `coverage.required_staff` = maximum `required_staff` among applicable hard requirements
  (summary, not a substitute for `coverage.ok`);
- `coverage.present_staff` = minimum `present_staff` over the required days;
- `coverage.shortfall` = maximum `shortfall_staff` over the required days;
- `coverage.affected_units` = sorted list of unit IDs with at least one failed day.

A period with no required day has no failed check: `coverage.ok` is true, `coverage.shortfall`
is 0 and `coverage.present_staff` is 0 (the minimum over an empty set of required days).
Non-required detail rows keep their present count but carry `shortfall = 0` and `ok = true`,
so consumers must gate on `required` before presenting a conflict.

Soft requirements are computed in the detail but do not make `coverage.ok` false; they are
emitted as alerts. W2 seed marks all requirements `hard` except `COV-HRADM` (`soft`).
Unknown or missing coverage data is not treated as covered: the engine returns
`EVALUATION_ERROR`, and the policy fails closed to `require_manager` (W1
`coverage.uncertainty`).

### 7.6 Holidays

- A holiday is not a required coverage day unless `requirement.includes_holidays = true`.
- A holiday still appears in the detail with `required = false` so the UI can render it.
- Weekend days are not required for `applies_on = working_days`, but a rotation employee on
  duty on Saturday is in scope if the requirement is `all_days`.

### 7.7 Complexity

Naive:

```text
O(D * (E + A) + R)
```

where `D` = days in range (≤366), `E` = employees in scope (≤60), `A` = absences, `R` =
requirements. A request typically has `D <= 31`, so the demo cost is negligible.

Optimised (recommended): bucket absences by date once, precompute schedules per employee,
then loop days × employees. Memory `O(D + E + A)`.

### 7.8 W2 seed conflict vector

Scope: `DOCS`, role `document_specialist`, `required_staff = 2`, hard. Requester:
EMP-0005 Ana (excluded). Other document specialists: EMP-0006 Ion (annual 2026-07-20..24),
EMP-0007 Tatiana (rotation 2/2), EMP-0008 Sergiu (annual 2026-07-21..22).

Request: EMP-0005 annual 2026-07-20..2026-07-28 (9 calendar days).

| Date | ISO weekday | Present specialists | Required | Shortfall |
|---|---|---|---|---|
| 2026-07-20 | Mon | 2 | 2 | 0 |
| 2026-07-21 | Tue | 1 | 2 | 1 |
| 2026-07-22 | Wed | 0 | 2 | 2 |
| 2026-07-23 | Thu | 1 | 2 | 1 |
| 2026-07-24 | Fri | 2 | 2 | 0 |
| 2026-07-27 | Mon | 2 | 2 | 0 |
| 2026-07-28 | Tue | 3 | 2 | 0 |

Result: `coverage.ok = false`, `coverage.required_staff = 2`,
`coverage.present_staff = 0`, `coverage.shortfall = 2`,
`coverage.affected_units = ["DOCS"]`. The policy routes to the manager and attaches
alternatives (rule `710 conflict_coverage`).

---

## 8. Blackout

### 8.1 Matching

A blackout matches a request iff:

1. the request range intersects `[blackout.starts_on, blackout.ends_on]`;
2. the requester's org unit is the blackout unit or a descendant;
3. the request absence type is in `blackout.absence_types`;
4. the blackout is effective.

Output facts: `blackout.active` (bool) and `blackout.ids` (sorted list of matching IDs).
`blackout.active` does not by itself reject. For annual and time-off, rule
`700 conflict_blackout` routes to the manager and attaches alternatives. For unpaid leave,
the length-based rules `510 unpaid_director` / `520 unpaid_manager` run before `700`, so the
approver is chosen by length and alternatives are attached when `alternatives_when` matches
(W1 `coverage.blackout.policy_effect`). `blocks_auto_approve` is informational for policy
authors; a blackout that allows exceptions can still be approved or rejected by a human.

### 8.2 Alternatives

For alternatives, `strict_blackout = true`: a candidate window that intersects any matching
blackout that blocks the requested absence type is filtered out. This is why W2's
`2026-09-07..2026-09-15` is not a valid alternative for a DOCS annual request: it intersects
`BO-2026-AUDITPEAK` (2026-09-14..2026-09-25). The seed top-3 is
2026-08-03..08-11, 2026-08-10..08-18, 2026-08-17..08-25.

### 8.3 Complexity

O(B) for B blackout periods (B is small; ≤32 in the demo). No interval tree is required.

---

## 9. Alternative-window generation and ranking

### 9.1 Purpose

When a request routes to a human (coverage, blackout, long duration, etc.), the manager
receives at most 3 ranked alternatives. Each alternative must satisfy the same hard
constraints as a valid request, except that it is not the original request.

### 9.2 Inputs

- the original request (absence type, start, end, charged amount and unit);
- `today` from the clock;
- existing absences;
- coverage requirements;
- blackout periods;
- balance;
- holiday calendar;
- options:
  - `search_days = 90` (default; horizon from the request start);
  - `same_weekday_start = true` (preserve the ISO weekday of the requested start);
  - `strict_blackout = true`;
  - `include_past = false` (future-only when the request starts today or later);
  - `same_leave_year = true` (annual alternatives stay in the request's leave year);
  - `max_results = 3`;
  - `require_equal_charge = true` (disabled only for the balance-shortfall variant in §9.4).

### 9.3 Candidate generation

For day-based requests (`calendar_days` or `working_days`):

```text
span_days = request.end_date - request.start_date     # inclusive span - 1
first_start = max(today, request.end_date + 1)        # no overlap with the request
last_start = request.start_date + search_days
for start in first_start..last_start:
    if same_weekday_start and start.isoweekday() != request.start_date.isoweekday():
        continue
    if not is_working_day(start, schedule, calendar):
        continue
    end = start + span_days
    candidate = range(start, end)
    if intersects(candidate, request): continue       # explicit, defensive
    if same_leave_year and leave_year(candidate) != leave_year(request): continue
    if strict_blackout and blackout_matches(candidate): continue
    if not schedule_compatible(candidate): continue
    if not balance_covers(candidate): continue
    if not notice_satisfied(candidate): continue
    if not split_valid(candidate): continue
    if not first_year_eligible(candidate): continue
    if require_equal_charge and charged_amount(candidate) != request.charged_amount:
        continue
    alternatives.add(candidate)
```

Notice-short alternatives are allowed only when the caller sets
`allow_notice_shortfall = true`; they are then marked with a `notice_shortfall` warning and
still satisfy every other filter. The default is strict.

For hourly requests (`time_off` in hours):

- shift the start date by whole days, preserving the local time window and the number of
  hours;
- the candidate must fit the employee's scheduled hours on each selected date;
- same-weekday, same leave year, future-only, blackout, coverage, notice, and balance filters
  apply.

The explicit `intersects(candidate, request)` check makes the no-overlap rule independent of
the `first_start` arithmetic and protects against off-by-one errors.

### 9.4 Shortened alternatives for balance shortfall

Rule `680 balance` returns `reject` with `alternatives_required: true`. If the request does
not fit the balance, a same-length window cannot satisfy the constraint. The engine may
produce **shortened** alternatives:

```text
max_charge = min(request.charged_amount, balance.remaining_amount)
if max_charge < 1:
    return [] with reason NO_VALID_ALTERNATIVE
candidate_span = span_for_charge(max_charge, request.charged_unit, request.start_date)
for each start candidate (same weekday, future-only, same leave year):
    end = start + candidate_span - 1
    apply the same filters with charged_amount(candidate) <= max_charge
rank with the same key, using balance_impact = charged_amount(candidate)
```

Shortened alternatives are marked `shortened: true` and carry
`reason_code: BALANCE_INSUFFICIENT`. The engine never proposes a window above the available
balance and never invents a negative balance.

### 9.5 Ranking

All valid candidates are sorted by the following total order. The names are normative and
appear in `DecisionTrace.alternatives.policy` as
`same_weekday_start,strict_blackout,slack_then_distance`.

| Order | Key | Direction | Definition |
|---|---|---|---|
| 1 | `coverage_slack` | descending | `min over required days of (present_staff - required_staff)`; higher is better. If no requirement, 0. |
| 2 | `balance_impact` | ascending | charged amount of the candidate; lower is better (holidays can reduce it). |
| 3 | `distance_days` | ascending | `abs(candidate.start_date - request.start_date)` in calendar days. |
| 4 | `same_weekday_start` | ascending | 0 if the candidate starts on the same ISO weekday as the request and is a working day; else 1. With the default generation filter this is always 0. |
| 5 | `start_date` | ascending | earlier start first. |
| 6 | `end_date` | ascending | shorter/earlier end first. |
| 7 | `alternative_id` | ascending | stable ID; final deterministic tie-break. |

`coverage_slack` uses the same coverage function as §7, including the requester's projected
absence. A candidate with a negative slack is invalid and never reaches ranking.

Return the first `max_results` candidates. If fewer than `max_results` exist, return all and
set `complete: false`; if none exist, return an empty list with reason
`NO_VALID_ALTERNATIVE`. Never invent a window. The configured minimum is 1, so a human-routed
outcome with zero valid alternatives is surfaced explicitly rather than silently approved.

W1 aligned `SPEC/03_POLICIES.yaml` and `config/policies/leave_approval_v1.yaml` to this exact
AC-03 order (`ranking_source: AC-03`), with matching output fields `coverage_slack`,
`balance_impact`, and `distance_days`. This table remains authoritative for the full
tie-break, including `same_weekday_start`, `start_date`, `end_date`, and `alternative_id`.

### 9.6 Why this order

AC-03 fixes the ranking dimensions: coverage slack, balance impact, distance, preference.
The order above is exactly that, with stable date and ID tie-breaks. It is not a weighted
score, so it is explainable in the UI and reproducible in a trace.

### 9.7 Complexity

```text
C = (search_days / 7) + 1 for same-weekday candidates; <= search_days + 1 otherwise.
For each candidate: coverage O(D * E), blackout O(B), overlap O(A).
Total: O(C * (D * E + A + B)).
```

With `search_days = 90`, `D <= 31`, `E <= 60`, `A <= 200`, this is below 200k simple
operations. No optimisation is needed for the demo.

### 9.8 W2 seed golden vector

Request EMP-0005 annual 2026-07-20..2026-07-28, 9 charged calendar days, today 2026-06-15.
Options: same weekday (Monday), future-only, strict blackout, equal charge, coverage min 2.

| Rank | Start | End | Distance | Min present | Charged | Notes |
|---|---|---|---|---|---|---|
| 1 | 2026-08-03 | 2026-08-11 | 14 | 2 | 9 | valid |
| 2 | 2026-08-10 | 2026-08-18 | 21 | 2 | 9 | valid |
| 3 | 2026-08-17 | 2026-08-25 | 28 | 2 | 9 | valid |
| - | 2026-08-24 | 2026-09-01 | 35 | 2 | 9 | rank 4 |
| - | 2026-09-07 | 2026-09-15 | 49 | 2 | 9 | rejected: BO-2026-AUDITPEAK |
| - | 2026-09-28 | 2026-10-06 | 70 | 2 | 9 | rank 5 |

`2026-07-29..2026-08-06` is rejected by the same-weekday filter (Wednesday). This is the
seed vector W2 committed; the trace metadata is
`alternatives_policy: same_weekday_start,strict_blackout,slack_then_distance`.

### 9.9 Independent unit fixture

Scope: `OU-CLAIMS` with E1 1.0 weekly, E2 1.0 weekly, E3 0.5 hourly, E4 1.0 weekly;
requirement `minimum_staff = 2`, `minimum_fte = 2.0`, hard, Mon-Fri. Existing absences:
E2 2026-03-18..20, E4 2026-03-16..17. Request E1 annual 2026-03-16..18 (3 days).

Per-day projected present after E1's absence:

| Date | Present FTE | Present staff | Required FTE | Required staff | Result |
|---|---|---|---|---|---|
| 2026-03-16 | 1.5 | 2 | 2.0 | 2 | FTE shortfall 0.5 |
| 2026-03-17 | 1.5 | 2 | 2.0 | 2 | FTE shortfall 0.5 |
| 2026-03-18 | 1.5 | 2 | 2.0 | 2 | FTE shortfall 0.5 |

`coverage.ok = false`; headcount is fine, FTE is not. This vector deliberately exercises the
difference between headcount and FTE. Alternatives with same weekday (Monday), future-only:

| Rank | Start | End | Distance | Min FTE | Min staff | Charged |
|---|---|---|---|---|---|---|
| 1 | 2026-03-23 | 2026-03-25 | 7 | 2.5 | 3 | 3 |
| 2 | 2026-03-30 | 2026-04-01 | 14 | 2.5 | 3 | 3 |
| 3 | 2026-04-06 | 2026-04-08 | 21 | 2.5 | 3 | 3 |

The 2026-04-20 alternative is skipped because it starts on a holiday; the next candidate is
2026-04-27. This shows the `start_must_be_working_day` filter.

---

## 10. Interview slot search

### 10.1 Inputs

- panel: 1..5 employee IDs (Tier-0 demo uses 2);
- `window_start_date`, `window_end_date` (≤60 days);
- `duration_minutes` (default 60);
- `granularity_minutes` (default 15);
- `buffer_minutes` (default 15) around existing busy intervals;
- candidate availability intervals (local time, default 09:00-18:00 in
  `Europe/Chisinau`);
- maximum results (default 3);
- `distinct_dates` (default true).

### 10.2 Availability

For each panel member and date:

1. Resolve the schedule; if no schedule, the member is unavailable.
2. If the date is a non-working holiday or a non-working schedule day, unavailable.
3. Take the schedule's `work_windows` (local). For `weekly` 09:00-13:00 and 14:00-18:00;
   for `rotation_2_2` 08:00-20:00; for `hourly` 09:00-13:00.
4. Subtract existing busy intervals for the date (interviews, absences, other), expanded by
   `buffer_minutes` on both sides.
5. The result is a list of free local intervals.

Candidate availability is intersected with the panel free intervals. If the candidate has no
explicit availability, use 09:00-18:00 local. Convert the intersection to UTC for storage and
comparison; keep the local rendering.

### 10.3 Slot enumeration

```text
for each date in window:
    free = intersection(panel free intervals, candidate free intervals)
    for each interval [a, b] in free:
        for start in a, a+granularity, ..., b-duration:
            if start is a valid local time (not skipped by DST):
                emit slot(start, start+duration)
```

- A slot must fit entirely inside one free interval.
- A slot may not overlap a buffer.
- A slot that starts in a nonexistent local time is skipped.
- A slot in an ambiguous local time uses `fold=0` and is emitted once.
- Slots are deduplicated by `(start_utc, end_utc, sorted(panel_ids))`.

### 10.4 Ranking

Sort by:

1. `start_utc` ascending (earliest first);
2. `panel_load` ascending (number of existing interviews for the panel that day);
3. `sorted(panel_ids)` lexicographic.

If `distinct_dates = true`, take at most one slot per local date in the first pass; if fewer
than `max_results` remain, take additional slots from the remaining sorted list and set
`distinct_dates: false`. This gives the user three different days when possible, without
inventing slots.

### 10.5 Complexity

```text
P = panel size (<=5), B = busy intervals per panel member, W = window days (<=60),
S = emitted slot candidates (<= W * 96).
O(P * (B log B + W * 96) + S log S)
```

The dominant cost is the final sort; `S` is bounded by 5,760 for a 60-day window.

### 10.6 Golden vector

Panel E1 and E2, both `weekly` 09:00-13:00 / 14:00-18:00. Existing interviews:
E1 on 2026-03-17 10:00-11:00; E2 on 2026-03-16 09:00-12:00. Buffer 15 min, duration 60,
window 2026-03-16..2026-03-20, candidate free 09:00-18:00.

Result (distinct dates):

| Rank | Local start | Local end | UTC start | UTC end | Panel | Reason |
|---|---|---|---|---|---|---|
| 1 | 2026-03-16 14:00 | 2026-03-16 15:00 | 2026-03-16 12:00Z | 2026-03-16 13:00Z | E1,E2 | E2 free after 12:15 buffer; E1 lunch 13-14; 14:00 fits |
| 2 | 2026-03-17 11:15 | 2026-03-17 12:15 | 2026-03-17 09:15Z | 2026-03-17 10:15Z | E1,E2 | E1 busy until 11:00 + 15 min buffer |
| 3 | 2026-03-18 09:00 | 2026-03-18 10:00 | 2026-03-18 07:00Z | 2026-03-18 08:00Z | E1,E2 | first free slot of the day |

The slots 2026-03-16 12:15 and 2026-03-17 09:00 are rejected: 12:15-13:15 overlaps E1's
lunch, and 09:00-10:00 overlaps E1's 10:00 buffer. This vector tests the buffer and break
handling.

---

## 11. Deterministic ranking framework

### 11.1 Rules

- Every ranking key is a tuple of typed values: `Decimal`, `int`, `date`, or `str`.
- Compare `Decimal` after quantising to 4 decimals; never compare floats.
- Ties are broken by ascending stable IDs. IDs are UUIDs or canonical strings, not database
  insertion order.
- Never use Python `set` iteration, `hash()`, `random`, or locale-dependent collation in a
  ranking key.
- The ranking function is pure and has no access to the clock except the passed `today`.
- The same ranking function is used for alternatives and interview slots; the key fields
  differ, the discipline does not.

### 11.2 Explainability

Every result carries a `rank` (1-based), the key values that determined it, and a
`reason_code`. The UI shows the first differing key, not a numeric score. This avoids
implying a precision the engine does not have.

---

## 12. Pseudocode summary and complexity

### 12.1 `resolve_schedule(employee_id, date)`

```text
versions = schedules where employee contract points to them and effective_from <= date < effective_to
if len(versions) == 0: error SCHEDULE_NOT_EFFECTIVE
if len(versions) > 1: error SCHEDULE_AMBIGUOUS
return versions[0]
```

Complexity: O(S) with S schedule versions for the employee (≤10); can be indexed to O(log S).

### 12.2 `is_working_day(date, schedule, calendar)`

```text
if date in calendar.working_overrides: return true
if is_non_working_holiday(date, calendar): return false
if schedule.kind in {weekly, hourly}: return date.isoweekday() in schedule.workdays
if schedule.kind == rotation_2_2: return on_duty(date, schedule)
return date.isoweekday() in schedule.workdays
```

Complexity: O(1) with a precomputed holiday set; O(log H) with a sorted list.

### 12.3 `charged_amount(range, unit, schedule, calendar)`

```text
if unit == calendar_days:
    return count(d in range where not is_non_working_holiday(d, calendar))
if unit == working_days:
    return count(d in range where is_working_day(d, schedule, calendar))
if unit == hours:
    return sum(scheduled_hours_on(d) for d in range where is_working_day(...))
error UNKNOWN_UNIT
```

`scheduled_hours_on(d)` is the paid scheduled duration of the day. `break_minutes` shapes the
work window used for interview slots and presence display; it is not deducted a second time
from the paid hours. The 2026 standard day is 8 paid hours with a 60-minute break inside a
09:00-18:00 window, and a 0.5 FTE day is 4 paid hours.

Complexity: O(D), D = range length (≤366).

### 12.4 `coverage(requirement, range, candidate)`

```text
for each date d in range:
    if not required_day(requirement, d): continue
    present_staff = 0; present_fte = 0
    for each employee e in scope(requirement, d):
        scheduled = scheduled_hours(e, d)
        absent = absent_hours(e, d) + projected_candidate_hours(e, d)
        remaining = max(0, scheduled - absent)
        if remaining > 0: present_staff += 1
        present_fte += remaining / 8
    shortfall_staff = max(0, required_staff - present_staff)
    shortfall_fte = max(0, required_fte - present_fte)
    if shortfall_staff > 0 or shortfall_fte > 0: fail(d)
return summary
```

Complexity: O(D * E + A), as in §7.7.

### 12.5 `blackout(request)`

```text
matches = [b for b in blackouts
           if overlaps(request, b)
           and unit_in_subtree(request.org_unit, b.org_unit)
           and request.absence_type in b.absence_types]
return active = len(matches) > 0, ids = sorted(b.id for b in matches)
```

Complexity: O(B).

### 12.6 `generate_alternatives(request)`

See §9.3; complexity O(C * (D * E + A + B)).

### 12.7 `interview_slots(panel, window)`

See §10.3; complexity O(P * (B log B + W * 96) + S log S).

---

## 13. Golden test vectors

All vectors are deterministic. Dates are ISO local dates in `Europe/Chisinau`. "W2 fixture"
means `SPEC/06_SEED.yaml` values as frozen on 2026-12-11. "Test fixture" means an independent
fixture in this document; it does not change W2's seed.

### 13.1 Orthodox Easter

| Year | Orthodox Easter | Monday after Easter |
|---|---|---|
| 2024 | 2024-05-05 | 2024-05-13 |
| 2025 | 2025-04-20 | 2025-04-28 |
| 2026 | 2026-04-12 | 2026-04-20 |
| 2027 | 2027-05-02 | 2027-05-10 |
| 2028 | 2028-04-16 | 2028-04-24 |

Test assertion: `orthodox_easter(2026) == 2026-04-12` and
`monday_after_easter(2026) == 2026-04-20`.

### 13.2 Holiday and charged-day vectors

Using the W2 partial calendar (no hram, no transfers):

| Start | End | Calendar days | Working days | Charged annual days | Holidays in range |
|---|---|---|---|---|---|
| 2026-01-01 | 2026-01-31 | 31 | 19 | 28 | 01-01, 01-07, 01-08 |
| 2026-04-06 | 2026-04-19 | 14 | 9 | 12 | 04-12, 04-13 |
| 2026-05-07 | 2026-05-15 | 9 | 7 | 8 | 05-09 |
| 2026-03-07 | 2026-03-09 | 3 | 1 | 2 | 03-08 |
| 2026-04-20 | 2026-04-24 | 5 | 4 | 4 | 04-20 |

Check: 2026-04-06..19 has 14 calendar days, 2 holidays, 12 charged; weekdays 10, minus one
holiday weekday (04-13) and one holiday Monday (04-20 is outside), gives 9 working days.
2026-04-20..24 is 5 calendar days, one holiday (04-20), four charged; working days Tue-Fri = 4.

### 13.3 Easter transfer test fixture

`CAL-TRANSFER-TEST` adds transfers `2026-03-08 -> 2026-03-09` and
`2026-05-09 -> 2026-05-11`. It is a mechanism test, not a production legal calendar.

| Start | End | Charged annual days | Working days | Explanation |
|---|---|---|---|---|
| 2026-03-07 | 2026-03-09 | 2 | 0 | 03-09 is the transferred non-working day; 03-07 (Sat) and 03-08 (Sun, the source) are chargeable calendar days |
| 2026-05-07 | 2026-05-15 | 8 | 6 | 05-11 is the transferred non-working day; 05-09 becomes a chargeable Saturday; 05-11 is excluded from working days |

This vector proves the §5.3 mechanism: the source stops being a non-working holiday and the
target becomes non-working. The source calendar day is therefore chargeable; a transfer does
not create a second free day. W1 must decide whether the production 2026 calendar uses these
transfers; `config/calendars/md-2026.yaml` deliberately encodes none, so the default remains
"a weekend holiday is not automatically transferred".

### 13.4 Schedule pattern vectors

| Schedule | Range | Expected days (basis below) | Expected hours | Notes |
|---|---|---|---|---|
| `SCH-STD-5-2` | 2026-01-01..2026-01-31 | 19 | 152 | 22 weekdays minus 3 holidays; 8 h/day |
| `SCH-STD-5-2` | 2026-04-01..2026-04-30 | 20 | 160 | 22 weekdays minus 04-13 and 04-20; 04-12 is Sunday |
| `SCH-PT-0-5` | 2026-01-01..2026-01-31 | 19 | 76 | 4 h/day, 0.5 FTE |
| `SCH-ROT-2-2` | 2026-01-01..2026-01-31 | 16 | 192 | on-days include weekends; 12 h shifts |
| `SCH-ROT-2-2` | 2026-03-16..2026-03-22 | 3 | 36 | on-days 03-18, 03-19, 03-22 |

Rotation cycle check around the anchor:

| Date | Cycle index `(d - 2026-01-05) mod 4` | On duty |
|---|---|---|
| 2026-01-05 | 0 | yes |
| 2026-01-06 | 1 | yes |
| 2026-01-07 | 2 | no |
| 2026-01-08 | 3 | no |
| 2026-01-09 | 0 | yes |

W2's `SCH-ROT-2-2` has `weekly_hours = 42`, FTE 1.0. The 16 on-days in January are 192 h
of scheduled pattern capacity; over the 4-day cycle the average is 42 h/week. One of those
on-days is 1 January, a public holiday. Under §4.6 and §5.4 a holiday is not a working day,
so the calendar-adjusted working-day count for annual/hour charging is 15 days and 180 h.
The 16/192 row is the schedule-pattern vector, not a charged-leave vector. Overtime premium
is out of scope.

### 13.5 FTE and presence vectors

| Case | Scheduled hours/day | Presence FTE | Present staff | Note |
|---|---|---|---|---|
| `weekly` 1.0 | 8 | 1.0 | 1 | full day |
| `hourly` 0.5 | 4 | 0.5 | 1 | 0.5 FTE |
| `rotation_2_2` on-day | 12 | 1.5 | 1 | capacity, not contractual FTE |
| `weekly` 1.0 with 2 h time_off | 8 - 2 = 6 | 0.75 | 1 | partial-day absence |
| `weekly` 1.0 with full-day annual | 0 | 0.0 | 0 | absent |

Annual leave is not reduced by FTE: a 0.5 FTE employee still has a 28-calendar-day
entitlement under the Tier-0 default. The seed `EMP-0003` follows this rule after W2's
correction.

### 13.6 Coverage vectors

**W2 seed conflict**: see §7.8. Golden assertions:

```yaml
- id: COV-W2-001
  request: {employee: EMP-0005, type: annual, start: 2026-07-20, end: 2026-07-28}
  requirement: COV-DOCS-SPEC
  expected:
    coverage.ok: false
    coverage.required_staff: 2
    coverage.present_staff: 0
    coverage.shortfall: 2
    coverage.affected_units: [DOCS]
    per_day: ["2", "1", "0", "1", "2", "2", "3"]
```

**Independent FTE fixture**: see §9.9. Golden assertions:

```yaml
- id: COV-UNIT-001
  requirement: {required_staff: 2, required_fte: "2.0", days_of_week: [1,2,3,4,5]}
  request: {employee: E1, type: annual, start: 2026-03-16, end: 2026-03-18}
  expected:
    coverage.ok: false
    headcount_min: 2
    fte_min: "1.5"
    shortfall_fte: "0.5"
    shortfall_staff: 0
```

**Exact-boundary vector**: with E1 absent and E3 present, present FTE is exactly 2.0 and
present staff is exactly 2; `coverage.ok` is true. Equality satisfies the requirement; the
engine uses `shortfall = max(0, required - present)`, not strict greater-than.

**Holiday vector**: 2026-04-13 is a holiday; a `working_days` coverage requirement does not
require coverage that day. An `all_days` requirement with `includes_holidays: true` does.

### 13.7 Alternative vectors

W2 seed: see §9.8. Expected top-3:
`2026-08-03..2026-08-11`, `2026-08-10..2026-08-18`, `2026-08-17..2026-08-25`.
`2026-09-07..2026-09-15` is rejected by strict blackout.

Independent fixture: see §9.9. Expected top-3:
`2026-03-23..2026-03-25`, `2026-03-30..2026-04-01`, `2026-04-06..2026-04-08`.

Deterministic tie vector: two candidates with the same coverage slack, balance impact, and
distance must be ordered by `same_weekday_start` (0 before 1), then earlier `start_date`,
then `end_date`, then `alternative_id`. The engine must not use dictionary order.

### 13.8 DST vectors

| Local (Europe/Chisinau) | UTC | Note |
|---|---|---|
| 2026-01-15 09:00 (EET) | 2026-01-15 07:00Z | winter offset +2 |
| 2026-03-29 01:59 (EET) | 2026-03-28 23:59Z | last minute before spring forward |
| 2026-03-29 03:30 | does not exist | skipped by slot generation |
| 2026-03-29 04:00 (EEST) | 2026-03-29 01:00Z | first minute after spring forward |
| 2026-03-30 09:00 (EEST) | 2026-03-30 06:00Z | summer offset +3 |
| 2026-10-25 03:30 fold 0 (EEST) | 2026-10-25 00:30Z | first occurrence; engine uses fold 0 |
| 2026-10-25 03:30 fold 1 (EET) | 2026-10-25 01:30Z | second occurrence; never emitted |
| 2026-10-25 04:30 (EET) | 2026-10-25 02:30Z | after fall back |

Interview slots that would start at 2026-03-29 03:30 are dropped; the next generated slot
is 04:00. Slots at 2026-10-25 03:30 are emitted once at fold 0.

### 13.9 Interview slot vector

See §10.6. Golden assertions:

```yaml
- id: SLOT-001
  panel: [E1, E2]
  duration_minutes: 60
  buffer_minutes: 15
  window: {start: 2026-03-16, end: 2026-03-20}
  busy:
    - {employee: E1, start: 2026-03-17T10:00+02:00, end: 2026-03-17T11:00+02:00}
    - {employee: E2, start: 2026-03-16T09:00+02:00, end: 2026-03-16T12:00+02:00}
  expected_starts_local:
    - 2026-03-16T14:00
    - 2026-03-17T11:15
    - 2026-03-18T09:00
  rejected:
    - 2026-03-16T12:15   # overlaps E1 lunch 13:00-14:00
    - 2026-03-17T09:00   # overlaps E1 buffer 09:45-11:15
```

### 13.10 Edge cases

| Case | Expected |
|---|---|
| `start > end` | `INVALID_RANGE`; no coverage, no alternatives |
| all dates are holidays or non-working | `INVALID_DURATION` for leave; empty slots for interview |
| 0-day annual request | `INVALID_DURATION`; policy evaluation error, fail-closed |
| employee has two schedule versions on the same date | `SCHEDULE_AMBIGUOUS`; do not pick |
| holiday calendar has a date in both `transferred_to` and `working_overrides` | `CALENDAR_CONFLICT` |
| candidate alternative has no working days | not generated |
| panel member has no schedule on the date | unavailable; not a slot |
| window spans DST spring forward | nonexistent local slots skipped |
| window spans DST fall back | ambiguous local slots emitted once with fold 0 |
| range crosses 31 December | `calendar.scope.invalid`; the caller splits by calendar year |
| blackout covers the whole search horizon | return fewer than 3 alternatives, `complete: false` |
| no coverage requirement | `coverage.ok = true`; slack 0 |

---

## 14. Cross-references, assumptions, and open issues

### 14.1 Cross-references

- `SPEC/03_POLICIES.yaml`: fact names, rule order, outcomes, and legal defaults. W4 does not
  redefine them.
- `SPEC/06_SEED.yaml`: W2's org units, schedules, coverage requirements, blackouts, holiday
  fixture, and personas used in §7.8 and §9.8.
- `SPEC/11_DATA_MODEL.sql`: table/column names for `work_schedules`,
  `holiday_calendars`, `coverage_requirements`, `blackout_periods`, `absences`.
- `SPEC/15_POLICY_ENGINE.md`: policy evaluation, facts, DecisionTrace, alternatives
  attachment, sick split, accrual, notice, compensation.
- `SPEC/16_DOCUMENTS.md`: pontaj/borderou columns and pay codes; W4 exports days/hours, not
  money.
- AC-02 (auto-approve), AC-03 (conflict and alternatives), AC-04 (sick coverage alert),
  AC-13 (holidays), AC-16 (leave validity).
- T04 (availability) and T08 (interview slots).

### 14.2 Assumptions for the lead

1. **Holiday transfers and hram**: W2's seed calendar is intentionally partial. W1 must
   supply the production transfers and local hram in `config/calendars/md-2026.yaml`. The
   `CAL-TRANSFER-TEST` fixture in §13.3 only tests the mechanism.
2. **Rotation weekly hours**: W2 froze `SCH-ROT-2-2` at 42 average weekly hours with
   contractual FTE 1.0. W4 records this and does not compute overtime. If W1 or payroll
   needs a different treatment, it is a policy/payroll decision, not an availability change.
3. **FTE and annual leave**: the Tier-0 default is no FTE proration (28 calendar days for
   all). W1 fixed `prorate_by_fte: false` in v1 and W2's seed now shows 28 for `EMP-0003`. If a later policy sets `prorate_by_fte: true`, the accrual calculator in
   `15_POLICY_ENGINE.md` changes; this document's schedule/coverage semantics do not.
4. **Same-weekday alternatives**: `same_weekday_start = true` is a product choice to keep
   the split/weekend structure readable. It is a candidate-generation filter, not a legal
   rule. W2's frozen alternatives (`2026-08-03/10/17`) follow it; the seed trace records
   `alternatives_policy: same_weekday_start,strict_blackout,slack_then_distance`.
5. **Strict blackout for alternatives**: alternatives never intersect a blackout that blocks
   their absence type. This is stricter than "manager may approve an exception" for the
   original request, and is intentional: the UI should offer clean options.
6. **Sick during annual leave**: the split/restore behavior in §6.4 is an operational
   assumption marked `verify: true`; W1 must confirm the legal treatment.
7. **Coverage FTE vs headcount**: W1's policy facts are headcount-based
   (`coverage.required_staff`, `present_staff`, `shortfall`). The engine also computes FTE
   detail for audit and hard requirements with `required_fte > 0`. Seed requirements are
   headcount-only as W2 specified.
8. **Alternatives ranking**: W1 aligned the policy text to AC-03 on 2026-12-11; the order in
   §9.5 is now the single normative order. W2's equal-slack seed vector matches it.
9. **Coverage field names**: canonical entity/seed/DDL names are W2's
   `minimum_staff`/`minimum_fte`/`applies_to_role`; the engine DTO aliases them to
   `required_staff`/`required_fte`/`role`. Policy facts stay
   `coverage.required_staff`/`coverage.present_staff`.

### 14.3 What is not specified here

- Money amounts, overtime premium, and payroll tax.
- UI labels and translations (W5).
- Legal citations beyond the brief (W1).
- A production-scale interval index; the demo uses per-day loops.
