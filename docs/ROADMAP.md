# Roadmap StaffLoop

> **Актуализировано:** 2026-12-14 по `origin/main` `919a3f8` (`SPEC_VERSION 1.8.16`;
> T17 E1/E2, T22a/b, T14e влиты; T14f — этот PR). CI `main` зелёный (run
> [49268872546](https://github.com/DKovalchuk/StaffLoop/actions/runs/49268872546), E2E
> [49268872606](https://github.com/DKovalchuk/StaffLoop/actions/runs/49268872606)).
> Локальный `make verify-full` зелёный: lint (591 files), type (298 files), test-quality
> (1587 tests), coverage — **1420 passed** (unit+acceptance) и **386 passed** (integration),
> overall **90%**, domain **92%** (гейты 80/90/85), spec 0/0, i18n ok, integration
> **386 passed**, e2e **140 passed**, security (bandit/pip-audit/SBOM) и gitleaks без
> находок. Собрано **1211 unit / 386 integration / 209 acceptance / 140 e2e**.
> Release evidence: [R-0.1.0 checkpoint](checkpoints/R-0.1.0-2026-12-14.md). Тег `v0.1.0`
> и публикация — за lead (VERSIONING.md §4).

## Принцип

Сначала — implementation-ready спецификация и правила. Потом — вертикальные срезы трёх
треков. Видео — не после «всего», а как только три трека и HR-disabled anchor проходят
end-to-end. Критерий готовности продукта: **видео можно записать без поддельных экранов.**

## Phase 0 — спецификации и правила

Цель: агент начинает `T01` без проектных вопросов; человек за 10 минут понимает продукт,
границы автоматизации и юридические допущения.

Артефакты: `SPEC/00…20`, `specs/features/AC-*.feature`, `docs/PROJECT.md`,
`docs/DECISIONS.md`, `docs/ROADMAP.md`, `docs/engineering/*`, `AGENTS.md`,
`CONTRIBUTING.md`, `SECURITY.md`, `CODEOWNERS`, `docs/legal/*`, `config/*`,
`tools/spec_lint.py`, ADR 0001–0017; Gherkin на все AC; `spec_lint` зелёный.

Оценка: ~14 agent-hours. **CP0:** завершён 2026-12-11.

## Phase 1 — фактическое состояние

В `main` влиты T01–T17 (T08 — application/API, T17 — полный hiring UI включая F-13 и P13;
T09 — backend/API/UI; T10 — документы), T11 (15/15 tools), T12, T13, T14a/c/d/e,
T16a/T16b, T18–T25 и UI-шелл T07/T07b с Playwright-паком. Схема — миграции `0001–0008`,
один head; seed `2.3.0`; `SPEC_VERSION 1.8.16`.

Три потока работают на application/API-границе; документы генерируются, скачиваются и
собираются в dossier; UI покрывает кабинет, заявки, календари, inbox менеджера, trace
viewer, ledger, P03 resignation, P09 offboarding и срезы найма P08a/P08b/CV profile/
интервью/F-11. JSON-логи, correlation ID, i18n и production-like harness влиты.

### Сводка

| Состояние | Задачи |
|---|---|
| **Готово** | T01–T14 (включая T14a/c/d/e/f и T17), T16, T18–T25 |
| **В работе** | — |
| **Не начато** | T15 (видео) |

### Статус задач

| ID | Объём | Статус | Evidence / что осталось |
|---|---|---|---|
| T01 | Scaffold, uv, app factory, DDD layout, compose, Makefile, CI, coverage | **Готово** | PR #1 |
| T02 | Домен, schema v2, mappers, Alembic, seed, clock, audit/outbox | **Готово** | PR #9, #11, #15–#28 |
| T03 | Auth/session, RBAC/ABAC, SoD, delegation, admin API, idempotency | **Готово** | PR #33–#35 |
| T04 | Availability, schedules, holidays, accrual, coverage, blackout | **Готово** | PR #29–#32; F-T04 checkpoint; API evidence T16a/T16b |
| T05 | Policy engine, AST, versions, trace, replay, veto, alternatives | **Готово** | PR #37; F-T04 checkpoint |
| T06 | Requests/approvals, reservations, outbox/DLQ, notifications, sick | **Готово** | PR #40–#42, #44; API evidence T16b |
| T07 | UI shell, cabinet, requests, calendars, inbox, trace, ledger | **Готово** | PR #55; T07b — #57; e2e-пак — #58 |
| T08 | Hiring: requisition → candidate → slots → scorecards → offer → hire | **Готово (API/домен)** | PR #39; UI — T17 |
| T09 | Offboarding, notice/compensation, checklist, date-X revocation, P03/P09 | **Готово** | PR #45, #47, #53, #54; документы — T10 |
| T10 | 4 семейства DOCX × 3 локали, dossier ZIP, pontaj/borderou | **Готово** | PR #60, #63–#66, #68–#73, #75–#84; AC-11; native RO review — DOC-P2 |
| T11 | AI layer, tool gateway, offline, resilience, evals | **Готово** | #46, #48–#52; T20/T21 добавили offboarding, payroll, `make_offer` и `accept_offer` (T21c); T22 — AC-07/AC-12 acceptance + checkpoint F-T11 |
| T12 | i18n complete, glossary, plural lint, DOCX labels | **Готово** | PR #115: onboarding-ключи ru/ro/en, missing-key scan, SPEC/07 1.1.1 |
| T13 | Observability, prod harness, backup/restore, runbook | **Готово** | PR #105, #107, #109: JSON logs, request/startup, prod smoke, runbook, restore chain, loopback ports |
| T14 | E2E, security, SBOM, release, README, AGENT_RUN | **Готово** | T14a — #93; T14c — #123/#124; T14d — #122; T14e — #133; T14f — этот PR (R-0.1.0 checkpoint, `make verify-full` зелёный); тег/публикация — lead |
| T15 | Видео ≤120 с, субтитры, озвучка | **Не начато** | — |
| T16 | Rebinding AC-02/03/13/16 на API-границу, accrual gate | **Готово** | PR #113, #114, #118, #119; F-T04 checkpoint |
| T17 | UI найма P08 + P13 | **Готово** | #94 (P08a), #110 (P08b), #111 (F-09), #112 (CV profile), #117 (interview/F-11), #121 (scorecards/scoped interviewer), #126 (F-13 offer wizard), #129 (P13 accept page) |
| T18 | Seed: Technology unit + Backend Developer position | **Готово** | PR #67; seed `2.3.0`; AC-01 на seeded ids |
| T19 | Hire decision evidence (AC-01) | **Готово** | PR #92: D-55 audit pair + integration test |
| T20 | Offboarding agent tools | **Готово** | PR #98, #101, #102 + integration tests AC-05/06/09/12 |
| T21 | Payroll export, download token, make_offer/accept_offer | **Готово** | T21a — #103, #104, #108; T21b — #116; T21c — #120 |
| T22 | Agent tools acceptance evidence (AC-07/AC-12) | **Готово** | acceptance `test_ac07_offline`/`test_ac12_agent_tools`, denial audit, checkpoint F-T11; этот PR |
| T23 | Correlation foundation | **Готово** | PR #80 |
| T24 | Correlation persistence (audit/events/trace/outbox) | **Готово** | PR #85 |
| T25 | Correlation в agent tools/LLM | **Готово** | PR #88 |

### Что уже можно показать в демо

- вход, роли, demo switcher, delegation, SoD и HR-disabled anchor (AC-06);
- заявки на отпуск/больничные: политика, DecisionTrace, veto, ranked alternatives,
  баланс/календарь/outbox — API и UI (AC-02/03/04/09/14/16);
- кабинет, профиль, директория, payroll/growth/schedule, company events, manager/HR/finance
  desks (часть — явно помеченные demo-моки T07b);
- календарь сотрудника и команды, inbox менеджера, trace viewer, automation/human ledger,
  demo clock/reset (T07);
- offboarding: resignation, notice/last working day/compensation, P09 checklist, date-X
  revocation и архивация (T09);
- документы (T10): 12 DOCX-шаблонов (offer/cim/ordin/adeverinta × ro/ru/en) с
  `X-Document-SHA256`, dossier ZIP, pontaj/borderou CSV и offer/CIM в ответах найма (AC-11);
- hiring: API/application (T08) и полный UI T17 — P08a requisitions, P08b candidate board,
  F-09 creation, CV profile с цитатами, interview panel, F-11 wizard, F-13 offer wizard и
  P13 accept page; hire-flow e2e (T14e);
- agent tools: все 15 инструментов, two-phase confirm, идемпотентность,
  audit `actor=agent`, offline LLM и NL intake (T11/T20/T21a/T21b);
- i18n ru/ro/en, dark theme, локализованные календари (T07/T12);
- JSON-логи с request/correlation ID, `/metrics`, `/healthz`, `/readyz`, `/version`,
  prod harness, backup/restore и runbook (T13).

### Чего не хватает для «видео без поддельных экранов»

1. **T15:** запись ≤120 с, три субтитра, озвучка, raw manifest.
2. **Релиз:** annotated tag `v0.1.0`, публикация release notes/digest/ассетов — за lead
   (VERSIONING.md §4); `make verify-full` и R-0.1.0 checkpoint готовы.

## План до сдачи

| Волна | Задачи | Условие старта | Выход |
|---|---|---|---|
| **0 — сейчас** | T15 | T14 зелёный (R-0.1.0) | видео, субтитры, озвучка, raw manifest |
| **Release** | tag `v0.1.0` (lead) | T15 и все обязательные гейты | release bundle, digest, SBOM, SHA256SUMS, demo |

Оценка остатка: T15 ~3 ч плюс release-тег/публикация lead; всё остальное по гейтам
закрыто. Оценка — порядок величины, не обещание даты.

## Контрольные точки

| Точка | Статус | Критерий / что осталось |
|---|---|---|
| CP0 | **пройдена** 2026-12-11 | spec_lint зелёный, все AC имеют feature/task |
| CP1 | **пройдена** | T01/T02: каркас, домен, миграции, seed, clock, CI |
| CP2 | **пройдена** | T04–T06 влиты; T16 API evidence зелёная (F-T04 checkpoint) |
| CP3 | **пройдена** | T08/T09/T10: документы, dossier, экспорты, offer/CIM (AC-11) |
| CP4 | **пройдена** | T11 15/15, F-T11/T22 evidence, T20/T21 готовы, T12/T13 готовы, T17 готов |
| CP5 | **пройдена** 2026-12-14 | T14a/c/d/e/f: `make verify-full` зелёный, [R-0.1.0 checkpoint](checkpoints/R-0.1.0-2026-12-14.md), PR #93/#122/#123/#124/#133 + этот PR; релизный тег — lead |
| CP6 | **не пройдена** | T15: видео и отправка |

## Остаточные риски и ограничения

- T15 (видео) — последний блокер критерия «видео без поддельных экранов»; критический
  путь закрыт до T15.
- `semgrep` и image-скан `trivy` не подключены в Tier-0; gitleaks, bandit, pip-audit и
  CycloneDX SBOM работают в CI. Это release-hardening follow-up, не заявляется как готовое.
- Provenance — Buildx attestation (`mode=max`); cosign-подпись не используется и не
  заявляется.
- Публичного demo URL, TLS, multi-instance и реальных SSO/CNAS нет по дизайну.
- Нативная проверка RO-терминов (DOC-P2) остаётся Tier-1.

## Cut-list (в порядке отрезания)

1. RO-озвучка и director's cut.
2. MCP-манифест, Telegram, симуляция политик, PDF.
3. OTel/Grafana, staging.
4. Mutation testing и nightly-расширения.
5. LLM-парсинг CV (оставить форму и ручной профиль).

**Never cut:** lifecycle core, HR-disabled anchor, offline demo, decision trace, coverage
gate, spec lint, idempotency, audit, health, public repo access and license; T17 и T14
влиты и больше не являются блокерами.

## Phase 2 — после сдачи

Tier-1: PDF, MCP-манифест, Telegram, симуляция политик и дашборд экономии, evals-отчёт,
озвучки и director's cut, e-sign адаптер, расширенные графики, exit-интервью. Публичный
репозиторий и лицензия PolyForm Noncommercial 1.0.0 зафиксированы (ADR-0017).
