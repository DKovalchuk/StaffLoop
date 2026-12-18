# Contributing to StaffLoop

StaffLoop is a public, source-available repository under the PolyForm Noncommercial 1.0.0
license (see `LICENSE`); it is not OSI open source. Noncommercial use is permitted; commercial
use, sublicensing, or transfer needs written permission from the copyright owner. Contributions
are accepted from the maintainer and from authorised agents working on the task plan.

## 1. Read before you start

1. [`AGENTS.md`](AGENTS.md) — the agent contract and hard constraints.
2. [`SPEC/00_INDEX.md`](SPEC/00_INDEX.md) — the normative specification index.
3. [`docs/engineering/RULES.md`](docs/engineering/RULES.md) — DoR/DoD, PR, security, and spec
   patch rules.
4. The task in `SPEC/09_TASKS.yaml` and its AC in `SPEC/10_ACCEPTANCE.md`.
5. The matching `specs/features/AC-*.feature` file.
6. The engineering guide for your change: [`DDD.md`](docs/engineering/DDD.md),
   [`TESTING.md`](docs/engineering/TESTING.md), [`VERSIONING.md`](docs/engineering/VERSIONING.md),
   [`BRANCHING.md`](docs/engineering/BRANCHING.md), [`CI_CD.md`](docs/engineering/CI_CD.md).

If a document and the specification disagree, the specification wins; report the conflict
instead of choosing silently.

## 2. Local setup

Phase 1 requirements: Python 3.15, uv, Docker with Compose v2, and PostgreSQL 16 through
Compose.

```bash
uv sync --frozen --all-extras
pre-commit install
docker compose -f compose.yaml up -d db
uv run alembic upgrade head
uv run python -m staffloop.bootstrap.seed
```

Run the app:

```bash
uv run uvicorn staffloop.bootstrap.app:create_app --factory --reload
```

The default run is offline: `OFFLINE=1` and no LLM key. AI mode is opt-in with your own key;
never commit it.

## 3. One task, one branch, one pull request

- Pick one task from `SPEC/09_TASKS.yaml`. Do not bundle tasks.
- Create a short-lived branch from the current `main`:
  - `feat/T05-policy-engine`
  - `fix/AC-14-sick-cap`
  - `docs/engineering-rules`
  - `test/AC-13-easter`
  - `chore/ci`
- Write the acceptance test first and confirm it fails for the expected reason.
- Keep the PR at or below 400 changed lines, excluding the lockfile, the OpenAPI snapshot,
  and the SBOM.
- Rebase on `main`, squash-merge, delete the branch. There is no `develop` branch.

## 4. Commit messages

Conventional Commits:

```text
feat(absences): auto-approve annual leave up to three days
fix(AC-14): cap employer-paid sick days at fifteen per calendar year
docs(engineering): add the reliability thresholds
```

The subject is imperative, lower case, and at most 72 characters. A breaking change uses `!`
and a `BREAKING CHANGE:` footer. `uv run cz check --rev-range origin/main..HEAD` validates the
range.

## 5. Tests and coverage

```bash
make test-unit
make test-integration
make test-acceptance
make test-contract
make test-e2e
make coverage
make verify
make verify-full
```

Gates:

- domain branch coverage at least **90%**;
- overall branch coverage at least **80%**;
- changed lines at least **85%**;
- all AC-01 through AC-16 scenarios pass;
- no retries for unit, integration, or acceptance; e2e retries once.

Do not lower a threshold, skip a scenario, or add a blanket coverage exclusion. Add tests or
split the code.

## 6. Specification changes

`SPEC/` is normative. If the implementation needs a normative change:

1. Patch the specification and the matching feature in the same PR.
2. Update the task/AC mapping.
3. Bump `SPEC_VERSION` in `SPEC/00_INDEX.md`.
4. Add an ADR and a `docs/DECISIONS.md` entry when the change is architectural, legal, or
   delivery-shaping.
5. Run `python3 tools/spec_lint.py`.

A change to code that contradicts the specification is a defect, not a spec update.

## 7. Internationalisation

- Locales: `ru`, `ro`, `en`; fallback `en`.
- Every user-facing string is a key in all three catalogs. No hardcoded text in templates or
  Python.
- Plurals use Babel categories; fixtures cover 1, 2, 5, 19, 20, and 101.
- Legal terms use `config/i18n/glossary.yaml` exactly. `time_off` is policy-only and is never
  presented as a statutory right.
- Run `make i18n` and include the result in the PR.

## 8. Database changes

- Alembic only; linear history; one head (`uv run alembic heads`).
- Never edit a merged migration. Add a new revision.
- Include a migration test on an empty database and on the previous release schema.
- Data migrations are idempotent and batched.
- Use `text` plus `CHECK` for enums, UUID primary keys, `timestamptz` for instants, `date` for
  date-only values, `numeric` for money and days, and a `version` column for optimistic
  locking.
- Take a backup before migrating an existing database in the production harness.

## 9. Changelog and versioning

- Add an `Unreleased` entry in `CHANGELOG.md` for a user-visible or normative change.
- Do not edit a released section.
- Releases are prepared by the lead with `make release-prep VERSION=X.Y.Z` (which rolls the
  curated `Unreleased` changelog and bumps `[project].version`), then an annotated tag and
  the release workflow. `cz bump --changelog` is not used. Contributors never tag or
  publish.
- API changes stay in `/api/v1` unless additive; a breaking change needs a new major version.

## 10. Security and privacy

- No secrets, tokens, `.env` files, private keys, or personal data in the repository, tests,
  fixtures, logs, or PR text.
- Run `gitleaks` before pushing. CI runs gitleaks, bandit, semgrep, trivy, and pip-audit.
- Use synthetic data only. The demo seed is synthetic.
- Authorization is enforced server-side; hiding a UI element is not a control.
- Never log request bodies, CV text, medical details, document content, or credentials.
- Report a vulnerability through [`SECURITY.md`](SECURITY.md), not in an issue.

## 11. Review

- Open a draft PR early; mark it ready when CI is green.
- Fill in `.github/PULL_REQUEST_TEMPLATE.md`: task/AC, what/why, test evidence, risk,
  rollback, UI screenshots, DoD.
- The reviewer agent checks AC fidelity, DDD boundaries, tests, idempotency, i18n, migrations,
  security, and observability.
- The human owner makes the final decision. Resolve review conversations; do not resolve them
  on the reviewer's behalf.
- `main` is protected. Do not push to it, force-push it, or change its protection.

## 12. Agents

Agents follow [`AGENTS.md`](AGENTS.md). In short: one task per PR, no `main` pushes, no scope
creep, tests-first, spec patch in the PR, no secrets, and an explicit report with evidence.
An agent that cannot complete the task reports the blocker instead of widening the change.

## 13. Phase 0

Phase 0 is documentation-only. It does not create `src/`, `tests/` (except
`specs/features/*.feature`), `pyproject.toml`, `uv.lock`, `Dockerfile`, compose files,
workflows, migrations, or a Makefile. Agents do not run git or GitHub commands; the lead
reviews and commits. The validation is `python3 tools/spec_lint.py` plus the YAML and Gherkin
checks.
