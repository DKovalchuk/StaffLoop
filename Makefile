SHELL := /bin/bash
.DEFAULT_GOAL := help

UV ?= uv
UV_ENV := UV_CACHE_DIR=$(CURDIR)/.uv-cache UV_PYTHON_INSTALL_DIR=$(CURDIR)/.uv-python
COMPOSE ?= docker compose
DOCKER_CONFIG ?= $(CURDIR)/.docker
export DOCKER_CONFIG
APP := staffloop.bootstrap.app:create_app

.PHONY: help setup env dev down run lint fmt type test test-unit test-integration \
	test-acceptance test-e2e test-quality checkpoint coverage spec i18n security verify verify-full \
	migrate seed demo-reset images prod-up prod-down prod-migrate prod-smoke \
	prod-backup prod-restore

help:
	@echo "StaffLoop — common targets"
	@echo "  setup            create .env if missing; uv sync"
	@echo "  dev              docker compose up --build (app + postgres)"
	@echo "  run              uvicorn with reload (no docker)"
	@echo "  lint fmt type    static checks"
	@echo "  test-*           unit / integration / acceptance / e2e"
	@echo "  test-quality     qualitative test guards and wall-clock guard"
	@echo "  checkpoint       scaled self-review checklist (BASE=origin/main SCOPE=task|feature|release)"
	@echo "  coverage         unit+acceptance+integration coverage gates (80/90)"
	@echo "  spec i18n        spec_lint and glossary lint"
	@echo "  verify           lint + type + coverage + spec + i18n"
	@echo "  verify-full      verify + integration + e2e + security"
	@echo "  prod-*           production-like compose harness (T13 completes it)"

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
	$(UV_ENV) $(UV) run uvicorn $(APP) --factory --reload --host 0.0.0.0 --port 8000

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

security:
	$(UV_ENV) $(UV) run bandit -q -c pyproject.toml -r src -x tests -ll
	$(UV_ENV) $(UV) run pip-audit
	$(UV_ENV) $(UV) run cyclonedx-py environment -o sbom.cdx.json

verify: lint type test-quality coverage spec i18n

verify-full: verify test-integration test-e2e security

migrate:
	$(UV_ENV) $(UV) run alembic upgrade head

seed:
	@echo "seed is implemented in T02; no data loaded"

demo-reset:
	@echo "demo-reset is implemented in T02; no data reset"

images:
	docker build -t staffloop:dev .

prod-up:
	@test -f .env.prod || cp .env.prod.example .env.prod
	$(COMPOSE) -f compose.prod.yaml --env-file .env.prod up -d --build

prod-down:
	$(COMPOSE) -f compose.prod.yaml --env-file .env.prod down

prod-migrate:
	$(COMPOSE) -f compose.prod.yaml --env-file .env.prod run --rm migrate

prod-smoke:
	BASE_URL=http://127.0.0.1:8000 $(UV_ENV) $(UV) run pytest -m prod_smoke

prod-backup:
	./scripts/backup.sh

prod-restore:
	./scripts/restore.sh $(FILE)
