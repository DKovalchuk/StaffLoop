# ADR-0019: Upgrade the supported Python runtime from 3.12 to 3.15

- **Status:** Proposed (planning; requires owner acceptance)
- **Date:** 2026-12-18
- **Deciders:** product owner, project lead
- **Related:** ADR-0001, ADR-0015, `docs/engineering/VERSIONING.md` §12,
  `docs/engineering/BRANCHING.md`, `docs/DECISIONS.md` D-03/Q-04,
  `SPEC/00_INDEX.md`, `SPEC/18_TEST_PLAN.md`, `SPEC/19_DELIVERY_SECURITY.md`, PR #145

## Context

ADR-0001 and `VERSIONING.md` §12 pin the only supported runtime to Python 3.12. The pin
lives in several places:

- `pyproject.toml`: `requires-python = ">=3.12,<3.13"`, `[tool.ruff] target-version =
  "py312"`, `[tool.mypy] python_version = "3.12"`;
- `.python-version`, `Dockerfile` (both stages), and all Python setup steps in
  `.github/workflows/ci.yml`, `e2e.yml`, `nightly.yml`, and `release.yml`;
- `uv.lock` (`requires-python = "==3.12.*"`);
- current-contract docs and spec rows: `README.md`, `README.ru.md`, `CONTRIBUTING.md`,
  `docs/engineering/VERSIONING.md`, `SPEC/00_INDEX.md`, `SPEC/18_TEST_PLAN.md`,
  `SPEC/19_DELIVERY_SECURITY.md`.

Python 3.12 left the bugfix window on 2025-04-02 and receives security fixes until
2028-10-31. Python 3.15 is the current stable line (3.15.0 released 2026-10-09; 3.15.3
on 2026-12-08). The upgrade is not urgent, but it should be planned while 3.12 still
works, not driven by an out-of-support runtime at the end of the window.

Dependabot PR #145 changed only the two `FROM` lines in `Dockerfile` from
`python:3.12-slim` to `python:3.15-slim`. That cannot work with the rest of the pin:
`uv sync --frozen` in the builder sees `requires-python = ">=3.12,<3.13"` and downloads
a uv-managed CPython 3.12 into the builder. The virtualenv links to that interpreter,
while the runtime stage copies only `/app/.venv` and provides Python 3.15. The image
builds, but the container fails at startup with
`exec /app/.venv/bin/alembic: no such file or directory` (compose `migrate` exits 255)
and E2E fails. The lockfile, CI, tooling, docs, and spec rows would also still claim
3.12.

## Decision

1. **Target Python 3.15 (`3.15.x`) with one supported runtime.** When the implementation
   lands, `requires-python` becomes `>=3.15,<3.16`, matching the project's
   single-runtime policy. Python 3.12 remains the supported runtime until then.
2. **Do not merge Dependabot PR #145 as-is.** It is superseded by this plan and should
   be closed with a link to this ADR. The base-image bump happens only together with
   the metadata, lockfile, CI, Docker, and documentation changes below.
3. **Switch in one planned task, with a preflight compatibility spike when needed.**
   The implementation PR owns:
   - `pyproject.toml`: `requires-python`, `[tool.ruff] target-version`, and
     `[tool.mypy] python_version`; `uv.lock` re-resolved for 3.15 (dependency bumps
     only where required for 3.15 compatibility, with a licence check and pinned lock);
   - `.python-version` set to 3.15;
   - `Dockerfile` builder and runtime stages set to `python:3.15-slim`; the builder
     must not download a uv-managed interpreter, and `/app/.venv/bin/python` in the
     runtime image must resolve to an interpreter present in that image;
   - CI Python versions in `.github/workflows/ci.yml`, `e2e.yml`, `nightly.yml`, and
     `release.yml` (all 12 occurrences); no mixed 3.12/3.15 Tier-0 matrix;
   - current-contract docs and spec references: `README.md`, `README.ru.md`,
     `CONTRIBUTING.md`, `docs/engineering/VERSIONING.md` §12, the runtime line in
     `SPEC/00_INDEX.md`, the runtime rows in `SPEC/18_TEST_PLAN.md` and
     `SPEC/19_DELIVERY_SECURITY.md`; historical entries (T01 text, released changelog
     sections) stay intact;
   - ADR-0001 marked as amended by this ADR; `docs/DECISIONS.md` D-03/Q-04 updated and
     a new `D-59` row added when this ADR is accepted; `CHANGELOG.md` `Unreleased`
     entry; `SPEC_VERSION` bump per `VERSIONING.md` §7 (the runtime contract changed);
     product minor release per `VERSIONING.md` §12 (the lead performs the bump and tag);
   - no schema, migration, API, template, or policy change; tests, coverage gates,
     offline mode, and security checks stay unchanged.

## Implementation plan and estimate

| Slice | Work | Estimate |
|---|---|---|
| Compatibility spike (optional, `spike/*` throwaway) | Resolve and install the full runtime+dev graph under 3.15; confirm wheels for C-extension packages (for example `psycopg-binary`, `lxml`, `argon2-cffi`, `uvloop`); run unit/integration smoke; check tooling support (`ruff`, `mypy`, `coverage`, `pytest`, `pytest-playwright`, `bandit`, `pip-audit`). | 1–2 h |
| Runtime and lockfile | Update `requires-python`, Ruff/mypy targets, `.python-version`; re-resolve `uv.lock`; update `Dockerfile`; bump only dependencies that block 3.15. | 1–2 h |
| CI, docs, spec, changelog | Update all workflow Python versions; patch current-contract docs/spec rows; amend ADR-0001; add `D-59`; add the `Unreleased` changelog entry; bump `SPEC_VERSION`. | 1–2 h |
| Verification and checkpoint | `make verify-full`, E2E, image build and compose smoke, `git grep "3\.12"` audit, single Alembic head check; record an **L2** checkpoint because `Dockerfile` and workflows change. | 2–3 h |
| Risk reserve | Unplanned fixes if a dependency or 3.13–3.15 behaviour change breaks tests or typing. | 0–4 h |
| **Total** | One engineer; typical around 8 h | **5–13 h** |

The estimate is a planning estimate, not a date commitment. The only hard deadline is
the Python 3.12 end of security support on 2028-10-31; the lead may schedule the task
after the current Phase 1 delivery.

### Verification gates for the implementation

- `make verify` and `make verify-full` (including E2E, image build, and prod smoke) are
  green on Python 3.15; no gate is waived or weakened.
- The image reports Python 3.15 both in the builder and at runtime, and the `migrate`
  container starts without a uv-managed interpreter.
- `uv run alembic heads` still returns exactly one revision; no migration is expected.
- `git grep -n "3\\.12"` finds only historical entries and intentional compatibility
  notes after the change.
- Coverage thresholds (domain 90%, overall 80%, changed lines 85%) and all acceptance
  scenarios are unchanged.

## Consequences

- One runtime, one lockfile, one CI matrix; no mixed-version support burden.
- PR #145 is closed instead of merged. While the migration is pending, new Docker
  Python base-image updates from Dependabot are closed with a link to this ADR rather
  than merged alone.
- The container build is predictable again: base image, `requires-python`, lockfile,
  CI, and tooling agree on 3.15, so `uv` uses the image interpreter instead of
  downloading one into the builder.
- Python 3.15 is supported until 2031-10-31, giving the project a long security window.
- No database, API, template, or policy change; no migration and no data loss path.
  Rollback is a revert of the implementation PR (and the previous image digest after a
  release); database rollback is not involved.
- If the spike finds a blocking dependency without a 3.15 wheel, the fallback is to
  target 3.14 (supported until 2030-10-31) or wait for the upstream release; that
  decision amends this ADR before implementation.
- The product version increases by a minor release (from 0.1.0 to 0.2.0) per
  `VERSIONING.md` §12, with the changelog entry and CI matrix update in the same PR
  series.

## Alternatives considered

- **Merge PR #145 as-is:** rejected; it leaves a broken virtualenv in the runtime image
  and inconsistent pins across lockfile, CI, tooling, docs, and spec.
- **Defer until Python 3.12 reaches end of support:** valid because 3.12 still gets
  security fixes until 2028-10-31, but it turns a planned change into an end-of-life
  scramble and leaves Dependabot proposing unsupported base-image-only bumps.
- **Target Python 3.14 instead:** a reasonable conservative fallback, but 3.14 enters
  security-only maintenance on 2027-10-01, which would schedule another upgrade sooner;
  chosen only if 3.15 has a blocking dependency.
- **Support 3.14 and 3.15 in a CI matrix:** rejected; the project contract is one
  supported runtime and the extra matrix doubles CI cost with no product benefit.
- **Bump only the Docker base image:** rejected; this is the failure mode of PR #145.

## References

- ADR-0001 — Python 3.12 + FastAPI + PostgreSQL 16.
- ADR-0015 — trunk-based branches and digest promotion.
- `docs/engineering/VERSIONING.md` §7, §12 — specification versioning and runtime
  compatibility.
- Python release lifecycle: PEP 693 (3.12), PEP 790 (3.15).
