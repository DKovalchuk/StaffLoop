SHELL := /bin/bash
.DEFAULT_GOAL := help

UV ?= uv
UV_ENV := UV_CACHE_DIR=$(CURDIR)/.uv-cache UV_PYTHON_INSTALL_DIR=$(CURDIR)/.uv-python
COMPOSE ?= docker compose
DOCKER_CONFIG ?= $(CURDIR)/.docker
export DOCKER_CONFIG
APP := staffloop.bootstrap.app:create_app
STAGING_IMAGE ?= staffloop:staging

.PHONY: help setup env dev down run lint fmt type test test-unit test-integration \
	test-acceptance test-e2e e2e-prepare test-quality checkpoint coverage spec i18n documents-hash documents-seed security verify verify-full \
	migrate seed demo-reset images prod-up prod-down prod-migrate demo-seed prod-smoke \
	prod-backup prod-restore staging-env staging-up staging-down staging-migrate \
	staging-smoke staging-logs release-prep

help:
	@echo "StaffLoop — common targets"
	@echo "  setup            create .env if missing; uv sync"
	@echo "  dev              docker compose up --build (db, migrate, seed, app)"
	@echo "  run              uvicorn with reload (no docker)"
	@echo "  lint fmt type    static checks"
	@echo "  test-*           unit / integration / acceptance / e2e"
	@echo "  e2e-prepare      migrations + demo seed/reset for browser e2e"
	@echo "  test-quality     qualitative test guards and wall-clock guard"
	@echo "  checkpoint       scaled self-review checklist (BASE=origin/main SCOPE=task|feature|release)"
	@echo "  coverage         unit+acceptance+integration coverage gates (80/90)"
	@echo "  spec i18n        spec_lint and glossary lint"
	@echo "  verify           lint + type + coverage + spec + i18n"
	@echo "  verify-full      verify + integration + e2e + security"
	@echo "  staging-*        prod-like staging on :8001 (local image or tested digest)"
	@echo "  prod-*           production-like compose harness on :8000 (T13 completes it)"
	@echo "  release-prep     prepare the release branch, version and curated changelog (VERSION=x.y.z)"

setup: env
	$(UV_ENV) $(UV) sync

bootstrap: setup

env:
	@test -f .env || cp .env.example .env

dev: env
	$(COMPOSE) up --build

down:
	$(COMPOSE) down

run:
	$(UV_ENV) $(UV) run python -m staffloop --reload

lint:
	$(UV_ENV) $(UV) run ruff format --check .
	$(UV_ENV) $(UV) run ruff check .

fmt:
	$(UV_ENV) $(UV) run ruff format .
	$(UV_ENV) $(UV) run ruff check --fix .

type:
	$(UV_ENV) $(UV) run mypy src/staffloop

test:
	$(UV_ENV) $(UV) run pytest

test-unit:
	$(UV_ENV) $(UV) run pytest -m unit

test-integration:
	$(UV_ENV) $(UV) run pytest -m integration

test-acceptance:
	$(UV_ENV) $(UV) run pytest -m acceptance

e2e-prepare:
	$(UV_ENV) $(UV) run alembic upgrade head
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.seed --reset
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.documents_registry
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.demo_document

test-e2e:
	$(UV_ENV) $(UV) run pytest -m e2e

test-contract:
	@echo "contract tests are introduced with T14; no contract tests yet"

test-quality:
	$(UV_ENV) $(UV) run python tools/check_test_quality.py
	$(UV_ENV) $(UV) run python tools/check_clock.py

BASE ?= origin/main
SCOPE ?= task
checkpoint:
	$(UV_ENV) $(UV) run python tools/checkpoint.py --base $(BASE) --scope $(SCOPE)

coverage:
	$(UV_ENV) $(UV) run coverage erase
	$(UV_ENV) $(UV) run coverage run --parallel-mode -m pytest -m "unit or acceptance"
	$(UV_ENV) $(UV) run coverage run --parallel-mode -m pytest -m integration
	$(UV_ENV) $(UV) run coverage combine
	$(UV_ENV) $(UV) run coverage report --fail-under=80
	$(UV_ENV) $(UV) run coverage report --include="src/staffloop/domain/*" --fail-under=90

spec:
	$(UV_ENV) $(UV) run python tools/spec_lint.py

i18n:
	$(UV_ENV) $(UV) run python -m staffloop.i18n.lint

documents-hash:
	$(UV_ENV) $(UV) run python scripts/build_document_templates.py

documents-seed:
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.documents_registry

security:
	$(UV_ENV) $(UV) run bandit -q -c pyproject.toml -r src -x tests -ll
	$(UV_ENV) $(UV) run pip-audit
	$(UV_ENV) $(UV) run cyclonedx-py environment -o sbom.cdx.json

verify: lint type test-quality coverage spec i18n

verify-full: verify test-integration test-e2e security

migrate:
	$(UV_ENV) $(UV) run alembic upgrade head

seed:
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.seed
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.documents_registry
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.demo_document

demo-reset:
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.seed --reset
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.documents_registry
	$(UV_ENV) $(UV) run python -m staffloop.bootstrap.demo_document

images:
	docker build -t staffloop:dev .

prod-up:
	@test -f .env.prod || cp .env.prod.example .env.prod
	docker build -t staffloop:prod .
	IMAGE=staffloop:prod $(COMPOSE) -f compose.prod.yaml --env-file .env.prod up -d --remove-orphans
	@for _ in $$(seq 1 60); do \
		if curl -fsS http://127.0.0.1:8000/readyz >/dev/null; then \
			echo "prod harness: http://127.0.0.1:8000"; exit 0; \
		fi; \
		sleep 2; \
	done; \
	echo "prod harness did not become ready" >&2; exit 1

prod-down:
	$(COMPOSE) -f compose.prod.yaml --env-file .env.prod down

prod-migrate:
	IMAGE=staffloop:prod $(COMPOSE) -f compose.prod.yaml --env-file .env.prod run --rm migrate

demo-seed:
	IMAGE=staffloop:prod $(COMPOSE) -f compose.prod.yaml --env-file .env.prod run --rm --no-deps app \
		python -m staffloop.bootstrap.seed

prod-smoke:
	BASE_URL=http://127.0.0.1:8000 $(UV_ENV) $(UV) run pytest -m prod_smoke

staging-env:
	@test -f .env.staging || cp .env.staging.example .env.staging

staging-up: staging-env
	docker build -t $(STAGING_IMAGE) .
	IMAGE=$(STAGING_IMAGE) $(COMPOSE) -f compose.staging.yaml --env-file .env.staging up -d --remove-orphans
	@echo "staging: http://127.0.0.1:8001"

staging-down:
	IMAGE=$(STAGING_IMAGE) $(COMPOSE) -f compose.staging.yaml --env-file .env.staging down

staging-migrate: staging-env
	IMAGE=$(STAGING_IMAGE) $(COMPOSE) -f compose.staging.yaml --env-file .env.staging run --rm migrate

staging-smoke:
	@for path in healthz readyz version; do \
		curl -fsS "http://127.0.0.1:8001/$$path" >/dev/null; \
	done
	@echo "staging smoke: ok"

staging-logs:
	IMAGE=$(STAGING_IMAGE) $(COMPOSE) -f compose.staging.yaml --env-file .env.staging logs -f --tail=100

prod-backup:
	./scripts/backup.sh

prod-restore:
	./scripts/restore.sh $(FILE)

release-prep:
	@test -n "$(VERSION)" || { echo "usage: make release-prep VERSION=x.y.z" >&2; exit 2; }
	$(UV_ENV) $(UV) run python tools/prepare_release.py "$(VERSION)"
