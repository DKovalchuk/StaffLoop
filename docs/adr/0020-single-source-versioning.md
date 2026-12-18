# ADR-0020: Single-source product version and release validation

- **Status:** Accepted (owner approval 2026-12-18)
- **Date:** 2026-12-18
- **Deciders:** product owner, project lead
- **Related:** ADR-0015, ADR-0019, `docs/engineering/VERSIONING.md`,
  `docs/engineering/BRANCHING.md`, `docs/DECISIONS.md`, `SPEC/04_API.yaml`,
  `SPEC/05_UI.md`, `SPEC/19_DELIVERY_SECURITY.md`, `SPEC/20_TRACING.md`, release 0.2.0
  (PR #150, PR #151)

## Context

Release 0.2.0 showed that the documented versioning model and the repository did not
match. The product version was declared in several independent places:

- `[project].version` and `[tool.commitizen].version` in `pyproject.toml`;
- the literal `__version__` in `src/staffloop/__init__.py`;
- `APP_VERSION` in `compose.yaml`, the three `.env*.example` files and the prod-harness
  documentation;
- the acceptance test literal, the OpenAPI `info.version`, and the generated `uv.lock`
  workspace entry.

`cz bump 0.2.0` updated only `[tool.commitizen].version`, because the default Commitizen
version provider reads that key. The package metadata, runtime `/version`, compose
defaults and tests still said 0.1.0 and had to be amended manually. `cz bump --changelog`
also regenerated `CHANGELOG.md` from commit subjects, which would have discarded the
manually written Keep-a-Changelog entries; the 0.2.0 release therefore rolled the
`Unreleased` section by hand.

The reverse drift existed as well: `VERSIONING.md` claimed `major_version_zero = true`,
a single version source exposed through `importlib.metadata`, OCI labels/build arguments,
and a `/version` payload with `spec_version` and `schema_version`; none of these were
implemented. `SPEC/04_API.yaml` requires
`version, spec_version, api_version, git_sha, build_time, environment`, while the
endpoint returned `name, version, env, offline, ai`. The endpoint also let an
`APP_VERSION` environment variable override the product version, and the image carried
no OCI labels or build identity arguments.

The existing layered model is sound and worth keeping: SemVer for the product, `/api/v1`
for the HTTP contract, an independent `SPEC_VERSION`, Alembic revisions for the schema,
immutable `policy@N` and template versions, and immutable image digests. The defect is
the lack of a single source of truth and of release-time validation.

## Decision

1. **Keep SemVer 2.0 and the layered model.** The product version stays `MAJOR.MINOR.PATCH`;
   API, spec, schema, policy, template and image versions remain independent. While the
   major version is 0, Commitizen runs with `major_version_zero = true`: a breaking
   change increments the minor version unless the lead explicitly declares 1.0.0.
2. **One product version source: `[project].version` in `pyproject.toml`.**
   Commitizen uses `version_provider = "pep621"` and has no `version` key in
   `[tool.commitizen]`. Runtime code reads the installed distribution version through
   `importlib.metadata.version("staffloop")`; `Settings.app_version` is a read-only
   property. `APP_VERSION` is removed from compose, environment examples and settings;
   the version is never supplied by an environment variable.
3. **Keep the curated changelog, not a commit dump.** A release PR moves the entries under
   `## [Unreleased]` into `## [X.Y.Z] - YYYY-MM-DD` and leaves a fresh empty
   `Unreleased` section. `cz bump` is used only to update version files
   (`--version-files-only`); `cz bump --changelog` is not part of the release process.
   A small release-preparation tool updates the version, the curated changelog and the
   root `uv.lock` entry, and creates the release commit on a branch; `cz check` and the
   normal PR gates still validate it.
4. **Tags and releases are validated, not assumed.** `release.yml` runs only after all
   required checks on `main` and verifies, before promoting an image, that:
   the tag is annotated; the tag matches `v` plus `[project].version`; the tag's commit is
   an ancestor of `origin/main`; and `CHANGELOG.md` contains the matching released
   section. The existing image-existence check remains. The lead still creates the tag and
   the GitHub Release; this ADR does not make release publication automatic on merge.
5. **`/version` exposes one canonical response.** The endpoint returns the product name,
   product version, `spec_version`, `api_version`, `git_sha`, `build_time`, `environment`,
   `schema_version`, `offline` and `ai`. `spec_version` is a code constant checked against
   `SPEC/00_INDEX.md` by a test; `schema_version` comes from `alembic_version` (or
   `unknown` when the database is absent); `environment` is `prod_harness`, `ai` or
   `demo`; `git_sha` and `build_time` come from image build arguments and are `unknown`
   for source-only runs. `SPEC/05`, `SPEC/19`, `SPEC/20` and `VERSIONING` are aligned with
   this response, and the normative change bumps `SPEC_VERSION`.
6. **Images carry their identity.** `Dockerfile` accepts `VERSION`, `GIT_SHA` and
   `BUILD_TIME` build arguments and writes OCI labels
   (`org.opencontainers.image.version`, `.revision`, `.created`, `.source`, `.licenses`).
   CI passes those arguments; the release workflow continues to promote the digest built
   by `ci.yml` and never rebuilds the image.
7. **Out of scope.** Switching to CalVer, Release Please or another release bot,
   product/API major-version changes, and declaring 1.0.0 remain separate decisions.
   `SPEC_VERSION` remains independent of the product version.

## Implementation slices

| Slice | Work | PR |
|---|---|---|
| Single source and decision | ADR-0020 and `DECISIONS.md`; `pyproject.toml` Commitizen provider and pre-1.0 flag; `importlib.metadata` version; remove `APP_VERSION`; docs and tests | This ADR PR |
| Release preparation and guard | Release-preparation tool, `uv.lock` update, curated changelog roll, tag guard in `release.yml`, tests and `VERSIONING` release steps | Follow-up PR |
| Version contract and image identity | `/version` response, constants/migration head helper, Dockerfile build arguments and OCI labels, CI build arguments, SPEC/05/19/20 and `VERSIONING` §10–§11, `SPEC_VERSION` bump | Follow-up PR |

## Consequences

- A release no longer edits the product version in a dozen places; changing
  `[project].version` changes the package metadata, `/version`, the footer, logs and the
  OpenAPI application version together.
- The curated changelog remains reviewable instead of being regenerated from commit
  subjects; the release-preparation tool only moves existing entries.
- A tag cannot promote an image for a different version, and an annotated tag can be
  traced to `main` and to a changelog section.
- `APP_VERSION` is removed; a stale `.env` no longer lies about the running version.
  Local source runs report `git_sha: unknown` and `build_time: unknown` until an image is
  built, which is visible and honest.
- `/version` gains fields and replaces `env` with `environment`; `/version` is an
  unversioned operational endpoint and this is a pre-1.0 minor release change. No database
  migration or domain change is involved.
- `SPEC_VERSION` and `API_VERSION` are small code constants with repository tests that
  compare them with `SPEC/00_INDEX.md` and the API contract; forgetting a bump fails CI
  rather than silently drifting.
- The release remains a deliberate lead action: the tool prepares a PR and CI validates
  it; the tag, promotion and GitHub Release are still created explicitly after merge.
