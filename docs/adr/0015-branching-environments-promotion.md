# ADR-0015: Trunk-based branches, environment contours, and build-once promotion

- **Status:** Accepted (owner approved 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** product owner, project lead
- **Related:** `docs/engineering/BRANCHING.md`, `docs/engineering/CI_CD.md`,
  `docs/engineering/PROD_HARNESS.md`, `docs/DECISIONS.md` D-30

## Context

The repository started trunk-based: short-lived branches, squash-merge to `main`, CI on PR
and on `main`, a tag-triggered release workflow that rebuilds the image, and a local
production-like compose harness. There was no `develop` branch, no staging environment, no
promotion by digest, no environment approval, and no rollback workflow.

The owner asked for a CI/CD model that is closer to industry practice and ready to grow. The
question of `develop` is a process question, not a testing-contour question: a branch is not
an environment. The project is still a small team and the production target is local, so the
model must be honest about what it can verify today while leaving the seams for a remote
staging/production later.

## Decision

1. **Branching is trunk-based.** `main` is the only permanent branch and is always
   releasable. Work happens on short-lived `feat/`, `fix/`, `chore/`, `docs/`, `test/`,
   `refactor/`, `perf/`, `build/`, `ci/` branches. There is **no `develop`**.
2. **Release branches are optional and temporary.** `release/x.y` may be cut from `main`
   when a stabilization window is required; only fixes for that release go there; it is
   merged back to `main` (or fast-forwarded) and deleted after the tag. It is not a second
   integration branch.
3. **Environments are the testing contours**, not branches:
   - local dev compose;
   - ephemeral CI (unit/integration/acceptance/e2e);
   - optional preview per PR;
   - staging, a prod-like local compose (`compose.staging.yaml`, port 8001) for now, with a
     self-hosted runner workflow gated by `CD_ENABLED`;
   - production, the local prod harness (`compose.prod.yaml`) for now, with the GitHub
     Environment `production` reserved for a future remote deployment.
4. **Build once, promote by digest.** CI on `main` builds and pushes an immutable image
   (`sha-<full>`, `sha-<short>`) with SBOM and provenance. Staging and production consume the
   same digest; release retags the existing digest; no workflow rebuilds an artifact for a
   different environment.
5. **Migrations are a separate job.** Backup → `alembic upgrade head` → smoke happens before
   the app rollout. The application rollback is by image digest; database changes are
   forward-only and follow expand/contract.
6. **CD is off by default.** `vars.CD_ENABLED` is unset/false until a staging runner exists;
   the workflows are present and reviewable but do not block merges or queue forever.
7. **GitHub Environments** `staging` and `production` hold environment secrets/vars and
   (for production, when it becomes remote) required reviewers. No long-lived PAT is added;
   GHCR uses `GITHUB_TOKEN` with least privilege.

## Consequences

- A merge to `main` is deployable; there is no long-lived integration branch to drift.
- The team gets a real promotion path without a server: local staging and local production
  use the same compose contract as a future runner.
- Hotfixes go through `main` and a patch tag; a release branch, if used, receives the fix and
  is merged back.
- Repo settings (branch protection, environments, `CD_ENABLED`, runner labels) must be
  documented and configured; GitHub Free private still cannot enforce branch protection, so
  the contract + CI remains the fallback (Q-10).
- The first remote staging deploy will need a self-hosted runner, `.env.staging`, and a
  backup/restore drill; none of that changes the branch model.

## Alternatives considered

- **Git Flow-lite with a permanent `develop`:** valid for teams with a separate QA gate, but
  it adds a second integration branch, double merges, and a slower feedback loop. Rejected
  for this team size; can be adopted later as a process change without rewriting the
  pipeline, because environments are already separate.
- **Rebuild the image in `release.yml`:** rejected; artifacts must be promoted, not rebuilt,
  so SBOM/provenance and the tested bytes stay identical.
- **Deploy to production automatically from `main`:** rejected while production is local and
  there is no server; the workflow is gated and the local harness is the supported path.
- **Kubernetes/GitOps now:** out of scope; the compose contract and digest promotion are the
  seam for a later GitOps migration.
