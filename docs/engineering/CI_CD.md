# CI/CD (StaffLoop)

Status: normative design. Phase 0 does not create workflow files; **T01 materialises**
`.github/workflows/ci.yml`, `e2e.yml`, `release.yml`, `nightly.yml`, `.github/dependabot.yml`,
`compose.yaml`, the Makefile, and `pyproject.toml` exactly as described here. **T13
materialises** `compose.prod.yaml`, `.env.prod.example`, backup/restore, and the runbook (see
[`PROD_HARNESS.md`](PROD_HARNESS.md)). The lead reviews the first green run.

## 1. Principles

- Every pull request runs the same checks locally (`make verify`) and in CI.
- A required check is deterministic, has a timeout, and fails closed.
- No secret is available to a pull request; no LLM key exists in CI.
- Actions are pinned by full commit SHA, permissions are minimal, and no workflow uses
  `pull_request_target`.
- The pipeline is fast enough to be run on every push: target **under 8 minutes** for
  `ci.yml` on a warm cache.
- CI is not a substitute for review; it proves the mechanical gates.

## 2. Workflow overview

| Workflow | Trigger | Purpose | Required |
|---|---|---|---|
| `ci.yml` | PR to `main`, push to `main`, manual | lint, type, tests, coverage, spec/i18n/security | yes |
| `e2e.yml` | PR with code paths, push to `main`, manual | compose + Playwright | yes (`e2e` gate) |
| `release.yml` | tag `v*` | image, SBOM, provenance, Release | release only |
| `nightly.yml` | cron `0 2 * * *` UTC, manual | mutation, audit, e2e, image scan | no |

`concurrency` on every workflow:

```text
group: ${{ github.workflow }}-${{ github.ref }}
cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

No workflow runs on a schedule with repository write permissions except `nightly`, which
only needs `contents: read` and `security-events: write` when the plan supports it.

## 3. `ci.yml`

Triggers: `pull_request` (opened, synchronize, reopened, ready_for_review) to `main`;
`push` to `main`; `workflow_dispatch`. Default permissions: `contents: read`.

Common setup for every Python job:

Install `astral-sh/setup-uv` pinned to a full commit SHA, with `enable-cache: true` and
`cache-dependency-glob: uv.lock`, then run:

```bash
uv sync --frozen --all-extras
```

`uv.lock` is committed. `--frozen` fails if the lockfile is stale. Python 3.12 is selected
by `uv python install 3.12` or the setup action.

| Job | Runner | Timeout | Commands | Artifacts |
|---|---|---|---|---|
| `lint` | ubuntu-latest | 5 min | `uv run ruff format --check .`; `uv run ruff check .`; `uv run lint-imports` | none |
| `type` | ubuntu-latest | 6 min | `uv run mypy --strict src/staffloop/domain src/staffloop/application`; `uv run mypy src/staffloop` | none |
| `unit` | ubuntu-latest | 8 min | `uv run coverage run --parallel-mode -m pytest -m unit -n auto` | `.coverage.*` |
| `integration` | ubuntu-latest + Postgres 16 | 12 min | `uv run alembic upgrade head`; `uv run coverage run --parallel-mode -m pytest -m "integration or contract" -n auto` | `.coverage.*` |
| `acceptance` | ubuntu-latest + Postgres 16 | 12 min | `uv run alembic upgrade head`; `OFFLINE=1 uv run coverage run --parallel-mode -m pytest -m acceptance -n auto` | `.coverage.*` |
| `coverage` | ubuntu-latest | 5 min | combine and enforce 90/80/85; generate XML/HTML | coverage XML/HTML |
| `spec-lint` | ubuntu-latest | 3 min | `python3 tools/spec_lint.py` | lint report |
| `i18n-lint` | ubuntu-latest | 4 min | `uv run python -m staffloop.i18n.lint` | lint report |
| `security` | ubuntu-latest + Postgres 16 | 12 min | gitleaks, bandit, semgrep, trivy fs, pip-audit, SBOM; `alembic upgrade head`; `OFFLINE=1 pytest -m security` | SARIF/report/SBOM |

### 3.1 Postgres service

```yaml
services:
  postgres:
    image: postgres:16
    env:
      POSTGRES_USER: staffloop
      POSTGRES_PASSWORD: staffloop
      POSTGRES_DB: staffloop_test
    ports:
      - 5432:5432
    options: >-
      --health-cmd "pg_isready -U staffloop -d staffloop_test"
      --health-interval 5s
      --health-timeout 5s
      --health-retries 10
```

The image is pinned by digest in the workflow. Integration, acceptance, and security jobs export:

```bash
DATABASE_URL=postgresql+psycopg://staffloop:staffloop@127.0.0.1:5432/staffloop_test
TEST_DATABASE_URL=$DATABASE_URL
OFFLINE=1
LOG_LLM=0
TZ=UTC
```

Each xdist worker creates its own schema and runs migrations once. The migration test also
runs `alembic upgrade head` against an empty database and against the previous release
schema; a second upgrade is a no-op.

The integration job also runs the `contract` marker (`-m "integration or contract"`), so the
OpenAPI snapshot, agent-tool schemas, DOCX field maps, and i18n catalog contracts are enforced
without a separate required check. The security job runs the `security`-marked authorization,
CSRF, and privacy tests against the Postgres service in addition to the scanners below.

### 3.2 Coverage job

Needs `unit`, `integration`, `acceptance`. Downloads all `.coverage.*` artifacts and runs:

```bash
uv run coverage combine
uv run coverage report --fail-under=80
uv run coverage report --include="src/staffloop/domain/*" --fail-under=90
uv run coverage xml -o coverage.xml
uv run diff-cover coverage.xml --compare-branch=origin/main --fail-under=85
```

The job fails if any gate is below threshold, if a source file is unexpectedly omitted, or
if `coverage combine` finds no data. The HTML report is uploaded for seven days. Thresholds
are monotonic; the CI file is not edited to lower them.

### 3.3 Security job

| Tool | Command | Fails on |
|---|---|---|
| gitleaks (pinned binary) | `gitleaks dir . --redact --exit-code 1` | any secret in the working tree/history range |
| bandit | `uv run bandit -q -r src -x tests -ll` | medium+ severity findings |
| semgrep | `uv run semgrep scan --config=p/python --config=p/owasp-top-ten --metrics=off --error` | error-severity findings |
| trivy fs | `trivy fs --scanners vuln,misconfig --severity HIGH,CRITICAL --exit-code 1 --ignore-unfixed .` | high/critical vulnerability or misconfiguration |
| pip-audit | `uv export --frozen --no-emit-project --format requirements-txt -o /tmp/requirements.txt`; `uv run pip-audit -r /tmp/requirements.txt --strict --disable-pip` | any known vulnerability |
| SBOM | `uv run cyclonedx-py environment -o sbom.cdx.json` | command failure |

`gitleaks` runs on the checked-out content, not only the diff, so a secret committed in an
earlier commit is still caught in the next PR. A detected secret is rotated immediately; the
commit history is not rewritten as part of the PR.

The same job runs `uv run pytest -m security` after `alembic upgrade head`, with `OFFLINE=1`.
These tests cover the authorization matrix, self-approval denial, CSRF, session cookie flags,
medical-data masking, and the absence of secrets in error payloads. Security tests need the
Postgres service; they are not run in the scanner-only step.

SARIF is uploaded as an artifact. Native GitHub code scanning is used only if the repository
plan provides it (see section 8).

### 3.4 `spec-lint` and `i18n-lint`

`python3 tools/spec_lint.py` checks the specification package: required files, YAML parse,
AC-to-feature-to-task mapping, canonical tables/routes/tools/roles, glossary, legal sources,
and the absence of application code in Phase 0.

`uv run python -m staffloop.i18n.lint` checks catalogs for missing keys, placeholder
mismatches, plural categories, glossary exactness, and hardcoded user-facing strings. Both
jobs are fast and always run; a docs-only PR still validates the specification.

## 4. `e2e.yml`

Triggers: `pull_request` to `main`; `push` to `main`; `workflow_dispatch`.
Permissions: `contents: read`.

Path filter for pull requests: `src/**`, `templates/**`, `static/**`, `compose*.yml`,
`migrations/**`, `pyproject.toml`, `uv.lock`, `tests/e2e/**`. On `push` to `main`, e2e always
runs.

Jobs:

1. `changes` — the `dorny/paths-filter` action, pinned to a full commit SHA, outputs
   `code=true|false`.
2. `e2e-run` — runs when `github.event_name == 'push'` or `code == 'true'`:
   - build and start: `docker compose -f compose.yaml up -d --build`;
   - run `alembic upgrade head` and load the demo seed;
   - wait for `/readyz` with a bounded retry;
   - `uv run playwright install --with-deps chromium`;
   - `OFFLINE=1 uv run pytest -m e2e --reruns 1`;
   - on failure, collect compose logs, Playwright traces, screenshots, and video;
   - always: `docker compose -f compose.yaml down -v`.
3. `e2e` — the required gate job, `if: always()`, `needs: [changes, e2e-run]`. It succeeds
   when `e2e-run` succeeded or was skipped for a docs-only PR, and fails when `e2e-run`
   failed or was cancelled. This keeps the required check deterministic even when path
   filters skip the expensive job.

Playwright retries once for e2e only. Unit, integration, and acceptance tests never retry.
Artifacts are retained for seven days.

## 5. `release.yml`

Trigger: `push` of a tag matching `v*`. Permissions: `contents: write`, `packages: write`,
`id-token: write` (keyless signing). Environment: `release` (see section 9).

Jobs:

1. `build`:
   - checkout with full history;
   - set up QEMU/buildx only when building `arm64`;
   - log in to GHCR with `GITHUB_TOKEN`;
   - `docker/build-push-action` with `provenance: mode=max`, `sbom: true`, labels
     `org.opencontainers.image.version`, `revision`, `created`, `source`;
   - tags `vX.Y.Z` and `sha-` plus the short commit;
   - output the image digest.
2. `sign` (conditional, `COSIGN_ENABLED=true`): keyless cosign signature over the digest;
   the signature is verified with the release workflow identity.
3. `release`:
   - generate `SHA256SUMS` for the SBOM and attached files;
   - create the GitHub Release with notes from the changelog section for the tag;
   - attach `sbom.cdx.json`, `SHA256SUMS`, `compose.prod.yaml`, `AGENT_RUN.md`, and
     `image-digest.txt`.

The release fails if the digest is empty, the SBOM is empty, or the tag does not match the
version in `pyproject.toml`. The workflow never pushes to `main`.

## 6. `nightly.yml`

Trigger: `schedule` at `0 2 * * *` UTC and `workflow_dispatch`. Permissions: `contents: read`.
Jobs, all non-blocking for merges:

- `mutation`: `uv run mutmut run --paths-to-mutate src/staffloop/domain` with the unit suite;
  publish the score; target 70% in domain.
- `dependency-audit`: `pip-audit` and `trivy fs` with a fresh database.
- `e2e`: the same compose + Playwright flow as `e2e.yml`, with a full artifact set.
- `image-scan`: `trivy image` on the released digest and on the current `sha-` image.

Nightly failures are triaged the next working day. A repeated failure opens a tracked issue;
it never silently disables a check.

## 7. Required checks

Branch protection on `main` requires exactly these check names:

| Check | Workflow/job | Notes |
|---|---|---|
| `lint` | ci/lint | ruff + import-linter |
| `type` | ci/type | mypy strict for domain/application |
| `unit` | ci/unit | |
| `integration` | ci/integration | Postgres 16 |
| `acceptance` | ci/acceptance | all AC scenarios |
| `coverage` | ci/coverage | 90/80/85 |
| `spec-lint` | ci/spec-lint | |
| `i18n-lint` | ci/i18n-lint | |
| `security` | ci/security | gitleaks, bandit, semgrep, trivy, pip-audit; security-marked tests |
| `e2e` | e2e/e2e | gate job, always reports |

Also required: branch up to date, conversation resolution, linear history, no force push, no
direct push to `main`. Approvals: 0 while there is one maintainer, 1 CODEOWNER after a
second maintainer exists. See [`BRANCHING.md`](BRANCHING.md).

A check may be made non-required only by a lead decision recorded in `docs/DECISIONS.md`.
Disabling a check in a PR is forbidden.

## 8. Private repository caveats

The default repository is private. Plan-dependent limitations are handled explicitly:

- **CodeQL / GitHub code scanning.** Not available on Free or Pro private repositories; it
  requires GitHub Code Security (GHAS). Do not add a CodeQL workflow until the organisation
  has the add-on. `gitleaks`, `bandit`, `semgrep`, `trivy`, and `pip-audit` are the Tier-0
  substitutes.
- **GitHub secret scanning and push protection.** Not available on Free/Pro private
  repositories; they require GitHub Secret Protection. `gitleaks` runs in CI and in the
  pre-commit hook. A leaked secret is rotated, not excused.
- **SARIF / code-scanning upload.** Unavailable without code scanning; keep SARIF as a
  build artifact and review it in the PR.
- **Dependabot.** Alerts and security updates are available for private repositories on all
  plans; version updates run GitHub Actions and consume minutes. Configure ecosystems `uv`,
  `github-actions`, and `docker`; weekly schedule; group patch updates; no auto-merge.
- **Actions minutes.** Free private repositories have **2,000 minutes/month**. The budget in
  section 11 is designed to stay below it. A Team/Enterprise plan changes the cap but not
  the design.
- **GHCR.** Private images require authentication. The reviewer uses a fine-grained PAT with
  `read:packages` (plus contents/metadata read), 7-day expiry, revoked after review. Inside
  Actions, `GITHUB_TOKEN` receives `packages: write` only in `release.yml`.
- **Environments.** Environment-scoped secrets and deployment rules depend on the plan for
  private repositories. If Environments are unavailable, the release secret is scoped to the
  `release` job and protected by the tag trigger; the exception is recorded in
  `docs/DECISIONS.md`.
- **Branch protection.** Availability on private repositories depends on the plan; see
  `BRANCHING.md` for the fallback. The protection intent is not dropped.
- **Fork PRs.** Forks are disabled for the private repository; no workflow runs with secrets
  from an untrusted fork. `pull_request_target` is forbidden regardless.

## 9. Secrets, permissions, action pinning

- No LLM API key exists in CI. Tests use the fake adapter and `OFFLINE=1`.
- No secret is printed; `gitleaks` and review catch accidental values.
- Long-lived secrets are avoided. `GITHUB_TOKEN` is the default for GHCR and releases;
  cosign keyless uses OIDC, not a stored key.
- If a secret is unavoidable, it lives in an Environment named `release`, limited to the
  release job, with deployment branches restricted to `main` and tags `v*`.
- Default workflow permission is `contents: read`. Each job adds only what it needs:
  `packages: write` and `contents: write` for release, `id-token: write` for keyless signing.
- Every `uses:` is pinned to a full 40-character commit SHA with a version comment, for
  example `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2`. Dependabot
  updates pins; a floating tag such as `@v4` is not used.
- `pull_request_target` is forbidden. Untrusted input is not interpolated into `run:`;
  values go through environment variables or action inputs.
- Workflows declare `timeout-minutes` on every job and `concurrency` at the workflow level.
- `permissions` are declared at the workflow level, not inherited from repository defaults.

## 10. Caching and artifacts

- uv cache: `astral-sh/setup-uv` cache keyed on `uv.lock`; install is skipped when the
  environment is warm.
- Playwright browsers: cache `~/.cache/ms-playwright` keyed on the lockfile hash; install only
  on a miss.
- Docker: buildx `type=gha,mode=max` cache for the app image; compose builds reuse it.
- pytest and coverage artifacts are small; no cache is needed.
- Artifacts: coverage XML/HTML, JUnit XML, e2e traces/screenshots/video/compose logs,
  security reports, SBOM. Retention seven days in CI, ninety days for release assets.
- Logs are not uploaded when they may contain PII; compose logs are scrubbed of environment
  values before upload.

## 11. Minutes budget

Target for a 2–3 day delivery month, Free plan (2,000 minutes):

| Activity | Runs | Job-minutes each | Total |
|---|---|---|---|
| PR pipeline (`ci` + `e2e`) | 25 | 33 | 825 |
| Post-merge `main` pipeline | 25 | 30 | 750 |
| Nightly | 3 | 20 | 60 |
| Release | 2 | 20 | 40 |
| Buffer | | | 325 |
| **Total** | | | **2,000** |

The buffer is the stop line, not a target. If usage approaches 1,800 minutes, the lead
reduces the matrix (single Python version, single Postgres version, amd64 only) and keeps
all required checks. Minutes are not saved by disabling security scans or acceptance tests.
Concurrency cancellation on PRs and the e2e path filter are the first levers.

## 12. Local parity

| CI job | Local command |
|---|---|
| `lint` | `make lint` |
| `type` | `make type` |
| `unit` | `make test-unit` |
| `integration` | `make test-integration` |
| `acceptance` | `make test-acceptance` |
| `coverage` | `make coverage` |
| `spec-lint` | `make spec` |
| `i18n-lint` | `make i18n` |
| `security` | `make security` |
| `e2e` | `make test-e2e` |
| all gates | `make verify` |
| all gates plus e2e and prod smoke | `make verify-full` |

Local runs use the same tool versions from `uv.lock`. CI is the authority when the local and
CI results differ; the difference is investigated, not ignored.

## 13. Failure handling

- A test failure is fixed, not retried. The only retry is e2e, once.
- A failure caused by infrastructure (runner outage, registry timeout, package registry
  outage) may be rerun once after the cause is identified; the rerun is noted in the PR.
- A flaky test is quarantined with an issue and fixed within three days; it is not skipped
  indefinitely.
- A security finding blocks merge. A false positive needs a documented inline suppression
  with a reason and lead approval; a blanket ignore file is not used.
- A red `main` blocks new merges until the revert or fix lands.
- Nightly failures are triaged the next working day; they do not block a merge but are not
  ignored.
- Workflow changes are themselves code: they require review, pinned actions, and a green run
  before they become required.
