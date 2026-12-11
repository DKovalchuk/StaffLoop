# Changelog

All notable changes to StaffLoop are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Normative architecture and code pattern guide (`docs/engineering/PATTERNS.md`); AGENTS.md,
  RULES.md, and DDD.md updated to reference it (D-22).

### Added

- T01 scaffold: Python 3.12/uv project, FastAPI app factory, health/version/metrics
  endpoints, DDD package layout, settings, clock, domain id helper, Alembic skeleton,
  tests, Docker dev/prod compose skeletons, Makefile, CI workflows, pre-commit and
  commitizen configuration.

### Security

- Private repository; no secrets committed; offline demo remains the default.
