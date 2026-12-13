# Roadmap StaffLoop

## Принцип

Сначала — implementation-ready спецификация и правила. Потом — вертикальные срезы
трёх треков. Видео — не после «всего», а как только три трека и HR-disabled anchor
проходят end-to-end.

Критерий готовности продукта: **видео можно записать без поддельных экранов.**

## Phase 0 — спецификации и правила

Цель: агент начинает `T01` без проектных вопросов; человек за 10 минут понимает
продукт, границы автоматизации и юридические допущения.

Артефакты:

- `SPEC/00…19`, `specs/features/AC-*.feature`;
- `docs/PROJECT.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`;
- `docs/engineering/*`, `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODEOWNERS`;
- `docs/legal/*`, `config/*`, `tools/spec_lint.py`;
- ADR 0001–0010; Gherkin на все AC; `spec_lint` зелёный.

Оценка: ~14 agent-hours; 5–6 часов wall clock при 5–6 параллельных агентах.
**CP0:** завершён 2026-12-11; пакет запушен в приватный репозиторий.
**Phase 1:** T01–T06, T08 влиты.
T02 закрыт: схема v2 (identity/RBAC/справочники), домен people/absences/administration,
аудит и виртуальные часы, полный demo seed (employment, leave, requests, absences,
hiring) версии `2.2.0`.
T03 закрыт тремя stacked-PR: T03a — auth/session и audit actor context (миграция `0004`);
T03b — RBAC/ABAC, SoD и delegation; T03c — admin API и idempotency (PR #33–#35).
T04 условно завершён: availability engine и coverage/blackout/accrual влиты, проверка
AC-02/AC-03/AC-13/AC-16 вынесена в T16.
T05 (policy engine: AST, версии, trace, replay, veto, alternatives) влит и проверен на
доменном уровне; AC-02/03/16 API-bound evidence — T16, персистентность — T06.
T06 (requests/approvals, reservations, outbox/DLQ, notifications, sick flow) реализован:
домен заявок и согласований, сборка фактов SPEC/15, DecisionTrace в БД, идемпотентные
API-мутации, транзакционный outbox с retry/DLQ и заглушкой e-mail, sick-регистрация без
согласования с payroll-строками. API-bound AC-02/04/09/14 и конфликтная/альтернативная
часть AC-03 покрыты acceptance-тестами; выбор альтернативы в UI, запись выбора в отдельную
trace-запись и полная seed-регенерация трасс — T07/T16.
T08 влит; T18 (выравнивание сида под AC-01) выполнен, T17 (UI найма) и T19 (evidence
найма) остаются follow-up.
T11 (AI layer, tool API, offline, circuit breaker/retry, evals) стартовал и разбит на
вертикальные срезы T11a–T11e. T11a (agent tokens + admin API), T11b (gateway, two-phase, audit, четыре read-only tool),
T11c (propose_leave/report_sick/decide_request) влиты в main; T11e (LLM adapter, offline
guard, resilience, NL intake, explanations, golden set) реализован; T11d (hiring tools;
offer/CIM-поля ждут T10) — следующий шаг.
Инструменты, которым нужны offboarding (T09) и экспорт/документы (T10), вынесены в
T20/T21, финальный AC-07/AC-12 evidence — T22. До T20/T21/T22 T11 остаётся «условно готов». Сквозная трассировка операций вынесена в SPEC/20 и задачи
T23–T25: фундамент заголовков, персистентность audit/events/outbox и rollout на agent/LLM.
T09 реализован на backend/API-границе: домен offboarding case/checklist, калькуляторы
notice/компенсации, resignation/list/task API, планировщик отзыва доступа и архивации,
сид `OFF-2026-001`, AC-05 и offboarding-часть AC-06. UI offboarding — T07, документы
увольнения — T10.

## Phase 1 — реализация Tier-0

| ID | Задача | Deps | Оценка |
|---|---|---|---|
| T01 | Scaffold, uv, app factory, DDD layout, compose dev/prod, Makefile, CI, pre-commit, coverage, release, commitizen — **готово** | — | 4 ч |
| T02 | Домен, SQLAlchemy models/mappers, Alembic, seed, virtual clock, audit/outbox — **готово** (T02a схема/аудит/часы; v2 identity/RBAC/справочники; T02b домен + seed `2.2.0`) | T01 | 6 ч |
| T03 | Auth/session, RBAC/ABAC, role switcher, SoD, delegation, admin API — **готово** (T03a auth/session + audit; T03b RBAC/ABAC/SoD/delegation; T03c admin API + idempotency; PR #33–#35) | T02 | 2,5 ч |
| T04 | Availability, schedules, holidays, accrual, coverage — **условно готово** (AC-02/03/13/16 — T16) | T02 | 3,5 ч |
| T05 | Policy engine, AST, versions, trace, alternatives, veto — **готово условно** (AC-02/03/16 API → T16) | T04 | 3,5 ч |
| T06 | Requests/approvals, reservations, outbox, idempotency, notifications — **готово условно** (AC-02/04/09/14 и routing/alternatives AC-03 API-bound; выбор в trace и seed-трассы — T07/T16) | T05 | 3,5 ч |
| T07 | UI shell, cabinet, manager, calendar, NL box, trace viewer, ledger | T06 | 3,5 ч |
| T08 | Hiring track: заявки, кандидаты, интервью, слепые scorecards, оффер, приём → сотрудник — **готово** (API/домен; UI — T17, seed alignment — T18, evidence — T19) | T04 | 3,5 ч |
| T09 | Offboarding, revocation, HR-disabled anchor — **backend готово** (UI — T07, документы — T10) | T06 | 3,5 ч |
| T10 | DOCX, dossier ZIP, pontaj/borderou | T08, T09 | 3 ч |
| T11 | AI layer, tool API, offline, circuit breaker/retry, evals — **T11a–T11c и T11e влиты**, T11d частично (schedule_interview/submit_scorecard; make_offer/accept_offer — T21/T10); T09/T10-зависимые инструменты — T20/T21, финальный evidence — T22 | T06 | 12 ч |
| T12 | i18n complete, glossary, plural lint | T07 | 2,5 ч |
| T13 | Observability, prod harness, backup/restore, runbook | T06 | 3 ч |
| T14 | E2E, security, SBOM, release, README, AGENT_RUN | T10–T13 | 3,5 ч |
| T15 | Видео 2 мин, director's cut, субтитры/озвучка | T14 | 3 ч |
| T16 | Проверка AC-02/AC-03/AC-13/AC-16 acceptance после policy/request слоёв; T04 условно завершён | T05, T06, T14 | 0,5 ч |
| T17 | UI найма (P08 + страница приёма оффера P13) | T07, T08, T10 | 3 ч |
| T18 | Выравнивание сида под AC-01: Technology unit + Backend Developer position — **готово** (TECH + POS-014 в сиде, AC-01 acceptance привязан к seeded ids; seed `2.3.0`, SPEC_VERSION `1.8.2`) | T08 | 0,5 ч |
| T19 | Hire decision evidence: зафиксировать трактовку AC-01 и реализовать выбранный вариант | T08 | 1 ч |
| T20 | Agent tools offboarding: `initiate_resignation`, `complete_task`, `get_offboarding_status` | T09, T11 | 2 ч |
| T21 | Agent tool payroll export: `export_payroll`, one-time download token, offer/CIM document fields | T10, T11 | 1,5 ч |
| T22 | Agent tools acceptance evidence: AC-07/AC-12 на API-boundary, T11 checkpoint | T11, T20, T21 | 1 ч |
| T23 | Correlation id foundation: `X-Request-ID`/`X-Correlation-ID`, middleware, problem details, structlog | T03 | 1,5 ч |
| T24 | Correlation id persistence: `audit_logs.correlation_id`, `AuditRecord`/`DomainEvent`, DecisionTrace/outbox, миграция | T23 | 2 ч |
| T25 | Correlation id в agent tools/LLM: audit, confirm token, логи/метрики | T11, T24 | 1 ч |

Итого ~72.5 agent-hours. Критический путь:
`T01 → T02 → T04 → T05 → T06 → T09 → T14 → T15` ≈ **30,5 ч**.
Параллельно: T07, T08, T10, T11, T12, T13; T16 — после T05, T06 и T14;
T20/T21 — после T09/T10 и T11; T22 — после T11, T20, T21; T23–T25 — параллельно T11.

### T11 slices (one branch/PR each)

| Срез | Что входит | Зависит от |
|---|---|---|
| T11a | **Готово.** Agent-token lifecycle: admin issue/list/revoke, `sl_agent_<id>.<secret>`, SHA-256 at rest, bearer authentication, scope intersection, отзыв при disable | T03, T06 |
| T11b | **Основное готово.** Tool gateway `POST /api/v1/agent/tools/{tool}`: envelope, confirm-token store, two-phase, idempotency, audit `agent on_behalf_of`, rate limits, четыре read-only tool; parity multi-employee/org_unit/prefer_direction — T22 | T11a, T04, T05 |
| T11c | **Готово.** Leave/sick mutation tools: `propose_leave`, `decide_request`, `report_sick` с preview/dry-run, повторной валидацией и idempotent replay | T11b, T06 |
| T11d | **Частично.** `schedule_interview` и `submit_scorecard` готовы; `make_offer`/`accept_offer` и offer/CIM-поля ждут T10 (T21) | T11b, T08, T10 |
| T11e | **Готово.** LLM: OpenAI-compatible adapter, structured outputs, offline guard, retry/circuit breaker/timeout/bulkhead, NL intake, explanations, golden set evals; live CV text — T10 | T11b |

### Решения Phase 1 по открытым вопросам

Выбраны варианты, которые не расширяют Tier-0 и соответствуют спеке:

- **Первый администратор.** В seed нет системной роли с `admin.*`. Администратор — это
  отдельная company-scoped кастомная роль, которую создаёт оператор/миграция; admin API
  сам себя не бутстрапит. UI админки — T07 и только если объём оправдан (D-28, SPEC/13
  §3.2/§14.6).
- **Outbox/DLQ.** T03 пишет доменные события в транзакции; dispatcher, retry и DLQ — T06.
  Это не блокирует T03: событие и аудит уже атомарны.
- **Agent tokens.** Схема и scope-модель готовы (T02/T03); проверка токенов, two-phase,
  rate limits и tool gateway — T11a/T11b. Открытые вопросы T11 (выпуск токена, таблица
  confirm-token, извлечение preview из use case, уровень audit, транспорт NL-intake)
  зафиксированы в `docs/DECISIONS.md` Q-13…Q-21 и должны быть решены до T11a/T11b.
- **Login rate limiting.** Сейчас process-local limiter (5/мин/IP, 10/ч/аккаунт, demo
  switcher исключён). Общий store для multi-worker — T14 hardening; контракт 429 уже есть.
- **AC-02/AC-03/AC-13/AC-16.** Acceptance-проверка после T05/T06/T14 — T16; T04 остаётся
  «условно готово» до неё.

### Контрольные точки

| Точка | Когда | Критерий |
|---|---|---|
| CP0 | конец Phase 0 | `spec_lint` зелёный, все AC имеют feature/task, пакет отревьюен |
| CP1 | Sat | T01/T02: каркас, домен, миграции, seed, clock, CI |
| CP2 | Sat 18:00 | T04–T06: движки и заявки; **go/no-go** |
| CP3 | Sun | T08–T10: три трека + HR-disabled anchor + документы |
| CP4 | Sun | T11–T13: AI/offline, i18n, observability/prod harness |
| CP5 | Sun/Mon | T14: `make verify`, e2e, security, release |
| CP6 | Mon | T15: видео и отправка |

### Go/no-go

- Отставание >3 ч на CP2 — режем Tier-1 из cut-list.
- Отставание >6 ч — сдвигаем сдачу на вторник; не жертвуем ядром и quality gate.
- Полный quality bar (DDD + spec flow + coverage + CI + reliability + observability +
  prod harness) в два дня достижим только без Tier-1 и при раннем старте.

### Cut-list (в порядке отрезания)

1. RO-озвучка и director's cut.
2. Dossier ZIP (оставить отдельные документы).
3. MCP-манифест, Telegram, симуляция политик, PDF.
4. OTel/Grafana, staging.
5. Mutation testing и nightly.
6. LLM-парсинг CV (оставить форму и ручной профиль).

**Never cut:** lifecycle core, HR-disabled anchor, offline demo, decision trace,
coverage gate, spec lint, idempotency, audit, health, public repo access and license.

## Phase 2 — после сдачи

Tier-1: PDF через WeasyPrint, MCP-манифест, Telegram, симуляция политик и дашборд
экономии, evals-отчёт, 3 озвучки и director's cut, e-sign адаптер, расширенные
графики, exit-интервью. Публичный репозиторий и лицензия PolyForm Noncommercial 1.0.0 зафиксированы
(ADR-0017).

## Риски расписания

| Риск | Мера |
|---|---|
| Тайтовый дедлайн | CP2 go/no-go, cut-list, параллельные агенты |
| Coverage gate в конце | Тесты пишутся вместе с задачами, features-first |
| Приватный доступ | PAT выпускается до T14, проверка clone/pull/docker login |
| Сложность DDD-маппинга | Mappers только для core-агрегатов, справочники — ORM |
| RO-качество | Глоссарий, native review, EN fallback |
| LLM-недетерминизм | Fakes, offline fallback, golden set |
| Видео | Playwright, virtual clock, сырые дубли после CP3 |
