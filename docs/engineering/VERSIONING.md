# Versioning and releases (StaffLoop)

Status: normative. Versioning is SemVer 2.0 for the product, the API, the database, the
specification, policies, templates, and container images.

## 1. Product version

- SemVer 2.0: `MAJOR.MINOR.PATCH`.
- Submission version: **`v0.1.0`**.
- While the major version is `0`, the project follows the SemVer pre-1.0 convention:
  `feat` increments minor, `fix` increments patch, and a breaking change increments minor
  unless the lead explicitly decides to release `1.0.0`. Commitizen is configured with
  `major_version_zero = true` so a breaking change produces `0.(y+1).0`, not `1.0.0`.
- Pre-releases use `v0.2.0-rc.1`; build metadata is not used in the product tag.
- The version is declared once in `[project].version` in `pyproject.toml`; Commitizen
  uses `version_provider = "pep621"` and has no separate `version` key. Runtime code reads
  `importlib.metadata.version("staffloop")`; `APP_VERSION` is not an environment setting
  and must not override the reported version. The image also receives `VERSION`,
  `GIT_SHA`, and `BUILD_TIME` as build arguments.
- The version is present in `/version`, in the startup log, in the OCI image labels, and in
  the GitHub Release title.

## 2. Conventional Commits

Format: `type(scope)!: subject`.

Types:

| Type | Use |
|---|---|
| `feat` | user-visible capability |
| `fix` | defect fix |
| `docs` | documentation only |
| `test` | tests only |
| `refactor` | behaviour-preserving change |
| `perf` | performance improvement |
| `build` | build system or dependencies |
| `ci` | CI/CD only |
| `chore` | maintenance, no product behaviour |
| `revert` | revert a previous commit |

Scopes: `domain`, `app`, `infra`, `api`, `ui`, `db`, `i18n`, `docs`, `ci`, `deps`,
`release`, `security`. A scope is optional but recommended.

Examples:

```text
feat(absences): auto-approve annual leave up to three days
fix(AC-14): cap employer-paid sick days at fifteen per calendar year
docs(engineering): add the reliability thresholds
feat(api)!: change the request decision payload
```

Rules:

- Subject in the imperative mood, lower case, no trailing period, at most 72 characters.
- Body explains why and lists the AC/task IDs.
- A breaking change uses `!` and a `BREAKING CHANGE:` footer with the migration path.
- One logical change per commit. Squash merge produces one commit on `main` whose subject
  is the PR title.
- Commitizen validates the range: `uv run cz check --rev-range origin/main..HEAD`.

## 3. CHANGELOG

- Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) with an `Unreleased`
  section.
- Sections: `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`.
- Written for a human reviewer, not a commit dump. Every entry names the AC or task when it
  is user-visible.
- A PR with a user-visible or normative change adds an `Unreleased` entry.
- On release, the release-preparation tool moves the curated `Unreleased` entries into a
  new `## [X.Y.Z] - YYYY-MM-DD` section and leaves an empty `Unreleased` section.
- `cz bump --changelog` is not used: it regenerates the file from commit subjects and loses
  the curated entries. `cz bump --version-files-only` updates `[project].version` only.
- No entry is removed to make a release look smaller.

## 4. Release process

The lead performs releases. Agents never tag, publish, or create a GitHub Release.

1. Confirm `main` is green: lint, type, unit, integration, acceptance, coverage, spec-lint,
   i18n-lint, security, e2e.
2. Confirm the changelog and `SPEC_VERSION` are current.
3. From a clean `main`, run `make release-prep VERSION=X.Y.Z` (or
   `uv run python tools/prepare_release.py X.Y.Z`). It creates
   `chore/release-X.Y.Z`, bumps `[project].version` through Commitizen's PEP 621 provider,
   updates the root `uv.lock` entry, moves the curated `Unreleased` entries under
   `## [X.Y.Z] - YYYY-MM-DD`, and commits `chore(release): X.Y.Z`.
4. Push the branch, open the release PR, review the changelog and merge it after the
   required checks. Do not run `cz bump --changelog`; the changelog is curated.
5. Create an annotated tag on the merged release commit: `git tag -a vX.Y.Z -m "vX.Y.Z"`.
6. Push the tag; `release.yml` validates the tag (annotated, matching
   `[project].version`, reachable from `origin/main`, matching released changelog section)
   and then promotes the tested `sha-<commit>` digest to the release tag, generates the
   release SBOM, writes `SHA256SUMS`, attaches the evidence assets and creates the GitHub
   Release. The image itself is built once by `ci.yml` with Buildx provenance (`mode=max`);
   release promotion does not rebuild it. Cosign signing is not used in Tier-0 and is not
   claimed.
7. Verify the release: image digest, SBOM, checksums, GitHub Release notes, and a local
   `compose.prod.yaml` smoke test with the released digest.
8. Record the digest in the release notes and in `AGENT_RUN.md` when a reviewer bundle is
   produced. Never rewrite a released tag.

Artifacts attached to the GitHub Release: SBOM (`sbom.cdx.json`), checksums
(`SHA256SUMS`), `compose.prod.yaml`, `AGENT_RUN.md`, and the image digest file. Checksums
cover every generated release asset; the source archive is generated by GitHub. Provenance
is the Buildx attestation attached to the promoted image digest.

### 4.1 Rollback

- Application rollback: redeploy the previous image digest; do not rebuild from a branch.
- Database rollback: restore the pre-release backup (see
  [`PROD_HARNESS.md`](PROD_HARNESS.md)); Alembic downgrade is written when practical but is
  not the primary rollback mechanism.
- A schema migration is forward-only after merge; a defect is fixed by a new migration.
- A rollback is recorded in the release notes and in `docs/DECISIONS.md` when it changes a
  durable decision.

## 5. API versioning

- Public REST surface is under `/api/v1`. Operational endpoints are unversioned:
  `/healthz`, `/readyz`, `/metrics`, `/version`.
- The OpenAPI document is generated from the app and compared with the committed snapshot
  in `tests/contract/openapi.v1.json`. Any diff must be explained in the PR and match
  `SPEC/04_API.yaml`.
- Additive changes (new optional field, new endpoint, new error code) are allowed in
  `/api/v1`.
- Removing or renaming a field, changing a type, changing a status code, or changing
  semantics is breaking and requires `/api/v2`. Tier-0 does not implement v2.
- Deprecation: mark the field or route `deprecated: true` in OpenAPI, add a changelog entry,
  and keep it for at least one release before removal.
- Agent-tool contracts are versioned in `SPEC/12_AGENT_TOOLS.yaml`. A breaking input or
  output change requires a new contract version and a compatibility test.
- Errors remain RFC 7807 `application/problem+json` with a stable `code`; changing a code is
  a breaking contract change.

## 6. Database versioning

- Alembic, linear history, one head. `uv run alembic heads` must return exactly one
  revision.
- Revision file naming: `NNNN_short_description.py`, with a monotonic sequence and a
  descriptive slug.
- Merged revisions are immutable. A correction is a new revision, never an edit to a
  merged one.
- Every migration is tested:
  - `alembic upgrade head` against an empty PostgreSQL 16 database;
  - `alembic upgrade head` against a database at the previous release schema;
  - a data migration is run twice and is idempotent;
  - the app starts and the seed loads after the upgrade.
- Data migrations use `INSERT` with `ON CONFLICT DO NOTHING`, guarded updates, and batches.
  They do not depend on application code that may change later.
- Migrations are transactional where PostgreSQL allows it. Set `lock_timeout` (for example
  `3s`) for DDL that takes a strong lock; do not block the running app indefinitely.
- Downgrades are written when practical, but production rollback uses a backup and the
  previous image. A migration is not considered reversible merely because a downgrade
  function exists.
- The app exposes the current schema revision in `/version` as `schema_version`.

## 7. Specification version

- `SPEC_VERSION` lives in `SPEC/00_INDEX.md`; the current value is declared there (Phase 0
  was `1.1.0`).
- Patch: clarification, typo, formatting, no normative change.
- Minor: additive normative content (new field, route, scenario, tool) that does not break
  existing implementations.
- Major: a breaking normative change (renamed entity, changed status, removed route,
  changed legal default).
- The bump is in the same PR as the change. A major bump needs an ADR and lead approval.
- Features, tasks, and acceptance text are updated in the same PR as the specification.

## 8. Policy versions

- Policies are data, not code. A policy change is a new version with `effective_from` and,
  when relevant, `effective_to`.
- Version identifiers are stable strings, for example `leave_approval@1` and
  `leave_approval@2`.
- A version is immutable once effective. Editing an effective policy is forbidden; create a
  new version.
- Exactly one version of a policy key is active for an evaluation instant in
  `Europe/Chisinau`; selection is deterministic and recorded in the `DecisionTrace`.
- The 2028 fixture (22 working days) is a test fixture, not a legal claim and not active in
  2026. It is introduced as a new policy version without a code change.
- A trace stores the policy version and the facts snapshot, so a replay reproduces the
  original outcome after newer versions exist.

## 9. Template versions

- Document templates are versioned independently with IDs such as `offer.ro.v1`,
  `cim.ru.v1`, `ordin.en.v1`, and `adeverinta.ro.v1`.
- Every generated document stores the template version and SHA-256 of the rendered bytes.
- A template change creates a new version. Existing documents remain immutable and keep
  their version and hash.
- A template version is never reused for different content.
- The template registry maps a family and locale to the current version; old versions stay
  readable for regeneration and audit.

## 10. Image versions and digests

- Images are published to GHCR: `ghcr.io/dkovalchuk/staffloop`.
- Tags: `vX.Y.Z` (release), `sha-` plus the short commit SHA (every main build), and
  `latest` (convenience only).
- OCI labels: `org.opencontainers.image.version`, `org.opencontainers.image.revision`,
  `org.opencontainers.image.created`, `org.opencontainers.image.source`,
  `org.opencontainers.image.licenses` is `PolyForm-Noncommercial-1.0.0` (ADR-0017).
- `compose.prod.yaml` pins the image by digest using the `@sha256:` form. A tag alone is not
  sufficient for the production harness.
- The release notes publish the digest; the reviewer uses the same digest.
- Multi-arch builds are optional; the default release target is `linux/amd64`. If an
  `arm64` image is added, it is built and tested in the same release.
- Private GHCR images require a `read:packages` fine-grained PAT for the reviewer; the
  default `GITHUB_TOKEN` in Actions receives `packages: write` only in the release job.

## 11. Version exposure

`GET /version` returns the canonical `VersionResponse`:

```json
{
  "name": "StaffLoop",
  "version": "0.2.0",
  "spec_version": "1.10.0",
  "api_version": "v1",
  "git_sha": "633fbd40e6e18e6aad522d9f5df8d2623acdbc10",
  "build_time": "2026-12-18T13:00:00Z",
  "environment": "demo",
  "schema_version": "0008_export_tokens",
  "offline": true,
  "ai": "disabled"
}
```

`environment` is `demo`, `ai` or `prod_harness`; `spec_version` is a code constant checked
against `SPEC/00_INDEX.md`; `schema_version` is the current `alembic_version` row or
`unknown`; `git_sha` and `build_time` come from the image build arguments and are `unknown`
for source-only runs. No secrets, environment values, tokens, host paths, or PII are
returned. `/healthz` and `/readyz` stay minimal; use `/version` to identify a running
container without logs.

## 12. Compatibility

- Python 3.15 is the only supported runtime.
- PostgreSQL 16 is the only supported database.
- Ubuntu `latest` GitHub runners are the CI baseline; the prod harness is amd64 by default.
- A dependency upgrade that changes a supported runtime or database version is a minor
  release with a changelog entry and a CI matrix update; it is not a silent lockfile change.
