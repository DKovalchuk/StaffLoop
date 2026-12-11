# ADR-0009: Spec-first workflow with Gherkin and pytest-bdd

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

“Spec Flow” was requested, but the term is ambiguous: it may mean the .NET SpecFlow/Reqnroll
BDD tool or a spec-driven workflow. The stack is Python. The project needs traceability from
acceptance criteria to tasks, tests, and code, with agents executing tasks independently.

## Decision

Adopt a spec-first workflow: `SPEC/` is normative, `specs/features/AC-*.feature` are executable
Gherkin scenarios, and pytest-bdd binds steps to application/API-level behaviour. Playwright
covers UI e2e. The loop is Specify → Plan → Tasks → Implement → Verify. Every task references
AC IDs; every PR starts with a failing acceptance test. DoR/DoD and the spec patch process live
in `docs/engineering/RULES.md` and `SPEC_FLOW.md`. The .NET SpecFlow tool is not used.

## Consequences

- Acceptance criteria are executable and visible to non-coders.
- Gherkin steps avoid CSS selectors; UI-specific checks live in Playwright.
- Feature files and `10_ACCEPTANCE.md` must stay in sync; spec lint checks traceability.
- Agents get a clear “tests-first” contract and cannot silently change scope.
- If the team later wants .NET SpecFlow, it would require a stack change; this ADR records why
  the Python analogue was chosen.

## Alternatives considered

- **SpecFlow/Reqnroll (.NET):** rejected because the implementation stack is Python.
- **Plain pytest only:** rejected; loses the shared acceptance language and traceability.
- **behave:** viable, but pytest-bdd integrates with pytest, fixtures, coverage, and markers.

## References

- `docs/engineering/SPEC_FLOW.md`, `specs/features/`, `SPEC/10_ACCEPTANCE.md`
