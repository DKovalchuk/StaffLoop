# ADR-0003: Policy-as-data with typed AST and DecisionTrace

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

Leave approval rules combine legal parameters, balances, coverage, blackout periods,
contract type, probation, documents, and delegation. Hardcoded `if/else` would be opaque,
hard to change, and impossible to replay. The task also asks to show the automation/human
boundary and explain decisions.

## Decision

Store approval policies as versioned data: `ApprovalPolicy` + `PolicyRule` with priority,
a typed condition AST (`all`/`any`/`not` + comparisons over a fixed fact vocabulary), and an
outcome. Evaluate with a purpose-built interpreter; never use `eval` or untyped JSONLogic.
Persist a `DecisionTrace` with the policy version, facts snapshot, rules evaluated, outcome,
and explanation keys. Policies are effective-dated. LLM may propose a policy diff (Tier-1),
but a human must approve and activate it.

## Consequences

- Decisions are explainable, replayable, and testable as data.
- Legal changes (e.g., the 2028 leave reform) can be shipped as new policy versions.
- The admin UI needs a policy viewer; a full editor is Tier-1.
- The fact vocabulary must stay small and typed; new facts require a spec change.
- The engine is deterministic, so it works offline and in tests.

## Alternatives considered

- **Hardcoded rules:** rejected for explainability and change management.
- **JSONLogic:** rejected because it is untyped and easy to misuse.
- **Drools/CEP:** rejected as too heavy for this scope.
- **LLM as the decision maker:** rejected; the model may not evaluate balances or legal rules.

## References

- `SPEC/03_POLICIES.yaml`, `SPEC/15_POLICY_ENGINE.md`, `SPEC/10_ACCEPTANCE.md` AC-10/AC-15
