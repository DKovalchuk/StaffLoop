# SPEC/15_POLICY_ENGINE.md — Typed Policy Engine, DecisionTrace and Calculators

**Status:** normative (Phase 0)
**Owner:** W4 — engine agent
**Version:** 1.0.0
**SPEC_VERSION:** 1.3.4
**Depends on:** `SPEC/00_INDEX.md` (locked decisions, legal note),
`SPEC/03_POLICIES.yaml`, `config/policies/leave_approval_v1.yaml`, `SPEC/02_DOMAIN.yaml`,
`docs/legal/md-labor-code-notes.md`, `SPEC/14_AVAILABILITY.md`, `SPEC/11_DATA_MODEL.sql`.
**Acceptance:** AC-02, AC-03, AC-04, AC-09, AC-10, AC-14, AC-15, AC-16; task T05.
**Companion:** `SPEC/14_AVAILABILITY.md` owns schedules, holidays, coverage, alternatives,
and interview slots. This document owns facts, the typed AST, outcomes, traces, the veto
window, effective dating, and the deterministic calculators.

The policy engine is a pure function. It never reads the wall clock, the network, the LLM, or
the database directly; all inputs are passed in. It never executes policy text as code. It
emits an outcome and a trace; the application commits the outcome, approvals, absence,
balance reservation, and outbox event in one unit of work.

---

## 1. Scope, non-goals, invariants

### 1.1 In scope

- The fact vocabulary consumed by policy rules, aligned with `SPEC/03_POLICIES.yaml`.
- The typed condition AST (`all` / `any` / `not` / comparisons), its JSON Schema, validation,
  and evaluation.
- The policy document schema and the v1/v2 rule catalog.
- Evaluation order and fail-closed behavior.
- Approval outcome mapping and the pre-rule SoD/delegation resolver.
- The `DecisionTrace` schema, canonicalisation, hashing, and replay.
- The veto window.
- Effective-dated policy versions and the 2028 fixture.
- Alternative generation attachment and ranking (algorithm in `14_AVAILABILITY.md`).
- Deterministic calculators: sick split, annual accrual, leave validity, notice/last working
  day, and unused-leave compensation.
- Tier-1 policy simulation and the LLM policy-proposal boundary.

### 1.2 Out of scope

- Payroll money, tax, and overtime premium (brief non-goals).
- UI wording and layout (W5).
- Legal interpretation beyond W1's config and the brief.
- An editable policy UI in Tier-0; policy administration is read-only in Tier-0.
- Any use of an LLM to decide approval, balance, notice, compensation, or eligibility.

### 1.3 Invariants

| ID | Invariant |
|---|---|
| PE-1 | Determinism: same request, policy version, facts snapshot, evaluator version, and clock produce the same outcome and byte-identical trace. |
| PE-2 | No dynamic code execution. Policies are data; the interpreter is a fixed typed tree walk. builtin code evaluation, imports, attribute access, and callables are forbidden. |
| PE-3 | Facts are total and typed. A missing or null fact cannot silently become false. |
| PE-4 | First match wins by ascending priority; duplicate priorities are a validation error. |
| PE-5 | The policy never emits `approved`; that is a human transition. |
| PE-6 | `auto_approve` is allowed only when all rule facts are present, no guard fails, and the rule matches. Fail-closed outcomes are `require_manager` or `reject` as declared. |
| PE-7 | The SoD resolver runs before rules; `approval.is_self` must be false when rules run. |
| PE-8 | A decision trace is append-only. Human decisions append events; they never rewrite the policy evaluation. |
| PE-9 | Effective-dated policies are immutable once activated; a change creates a new version. |
| PE-10 | No PII or medical detail in traces beyond opaque IDs and the `sick` category. |
| PE-11 | Alternatives are suggestions, never approvals; at most 3 and always valid. |
| PE-12 | The 2028 reform fixture is not applied in 2026 and is not a legal prediction. |

---

## 2. Domain model and responsibilities

### 2.1 Entities

- `ApprovalPolicy` (`approval_policies`): `policy_id`, `version`, `effective_from`,
  `effective_to`, `status`, `scope`, immutable rule payload, content hash.
- `PolicyRule` (`policy_rules`): one row per rule, `rule_id`, `priority`, `when` AST JSON,
  `outcome`, `reason_code`, `alternatives_when` AST JSON, `required_documents`,
  `document_gate`, `enabled`, `tags`.
- `Request` (`requests`): the leave request lifecycle; statuses are canonical.
- `Approval` (`approvals`): one row per required human decision; statuses `pending`,
  `approved`, `rejected`, `delegated`, `vetoed`.
- `DecisionTrace` (`decision_traces`): immutable evaluation record.
- `DelegationRule` (`delegation_rules`): effective-dated delegation scope.
- `LeaveBalance` (`leave_balances`): bucket ledger; `annual` and `time_off_quota`.
- `Absence` (`absences`): materialised absence; `planned`, `active`, `completed`, `cancelled`.

### 2.2 Responsibilities

| Component | Responsibility |
|---|---|
| Request application service | Normalise, validate, call the engine, commit the outcome and outbox. |
| Policy compiler | Validate a policy document against the fact vocabulary and AST schema; produce immutable rule rows and content hash. |
| Fact assembler | Compute the typed fact snapshot in a fixed order; no side effects. |
| Evaluator | Interpret the AST; no I/O; return match/error. |
| Approval resolver | Resolve SoD/delegation before rules; produce approval facts. |
| Outcome mapper | Map outcome to canonical request status and required role. |
| Alternatives service | Use `14_AVAILABILITY.md`; attach at most 3 ranked windows. |
| Trace writer | Canonicalise and hash the snapshot; persist with the unit of work. |
| Veto service | Apply the veto window, reverse materialisation, append audit. |
| Simulation service | Tier-1 only; evaluate a proposed policy over frozen facts with no writes. |

### 2.3 Policy is data

The executable conditions live in `config/policies/leave_approval_v1.yaml`; the policy
identity, rule IDs, priorities, outcomes, reason codes, and legal defaults are fixed in
`SPEC/03_POLICIES.yaml`. This document defines the contract between them. If a rule condition
and this document disagree, `03_POLICIES.yaml` and the config are authoritative for the
condition; this document is authoritative for evaluation semantics, trace shape, and the
calculators.

---

## 3. Fact vocabulary

The vocabulary is closed. A policy may reference only the facts below; a new fact requires a
spec change (ADR-0003). Types and units are exactly those in
`SPEC/03_POLICIES.yaml > fact_vocabulary`.

### 3.1 Request facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `request.absence_type` | enum | — | no | request | `annual, sick, unpaid, maternity, parental_paid, parental_unpaid, time_off` |
| `request.subtype` | enum | — | yes | request | `standard, complicated, twins, multiple_3_plus, paid_until_3, unpaid_3_4`; null for other types |
| `request.charged_amount` | decimal | `request.charged_unit` | no | request | duration charged in the type's accounting unit |
| `request.charged_unit` | enum | — | no | request | `calendar_days, working_days, hours` |
| `request.calendar_days` | decimal | calendar_days | yes | request | null when not calendar-day based |
| `request.working_days` | decimal | working_days | yes | request | null when not working-day based |
| `request.hours` | decimal | hours | yes | request | null when not hourly |
| `request.starts_on` | date | — | no | request | inclusive |
| `request.ends_on` | date | — | no | request | inclusive |
| `request.submitted_at` | timestamp | — | no | request | org timezone; policy selection |
| `request.is_retroactive` | bool | — | no | computed | true when submitted after `starts_on` (Tier-1 fact) |

### 3.2 Balance facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `balance.bucket` | enum | — | no | balance | `annual, time_off_quota, none` |
| `balance.remaining_amount` | decimal | `balance.unit` | no | balance | available before the request |
| `balance.unit` | enum | — | no | balance | `calendar_days, working_days, hours` |
| `balance.covers_request` | bool | — | no | computed | remaining >= charged |
| `balance.shortfall_amount` | decimal | `balance.unit` | no | computed | max(0, charged - remaining) |

### 3.3 Coverage and blackout facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `coverage.requirement_configured` | bool | — | no | coverage | a requirement applies |
| `coverage.ok` | bool | — | no | coverage | every required day/hour meets the floor |
| `coverage.required_staff` | int | — | no | coverage | tightest required headcount |
| `coverage.present_staff` | int | — | no | coverage | tightest present headcount |
| `coverage.shortfall` | int | — | no | coverage | max(0, required - present) |
| `coverage.affected_units` | list<string> | — | no | coverage | unit IDs breached (Tier-1) |
| `blackout.active` | bool | — | no | blackout | range intersects an applicable blackout |
| `blackout.ids` | list<string> | — | no | blackout | matched blackout IDs (Tier-1) |

### 3.4 Document and notice facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `document.required` | bool | — | no | absence_type | document gate for the type |
| `document.present` | bool | — | no | documents | all required types accepted |
| `document.pending` | bool | — | no | documents | post-recording follow-up flag; false under the corrected sick gate (`pending_after_record: false`) |
| `document.types` | list<string> | — | no | absence_type | required type keys |
| `document.missing_types` | list<string> | — | no | documents | missing type keys |
| `notice.actual_days` | int | `notice.unit` | no | computed | given before `starts_on` |
| `notice.required_days` | int | `notice.unit` | yes | policy | null when no notice rule |
| `notice.unit` | enum | — | no | policy | `calendar_days, working_days` |
| `notice.satisfied` | bool | — | no | computed | required null or actual >= required |
| `notice.shortfall_days` | int | `notice.unit` | no | computed | max(0, required - actual) |

### 3.5 Approval, requester, and delegation facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `approval.is_self` | bool | — | no | approval | must be false after the SoD resolver |
| `approval.required_role` | enum | — | no | approval | `manager, director, owner, none` |
| `approval.chain` | list<string> | — | no | approval | ordered non-self approver employee IDs |
| `approval.current_approver_id` | string | — | yes | approval | null for auto/record-only |
| `approval.resolved_by` | enum | — | no | approval | `direct, delegation, fallback` |
| `requester.employee_id` | string | — | no | hr_data | opaque ID |
| `requester.role` | enum | — | no | hr_data | `employee, manager, director, hr, accountant, owner` |
| `requester.org_unit_id` | string | — | no | hr_data | org unit |
| `requester.is_manager` | bool | — | no | hr_data | has direct reports |
| `requester.fte` | decimal | — | no | hr_data | 0.1..1.0 |
| `requester.hire_date` | date | — | no | hr_data | employment start |
| `requester.tenure_months` | int | — | no | computed | completed months at `starts_on` |
| `requester.probation_active` | bool | — | no | hr_data | starts_on inside probation; trace/UI only, no v1 rule uses it |
| `delegation.active` | bool | — | no | delegation | effective delegation covers the approver |
| `delegation.to_employee_id` | string | — | yes | delegation | delegate ID |
| `delegation.depth` | int | — | no | delegation | hops used (Tier-1) |

### 3.6 Annual, sick, schedule, and family facts

| Fact | Type | Unit | Null | Source | Notes |
|---|---|---|---|---|---|
| `annual.first_year_eligible` | bool | — | no | computed | six months completed at `starts_on` |
| `annual.parts_count` | int | — | no | computed | annual parts in the same leave year, including this request |
| `annual.longest_part_days` | decimal | `request.charged_unit` | yes | computed | longest part; null when no parts |
| `annual.split_plan_valid` | bool | — | no | computed | parts_count < 2 or longest >= 14 calendar days |
| `annual.entitlement_days` | decimal | `request.charged_unit` | no | policy | 28 calendar days v1; 22 working days v2 |
| `sick.episode_days` | decimal | calendar_days | no | request | calendar days in the episode |
| `sick.employer_days_used` | decimal | calendar_days | no | computed | employer-paid days earlier in the start year |
| `sick.employer_days_used_by_year` | object<int,decimal> | calendar_days | no | computed | per-calendar-year employer-paid days before this episode; required for cross-year episodes |
| `sick.cap_days` | int | calendar_days | no | policy | 15 |
| `sick.episode_employer_days` | decimal | calendar_days | no | computed | employer days after both caps |
| `sick.cnas_days` | decimal | calendar_days | no | computed | remaining episode days |
| `schedule.kind` | enum | — | no | schedule | `weekly, rotation_2_2, hourly` |
| `schedule.weekly_hours` | decimal | hours | no | schedule | contracted weekly hours (Tier-1) |
| `schedule.compatible` | bool | — | no | computed | schedule/FTE/capacity compatibility |
| `maternity.entitlement_days` | decimal | calendar_days | no | policy | 126, 140, or 182 |
| `maternity.within_entitlement` | bool | — | no | computed | requested <= entitlement |
| `parental.within_age_limit` | bool | — | no | computed | child age inside the type's limit |
| `parental.max_age_months` | int | — | no | policy | 36 paid, 48 unpaid (Tier-1) |
| `unpaid.parental_guarantee_applies` | bool | — | no | computed | 2+ children under 14 or disabled child, 14 days/year |
| `policy.version` | int | — | no | policy | selected version |
| `policy.effective_from` | date | — | no | policy | selected version effective date |
| `calendar.holiday_count` | int | — | no | calendar | holidays in range (Tier-1) |
| `calendar.holiday_dates` | list<date> | — | no | calendar | holiday dates in range (Tier-1) |

### 3.7 Fact ownership and unit rules

- Fact IDs use dot-separated snake_case. A policy may not use aliases. The engine rejects
  unknown IDs at compile time.
- Day-based facts compare only with the same unit. `balance.unit` must equal
  `request.charged_unit` for balance comparisons; a mismatch is a validation error
  (`UNIT_MISMATCH`) and the evaluation fails closed to `require_manager`.
- `request.charged_amount` is the canonical duration fact. `request.calendar_days`,
  `request.working_days`, and `request.hours` are the typed legal-check facts and may be null.
- Object-valued facts (`sick.employer_days_used_by_year`) are calculator inputs, not
  rule-visible. A leaf that references an object fact is a validation error; rules use the
  scalar projections (`sick.employer_days_used`, `sick.episode_employer_days`,
  `sick.cnas_days`).
- `approval.*` facts are produced by the resolver (§7) and are not policy inputs that a rule
  may invent. The SoD guard runs before rules.
- `sick.*` facts are produced only for `absence_type=sick`.
- `calendar.*` facts are Tier-1 explanatory facts; v1 rules do not use them.

---

## 4. Typed condition AST

### 4.1 Grammar

```text
node    := all | any | not | leaf
all     := { "all": [node, ...] }          # 1..32 children
any     := { "any": [node, ...] }          # 1..32 children
not     := { "not": node }
leaf    := { "fact": <fact-id>, "op": <operator>, "value": <literal>? }
```

There is no arithmetic, function call, variable binding, regex, string concatenation, array
indexing, object access, or implicit truthiness. A leaf compares one fact to one literal or
to a list of literals. The AST is JSON-serialisable and hashable.

### 4.2 JSON Schema (draft 2020-12)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://staffloop.local/spec/typed-condition-ast-1.0.json",
  "title": "StaffLoop typed condition AST v1",
  "$ref": "#/$defs/node",
  "$defs": {
    "node": {
      "oneOf": [
        { "$ref": "#/$defs/all" },
        { "$ref": "#/$defs/any" },
        { "$ref": "#/$defs/not" },
        { "$ref": "#/$defs/leaf" }
      ]
    },
    "all": {
      "type": "object",
      "additionalProperties": false,
      "required": ["all"],
      "properties": {
        "all": {
          "type": "array",
          "minItems": 1,
          "maxItems": 32,
          "items": { "$ref": "#/$defs/node" }
        }
      }
    },
    "any": {
      "type": "object",
      "additionalProperties": false,
      "required": ["any"],
      "properties": {
        "any": {
          "type": "array",
          "minItems": 1,
          "maxItems": 32,
          "items": { "$ref": "#/$defs/node" }
        }
      }
    },
    "not": {
      "type": "object",
      "additionalProperties": false,
      "required": ["not"],
      "properties": {
        "not": { "$ref": "#/$defs/node" }
      }
    },
    "leaf": {
      "type": "object",
      "additionalProperties": false,
      "required": ["fact", "op"],
      "properties": {
        "fact": {
          "type": "string",
          "pattern": "^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$"
        },
        "op": {
          "type": "string",
          "enum": [
            "eq", "ne", "lt", "lte", "gt", "gte",
            "in", "not_in", "between", "is_null", "is_not_null", "contains"
          ]
        },
        "value": {
          "anyOf": [
            { "type": "string" },
            { "type": "number" },
            { "type": "boolean" },
            {
              "type": "array",
              "minItems": 1,
              "maxItems": 32,
              "items": {
                "anyOf": [
                  { "type": "string" },
                  { "type": "number" },
                  { "type": "boolean" }
                ]
              }
            }
          ]
        }
      }
    }
  }
}
```

The JSON Schema validates shape and syntax. A second semantic validator (§4.5) enforces
fact existence, operator arity, types, nullability, depth, leaves, and enum membership.
Schema validation alone is not sufficient and never activates a policy.

### 4.3 Operators

| Operator | Arity | Allowed fact types | Semantics |
|---|---|---|---|
| `eq` | 1 | bool, int, decimal, string, enum, date | exact equality |
| `ne` | 1 | bool, int, decimal, string, enum, date | not equal |
| `lt`, `lte`, `gt`, `gte` | 1 | int, decimal, date | ordered comparison |
| `in` | 1 (list) | string, enum | fact value is a member of the literal list |
| `not_in` | 1 (list) | string, enum | fact value is not a member |
| `between` | 2 (array) | int, decimal, date | inclusive `low <= fact <= high` |
| `is_null` | 0 | any nullable | fact is null |
| `is_not_null` | 0 | any nullable | fact is not null |
| `contains` | 1 | list<string>, list<date> | list fact contains the literal |

Rules:

- Decimal literals are parsed as `Decimal` with scale 4. A JSON number such as `3` is
  accepted; a decimal fact may also be written as a string (`"2.5"`). Binary floating point
  is never used for comparison.
- Dates are ISO `YYYY-MM-DD`; timestamps are ISO 8601 with an offset.
- Enums are exact canonical values. An unknown enum literal is a validation error.
- Lists are only used with `contains`, `is_null`, or `is_not_null`. List equality is not
  supported.
- Mixed units are a validation error: a day fact cannot be compared with an hours literal.
- `is_null` and `is_not_null` must not carry a `value`; any other operator requires one
  (except `between`, which requires exactly two in a JSON array).

### 4.4 Nullability and guards

Nullable facts: `request.subtype`, `request.calendar_days`, `request.working_days`,
`request.hours`, `annual.longest_part_days`, `notice.required_days`,
`approval.current_approver_id`, `delegation.to_employee_id`.

- A nullable fact may be used with `is_null` / `is_not_null`.
- Any other operator on a nullable fact requires a preceding non-null guard in the same
  `all` node, before the use. A guard is a leaf `{fact: F, op: is_not_null}`.
- A guard inside `any`, `not`, or a different branch does not count. The compiler rejects a
  policy that uses a nullable fact without a dominating guard.
- At runtime, if a nullable fact is null in a comparison, the evaluation fails closed with
  `EVALUATION_ERROR`; it is never treated as false.

### 4.5 Validation pipeline

Before a policy can be activated:

1. **Schema** — validate every condition and `alternatives_when` against §4.2.
2. **Fact existence** — every `fact` must be in the closed vocabulary (§3). Unknown fact =
   `VALIDATION_ERROR`.
3. **Operator/type** — check arity, literal shape, allowed types, and enum membership.
4. **Units** — a decimal literal inherits the fact's declared unit because the AST has no
   unit syntax; a day fact therefore cannot be compared with an hours literal. A dynamic unit
   reference (`request.charged_unit`, `balance.unit`, `notice.unit`) must resolve through the
   same snapshot. `G_FACTS_COMPLETE` additionally fails closed with `UNIT_MISMATCH` when
   `balance.unit != request.charged_unit` (§3.7).
5. **Guards** — enforce §4.4.
6. **Depth** — maximum 8 nested nodes.
7. **Leaves** — maximum 64 leaves per rule.
8. **Rules** — maximum 64 rules per policy; unique `id`; unique `priority`; priority 0..999.
9. **Outcomes** — every rule outcome is a declared outcome (§6.1).
10. **Scope** — absence types and org-unit scope are known and non-contradictory.
11. **Effective dates** — `effective_from < effective_to` (when set); explicit
    `effective_to` ranges of the same policy must not overlap. A later version may shadow an
    open-ended earlier version (§11.1).
12. **Fallback** — a rule with priority 999 and a total condition exists and is enabled.

Any failure blocks activation; the previously active version remains in force.

### 4.6 Evaluation semantics

```text
evaluate(node, facts):
    if "all" in node:
        results = []
        for child in node.all:
            results.append(evaluate(child, facts))
        return every(results)
    if "any" in node:
        results = []
        for child in node.any:
            results.append(evaluate(child, facts))
        return any(results)
    if "not" in node:
        return not evaluate(node.not, facts)
    return evaluate_leaf(node, facts)

evaluate_leaf(leaf, facts):
    fact = facts.get(leaf.fact)
    if missing: raise EvaluationError("FACT_MISSING", leaf.fact)
    if fact.value is null and leaf.op not in {is_null, is_not_null}:
        raise EvaluationError("NULL_IN_COMPARISON", leaf.fact)
    check type and unit
    switch leaf.op:
        eq/ne/lt/lte/gt/gte: compare fact.value with literal
        in/not_in: membership in literal list
        between: low <= value <= high
        is_null/is_not_null: null check
        contains: literal in list fact
```

- `all` and `any` evaluate every child (no short-circuit) so the trace records the full
  rule result. The leaf count is bounded (≤64), so the cost is bounded.
- `not` negates exactly one child.
- A leaf error aborts the rule and is recorded in `rules_evaluated[].error`; the engine
  continues to the fail-closed outcomes in §6.4. It never continues to the next rule after a
  fact error, because a missing fact makes the policy unreliable.
- No rule may read a fact outside the snapshot. No rule may mutate the snapshot.

### 4.7 Complexity

For a rule with `L` leaves and depth ≤8, evaluation is `O(L)`. For `R` rules, worst case
`O(R * L)`; with `R ≤ 64` and `L ≤ 64`, the bound is 4,096 comparisons. Fact assembly
dominates in practice (`O(days × employees)` for coverage).

### 4.8 Canonical serialisation and hashing

- Canonical JSON: UTF-8, keys sorted, separators `,` and `:`, no insignificant whitespace,
  no trailing newline in the hashed bytes.
- Decimal values are serialised as strings in the canonical policy/facts payload to avoid
  binary float drift.
- `SHA-256` over the canonical bytes. The policy content hash is stored with the immutable
  policy version; the facts hash is stored in the trace.
- The hash is over the **logical** payload, not over the YAML formatting. Comments and key
  order in the YAML do not change the hash.

---

## 5. Policy document schema

### 5.1 Top-level fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `policy_id` | string | yes | `leave_approval` |
| `version` | int | yes | monotonic per policy_id, starting at 1 |
| `name` | string | yes | human label |
| `description` | string | no | purpose |
| `status` | enum | yes | `active`, `fixture`, `retired` |
| `effective_from` | date | yes | inclusive |
| `effective_to` | date null | yes | exclusive; null = open |
| `owner_role` | enum | yes | `director` |
| `scope` | object | yes | `absence_types`, `org_unit` (subtree or `*`) |
| `facts_used` | list<string> | yes | closed fact set checked by `G_FACTS_COMPLETE` |
| `constants` | object | yes | threshold values; see §5.3 |
| `rules` | list | yes | ordered rule catalog; see §5.2 |
| `metadata` | object | no | source IDs, `verify`, `pending_reform` |
| `content_hash` | string | computed | SHA-256 of the canonical policy payload |

### 5.2 Rule fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `id` | string | yes | stable rule id, unique within the version |
| `priority` | int | yes | 0..999, unique; ascending evaluation |
| `when` | AST | yes | typed condition |
| `outcome` | enum | yes | §6.1 |
| `reason_code` | string | yes | stable code from `03_POLICIES.yaml` |
| `alternatives_when` | AST null | no | attach alternatives when this condition is true |
| `alternatives_required` | bool | no | force alternatives for this outcome (e.g. balance reject) |
| `document_gate` | bool | no | documents must be present before the outcome |
| `required_documents` | list<string> | no | document type keys |
| `statutory_guarantee` | bool | no | informational; unpaid parental guarantee |
| `enabled` | bool | no | default true; false = skipped and recorded |
| `tags` | list<string> | no | AC/task traceability |

### 5.3 Constants (v1, exact)

From `03_POLICIES.yaml > approval_policy_v1.constants`:

- `auto_approve_max_charged_days: 3`
- `annual_min_days: 28`
- `annual_prorate_by_fte: false`
- `annual_split_min_longest_part_days: 14`
- `annual_first_year_after_months: 6`
- `unpaid_manager_max_calendar_days: 14`
- `unpaid_max_calendar_days: 120`
- `time_off_auto_approve_max_hours: 8`
- `time_off_quota_hours_per_year: 16`
- `sick_employer_first_calendar_days_per_episode: 5`
- `sick_employer_max_calendar_days_per_year: 15`
- `veto_window_hours: 24`
- `alternatives_count: 3`, `alternatives_min: 1`

These are policy constants, not facts. Changing one requires a new policy version.

### 5.4 Rule catalog v1 (exact IDs and order)

The conditions are in `config/policies/leave_approval_v1.yaml`; the following table fixes the
identity and order. First match wins.

| Priority | Rule ID | Outcome | Reason code | Applies to | Alternatives |
|---:|---|---|---|---|---|
| 90 | `sick_documents` | `needs_documents` | `DOCUMENTS_REQUIRED` | sick | no |
| 100 | `sick_record` | `record_only` | `SICK_NO_APPROVAL` | sick | no |
| 200 | `annual_first_year` | `reject` | `FIRST_YEAR_NOT_ELIGIBLE` | annual | no |
| 210 | `annual_split_part` | `reject` | `SPLIT_PART_MIN_14` | annual | no |
| 300 | `unpaid_over_limit` | `reject` | `UNPAID_LIMIT_EXCEEDED` | unpaid | no |
| 400 | `maternity_documents` | `needs_documents` | `DOCUMENTS_REQUIRED` | maternity | no |
| 410 | `parental_documents` | `needs_documents` | `DOCUMENTS_REQUIRED` | parental_paid, parental_unpaid | no |
| 420 | `maternity_entitlement` | `reject` | `MATERNITY_EXCEEDS_ENTITLEMENT` | maternity | no |
| 430 | `maternity_route` | `require_director` | `MATERNITY_ORDER` | maternity | no |
| 440 | `parental_age_limit` | `reject` | `PARENTAL_AGE_LIMIT` | parental_paid, parental_unpaid | no |
| 450 | `parental_route` | `require_director` | `PARENTAL_ORDER` | parental_paid, parental_unpaid | no |
| 500 | `unpaid_parental_guarantee` | `require_manager` | `UNPAID_PARENTAL_GUARANTEE` | unpaid | when conflict |
| 510 | `unpaid_director` | `require_director` | `UNPAID_LONG` | unpaid | when conflict |
| 520 | `unpaid_manager` | `require_manager` | `UNPAID_CONSENT` | unpaid | when conflict |
| 680 | `balance` | `reject` | `BALANCE_INSUFFICIENT` | annual, time_off | required |
| 700 | `conflict_blackout` | `require_manager` | `BLACKOUT_CONFLICT` | annual, time_off | required |
| 710 | `conflict_coverage` | `require_manager` | `COVERAGE_CONFLICT` | annual, time_off | required |
| 720 | `conflict_notice` | `require_manager` | `NOTICE_SHORTFALL` | annual, time_off | required |
| 730 | `conflict_schedule` | `require_manager` | `SCHEDULE_CONFLICT` | annual, time_off | required |
| 740 | `retroactive` | `require_manager` | `RETROACTIVE_REQUEST` | annual, time_off | required |
| 900 | `annual_auto` | `auto_approve` | `AUTO_APPROVED_ANNUAL` | annual | no |
| 910 | `annual_manager` | `require_manager` | `ANNUAL_REQUIRES_MANAGER` | annual | when conflict |
| 920 | `time_off_auto` | `auto_approve` | `AUTO_APPROVED_TIME_OFF` | time_off | no |
| 930 | `time_off_manager` | `require_manager` | `TIME_OFF_REQUIRES_MANAGER` | time_off | when conflict |
| 999 | `fallback` | `require_manager` | `FALLBACK_MANAGER` | all absence types | when conflict |

Notes:

- `sick_documents` (90) is a document gate, not an approval: it emits `needs_documents` with no
  Approval row. `sick_record` (100) fires only after the certificate is present and is the
  only rule that emits `record_only`.
- `unpaid_director` fires for unpaid leave **over 14 calendar days**; `unpaid_manager` covers
  1..14. The parental-guarantee rule 500 runs first for eligible parents.
- `balance` is a **reject**, not a manager route. Alternatives are required because the engine
  can propose a shorter balanced window (`14_AVAILABILITY.md` §9.4).
- `conflict_schedule` covers schedule/FTE/capacity incompatibility, not same-employee
  overlap. Overlap is rejected earlier by `E2_DOMAIN_VALIDATE`.
- `annual_auto` requires `first_year_eligible`, `split_plan_valid`, `balance.covers_request`,
  `coverage.ok`, `blackout.active=false`, `notice.satisfied`, `schedule.compatible`,
  `is_retroactive=false`, and `charged_amount <= 3`.
- `fallback` uses an `in` leaf over all absence types; there is no `always` node.

### 5.5 Policy versions and the 2028 fixture

| Policy version | `effective_from` | Status | Annual entitlement | Unit | Split rule 210 |
|---|---|---|---|---|---|
| `leave_approval@1` | 2026-01-01 | active | 28 | calendar_days | 14 calendar days |
| `leave_approval@2` | 2028-01-01 | fixture (AC-15) | 22 | working_days | disabled (`null`, verify) |

`v2` inherits all v1 rules unchanged; only the entitlement/unit changes and rule 210 is
disabled because the brief does not specify the 2028 split rule. `v2` is a synthetic
effective-dating fixture, not a legal prediction, and is not applied in 2026.

---

## 6. Outcomes, statuses, and guards

### 6.1 Declared outcomes

| Outcome | Request status | Auto-materialise | Veto eligible | Required role |
|---|---|---|---|---|
| `auto_approve` | `auto_approved` | yes | yes | `none` |
| `require_manager` | `pending_manager` | no | no | `manager` |
| `require_director` | `pending_director` | no | no | `director` |
| `require_owner` | `pending_director` | no | no | `owner` |
| `needs_documents` | `needs_doc` | no | no | `none` |
| `record_only` | `recorded` | yes | no | `none` |
| `reject` | `rejected` | no | no | `none` |

`require_owner` maps to `pending_director` because the canonical status set has no
`pending_owner`; the Approval row carries `required_role=owner`. This is a deliberate
mapping, flagged for the lead.

### 6.2 Invariants

- The policy never emits `approved`. A human decision moves `pending_*` to `approved`; the
  materialisation step then moves it to `materialized`.
- `auto_approve` materialises the absence and reserves balance immediately (AC-02); the veto
  window can reverse it.
- `record_only` is allowed only for sick; it materialises the absence and emits a coverage
  alert if `coverage.ok=false`.
- `needs_documents` is used for sick (rule 90) and for maternity/parental (rules 400/410).
  For sick it gates the recorded state; it never creates an Approval row.
- `reject` is terminal unless a new request is created.

### 6.3 Guards (pre/post rules)

| Guard | Stage | Check | Failure |
|---|---|---|---|
| `G_POLICY_VERSION` | before rules | exactly one effective version | `reject` / `POLICY_VERSION_NOT_FOUND` |
| `G_FACTS_COMPLETE` | before rules | every fact declared by the policy is present and type-correct | `require_manager` / `EVALUATION_ERROR` |
| `G_SOD` | before rules | `approval.is_self=false` and a non-self approver exists | `reject` / `NO_NON_SELF_APPROVER` |
| `G_DELEGATION` | before rules | delegation effective, in scope, depth ≤2 | fallback chain / `DELEGATION_FALLBACK` |
| `G_OUTCOME` | after rules | outcome declared and maps to a status | `require_manager` / `EVALUATION_ERROR` |

### 6.4 Fail-closed behavior

- Missing fact, type mismatch, null in comparison, unknown operator, invalid AST, or evaluator
  timeout: `require_manager`, reason `EVALUATION_ERROR`, `matched_rule_id=null`,
  `auto_approve=false`.
- No effective policy version or ambiguous version: `reject`,
  `POLICY_VERSION_NOT_FOUND`, `matched_rule_id=null`. No version means no policy identity, so
  the request is rejected with a request-level policy-version error and no `DecisionTrace` is
  written; the error code is the stable `POLICY_VERSION_NOT_FOUND`/`POLICY_VERSION_AMBIGUOUS`.
- No non-self approver: `reject`, `NO_NON_SELF_APPROVER`, `matched_rule_id=null`.
- `auto_approve` is never the error outcome.

---

## 7. Evaluation pipeline

The pipeline is exactly the W1 `evaluation_pipeline` steps E1..E10. Each step is pure until
E10; all writes happen in one unit of work.

### 7.1 E1 — Normalise

- Resolve the canonical absence type and subtype.
- Normalise dates to `Europe/Chisinau` local dates.
- Determine `request.charged_unit` from the absence type and policy version:
  - annual v1: `calendar_days`; annual v2: `working_days`;
  - sick, maternity, parental, unpaid: `calendar_days`;
  - time_off: `hours`.
- Compute `request.calendar_days`, `request.working_days`, and `request.hours` where the
  type makes them meaningful; leave the others null.
- Compute `request.is_retroactive = submitted_at.date() > starts_on`.
- Failure: `VALIDATION_ERROR`, reject before policy evaluation.

### 7.2 E2 — Domain validate

- Absence type is canonical.
- `starts_on <= ends_on`; charged amount > 0.
- No overlap with an existing planned/active/completed absence of the same employee
  (`OVERLAP_EXISTING_ABSENCE`).
- Employee status is `active` or `on_leave`; `leaving` cannot create a new request;
  `terminated`/`alumni` rejected.
- The request fits the absence type's maximum duration or document shape (unpaid ≤120,
  maternity variant, parental age) where that is a domain invariant rather than a policy
  rule.
- Failure: `VALIDATION_ERROR`, reject with `matched_rule_id=null`.

### 7.3 E3 — Policy version

Select by `request.submitted_at` in `Europe/Chisinau` (§11). Exactly one version must match
the policy scope. Failure: `G_POLICY_VERSION`.

### 7.4 E4 — Approval resolver

Run the SoD/delegation resolver (§8) before rules. It produces the approval facts.
`approval.is_self` must be false. If no non-self approver exists, `G_SOD` rejects. The
resolver also builds the full non-self chain used by the outcome mapper.

### 7.5 E5 — Assemble facts

Facts are assembled in a fixed order so the snapshot is reproducible:

1. `request.*` (from E1)
2. `requester.*` (employee, contract, org unit)
3. `schedule.*` (schedule resolution, FTE, capacity)
4. `calendar.*` (holiday count/dates)
5. `balance.*` (bucket, remaining, covers, shortfall)
6. `annual.*` (gate, parts, split, entitlement)
7. `sick.*` (episode, prior employer days, cap, split)
8. `coverage.*` (from `14_AVAILABILITY.md` §7)
9. `blackout.*`
10. `document.*`
11. `notice.*`
12. `maternity.*`, `parental.*`, `unpaid.*`
13. `delegation.*`, `approval.*`
14. `policy.version`, `policy.effective_from`

A fact is computed once. If a calculator cannot compute a fact because required input is
missing, the fact is absent (not defaulted) and `G_FACTS_COMPLETE` fails closed.

### 7.6 E6 — Guards

Run `G_POLICY_VERSION`, `G_FACTS_COMPLETE`, `G_SOD`, `G_DELEGATION` before rules. A guard
failure produces a trace with `matched_rule_id=null` and the declared reason, except
`G_POLICY_VERSION`: with no effective version there is no policy identity to record, so it is
a request-level policy-version rejection without a trace (§6.4).

### 7.7 E7 — Rules

- Sort rules by `priority` ascending; duplicate priorities are a validation error.
- Skip `enabled=false` rules and record them as skipped.
- Evaluate `when`; first true rule wins.
- Record every evaluated rule with `rule_id`, `priority`, `matched`, `nodes_evaluated`, and
  `error` (if any).
- If no rule matches (should be impossible because of fallback 999), fail closed to
  `require_manager` / `EVALUATION_ERROR`.

### 7.8 E8 — Outcome and alternatives

- Map the outcome to the canonical request status (§6.1).
- If the outcome is `require_manager`, `require_director`, `require_owner`, `reject`, or
  `needs_documents`, and (`alternatives_required` or `alternatives_when` is true), generate
  up to 3 alternatives using `14_AVAILABILITY.md` §9.
- Alternatives are attached to the trace and to the UI payload; they do not change the
  outcome.

### 7.9 E9 — Trace

Canonicalise facts, compute `facts_hash`, build the trace, persist it with the request status,
approval rows, absence, balance reservation, and outbox event in one transaction.

### 7.10 E10 — Effects

- Set request status.
- Create/update Approval rows for the required role; create **no** Approval row for
  `needs_documents` or `record_only`.
- Materialise the absence when the outcome auto-materialises (auto, record-only).
- Reserve/consume balance for annual/time_off.
- Generate the order draft (ordin) for an approved/auto-approved absence; the draft is not
  signed by the engine.
- Update the company calendar projection.
- Notify the manager (including the veto window for auto-approve) and the requester.
- Write the audit entry.
- Emit events: `request.submitted`, `policy.evaluated`, `request.auto_approved`,
  `request.needs_documents`, `request.rejected`, `request.pending_approval`,
  `absence.recorded`, `absence.materialized`, `coverage.alert`.
- On veto: `request.vetoed`.

### 7.11 Idempotency

- Engine key: `request_id + policy_id + policy_version`.
- Replay returns the stored trace and outcome without re-evaluating side effects.
- A different payload under the same key returns `409 CONFLICT` (API-level).
- Human decisions are idempotent by `approval_id + decision`.

### 7.12 Complexity

`O(F + R * L + A)` where `F` is fact assembly (dominated by coverage
`O(days × employees)`), `R ≤ 64` rules, `L ≤ 64` leaves, and `A` is alternatives generation.
The rule evaluation itself is at most 4,096 comparisons.

---

## 8. SoD, delegation, and approver resolution

### 8.1 Purpose

The resolver runs before policy rules (`E4`) and produces a non-self approval chain. It
implements the brief's SoD rules; it is not a policy rule. If it cannot find a non-self
approver, the request fails closed.

### 8.2 Inputs

- requester employee ID, role, org unit, manager ID, direct reports;
- absence type and requested dates;
- policy scope;
- delegation rules effective on the decision date;
- user account status (`active`, `disabled`);
- approver absences covering the decision date;
- fallback chain configuration.

### 8.3 Resolution order (W1 exact)

1. `explicit_delegation` — an effective DelegationRule for the approver, role, org unit, and
   absence type. It substitutes an unavailable or absent approver; an available approver
   decides directly (§8.6). Two effective delegations to different targets are ambiguous and
   are rejected as `DELEGATION_AMBIGUOUS`.
2. `manager_of_requester` — the requester's direct manager.
3. `manager_manager` — the manager's manager.
4. `director` — the company director.
5. `owner` — the owner.

`max_depth = 2` delegation hops. The chain is deduplicated and self is skipped.

### 8.4 Rules

| Rule ID | Rule |
|---|---|
| `R_SOD_SELF` | the requester is never the approver; skip self and continue |
| `R_SOD_MANAGER` | a manager cannot approve their own request; route to manager.manager, then director, then owner |
| `R_SOD_HR` | an HR request routes to the director |
| `R_SOD_DIRECTOR` | a director request routes to the owner |
| `R_DELEGATION` | an explicit effective delegation wins over the fallback chain |
| `R_INACTIVE` | a disabled or absent approver is replaced by the delegate or the next fallback |
| `R_NO_SELF_DELEGATION` | a delegate may not be the requester; skip to the next link |
| `R_DEPTH` | at most two delegation hops; beyond that use the fallback chain |
| `R_AUDIT` | every delegation/fallback records rule id, from, to, effective dates, reason |

### 8.5 Output facts

- `approval.required_role` — default role from the requester's position: `manager` for a
  regular employee, `director` for HR, `owner` for director; `none` for auto/record-only.
- `approval.chain` — ordered non-self approver employee IDs.
- `approval.current_approver_id` — first eligible approver; null for auto/record-only.
- `approval.resolved_by` — `direct`, `delegation`, or `fallback`.
- `approval.is_self` — always false after the resolver; a true value is a guard failure.
- `delegation.active`, `delegation.to_employee_id`, `delegation.depth`.

The final decision level comes from the policy outcome (`require_manager`,
`require_director`, `require_owner`). The outcome mapper walks the chain to that level after
rules; it never bypasses `G_SOD`.

### 8.6 Algorithm

```text
resolve(requester, type, date):
    chain = []
    depth = 0
    add manager_of(requester) if exists and != requester
    add manager_of(manager) if exists and != requester
    add director if exists and != requester
    add owner if exists and != requester
    # explicit delegation wins at each link
    for link in chain:
        if inactive(link) or on_leave(link, date):
            target = effective_delegation(link, type, date)
            if target and target != requester and depth < 2:
                link = target; resolved_by = delegation
            else:
                continue
        if link == requester: continue
        chain.append(link)
    if chain is empty:
        guard_fail(NO_NON_SELF_APPROVER)
    return facts
```

### 8.7 Golden vectors

| Case | Requester | Expected chain | Resolved by |
|---|---|---|---|
| Regular employee | EMP-0005 | [EMP-0004, EMP-0001, owner] | direct |
| Manager's own request | EMP-0004 | [EMP-0001, owner] | direct |
| Director's own request | EMP-0001 | [owner] | direct |
| HR's own request | EMP-0002 | [EMP-0001, owner] | direct |
| Manager absent, delegation to director | EMP-0005 | [EMP-0001, owner] | delegation |
| Director disabled | EMP-0005 | [EMP-0004, owner] | fallback |
| No non-self approver | owner | [] | reject `NO_NON_SELF_APPROVER` |

The demo anchor: HR (EMP-0002) is on maternity leave and disabled; her rights are delegated
to the director. The resolver must produce a non-self chain and the trace must show
`resolved_by=delegation` or `fallback`.

`approval.chain` entries are actor IDs: employee IDs for employees, and the owner user ID for
the owner chain link. W2's seed has an owner user without an employee row. The engine must not
invent an employee row for the owner; the trace records the owner actor ID and
`required_role=owner`. This is flagged for the lead because the fact is typed as
`list<string>`, not `list<employee_id>`.

### 8.8 Complexity

`O(C + D)` where `C` is the chain length (≤5) and `D` is the number of effective delegation
rules for the links. Self/cycle checks are O(C). No recursive traversal beyond the fixed
chain.

---

## 9. DecisionTrace

### 9.1 Requirements

- Immutable and append-only.
- Contains the policy identity/version, evaluator version, evaluated-at instant, actor,
  correlation ID, facts snapshot, facts hash, rules evaluated, matched rule, outcome,
  request status, reason code, required role, approver selector, alternatives, error, veto.
- Contains no secrets, no diagnosis, no document content, no other employees' personal data
  beyond aggregate coverage.
- Reproduces the outcome from the frozen facts and policy version (AC-10).

### 9.2 Field contract (W1 exact)

| Field | Type | Meaning |
|---|---|---|
| `trace_id` | UUID | stable trace id |
| `request_id` | UUID | request |
| `policy_id` | string | `leave_approval` |
| `policy_version` | int | selected version |
| `policy_effective_from` | date | selected version start |
| `evaluator_version` | string | e.g. `policy-engine/1.0.0` |
| `evaluated_at` | timestamp | instant captured once from the clock |
| `actor_id` | string | user or agent actor |
| `correlation_id` | string | request/trace correlation |
| `facts_snapshot` | array | typed facts |
| `facts_hash` | string | SHA-256 of canonical facts |
| `rules_evaluated` | array | ordered rule results |
| `matched_rule_id` | string null | fully qualified `leave_approval@<v>:<rule>`; null only for guard rejection |
| `outcome` | enum | §6.1 |
| `request_status` | enum | canonical request status |
| `reason_code` | string | stable code |
| `projections` | object | derived views for AC assertions: `is_self_approval` (from `approval.is_self`), `policy_version` (from `policy.version`), `facts_snapshot_hash` (from `facts_hash`) |
| `required_role` | enum | `none, manager, director, owner` |
| `approver_selector` | object | chain/current/resolved_by/delegation |
| `alternatives` | object | policy, complete, items |
| `error` | object null | fail-closed details |
| `veto` | object | eligibility/window/state |

### 9.3 JSON Schema (draft 2020-12)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://staffloop.local/spec/decision-trace-1.0.json",
  "title": "StaffLoop DecisionTrace v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "trace_id", "request_id", "policy_id", "policy_version", "policy_effective_from",
    "evaluator_version", "evaluated_at", "actor_id", "correlation_id", "facts_snapshot",
    "facts_hash", "rules_evaluated", "matched_rule_id", "outcome", "request_status",
    "reason_code", "projections", "required_role", "approver_selector", "alternatives",
    "error", "veto"
  ],
  "properties": {
    "trace_id": { "type": "string", "format": "uuid" },
    "request_id": { "type": "string", "format": "uuid" },
    "policy_id": { "type": "string", "const": "leave_approval" },
    "policy_version": { "type": "integer", "minimum": 1 },
    "policy_effective_from": { "type": "string", "format": "date" },
    "evaluator_version": { "type": "string", "pattern": "^policy-engine/[0-9]+\\.[0-9]+\\.[0-9]+$" },
    "evaluated_at": { "type": "string", "format": "date-time" },
    "actor_id": { "type": "string" },
    "correlation_id": { "type": "string" },
    "facts_snapshot": {
      "type": "array",
      "items": { "$ref": "#/$defs/fact" }
    },
    "facts_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
    "rules_evaluated": {
      "type": "array",
      "items": { "$ref": "#/$defs/rule_eval" }
    },
    "matched_rule_id": { "type": ["string", "null"] },
    "outcome": {
      "type": "string",
      "enum": ["auto_approve", "require_manager", "require_director", "require_owner", "needs_documents", "record_only", "reject"]
    },
    "request_status": {
      "type": "string",
      "enum": ["auto_approved", "pending_manager", "pending_director", "needs_doc", "recorded", "rejected"]
    },
    "reason_code": { "type": "string" },
    "projections": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "is_self_approval": { "type": "boolean" },
        "policy_version": { "type": "integer", "minimum": 1 },
        "facts_snapshot_hash": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
      }
    },
    "required_role": { "type": "string", "enum": ["none", "manager", "director", "owner"] },
    "approver_selector": { "$ref": "#/$defs/approver_selector" },
    "alternatives": { "$ref": "#/$defs/alternatives" },
    "error": {
      "oneOf": [
        { "type": "null" },
        { "$ref": "#/$defs/error" }
      ]
    },
    "veto": { "$ref": "#/$defs/veto" }
  },
  "$defs": {
    "fact": {
      "type": "object",
      "additionalProperties": false,
      "required": ["fact", "value", "type", "unit", "source"],
      "properties": {
        "fact": { "type": "string" },
        "value": {
          "anyOf": [
            { "type": "string" },
            { "type": "number" },
            { "type": "boolean" },
            { "type": "null" },
            { "type": "array", "items": { "anyOf": [{ "type": "string" }, { "type": "number" }, { "type": "boolean" }] } },
            {
              "type": "object",
              "additionalProperties": {
                "anyOf": [{ "type": "string" }, { "type": "number" }]
              }
            }
          ]
        },
        "type": {
          "type": "string",
          "enum": ["bool", "int", "decimal", "string", "enum", "date", "timestamp", "list<string>", "list<date>", "object"]
        },
        "unit": { "type": ["string", "null"] },
        "source": { "type": "string" }
      }
    },
    "rule_eval": {
      "type": "object",
      "additionalProperties": false,
      "required": ["rule_id", "priority", "matched", "nodes_evaluated"],
      "properties": {
        "rule_id": { "type": "string" },
        "priority": { "type": "integer" },
        "matched": { "type": "boolean" },
        "nodes_evaluated": { "type": "integer", "minimum": 0 },
        "skipped": { "type": "boolean" },
        "error": { "type": ["string", "null"] }
      }
    },
    "approver_selector": {
      "type": "object",
      "additionalProperties": false,
      "required": ["required_role", "current_approver_id", "chain", "resolved_by", "delegation"],
      "properties": {
        "required_role": { "type": "string", "enum": ["none", "manager", "director", "owner"] },
        "current_approver_id": { "type": ["string", "null"] },
        "chain": { "type": "array", "items": { "type": "string" } },
        "resolved_by": { "type": "string", "enum": ["direct", "delegation", "fallback"] },
        "delegation": {
          "type": "object",
          "additionalProperties": false,
          "required": ["active", "to_employee_id", "depth"],
          "properties": {
            "active": { "type": "boolean" },
            "to_employee_id": { "type": ["string", "null"] },
            "depth": { "type": "integer", "minimum": 0, "maximum": 2 }
          }
        }
      }
    },
    "alternatives": {
      "type": "object",
      "additionalProperties": false,
      "required": ["policy", "complete", "items"],
      "properties": {
        "policy": { "type": "string" },
        "complete": { "type": "boolean" },
        "reason_code": { "type": ["string", "null"] },
        "items": {
          "type": "array",
          "maxItems": 3,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": ["alternative_id", "start_on", "end_on", "charged_amount", "charged_unit", "coverage_slack", "balance_impact", "distance_days", "rank", "reason_code"],
            "properties": {
              "alternative_id": { "type": "string" },
              "start_on": { "type": "string", "format": "date" },
              "end_on": { "type": "string", "format": "date" },
              "charged_amount": { "type": "string" },
              "charged_unit": { "type": "string", "enum": ["calendar_days", "working_days", "hours"] },
              "coverage_slack": { "type": "integer" },
              "balance_impact": { "type": "string" },
              "distance_days": { "type": "integer" },
              "rank": { "type": "integer", "minimum": 1, "maximum": 3 },
              "reason_code": { "type": "string" },
              "shortened": { "type": "boolean" }
            }
          }
        }
      }
    },
    "error": {
      "type": "object",
      "additionalProperties": false,
      "required": ["code", "message"],
      "properties": {
        "code": { "type": "string" },
        "message": { "type": "string" },
        "fact": { "type": ["string", "null"] },
        "rule_id": { "type": ["string", "null"] }
      }
    },
    "veto": {
      "type": "object",
      "additionalProperties": false,
      "required": ["eligible", "window_hours", "veto_until", "state", "vetoed_by", "reason"],
      "properties": {
        "eligible": { "type": "boolean" },
        "window_hours": { "type": "integer", "minimum": 0, "maximum": 72 },
        "veto_until": { "type": ["string", "null"], "format": "date-time" },
        "state": { "type": "string", "enum": ["not_eligible", "open", "closed", "vetoed"] },
        "vetoed_by": { "type": ["string", "null"] },
        "reason": { "type": ["string", "null"] }
      }
    }
  }
}
```

### 9.4 Canonicalisation and hashing

- `facts_snapshot` is sorted by `fact` ID before hashing.
- Decimal values are plain decimal strings with trailing zeros removed (`3`, `3.5`, `14`),
  so the canonical bytes do not depend on a scale. The §9.5 golden `facts_hash` is the
  tie-breaker: it reproduces only this representation; the earlier "scale 4" wording is
  superseded.
- `facts_hash = SHA-256(canonical_json(facts_snapshot))` with UTF-8 bytes.
- The trace itself is stored as JSONB; the hash is over the facts only, so a historical trace
  can be replayed even if the storage representation changes.
- The policy content hash is stored on the immutable `ApprovalPolicy` row; a replay loads the
  content by `policy_id + version`, not by current active version.

### 9.5 Worked trace example (fixture)

This example uses `TEST-POLICY-1` (a two-rule fixture: `annual_auto` and `fallback`) so the
fact snapshot is small. Production traces use the full `leave_approval@1` fact set.

```json
{
  "trace_id": "11111111-1111-4111-8111-111111111111",
  "request_id": "22222222-2222-4222-8222-222222222222",
  "policy_id": "leave_approval",
  "policy_version": 1,
  "policy_effective_from": "2026-01-01",
  "evaluator_version": "policy-engine/1.0.0",
  "evaluated_at": "2026-03-02T10:00:00+02:00",
  "actor_id": "EMP-0005",
  "correlation_id": "req-2026-03-02-0001",
  "facts_snapshot": [
    { "fact": "annual.first_year_eligible", "value": true, "type": "bool", "unit": null, "source": "computed" },
    { "fact": "annual.split_plan_valid", "value": true, "type": "bool", "unit": null, "source": "computed" },
    { "fact": "balance.covers_request", "value": true, "type": "bool", "unit": null, "source": "computed" },
    { "fact": "blackout.active", "value": false, "type": "bool", "unit": null, "source": "blackout" },
    { "fact": "coverage.ok", "value": true, "type": "bool", "unit": null, "source": "coverage" },
    { "fact": "notice.satisfied", "value": true, "type": "bool", "unit": null, "source": "computed" },
    { "fact": "request.absence_type", "value": "annual", "type": "enum", "unit": null, "source": "request" },
    { "fact": "request.charged_amount", "value": "3", "type": "decimal", "unit": "calendar_days", "source": "request" },
    { "fact": "request.charged_unit", "value": "calendar_days", "type": "enum", "unit": null, "source": "request" },
    { "fact": "request.is_retroactive", "value": false, "type": "bool", "unit": null, "source": "computed" },
    { "fact": "schedule.compatible", "value": true, "type": "bool", "unit": null, "source": "computed" }
  ],
  "facts_hash": "7ba88496f856f233dbb80acb9b05230ab32155896003cb3d1825dc01dcceac10",
  "rules_evaluated": [
    { "rule_id": "leave_approval@1:annual_auto", "priority": 900, "matched": true, "nodes_evaluated": 11 }
  ],
  "matched_rule_id": "leave_approval@1:annual_auto",
  "outcome": "auto_approve",
  "request_status": "auto_approved",
  "reason_code": "AUTO_APPROVED_ANNUAL",
  "projections": {
    "is_self_approval": false,
    "policy_version": 1,
    "facts_snapshot_hash": "7ba88496f856f233dbb80acb9b05230ab32155896003cb3d1825dc01dcceac10"
  },
  "required_role": "none",
  "approver_selector": {
    "required_role": "none",
    "current_approver_id": null,
    "chain": ["EMP-0004"],
    "resolved_by": "direct",
    "delegation": { "active": false, "to_employee_id": null, "depth": 0 }
  },
  "alternatives": {
    "policy": "same_weekday_start,strict_blackout,slack_then_distance",
    "complete": true,
    "items": []
  },
  "error": null,
  "veto": {
    "eligible": true,
    "window_hours": 24,
    "veto_until": "2026-03-03T10:00:00+02:00",
    "state": "open",
    "vetoed_by": null,
    "reason": null
  }
}
```

The `facts_hash` is real for the exact canonical snapshot above and is asserted by a golden
test. It is not a placeholder.

### 9.6 Replay (AC-10)

```text
replay(trace):
    policy = load_immutable_policy(trace.policy_id, trace.policy_version)
    if policy.effective_from != trace.policy_effective_from: error POLICY_MISMATCH
    if trace.evaluator_version != current_engine.version:
        if not compatibility(trace.evaluator_version): error REPLAY_ENGINE_MISMATCH
    facts = trace.facts_snapshot
    if sha256(canonical(facts)) != trace.facts_hash: error TRACE_TAMPERED
    result = evaluate_rules(policy.rules, facts)
    compare result.matched_rule_id, result.outcome, result.request_status with trace
    return REPLAY_OK or REPLAY_DIFF with the first differing field
```

- The replay never reads the current active policy, the current clock, or current employee
  data.
- Human decisions are appended as events, not replayed as policy evaluation.
- The audit hash chain covers the trace insert; tampering breaks the chain.
- AC-10 golden test: replay the §9.5 trace, get the same `annual_auto`/`auto_approve`, and
  verify `facts_hash`.

### 9.7 Trace size and retention

- Facts snapshot ≤72 facts; rules ≤64; alternatives ≤3.
- Facts snapshot ≤72 facts. The full trace payload must be ≤256 KiB; if exceeded, the
  request is rejected with `TRACE_TOO_LARGE` rather than truncated. The engine raises
  `TRACE_TOO_LARGE` at the trace boundary and the request use case (T06) maps it to the
  rejection.
- Traces are retained for the demo lifetime and are immutable; no PII cleanup is needed for
  synthetic data, but the same schema is PII-minimised.

---

## 10. Veto window

### 10.1 Purpose

`auto_approve` is a machine decision, but a manager or director may reverse it inside a short
window before the leave starts (AC-02). The veto is a human override, not a policy rule. It
never turns an automatic approval into an approval by the requester, and it never bypasses
SoD.

### 10.2 Configuration (W1 exact)

| Setting | Value |
|---|---|
| enabled | true |
| window_hours | 24 |
| eligible_roles | `manager`, `director` |
| eligible_statuses | `auto_approved`, `materialized` |
| not_after_start | true |
| reason_required | true |
| release_balance_reservation | true |
| status_on_veto | `vetoed` |
| audit | true |

The window is a policy constant, not a fact. Changing it creates a new policy version.

### 10.3 Timeline

```text
decided_at  = evaluation instant (UTC)
veto_until  = decided_at + window_hours
start_guard = starts_on at 00:00 Europe/Chisinau
```

The request is `auto_approved` and its absence is materialised immediately (AC-02). The
manager receives a notification with the veto action. The window is open while:

```text
now < veto_until
and now < start_guard
and request.status in {auto_approved, materialized}
and actor.role in {manager, director}
and actor.employee_id != requester.employee_id
```

All comparisons use UTC instants. `now` comes from `Clock.now()`; the engine never reads the
system clock. Checks are evaluated in order: status/role/self, then `veto_until`, then
`start_guard`; the first failure code wins. At exactly `veto_until` the window is closed
(`VETO_WINDOW_CLOSED`). At exactly `start_guard` the request has started; a veto is closed
(`VETO_AFTER_START`) and a normal cancellation path applies instead.

### 10.4 Authorization and SoD

- The actor must be the assigned manager/director or their effective delegate. The owner has no
  veto in v1 unless a future policy version adds it.
- The requester can never veto their own request (`VETO_NOT_AUTHORIZED`).
- A delegate must be within the delegated scope; a delegation cannot widen the veto right.
- The reason is required and stored in the audit entry; it is not used for policy evaluation.
- The veto records `actor_id`, `role`, `reason`, `decided_at`, `veto_until`, and the request
  version.

### 10.5 Effects

Within one unit of work:

1. request status → `vetoed` (terminal for this request);
2. absence → `cancelled` (if materialised);
3. balance reservation released; annual/time_off balance restored to the pre-request value;
4. order draft → `voided`; no signed order is generated;
5. provisional payroll mapping removed or marked `reversal` for the export;
6. `request.vetoed` event + audit entry appended;
7. the original `DecisionTrace` is not rewritten; a new trace event records the veto.

The employee and manager receive a notification. The request cannot be re-approved in place;
the employee creates a new request.

### 10.6 Races and idempotency

- The veto uses optimistic locking on `requests.version`. The materialiser/scheduler and the
  veto both check the status and version; exactly one wins.
- If the materialiser runs first, the request is `materialized`; the veto is still allowed
  inside the window and reverses it.
- If the veto runs first, the materialiser must not materialise; it sees `vetoed` and exits.
- A duplicate veto by the same actor with the same reason returns `200` with the existing
  veto (idempotent). A different reason after a veto returns
  `409 VETO_ALREADY_RECORDED`.
- A veto after the window or after the start returns `409` with the stable code; it never
  silently succeeds.

### 10.7 Golden vectors

| Case | `decided_at` | `now` | `starts_on` | Result |
|---|---|---|---|---|
| inside window | 2026-03-02T10:00+02:00 | 2026-03-03T09:59:59+02:00 | 2026-03-10 | allowed |
| boundary | 2026-03-02T10:00+02:00 | 2026-03-03T10:00:00+02:00 | 2026-03-10 | `VETO_WINDOW_CLOSED` |
| after start | 2026-03-09T10:00+02:00 | 2026-03-10T00:00:00+02:00 | 2026-03-10 | `VETO_AFTER_START` |
| unauthorized role | 2026-03-02T10:00+02:00 | 2026-03-02T11:00+02:00 | 2026-03-10 | `VETO_NOT_AUTHORIZED` |
| self-veto | 2026-03-02T10:00+02:00 | 2026-03-02T11:00+02:00 | 2026-03-10 | `VETO_NOT_AUTHORIZED` |
| duplicate | 2026-03-02T10:00+02:00 | 2026-03-02T11:00+02:00 | 2026-03-10 | idempotent 200 |

`veto_until` for the first row is `2026-03-03T10:00:00+02:00` (08:00Z). The boundary row is
exactly that instant and is closed.

### 10.8 Complexity

`O(1)` plus one optimistic-lock write; the balance release is a ledger append, not a scan.

---

## 11. Effective-dated policy versions

### 11.1 Semantics

- `effective_from` is inclusive; `effective_to` is exclusive; null = open.
- A later version shadows an open-ended earlier version from its `effective_from`; the
  earlier immutable row is not edited and remains loadable for replay. Explicit
  `effective_to` ranges of the same `policy_id` must not overlap. Gaps are allowed but a
  request in a gap is rejected with `POLICY_VERSION_NOT_FOUND`.
- `version` is monotonically increasing per `policy_id`.
- An activated version is immutable; a change creates a new version with a new
  `effective_from`. Content is stored with a SHA-256 hash.
- The trace stores `policy_id`, `policy_version`, and `policy_effective_from`.

### 11.2 Selection

```text
as_of = request.submitted_at in Europe/Chisinau
candidates = versions of policy_id where
    effective_from <= as_of and (effective_to is null or as_of < effective_to)
    and scope matches the request
if len(candidates) == 0: reject POLICY_VERSION_NOT_FOUND
# highest version of the same policy_id wins; an open-ended earlier version is shadowed
if two candidates share (policy_id, version): reject AMBIGUOUS
if candidates span different policy_ids:
    keep the most specific scope; equal specificity -> reject AMBIGUOUS
return the single remaining version
```

Scope matching:

- absence type must be in `scope.absence_types`;
- `scope.org_unit = "*"` or the requester's unit is in the subtree;
- if multiple policies match, the most specific scope wins; equal specificity with different
  `policy_id` is ambiguous and rejected.

### 11.3 v1 and v2

| Item | v1 | v2 fixture |
|---|---|---|
| Effective | 2026-01-01 | 2028-01-01 |
| Status | active | fixture |
| Annual entitlement | 28 calendar days | 22 working days |
| Annual unit | calendar_days | working_days |
| Split rule 210 | enabled (14 calendar days) | disabled (`null`, verify) |
| Other rules | as v1 | inherited unchanged |
| `prorate_by_fte` | false | false (part-time 2028 treatment not specified) |

### 11.4 AC-15 golden vectors

| Request | Submitted | Policy | Annual unit | Entitlement | Rule 210 |
|---|---|---|---|---|---|
| R-2027 | 2027-12-20T10:00+02:00 | v1 | calendar_days | 28 | enabled |
| R-2028 | 2028-01-02T10:00+02:00 | v2 | working_days | 22 | disabled |

- R-2027 annual 2027-12-27..2027-12-31 = 5 calendar days; trace `policy_version=1`.
- R-2028 annual 2028-01-10..2028-01-14 = 5 working days; trace `policy_version=2`,
  `annual.entitlement_days=22`, `annual_split_part` skipped (`enabled=false`).
- Replaying R-2027 uses v1 even after v2 is active; replaying R-2028 uses v2.
- No code change is required to switch versions; only data effective dates.
- The v2 fixture is not applied in 2026 and is not a legal prediction.

### 11.5 Complexity

Selecting a version is `O(V)` for `V` versions (≤8 in the demo); with an index on
`(policy_id, effective_from)` it is `O(log V)`.

---

## 12. Alternatives attachment and ranking

### 12.1 When alternatives are generated

`E8` generates alternatives when the outcome is `require_manager`, `require_director`,
`require_owner`, `reject`, or `needs_documents`, and either:

- the rule has `alternatives_required: true` (e.g. `680 balance`), or
- `alternatives_when` evaluates to true (coverage, blackout, notice, schedule, retroactive,
  long annual, long unpaid).

For `auto_approve` and `record_only`, no alternatives are generated.

### 12.2 Algorithm

The full algorithm, filters, same-weekday rule, strict blackout, same-leave-year constraint,
shortened balance windows, and complexity are in `SPEC/14_AVAILABILITY.md` §9. The engine
calls it with:

- `same_weekday_start = true`;
- `strict_blackout = true`;
- `same_leave_year = true`;
- `include_past = false` when `starts_on >= today`, otherwise `true` within the search
  horizon;
- `max_results = 3`;
- `require_equal_charge = true` except for the balance-shortfall variant.

### 12.3 Ranking (AC-03 exact)

1. `coverage_slack` descending (`present_staff - required_staff`, min over days);
2. `balance_impact` ascending (candidate charged amount);
3. `distance_days` ascending (absolute shift from requested start);
4. `same_weekday_start` preference (same ISO weekday first), then earlier start, earlier end;
5. stable `alternative_id` ascending.

This is not a weighted score. W1 aligned `03_POLICIES.yaml` and the config to this order on
2026-12-11.

### 12.4 Output contract

Each item: `alternative_id`, `start_on`, `end_on`, `charged_amount`, `charged_unit`,
`coverage_slack`, `balance_impact`, `distance_days`, `rank`, `reason_code`,
`shortened` (optional), `warnings` (optional).

### 12.5 Golden vectors

W2 seed (EMP-0005 annual 2026-07-20..28, 9 charged calendar days, today 2026-06-15):

| Rank | Start | End | Coverage slack | Balance impact | Distance | Reason |
|---|---|---|---|---|---|---|
| 1 | 2026-08-03 | 2026-08-11 | 0 | 9 | 14 | COVERAGE_CONFLICT |
| 2 | 2026-08-10 | 2026-08-18 | 0 | 9 | 21 | COVERAGE_CONFLICT |
| 3 | 2026-08-17 | 2026-08-25 | 0 | 9 | 28 | COVERAGE_CONFLICT |

`2026-09-07..09-15` is rejected by strict blackout (`BO-2026-AUDITPEAK`).
`2026-07-29..08-06` is rejected by the same-weekday filter. `complete=true`.

Independent fixture (E1 annual 2026-03-16..18, 3 days): top-3
2026-03-23..25, 2026-03-30..04-01, 2026-04-06..08, all with coverage slack 0.5 FTE / 1
headcount. See `14_AVAILABILITY.md` §9.9.

### 12.6 No-valid-alternative

If no candidate passes the filters, return `items: []`, `complete: false`, and
`alternatives.reason_code: NO_VALID_ALTERNATIVE` in the trace. The outcome is unchanged. The UI must not invent dates;
the manager can reject or ask HR.

---

## 13. Sick split calculator

### 13.1 Inputs

- `starts_on`, `ends_on` — inclusive calendar dates of the sick request;
- `employer_days_used` — map `calendar_year -> employer-paid sick days already used before
  this episode`; at minimum the start year is required;
- `cap_days = 15` per calendar year;
- `per_episode = 5` — the first five calendar days of the episode;
- optional confirmed worked days for payroll mapping (AC-04 assumption).

### 13.2 Algorithm (W1 exact, per-day year allocation)

```text
episode_dates = [starts_on .. ends_on]                 # inclusive
first_five = first 5 dates of episode_dates
used = copy(sick.employer_days_used_by_year)           # per calendar year
segments = []
for d in episode_dates:
    y = year(d)
    if d in first_five and used.get(y, 0) < 15:
        payer = employer
        used[y] = used.get(y, 0) + 1
    else:
        payer = cnas
    segments.append({date: d, year: y, payer: payer})
employer_days = count(segments where payer == employer)
cnas_days = count(segments where payer == cnas)
assert employer_days + cnas_days == len(episode_dates)
```

- `sick.episode_days = len(episode_dates)`
- `sick.episode_employer_days = employer_days`
- `sick.cnas_days = cnas_days`
- `sick.cap_days = 15`
- `sick.employer_days_used` = `sick.employer_days_used_by_year[start_year]` before the episode
  (the start-year projection); `sick.employer_days_used_by_year` is the full map and is kept in
  the trace/payroll detail for cross-year episodes
- The 5-day per-episode allowance is the **first five calendar dates** of the episode, even
  when the episode spans 31 December. The 15-day cap is checked **per day's calendar year**,
  so a Dec-Jan episode can be employer-paid in January after the December cap is exhausted.
  This is the AC-14 rule and is no longer an open question.

### 13.3 Episode definition

Tier-0: **one sick request is one episode**. Adjacent or overlapping requests are not merged.
Adjacent-request merging is `false`, `verify: true`, and tracked as OQ-LEGAL-05. A certificate
corresponds to one episode. The December-January allocation is fixed by §13.2, not by the
start-year attribution that earlier drafts assumed.

### 13.4 Documents and approval

- Rule `90 sick_documents` runs first: if the certificate is missing, the request is
  `needs_doc`; **no Approval row is created**. This is a document gate, not an approval.
- After the certificate is present, rule `100 sick_record` returns `record_only`; the
  request is `recorded` and the absence is materialised.
- `document.pending` is false under the corrected flow (`pending_after_record: false`).
- No approval is ever created for sick, in either `needs_doc` or `recorded`.
- Coverage alert after `absence.recorded` if `coverage.ok=false`; recipients manager/HR;
  aggregate only, no diagnosis.

### 13.5 Payroll mapping

- Components: `sick_employer` days and `sick_cnas` days, emitted per calendar year from the
  per-day segments. A Dec-Jan episode can produce two year rows.
- Actual pay codes are owned by `SPEC/16_DOCUMENTS.md`; money is out of scope.
- AC-04 assumption: if a day in the sick range is confirmed as worked in the timesheet, the
  payroll mapping uses salary for that day, not indemnity. This is a payroll-layer
  reclassification documented in the trace; it does not change the policy split facts or
  invent a new legal rule.
- The trace carries the per-day segment list (`date`, `year`, `payer`) so payroll can split
  correctly across the year boundary.

### 13.6 Golden vectors

| Episode | Prior employer days | Employer days | CNAS days | Note |
|---|---|---:|---:|---|
| 2026-03-02..03-08 (7) | 2026: 0 | 5 | 2 | first episode |
| 2026-05-04..05-15 (12) | 2026: 5 | 5 | 7 | second episode |
| 2026-07-06..07-13 (8) | 2026: 10 | 5 | 3 | third episode |
| 2026-09-07..09-10 (4) | 2026: 15 | 0 | 4 | cap exhausted |
| 2026-10-01..10-07 (7) | 2026: 13 | 2 | 5 | W1 example |
| 2026-10-08..10-14 (7) | 2026: 15 | 0 | 7 | W1 example |
| 2026-12-29..2027-01-02 (5) | 2026: 15, 2027: 0 | 2 | 3 | Dec 29-31 CNAS; Jan 1-2 employer |
| 2026-12-29..2027-01-02 (5) | 2026: 13, 2027: 0 | 4 | 1 | Dec 29-30 employer (2); Dec 31 CNAS; Jan 1-2 employer (2) |
| 2026-12-31..2027-01-04 (5) | 2026: 15, 2027: 0 | 4 | 1 | Dec 31 CNAS; Jan 1-4 employer |

The per-day split is deterministic and is asserted for both years, not just the start year.
The old single-formula `min(5, remaining_cap, episode_days)` is superseded by §13.2.

### 13.7 Complexity

`O(1)` for the split; `O(E)` if a per-day segment list is materialised for payroll (E =
episode days).

---

## 14. Annual accrual calculator

### 14.1 Inputs

- `hire_date`;
- `as_of` date (usually `request.starts_on` or `last_working_day`);
- the active `accrual_rules` row effective on `as_of` (`method=annual_grant`):
  `days_per_year`, `waiting_period_months`, `prorate_by_fte`; the seed mirrors the policy
  versions (28 calendar days in 2026, 22 working days in the inactive 2028 fixture);
- used and pending annual days from the per-year balance ledger.

### 14.2 Formula (W1 exact)

```text
completed_months = full months from hire_date to as_of
accrued_total = round_half_up(entitlement_days * completed_months / 12, 2)
available = max(0, accrued_total - used_days - pending_days)
first_year_eligible = completed_months >= waiting_period_months
```

- `completed_months` counts full calendar months; a partial month does not count. The
  day-of-month comparison clamps to the target month's last day: 31 January to 28 February
  is one full month, 31 January to 27 February is not.
- `entitlement_days` is the annual rate (28 or 22), not the cumulative balance.
- Do **not** sum monthly rounded 2.33 amounts: 12 × 2.33 = 27.96 would contradict the
  28-day entitlement. The cumulative formula yields 14.00 at 6 months and 28.00 at 12.
- `prorate_by_fte=false`: a 0.5 FTE employee accrues 28, not 14. If a later policy sets it
  true, multiply `entitlement_days` by FTE before the formula; flag as a new policy version.
- `available` is clamped at 0; the ledger may retain a negative audit value but
  `balance.shortfall_amount` is non-negative.
- The request/balance gate does not replace the per-year ledger with the cumulative result:
  `balance.remaining_amount = min(available, ledger.available_days)`. The ledger is the
  leave-year entitlement and applies SPEC/03's 12-completed-month cap; the cumulative
  `available` below remains the calculator/replay value.
- Tier-0 does not expire unused annual leave; carryover is `verify: true` (OQ-LEGAL-10)
  because the brief only locks compensation of all unused leave. If W1 adds expiry, the
  ledger applies it as a separate rule.

### 14.3 Leave year and split

- Leave year = calendar year for the `annual.parts_count` / split rule.
- `parts_count` counts annual requests in the same leave year with status
  `auto_approved`, `pending_manager`, `pending_director`, `approved`, or `materialized`,
  including the current request.
- `longest_part_days` is the maximum charged amount among those parts; null when none.
- `split_plan_valid = parts_count < 2 or longest_part_days >= 14` (calendar days v1). v2
  disables rule 210 because the 2028 split rule is unspecified.
- The first-year gate applies only to `annual`; sick, maternity, parental, unpaid, and
  time_off are not gated by the annual six-month rule.

### 14.4 2028 working-day basis

- v2 entitlement 22 working days; unit `working_days`.
- A separate balance bucket with `balance.unit=working_days`; never mix with a 2026
  calendar-day balance.
- Cutover between bases is not automatic. The AC-15 fixture uses a fresh 2028 ledger; a
  production migration would be a separate administrative decision, not an engine rule.
- `accrual_rules.is_active=false` keeps the 2028 row out of the 2026 gate; activation is an
  administrative decision, not an automatic cutover.

### 14.5 Golden vectors

Hire 2026-01-15, entitlement 28 calendar days, `prorate_by_fte=false`:

| As of | Completed months | Accrued total | Used | Available | Gate |
|---|---:|---:|---:|---:|---|
| 2026-07-14 | 5 | 11.67 | 0 | 0 | not eligible |
| 2026-07-15 | 6 | 14.00 | 0 | 14.00 | eligible |
| 2026-08-15 | 7 | 16.33 | 3 | 13.33 | eligible |
| 2026-12-15 | 11 | 25.67 | 3 | 22.67 | eligible |
| 2027-01-15 | 12 | 28.00 | 3 | 25.00 | eligible |
| 2027-02-15 | 13 | 30.33 | 3 | 27.33 | eligible |
| 2027-12-15 | 23 | 53.67 | 3 | 50.67 | eligible |

Hire 2027-07-01, v2 22 working days:

| As of | Completed months | Accrued (working days) | Gate |
|---|---:|---:|---|
| 2028-01-01 | 6 | 11.00 | eligible |
| 2028-01-10 | 6 | 11.00 | eligible; request 5 -> 6.00 after reservation |

### 14.6 Complexity

`O(1)` month arithmetic plus `O(P)` for pending/used aggregation; no per-day loop.

---

## 15. Leave validity calculators

These calculators produce the annual/unpaid/maternity/parental/time_off facts. The policy
rules decide; the calculators never approve.

### 15.1 Annual

- `annual.first_year_eligible` = completed months at `starts_on` ≥ the effective rule's
  `waiting_period_months` (6).
- `annual.parts_count`, `annual.longest_part_days`, `annual.split_plan_valid` per §14.3.
- `annual.entitlement_days` from the effective accrual rule (28 or 22).
- `balance.covers_request` from the annual bucket.
- The v1 rule 900 auto threshold is `request.charged_amount <= 3` calendar days.

### 15.2 Unpaid

- `request.calendar_days` is the requested duration.
- Rule 300 rejects >120 calendar days (per request; cumulative unpaid usage is not modeled
  in v1 because no fact exists; flagged as an open question).
- `unpaid.parental_guarantee_applies` is true for parents with two or more children under
  14 or a disabled child; the guarantee is at least 14 calendar days/year. Rule 500 routes to
  the manager; it does not auto-approve.
- 1..14 days → rule 520 `require_manager`; >14 → rule 510 `require_director`.

### 15.3 Maternity

- Subtype → entitlement: `standard` 126; `complicated`/`twins` 140;
  `multiple_3_plus` 182.
- `maternity.within_entitlement` = requested calendar days ≤ entitlement.
- Rule 400 `needs_documents` when the medical certificate is missing; rule 420 rejects
  over-entitlement; rule 430 `require_director`.
- Return-to-work notice is 15 working days (art. 124/126; W1 `parental_return_notice`); it is
  informational for the leave flow, not an approval rule.
- The exact trigger boundary between 140 and 182 is `verify: true` (OQ-LEGAL-02); the engine
  uses the subtype the request declares and validates the day count only.

### 15.4 Parental

- `parental_paid`: child age < 36 months; `parental_unpaid`: 36..48 months.
- `parental.within_age_limit` from the child's date of birth and `starts_on`.
- Rules 410 documents, 440 age limit, 450 `require_director`.
- Payer details are not specified in the brief; the engine does not compute money.

### 15.5 Time-off

- Policy-only, never statutory.
- Quota 16 hours per calendar year (`time_off_quota` bucket).
- Rule 920 auto-approves `request.hours <= 8` if balance/coverage/blackout/notice/schedule
  pass; rule 930 routes to the manager otherwise.
- `time_off` is always labelled as a policy benefit, not a legal entitlement.

### 15.6 Leave notice facts

W1's product notice policy (not statutory):

| Type | Required notice | Unit |
|---|---:|---|
| annual | 3 | calendar_days |
| unpaid | 7 | calendar_days |
| time_off | 1 | working_days |
| sick | none | — |
| maternity/parental | none | — |

`notice.actual_days` = the notice given before `starts_on` in the applicable unit;
`notice.satisfied` = required is null or actual ≥ required. Rule 720 routes annual/time-off
short notice to the manager. This is distinct from the resignation notice in §16.

### 15.7 Complexity

Each calculator is `O(days)` for charged amounts or `O(parts)` for split checks; bounded by
366 days and ≤12 parts.

---

## 16. Notice and last-working-day calculator

### 16.1 Scope

This calculator is for **offboarding**, not the leave-notice facts in §15.6. It is
deterministic and does not use the policy AST.

### 16.2 Legal defaults (W1 exact)

| Case | Notice | Source |
|---|---|---|
| Resignation, general | 14 calendar days | art. 85 |
| Resignation, head of unit/deputy/chief accountant | 1 calendar month | art. 85 |
| Withdrawal of resignation | 7 calendar days | art. 85 |
| Probation failure | none | art. 63(2) |
| Fixed-term end | contract end date; no statutory notice asserted | brief |
| Mutual agreement | agreed date; no statutory notice asserted | brief |
| art. 85(2) reduced terms | not enumerated; `notice_art_85_2_reduced = null` | art. 85(2), `verify: true` |

The day-counting convention is `verify: true` (OQ-LEGAL-04). The Tier-0 engine default is
recorded in `SPEC/03_POLICIES.yaml` (`notice_counting_convention: start_next_day_inclusive`):
start counting the day after registration. This is an engineering convention, not a legal
claim.

### 16.3 Algorithm

```text
submitted_date = local_date(submitted_at)
notice_start = submitted_date + 1 day
if reason == probation_fail:
    notice_days = 0; last_calendar_day = order_date
elif reason == fixed_term_end:
    notice_days = 0; last_calendar_day = contract_end_date
elif reason == mutual:
    notice_days = 0; last_calendar_day = agreed_date
elif reason == art_85_2:
    if config.reduced_notice_days is null: return NOTICE_RULE_MISSING
    notice_days = config.reduced_notice_days; notice_end = notice_start + notice_days - 1
elif role_group in {head_of_unit, deputy, chief_accountant}:
    notice_end = add_months(notice_start, 1) - 1 day
else:
    notice_end = notice_start + 13 days
last_working_day = latest working day <= last_calendar_day
withdraw_deadline_date = submitted_date + 7 days
```

- `last_working_day` uses the employee's schedule and holiday calendar; if the calculated
  day is a weekend/holiday, walk back to the latest working day.
- `last_calendar_day` is retained for the legal record; `last_working_day` is used for access
  revocation, handover, and compensation cut-off.
- `withdraw_allowed` iff `today <= withdraw_deadline_date` and the case is still
  `initiated`/`notice_running`.
- `leave_with_subsequent_termination`: annual leave may be scheduled before the last working
  day; the notice end is not extended, the leave is charged, and compensation uses the
  remaining balance after leave.
- `probation_fail`: no notice, no severance, no motivation; the order must be before the
  probation end. Unused annual leave is still compensated (art. 119).
- `art_85_2`: without a configured value, return `NOTICE_RULE_MISSING` and do not guess a
  duration. The case routes to HR/legal.

### 16.4 Golden vectors

| Case | Submitted | Role | Notice start | Notice end / last calendar day | Last working day |
|---|---|---|---|---|---|
| General | 2026-03-02 Mon | employee | 2026-03-03 | 2026-03-16 Mon | 2026-03-16 |
| General, weekend end | 2026-03-07 Sat | employee | 2026-03-08 Sun | 2026-03-21 Sat | 2026-03-20 Fri |
| Management | 2026-03-31 Tue | head_of_unit | 2026-04-01 | 2026-04-30 Thu | 2026-04-30 |
| Management, month-end clamp | 2026-01-30 Fri | deputy | 2026-01-31 | 2026-02-27 Fri | 2026-02-27 |
| Probation fail | order 2026-04-10 | employee | — | 2026-04-10 | 2026-04-10 |
| Fixed-term end | contract 2026-06-30 | employee | — | 2026-06-30 | 2026-06-30 |
| art. 85(2) | 2026-03-02 | employee | — | `NOTICE_RULE_MISSING` | undefined |

Withdrawal: submitted 2026-03-02 → deadline 2026-03-09; withdrawal on 2026-03-09 is allowed,
on 2026-03-10 rejected.

### 16.5 Complexity

`O(1)` date arithmetic plus at most 7 working-day back-steps; bounded.

---

## 17. Unused-leave compensation calculator

### 17.1 Scope

Compensation **days**, not money. Payroll calculation is a non-goal; `16_DOCUMENTS.md` maps
days to pay codes, and payroll computes amounts.

### 17.2 Rule (W1 exact)

- All unused annual leave is compensated on termination (art. 119(1)).
- No 2-year cap (art. 119(2)).
- Leave with subsequent termination is allowed.
- Monetary calculation is out of scope.

### 17.3 Algorithm

```text
compensation_days = 0
for each annual balance bucket in all leave years:
    available = max(0, accrued - used - pending)
    compensation_days += available
return compensation_days
```

- A negative bucket contributes 0; it does not offset other years (no clawback in Tier-0).
- If leave with subsequent termination is scheduled, charge the leave first, then compensate
  the remaining balance.
- The accrual cut-off is `last_working_day`; use §14 to accrue to that date.
- No cap and no expiry in the calculation; if W1 later defines carryover/expiry, the ledger
  applies it before this calculator.

### 17.4 Golden vectors

| Bucket balances (available) | Compensation days |
|---|---:|
| [5.5, 12.25, -2.0] | 17.75 |
| [28, 28, 28] | 84.00 |
| [0, 0, 0] | 0.00 |
| 10.5 before 5 days of leave with termination | 5.50 |

### 17.5 Complexity

`O(Y)` for Y leave-year buckets (≤10 in the demo).

---

## 18. Tier-1 policy simulation and LLM proposal

### 18.1 Purpose

Simulation lets an admin see the effect of a proposed policy version before activation. It
is Tier-1: not required for the Tier-0 demo, but the boundary is specified so it cannot
become an LLM decision path.

### 18.2 Simulation inputs

- a validated proposed policy version (same schema as §5);
- a dataset of requests with frozen facts snapshots, or a date range + request IDs;
- `as_of` instant;
- `max_requests = 10000`.

### 18.3 Algorithm

```text
simulate(proposed, dataset, as_of):
    validate_policy(proposed)
    results = []
    for request in dataset:
        old = stored_trace_for(request) or evaluate(current_policy, request.facts)
        new = evaluate(proposed, request.facts)
        results.append({request_id, old_outcome, new_outcome,
                        old_rule, new_rule, changed, error})
    return aggregate(results)
```

- No writes: no request status, absence, balance, notification, or trace persistence.
- Same facts for both evaluations; do not recompute coverage/balance, otherwise the
  comparison is not a policy diff.
- If a fact is missing, record `EVALUATION_ERROR` and skip; do not default.
- Aggregate: counts by outcome, changed requests, new manager/director load, auto-approve
  delta, reject delta, error count.
- Deterministic ordering by request ID; no wall clock.

### 18.4 LLM policy proposal (Tier-1)

- The LLM may propose an AST diff or a full policy draft from natural language.
- The proposal is validated by the same schema/semantic validator; it is never activated
  automatically.
- The proposal is simulated; a human reviews the diff, simulation, and legal source; the
  human activates a new immutable version with an effective date.
- The LLM never evaluates an individual request, balance, notice, compensation, or
  eligibility. The deterministic engine remains the only decision maker.
- Offline mode: the proposal editor is a structured form; no LLM call.

### 18.5 Golden vector

Dataset of 4 requests, v1 vs a simulated v2 with `auto_approve_max_charged_days=2`
(illustrative, not the 2028 fixture):

| Request | Facts | v1 | simulated v2 | Changed |
|---|---|---|---|---|
| R1 | annual 2 days, all guards pass | auto_approve | auto_approve | no |
| R2 | annual 3 days, all guards pass | auto_approve | require_manager | yes |
| R3 | annual 5 days, all guards pass | require_manager | require_manager | no |
| R4 | unpaid 20 days, no conflicts | require_director | require_director | no |

Aggregate: v1 auto 2 / manager 1 / director 1; v2 auto 1 / manager 2 / director 1; changed 1;
errors 0. The simulation writes nothing and returns the same result on repeated runs.

### 18.6 Complexity

`O(N * R * L)` for N requests, R rules, L leaves; `N ≤ 10000`, `R ≤ 64`, `L ≤ 64`. The demo
simulation is expected to run on ≤100 requests.

---

## 19. Golden test vectors

The vectors below are normative for T04/T05. Unit tests use fixtures; integration tests use
the W2 seed.

### 19.1 Baseline fact fixture for policy tests

`BASELINE-ANNUAL-OK` (used by the VC cases; values not overridden are these):

```yaml
request.absence_type: annual
request.charged_amount: 3
request.charged_unit: calendar_days
request.calendar_days: 3
request.working_days: 3
request.hours: null
request.starts_on: 2026-03-16
request.ends_on: 2026-03-18
request.submitted_at: 2026-03-02T10:00:00+02:00
request.is_retroactive: false
balance.bucket: annual
balance.remaining_amount: 10
balance.unit: calendar_days
balance.covers_request: true
balance.shortfall_amount: 0
coverage.requirement_configured: true
coverage.ok: true
coverage.required_staff: 2
coverage.present_staff: 3
coverage.shortfall: 0
coverage.affected_units: []
blackout.active: false
blackout.ids: []
document.required: false
document.present: true
document.pending: false
document.types: []
document.missing_types: []
notice.actual_days: 14
notice.required_days: 3
notice.unit: calendar_days
notice.satisfied: true
notice.shortfall_days: 0
approval.is_self: false
approval.required_role: manager
approval.chain: [EMP-0004]
approval.current_approver_id: EMP-0004
approval.resolved_by: direct
requester.employee_id: EMP-0005
requester.role: employee
requester.org_unit_id: DOCS
requester.is_manager: false
requester.fte: 1.0
requester.hire_date: 2020-01-20
requester.tenure_months: 73
requester.probation_active: false
delegation.active: false
delegation.to_employee_id: null
delegation.depth: 0
annual.first_year_eligible: true
annual.parts_count: 1
annual.longest_part_days: 3
annual.split_plan_valid: true
annual.entitlement_days: 28
sick.episode_days: 0
sick.employer_days_used: 0
sick.cap_days: 15
sick.episode_employer_days: 0
sick.cnas_days: 0
schedule.kind: weekly
schedule.weekly_hours: 40
schedule.compatible: true
maternity.entitlement_days: 126
maternity.within_entitlement: true
parental.within_age_limit: true
parental.max_age_months: 36
unpaid.parental_guarantee_applies: false
policy.version: 1
policy.effective_from: 2026-01-01
calendar.holiday_count: 0
calendar.holiday_dates: []
```

`VC-01..VC-06` override the relevant facts.

### 19.2 Policy evaluation vectors (W1 validation cases)

| ID | Overrides | Expected matched rule | Outcome | Status |
|---|---|---|---|---|
| VC-01 | none | `annual_auto` | `auto_approve` | `auto_approved` |
| VC-02 | `coverage.ok=false` | `conflict_coverage` | `require_manager` | `pending_manager` |
| VC-03 | type sick; episode 7, prior 13, employer 2, cnas 5; `document.required=true`, `document.present=true` | `sick_record` | `record_only` | `recorded` |
| VC-04 | type unpaid; calendar_days 130 | `unpaid_over_limit` | `reject` | `rejected` |
| VC-05 | submitted_at 2028-02-01; unit working_days; amount 3; entitlement 22 | v2 `annual_auto` | `auto_approve` | `auto_approved` |
| VC-06 | `requester.fte=0.5`; entitlement 28 | `annual_auto` | `auto_approve` | `auto_approved` |

VC-02 must include all baseline facts (so the earlier rules are evaluated and none matches);
the trace records `annual_first_year`, `annual_split_part`, ... as not matched.

### 19.3 AST unit vectors

| Case | AST | Expected |
|---|---|---|
| all-true | `{"all":[{fact: request.absence_type, op: eq, value: annual}]}` | true |
| all-false | one false child | false |
| any-true | `{"any":[false, true]}` | true |
| any-false | all false | false |
| not | `{"not":{...true...}}` | false |
| between-inclusive | `annual.entitlement_days between [22,28]` | true at 22 and 28 |
| in | `request.absence_type in [annual,time_off]` | true |
| not_in | `request.absence_type not_in [sick]` | true |
| is_null | `request.hours is_null` | true |
| is_not_null | `request.calendar_days is_not_null` | true |
| contains | `coverage.affected_units contains DOCS` | true |
| missing fact | `unknown.fact eq 1` | validation error at compile |
| type mismatch | `request.charged_amount eq "three"` | validation error |
| null comparison | `request.hours gt 1` without guard | validation error at compile; runtime error if forced |
| depth 9 | nested `not` 9 deep | validation error |
| 65 leaves | 65 leaves in one rule | validation error |
| 33 children | `all` with 33 | schema validation error |
| duplicate priority | two rules priority 900 | validation error |
| unknown outcome | `outcome: approve` | validation error |
| empty all | `{"all":[]}` | schema validation error |

### 19.4 Trace and replay vectors

- §9.5 trace: `facts_hash` matches; replay returns `leave_approval@1:annual_auto`,
  `auto_approve`, `auto_approved`.
- Tamper one fact value → `TRACE_TAMPERED`.
- Change the policy identity, version or `effective_from` → `POLICY_MISMATCH`. A change inside
  an already-activated version is an immutability violation (storage integrity), not a replay
  case: replay loads the immutable version by `policy_id + version` and never reads current
  policy content.
- A malformed snapshot payload (unknown fact, declared type mismatch or unit mismatch) is
  `TRACE_TAMPERED`, not an evaluation error.
- Human approval appended after the trace does not change the replay outcome.
- A trace with `matched_rule_id=null` is valid only for a guard rejection; a rule outcome
  with null is invalid.

### 19.5 Veto vectors

Use the table in §10.7. The boundary is exact: at `veto_until` the window is closed; a veto
after the local start date is `VETO_AFTER_START`; a self-veto is `VETO_NOT_AUTHORIZED`;
a duplicate veto is idempotent.

### 19.6 Effective-dating vectors

- R-2027 and R-2028 from §11.4.
- A request submitted exactly at `2028-01-01T00:00:00+02:00` selects v2; at
  `2027-12-31T23:59:59+02:00` selects v1.
- v2 trace has `policy_version=2`, `annual.entitlement_days=22`, and rule 210 skipped.
- v1 replay after v2 activation still selects v1 from the trace.

### 19.7 Sick vectors

Use §13.6. Additional:
- Five-day episode with prior 10 → employer 5, CNAS 0, used 15.
- Six-day episode with prior 12 → employer 3, CNAS 3.
- Zero-day episode is invalid (`INVALID_DURATION`).
- Sick with missing certificate → rule 90 `sick_documents`, `needs_documents`,
  `needs_doc`, **no Approval row**. After the certificate is accepted, re-evaluate and rule
  100 records it.
- Sick with certificate present → rule 100 `sick_record`, `record_only`, `recorded`, no
  Approval row.
- Dec 29 2026..Jan 2 2027, 2026 used 15, 2027 used 0 → 2026 0 employer / 3 CNAS; 2027 2
  employer / 0 CNAS; total 2/3.
- Dec 29 2026..Jan 2 2027, 2026 used 13, 2027 used 0 → 2026 3 employer / 0 CNAS; 2027 1
  employer / 1 CNAS; total 4/1.
- Sick overlapping annual leave → annual charge restored for overlapping days; coverage
  alert; no double charge (verify true).

### 19.8 Accrual and compensation vectors

Use §14.5 and §17.4. Additional:
- Hire 2026-01-31; at 2026-07-31 completed 6 months → 14.00.
- Hire 2026-07-01; at 2027-01-01 completed 6 months → 14.00; gate passes on 2027-01-01.
- 0.5 FTE hire 2026-01-15 → 28.00 at 12 months, not 14.00.
- Compensation with a negative bucket does not offset positive buckets.

### 19.9 Notice vectors

Use §16.4. Additional:
- Submitted on a holiday 2026-03-08 → notice_start 2026-03-09; 14 days end 2026-03-22;
  last working day 2026-03-20.
- Management notice starting 2026-01-31 → end 2026-02-27 (clamp).
- Withdrawal after deadline → `WITHDRAWAL_CLOSED`.
- art. 85(2) → `NOTICE_RULE_MISSING`.

### 19.10 Simulation vector

Use §18.5; assert counts and `changed=1`, no writes.

---

## 20. Cross-references, acceptance, and open issues

### 20.1 Acceptance mapping

| AC | Covered by |
|---|---|
| AC-02 auto-approve | §5.4 rule 900, §7, §10 veto, §19.2 VC-01 |
| AC-03 conflict + alternatives | §7.8, §12, `14_AVAILABILITY.md` §9 |
| AC-04 sick | §13, §19.2 VC-03, §19.7 |
| AC-09 RBAC/SoD | §8, §8.7 |
| AC-10 audit replay | §9.6, §19.4 |
| AC-13 holidays | `14_AVAILABILITY.md` §5, §13 |
| AC-14 sick cap | §13.2, §19.7 |
| AC-15 effective dating | §11, §19.6 |
| AC-16 leave validity | §14, §15, §19.2 VC-02/04/06 |

### 20.2 Task mapping

- T04: availability, balances, holidays, coverage, blackout, conflicts.
- T05: typed AST, trace, veto, effective dating, alternatives, calculators.
- T09: notice/last day, compensation, offboarding.
- T11: Tier-1 simulation, LLM boundary.

### 20.3 Open issues for the lead

1. **Sick episode merging**: Tier-0 treats one request as one episode; adjacent-request
   merging is not implemented and is `verify: true` (OQ-LEGAL-05). The December-January
   allocation is resolved per day in §13.2 and is no longer open.
2. **Annual carryover**: Tier-0 does not expire unused annual leave; `annual_carryover` is
   `null`/`verify: true` (OQ-LEGAL-10). Compensation of all unused leave is locked, but
   expiry is not.
3. **Notice counting convention**: start the day after registration is an engineering
   default, `verify: true` (OQ-LEGAL-04). art. 85(2) reduced notice is unconfigured and the
   engine refuses to guess.
4. **`require_owner` status**: canonical statuses have no `pending_owner`; the request uses
   `pending_director` with `required_role=owner`. This is a deliberate mapping; flag for the
   lead.
5. **Coverage requirement fields**: W1 aligned to W2's canonical
   `minimum_staff`/`minimum_fte`/`applies_to_role`; the engine DTO uses
   `required_staff`/`required_fte`/`role`. No rename is required.
6. **Alternatives ranking**: W1 aligned to AC-03 on 2026-12-11; W2's seed alternatives are
   consistent. The engine ranking is AC-03.
7. **Time-off**: policy-only; never presented as a statutory entitlement. The 16 h/year
   quota is a product default.
8. **LLM boundary**: Tier-1 simulation and policy proposals only; no LLM decision on
   approval, balance, notice, compensation, or eligibility.
9. **Probation**: `requester.probation_active` is trace/UI only; no v1 rule uses it. The
   brief does not make probation a leave-eligibility blocker. Any restriction is a new
   policy version with a legal source.
