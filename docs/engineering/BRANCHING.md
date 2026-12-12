# Branching, environments, and review (StaffLoop)

Status: normative. Model: **trunk-based** with `main` as the only permanent branch. There is
no `develop` branch. Testing contours are environments, not branches. See ADR-0015.

## 1. Branches

| Branch | Lifetime | Purpose |
|---|---|---|
| `main` | permanent | always releasable; every merge is a deployment candidate |
| `feat/*`, `fix/*`, `chore/*`, `docs/*`, `test/*`, `refactor/*`, `perf/*`, `build/*`, `ci/*` | hours to one working day | one task/PR |
| `release/x.y` | only during a stabilization window | release fixes; cut from `main`, merged back, deleted after the tag |
| `spike/*` | throwaway | investigation; never merged; findings go to an ADR/task |

Rules:

- Branch from the current `main`; rebase on `main` before review and merge.
- One task from `SPEC/09_TASKS.yaml` maps to one branch and one PR.
- Branch lifetime target: at most one working day; older than two days → split or close.
- No direct pushes to `main`. No force-push, no deletion of shared branches.
- A `release/x.y` branch is not an integration branch: only fixes for that release, and it is
  merged back to `main` before/at the tag.

### 1.1 Naming

`<type>/<task-or-AC>-<slug>`, lower-case kebab-case, at most 60 characters:
`feat/T05-policy-engine`, `fix/AC-14-sick-cap`, `chore/ci`, `docs/engineering-rules`,
`test/AC-13-easter`, `refactor/absence-mappers`, `perf/availability-cache`,
`build/uv-lock`, `ci/coverage-combine`.

## 2. Environment contours

| Contour | Source | Trigger | Purpose |
|---|---|---|---|
| Local dev | working tree | `make dev` | development, demo, offline |
| CI ephemeral | PR | every PR | unit, integration, acceptance, e2e, security, coverage |
| Preview (optional) | PR | label/manual | UI/demo check; never a merge gate |
| Staging | `main` | CI success + `CD_ENABLED=true` on a self-hosted runner; locally `make staging-up` | prod-like migrate/smoke/e2e/backup |
| Production | tag | manual approval (remote) or `make prod-up` (local) | release smoke, rollback |

`main` feeds staging; a tag promotes the tested staging artifact to production. There is no
branch whose only job is "staging".

## 3. Pull requests

- Open a draft PR early; mark it ready when CI is green.
- Title: Conventional Commits.
- Body: `.github/PULL_REQUEST_TEMPLATE.md` with task/AC, what/why, test matrix, checkpoint,
  risk/rollback, screenshots for UI.
- Size: at most **400 changed lines**, excluding `uv.lock`, OpenAPI snapshot, SBOM. A larger
  change is split into vertical slices that keep `main` green, or the lead records an
  exception.
- One logical change per PR; no drive-by refactor, dependency bump, or formatting mix.
- A PR that changes an AC includes the spec/feature/task mapping; a schema change includes
  the migration, migration test, and changelog.
- The checkpoint in the PR is generated with `make checkpoint BASE=origin/main SCOPE=task`
  and follows `CHECKPOINTS.md`.

## 4. Review and merge

- Every PR is reviewed by the independent reviewer agent and the human owner.
- Reviewer checks: AC/spec fidelity, DDD boundaries, tests/checkpoint, idempotency and
  resilience, i18n, migration safety, security, observability, scope.
- Approvals: 0 while there is one maintainer; 1 CODEOWNER after a second maintainer exists.
  An agent never approves its own work.
- **Squash and merge only**, delete the branch, linear history on `main`.
- After merge, verify `main` is green. A red `main` blocks new merges.
- Revert is a normal PR titled `revert: ...`, referencing the commit and the reason.

## 5. Branch protection

Intended `main` settings:

- require a pull request; no direct pushes;
- required checks: `lint`, `type`, `unit`, `integration`, `acceptance`, `coverage`,
  `spec-lint`, `i18n-lint`, `security`, `e2e`, and the image build on `main`;
- require branches up to date, conversation resolution, linear history;
- block force pushes and deletion;
- 0 approvals while one maintainer; 1 CODEOWNER after a second;
- administrators bypass only with a reason in the PR, reviewed at the next checkpoint.

Public-repo note: the repository is public, so GitHub Free can enforce branch protection; the
lead configures the settings above after the visibility change (ADR-0017). Until they are
configured, the same checks are enforced by `AGENTS.md`, CI on every PR, and manual review.
The intent is never silently dropped.

## 6. Releases

- Tags `vX.Y.Z` are annotated and created only from `main` by the lead after the release PR
  is green.
- `release.yml` **promotes** the `sha-<commit>` image to `vX.Y.Z`; it does not rebuild.
- A tag is immutable; a defect is a new patch release.
- A `release/x.y` branch, if used, is merged back and deleted after tagging.
- Agents never create/move tags, publish Releases, or push images.

## 7. Hotfixes

- Branch `fix/...` from `main`; smallest fix + regression test.
- Full checks; patch tag.
- If `main` contains unrelated unreleased work, the lead decides whether to release current
  `main` or revert the unrelated work; cherry-picking onto a release branch is not used
  unless a `release/x.y` is already open, in which case the fix goes there and is merged
  back.

## 8. Agent rules

- Branch from current `main`; never commit to `main`.
- Never force-push `main`, delete shared branches, or change protection/settings/secrets.
- Never create a tag, Release, or GHCR image.
- Keep one task per branch; report cross-owner changes instead of editing them.
- Record the commit SHA, gates, checkpoint, and anything not run in the final report.
- Do not resolve a reviewer's conversation on the reviewer's behalf.
