# Branching and review (StaffLoop)

Status: normative. The model is trunk-based development with a protected `main`. There is
no `develop` branch and no long-lived release branch.

## 1. Branches

- `main` is the only permanent branch. It is always releasable.
- Work happens on short-lived branches created from the current `main`.
- One task from `SPEC/09_TASKS.yaml` maps to one branch and one pull request.
- Branch lifetime target: at most one working day. A branch older than two days is split or
  closed.
- Rebase on `main` before review and before merge. Do not merge `main` into the branch;
  keep history linear.
- Force-push is allowed only on your own task branch, only with `--force-with-lease`, and
  never after a reviewer has submitted a review without asking. `main` is never
  force-pushed.

### 1.1 Naming

Pattern: a type prefix, a task or AC identifier, and a short kebab-case slug, joined by
hyphens. Every segment is lower case.

| Prefix | Use | Example |
|---|---|---|
| `feat/` | new capability | `feat/T05-policy-engine` |
| `fix/` | defect | `fix/AC-14-sick-cap` |
| `chore/` | maintenance, tooling | `chore/ci` |
| `docs/` | documentation | `docs/engineering-rules` |
| `test/` | tests only | `test/AC-13-easter` |
| `refactor/` | behaviour-preserving change | `refactor/absence-mappers` |
| `perf/` | performance | `perf/availability-cache` |
| `build/` | dependencies, packaging | `build/uv-lock` |
| `ci/` | pipeline only | `ci/coverage-combine` |
| `spike/` | throwaway investigation, never merged | `spike/policy-simulation` |

Rules: lower case, kebab-case, at most 60 characters, no spaces, no personal names. The
task or AC identifier comes first so the branch is searchable. A `spike/` branch is deleted
after the findings are written into an ADR or a task; it is never merged.

## 2. Pull requests

- Open a draft PR early, then mark it ready when CI is green.
- Title: Conventional Commits, for example
  `feat(absences): auto-approve annual leave up to three days`.
- Body: use `.github/PULL_REQUEST_TEMPLATE.md`. It requires task/AC, what/why, test
  evidence, risk, rollback, UI screenshots when applicable, and the DoD checklist.
- Size: at most **400 changed lines**, excluding `uv.lock`, `openapi.v1.json`, and generated
  SBOM files. If the change is intrinsically larger, split it into vertical slices that each
  leave `main` green. A size exception is stated in the PR and approved by the lead.
- Review time target: at most one working day. A PR that cannot be reviewed in a day is too
  large.
- One logical change per PR. Do not mix a refactor with a behaviour change, a dependency
  bump with a feature, or formatting with logic.
- A PR that changes an AC includes the spec patch, the feature update, and the task mapping
  in the same PR.
- A PR that changes the database includes the migration, the migration test, and the
  changelog entry in the same PR.
- Do not commit generated artifacts except the committed OpenAPI snapshot, the lockfile, and
  test fixtures that are intentionally versioned.

## 3. Review

- Every PR is reviewed by the reviewer agent and by the human owner.
- The reviewer agent is independent: it did not author the change and does not edit it.
- The reviewer checks: AC fidelity, spec-first compliance, DDD boundaries, tests-first
  evidence, coverage, idempotency and resilience, i18n, migration safety, security, and
  observability. It reports findings by severity and never merges.
- The human owner makes the final decision, including any exception.
- The author self-reviews the diff before requesting review: no debug code, no secrets, no
  unrelated files, no placeholder comments, no stale TODOs.
- Review comments are resolved or explicitly deferred with an issue. Conversation
  resolution is required before merge.

### 3.1 Approvals

- While there is one maintainer, required approvals are **0**; the human owner reviews and
  merges, and any admin bypass is recorded in the PR with a reason.
- When a second maintainer joins, required approvals become **1** from a CODEOWNER, stale
  approvals are dismissed on new commits, and the last push must be approved.
- CODEOWNERS default: `* @DKovalchuk` (root `CODEOWNERS`).
- A reviewer who is also the author cannot approve. An agent cannot approve a human's or
  another agent's work.

## 4. Merge strategy

- Squash and merge only. The squashed commit subject is the PR title; the body carries the
  PR description and the AC/task references.
- Delete the branch after merge.
- Linear history on `main`; merge commits are not created.
- No merge queue is assumed: it is not available on every plan. Merge order follows task
  dependencies (T01 before T02, and so on).
- After merge, verify that `main` is green. A red `main` blocks new merges until fixed.
- A revert is a normal PR with `revert:` in the title; it references the reverted commit and
  the reason.

## 5. Branch protection

`main` protection settings:

- Require a pull request before merging; direct pushes are disabled.
- Required status checks: `lint`, `type`, `unit`, `integration`, `acceptance`, `coverage`,
  `spec-lint`, `i18n-lint`, `security`, `e2e`.
- Require branches to be up to date before merging.
- Require conversation resolution before merging.
- Require linear history.
- Block force pushes and branch deletion.
- Approvals: 0 while there is one maintainer; 1 CODEOWNER after a second maintainer exists.
- Dismiss stale approvals when new commits are pushed (when approvals are enabled).
- Administrators: the solo maintainer may bypass only with a reason recorded in the PR; the
  bypass is logged and reviewed at the next checkpoint. Do not disable the protection.
- Signed commits and signed tags are Tier-1, not Tier-0.

Private-repository caveat: branch protection and required checks on a private repository
depend on the GitHub plan. If the repository is on a plan where protection is unavailable,
the same checks are enforced by the `AGENTS.md` contract, CI on every PR, and the lead's
manual review; the gap is recorded in `docs/DECISIONS.md` until the plan is upgraded. The
`main`-protection intent is never silently dropped.

## 6. Release tags

- Tags are created only from `main` by the lead, after the release PR is merged and `main`
  is green.
- Tag format: annotated `vX.Y.Z`, for example `v0.1.0`.
- Agents never create or move tags and never publish a GitHub Release.
- A tag is immutable. A defect is fixed in a new patch release.
- Release branches are not used; the tag points at a commit on `main`.

## 7. Hotfixes

- Create `fix/AC-14-sick-cap` (or the issue-specific equivalent) from the current `main`.
- Apply the smallest fix; include a regression test that fails without it.
- Run the full required checks; the patch release increments PATCH.
- If `main` contains unrelated unreleased work, the lead decides whether to release the
  current `main` or to revert the unrelated work first. Cherry-picking onto a release branch
  is not used.

## 8. Agent rules

- Branch from the current `main`; never commit to `main`.
- Never force-push `main`; never delete or rewrite shared branches.
- Never change branch protection, repository settings, secrets, environments, or access.
- Never create a tag, GitHub Release, or GHCR image.
- Push only the task branch and open a PR only when the task brief allows it. If the agent
  cannot push, deliver a patch plus the exact commands to the lead.
- Keep the branch scoped to the task; if a cross-owner file is needed, stop and report.
- Record the commit SHA and the test evidence in the final report.
- Do not resolve a review conversation on behalf of the reviewer; reply and let the reviewer
  resolve it.

## 9. CODEOWNERS

```text
# Default owner for the whole repository.
* @DKovalchuk
```

The file is at the repository root. When additional maintainers join, path-specific entries
are added for `SPEC/`, `docs/engineering/`, `.github/`, and `src/staffloop/domain/` so that
the relevant owner is requested automatically.
