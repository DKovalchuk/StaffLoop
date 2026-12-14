# Roadmap StaffLoop

> **Актуализировано:** 2026-12-14 по `origin/main` `2e4b910` (`SPEC_VERSION 1.8.12`;
> T21c, T17 D2, T14d и docs-срез #123 влиты). CI PR #123 на `c72afe6` был зелёным
> (lint, type, unit, integration, acceptance, coverage, spec-lint, i18n-lint, security, e2e);
> `2e4b910` — docs-only squash этого среза. Собрано **1211 unit**,
> **367 integration**, **181 acceptance**, **139 e2e** тестов. Локальный `make verify` на
> `ab92b87` был зелёным: overall coverage **90%**, domain **92%**, lint/type/test-quality/spec/i18n
> без ошибок. `make verify-full` в этой сессии не запускался; его результат не заявляется
> как зелёный.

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

В `main` влиты T01–T10 (T08 — application/API + T17 UI-срезы; T09 — backend/API/UI;
T10 — документы), T11a–T11e и первый срез T11d, T12, T13, T14a, T16a/T16b, T18,
T19, T20, T21a/T21b, T23–T25 и UI-шелл T07/T07b с Playwright-паком. Схема — миграции
`0001–0008`, один head; seed `2.3.0`; `SPEC_VERSION 1.8.11`.

Три потока работают на application/API-границе; документы генерируются, скачиваются и
собираются в dossier; UI покрывает кабинет, заявки, календари, inbox менеджера, trace
viewer, ledger, P03 resignation, P09 offboarding и срезы найма P08a/P08b/CV profile/
интервью/F-11. JSON-логи, correlation ID, i18n и production-like harness влиты.

### Сводка

| Состояние | Задачи |
|---|---|
| **Готово** | T01–T07 (+T07b/e2e), T08 (API/домен; UI — T17), T09, T10, T12, T13, T14a, T16, T18, T19, T20, T21, T23–T25 |
| **В работе** | T11 (15/15 tools; AC evidence — T22), T14 (e2e hire/offboarding и release/verify-full), T17 (UI найма) |
| **Не начато** | T15 (видео), T22 (agent-tools acceptance evidence) |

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
| T11 | AI layer, tool gateway, offline, resilience, evals | **Условно (15/15 tools)** | #46, #48–#52; T20/T21 добавили offboarding, payroll, `make_offer` и `accept_offer` (T21c); остаётся AC evidence T22 |
| T12 | i18n complete, glossary, plural lint, DOCX labels | **Готово** | PR #115: onboarding-ключи ru/ro/en, missing-key scan, SPEC/07 1.1.1 |
| T13 | Observability, prod harness, backup/restore, runbook | **Готово** | PR #105, #107, #109: JSON logs, request/startup, prod smoke, runbook, restore chain, loopback ports |
| T14 | E2E, security, SBOM, release, README, AGENT_RUN | **Частично** | T14a — #93; T14d — #122 (offboarding + HR-disabled e2e); README/README.ru/PROJECT/AGENT_RUN/SECURITY — #123; этот PR — release SBOM/SHA256SUMS, roadmap и VERSIONING; открыты hire e2e и `make verify-full` |
| T15 | Видео ≤120 с, субтитры, озвучка | **Не начато** | — |
| T16 | Rebinding AC-02/03/13/16 на API-границу, accrual gate | **Готово** | PR #113, #114, #118, #119; F-T04 checkpoint |
| T17 | UI найма P08 + P13 | **В работе** | #94 (P08a), #110 (P08b), #111 (F-09), #112 (CV profile), #117 (interview/F-11), #121 (scorecards/scoped interviewer); остались offer wizard/P13 и финальный e2e |
| T18 | Seed: Technology unit + Backend Developer position | **Готово** | PR #67; seed `2.3.0`; AC-01 на seeded ids |
| T19 | Hire decision evidence (AC-01) | **Готово** | PR #92: D-55 audit pair + integration test |
| T20 | Offboarding agent tools | **Готово** | PR #98, #101, #102 + integration tests AC-05/06/09/12 |
| T21 | Payroll export, download token, make_offer/accept_offer | **Готово** | T21a — #103, #104, #108; T21b — #116; T21c — #120 |
| T22 | Agent tools acceptance evidence (AC-07/AC-12) | **Не начато** | T21 готов; нужен end-to-end evidence |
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
- hiring: API/application (T08) и UI-срезы T17 — P08a requisitions, P08b candidate board,
  F-09 creation, CV profile с цитатами, interview panel и F-11 wizard; offer/P13 ещё в работе;
- agent tools: все 15 инструментов, two-phase confirm, идемпотентность,
  audit `actor=agent`, offline LLM и NL intake (T11/T20/T21a/T21b);
- i18n ru/ro/en, dark theme, локализованные календари (T07/T12);
- JSON-логи с request/correlation ID, `/metrics`, `/healthz`, `/readyz`, `/version`,
  prod harness, backup/restore и runbook (T13).

### Чего не хватает для «видео без поддельных экранов»

1. **T17 UI найма:** остались offer wizard/P13 accept page и финальная полировка; API и
   четыре UI-среза уже влиты.
2. **T14:** hire Playwright e2e (offboarding/HR-disabled e2e уже влит, #122),
   `make verify-full`, финальный release checkpoint; README/AGENT_RUN влиты в #123, release
   SBOM/checksums закрывает этот PR.
3. **T15:** запись ≤120 с, три субтитра, озвучка, raw manifest.
4. **T22:** AC-07/AC-12 evidence на agent-tool API; T11 закрыт по tools (15/15).

## План до сдачи

| Волна | Задачи | Условие старта | Выход |
|---|---|---|---|
| **0 — сейчас** | T17 (offer/P13), T14 (e2e), T14c (этот срез) | T10/T12/T13/T16/T21 влиты | полный hiring UI, e2e hire/offboarding, release-доки |
| **1** | T22, T14 release checkpoint | T17 влит | AC-07/AC-12 tool evidence, README/AGENT_RUN/release, `make verify-full` |
| **2** | T15 | T14 зелёный | видео, субтитры, озвучка |
| **Release** | tag `v0.1.0` | все обязательные гейты и T15 | release bundle, digest, SBOM, SHA256SUMS, demo |

Оценка остатка: T17 ~1 ч, T22 ~1 ч, T14 e2e/verify-full ~1.5 ч, T15 ~3 ч;
всего ~7 agent-hours плюс release-проверки. Оценка — порядок величины, не обещание даты.

## Контрольные точки

| Точка | Статус | Критерий / что осталось |
|---|---|---|
| CP0 | **пройдена** 2026-12-11 | spec_lint зелёный, все AC имеют feature/task |
| CP1 | **пройдена** | T01/T02: каркас, домен, миграции, seed, clock, CI |
| CP2 | **пройдена** | T04–T06 влиты; T16 API evidence зелёная (F-T04 checkpoint) |
| CP3 | **пройдена** | T08/T09/T10: документы, dossier, экспорты, offer/CIM (AC-11) |
| CP4 | **почти** | T20/T21 готовы, T12/T13 готовы, T11 15/15, T17 частично; T22 открыт |
| CP5 | **не пройдена** | T14: hire e2e, `make verify-full`, release checkpoint; offboarding/HR-disabled e2e (#122) и docs (#123) влиты, release-срез в этом PR |
| CP6 | **не пройдена** | T15: видео и отправка |

## Остаточные риски и ограничения

- T22 (AC-07/AC-12 evidence) ещё открыт; все 15 tools зарегистрированы.
- T17 offer/P13 и e2e hire/offboarding — последний блокер критерия «видео без поддельных
  экранов»; критический путь T17 → T14 → T15.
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
gate, spec lint, idempotency, audit, health, public repo access and license, а также
T17 (UI найма) и T14 (e2e hire/offboarding).

## Phase 2 — после сдачи

Tier-1: PDF, MCP-манифест, Telegram, симуляция политик и дашборд экономии, evals-отчёт,
озвучки и director's cut, e-sign адаптер, расширенные графики, exit-интервью. Публичный
репозиторий и лицензия PolyForm Noncommercial 1.0.0 зафиксированы (ADR-0017).
