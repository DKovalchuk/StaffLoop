# CI/CD (StaffLoop)

Status: normative. Materialised in `.github/workflows/`, `compose.staging.yaml`,
`compose.prod.yaml`, the Makefile, and the scripts under `deploy/`. The model is
**build once, promote by digest**; production is local in Tier-0 (ADR-0015).

## 1. Principles

- Every PR runs the same checks locally (`make verify`) and in CI.
- Required checks are deterministic, time-bounded, and fail closed.
- No secret is available to a pull request; no LLM key exists in CI.
- Actions are pinned by full commit SHA; permissions are minimal; no `pull_request_target`.
- An image is built **once** on `main`, then promoted to staging and production by digest.
- Migrations are a separate job with a backup; the app rollback is by digest, the database is
  forward-only (expand/contract).
- The pipeline is ready for remote staging/production but is gated by
  `vars.CD_ENABLED` until a runner and an environment exist.

## 2. Stages

| Stage | Trigger | What runs | Gate |
|---|---|---|---|
| PR fast | PR to `main` | lint, type, unit, integration, acceptance, coverage, spec, i18n, security, checkpoint | required |
| PR deep | PR (path-filtered) | compose + Playwright e2e | required |
| Main | push to `main` | all PR gates + image build/push + SBOM/provenance | required |
| Staging | CI success on `main`, `CD_ENABLED=true` (self-hosted) or `make staging-up` locally | pull digest, migrate, deploy, smoke, e2e | staging smoke |
| Production | tag `v*` + approval (remote) or `make prod-up` (local) | promote digest, migrate, smoke | manual |
| Nightly | cron | e2e, mutation, pip-audit, restore drill | no |

`concurrency` cancels superseded PR runs and serializes staging/production deploys.

## 3. Workflows

| Workflow | Trigger | Purpose |
|---|---|---|
| `ci.yml` | PR to `main`, push to `main`, manual | gates; on `main` also builds and pushes the image |
| `e2e.yml` | PR, push to `main`, manual | compose + Playwright |
| `cd-staging.yml` | CI success on `main`, manual; `if vars.CD_ENABLED == 'true'` | deploy the main digest to staging, migrate, smoke |
| `release.yml` | tag `v*`, manual with tag | promote the existing digest to the semver tag, create the Release |
| `rollback.yml` | manual | redeploy a previous image digest to staging |
| `nightly.yml` | cron, manual | e2e, pip-audit, mutation/restore when available |

All workflows default to `permissions: contents: read`; write permissions are job-scoped.

## 4. PR gates

`ci.yml` runs, with a Postgres 16 service where needed:

- `lint`: ruff format/check, import-linter, test-quality, clock guard, checkpoint artifact;
- `type`: mypy `src/staffloop`;
- `unit`: `pytest -m unit`;
- `integration`: `alembic upgrade head` + `pytest -m integration` on an isolated schema;
- `acceptance`: `pytest -m acceptance`;
- `coverage`: combine unit/integration/acceptance; domain 90%, overall 80%, changed 85%;
- `spec-lint`, `i18n-lint`;
- `security`: gitleaks, bandit, pip-audit, SBOM.

`e2e.yml` builds the dev compose, waits for `/healthz`, runs Playwright, uploads artifacts.
A PR never receives repository secrets; it cannot push an image.

## 5. Build once

On a push to `main`, after every gate passes, the `image` job:

1. logs in to GHCR with `GITHUB_TOKEN` (`packages: write`, `id-token: write`);
2. builds `ghcr.io/dkovalchuk/staffloop` with Buildx, `provenance: mode=max`, `sbom: true`;
3. tags `sha-<full>` and `sha-<short>`; never `latest` on main;
4. records `image-digest.txt` as an artifact and in the job summary.

The digest is the deployment identity. Staging and production pull
`ghcr.io/dkovalchuk/staffloop@sha256:...`; nothing rebuilds for a different environment.

## 6. Staging

- Local: `make staging-up` builds `staffloop:staging`, starts `compose.staging.yaml` on port
  8001 with `.env.staging`, runs the migrate job, then `make staging-smoke`.
- Remote (ready, gated): `cd-staging.yml` runs on a runner labelled
  `[self-hosted, linux, staging]`, downloads the digest artifact, logs in to GHCR, runs the
  migrate job, `up -d`, then `/healthz`, `/readyz`, `/version`, and the prod smoke. It is
  disabled until `vars.CD_ENABLED=true` and the runner exists.
- Staging uses its own database/volumes and a seeded demo; it never touches local dev data.
- Before migrate: `scripts/backup.sh`; after migrate: smoke. A failed smoke blocks promotion.

## 7. Production

Tier-0 production is the **local prod harness**:

```bash
make prod-up        # compose.prod.yaml, migrate job, app on :8000
make prod-smoke
make prod-backup
make prod-restore FILE=...
```

A tag promotes the same tested digest in GHCR (`release.yml`). If a remote production is
added later, the GitHub Environment `production` gets required reviewers and the same
promote-by-digest workflow; no branch or code change is required. Rollback on the local
harness is `docker compose ... up -d` with the previous `IMAGE` tag/digest (documented in the
runbook); remote rollback uses `rollback.yml`.

## 8. Migrations and backup

- The `migrate` service runs `alembic upgrade head` once, before the app starts.
- Always take a backup before migrating an environment that holds data.
- Migrations follow expand → backfill → contract; a downgrade is documented and may be
  lossy, never the primary rollback.
- The migration test runs on an empty schema and on the previous release schema; exactly one
  Alembic head.
- `lock_timeout` is set in DDL migrations; long index builds use `CONCURRENTLY` outside the
  transaction when a real dataset exists.

## 9. GitHub settings

- Environments: `staging` (auto, no reviewers) and `production` (required reviewers when
  remote). Environment secrets/vars are not visible to PRs.
- Repository variable `CD_ENABLED` (default unset/false). When false, `cd-staging.yml` and
  `rollback.yml` are no-ops and do not queue indefinitely.
- Runner labels: `self-hosted`, `linux`, `staging`; production runner labels are added when
  remote production exists.
- Branch protection: intended settings in `BRANCHING.md`; the repository is public, so GitHub Free can enforce
  them (Q-10), so CI + contract are the fallback.
- No long-lived PAT; GHCR uses `GITHUB_TOKEN`. Add OIDC/cloud roles only when a cloud target
  exists.

## 10. Local commands

```bash
make verify                 # lint, type, test-quality, coverage (needs Postgres), spec, i18n
make verify-full            # + integration, e2e, security
make checkpoint             # scaled self-review (CHECKPOINTS.md)
make staging-env            # create .env.staging from the example
make staging-up             # build local image + prod-like staging on :8001
make staging-migrate        # run the migrate job only
make staging-smoke          # health/ready/version + prod smoke on :8001
make staging-down
make prod-up                # local production harness on :8000
make prod-smoke
make prod-backup / prod-restore
```

## 11. Security and supply chain

- gitleaks, bandit, pip-audit on every PR; SBOM artifact on PR and main.
- CodeQL is available on the public Free plan (ADR-0017); when T14 enables it, it runs in
  addition to these scans and never replaces them.
- Image build carries SBOM + provenance; cosign signing, trivy image scan, and SLSA
  attestation are added in T14.
- No secret in the repo; `.env*` is ignored except examples. Demo passwords are generated at
  seed time and never committed.
- A workflow change is reviewed like code and pinned by SHA; `actionlint` runs locally and in
  CI when available.

## 12. Limitations and next steps

- No persistent remote staging until a self-hosted runner/VM exists; `CD_ENABLED=false`.
- Production stays local for the demo; remote production is a later environment, not a
  branching change.
- Mutation testing and restore drills are Tier-1/nightly.
- K8s/GitOps, cosign, and multi-environment approvals are future layers; the digest promotion
  and compose contract are the seam.

## 13. Time-boxed Azure demo (T26)

ADR-0018 adds a temporary Azure Container Apps demo with scale-to-zero and ephemeral data.
It does not replace the local production harness or the release workflow:

- `cd-azure.yml` is manual (`workflow_dispatch`): it deploys a digest-pinned public GHCR
  image to one Container App with an app container and a PostgreSQL sidecar, uploads the
  static waiting page, and runs smoke checks. `operation=destroy` deletes the resource group.
- It uses GitHub OIDC and the `azure-demo` environment; no long-lived PAT or cloud secret is
  stored in the repository.
- `azure-cost-guard.yml` is scheduled/manual and deletes the resource group when actual
  month-to-date spend reaches the $2 budget. Azure budgets themselves only notify; cost
  reporting lag means the guard is a best-effort ceiling.
- The app's cold-start entrypoint (`staffloop.bootstrap.coldstart`) serves `/healthz`,
  `/readyz`, and `/wake-status` while it initialises the ephemeral database, seeds the demo,
  and only then starts uvicorn. The static page polls those endpoints and redirects.
- No merge to `main` deploys or creates a release. Tags and GitHub Releases remain manual and
  lead-owned; the existing `release.yml` contract is unchanged.
