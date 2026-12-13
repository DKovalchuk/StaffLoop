# Roadmap StaffLoop

> **Актуализировано:** 2026-12-13 по `origin/main` `60b79e6` (55 коммитов, `SPEC_VERSION 1.8.2`; T18 влит).
>
> Проверено на этой базе: `make spec` — 0 ошибок; `make i18n` — 3 каталога; `make lint` —
> чисто; `make type` — 266 файлов; `make test-unit` — **1110 passed**; `make test-acceptance` —
> **98 passed**; `make test-integration` — **245 passed, 1 skipped** (db-smoke без
> `TEST_DATABASE_URL`); `make test-quality` — 1317 тестов в 120 файлах, clock-guard — 264 файла.
>
> Не запускались в этой сессии: `make coverage`, `make test-e2e`, `make security`,
> `make verify-full`. Их результат не заявляется как зелёный.

## Принцип

Сначала — implementation-ready спецификация и правила. Потом — вертикальные срезы
трёх треков. Видео — не после «всего», а как только три трека и HR-disabled anchor
проходят end-to-end.

Критерий готовности продукта: **видео можно записать без поддельных экранов.**

## Phase 0 — спецификации и правила

Цель: агент начинает `T01` без проектных вопросов; человек за 10 минут понимает
продукт, границы автоматизации и юридические допущения.

Артефакты:

- `SPEC/00…20`, `specs/features/AC-*.feature`;
- `docs/PROJECT.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md`;
- `docs/engineering/*`, `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODEOWNERS`;
- `docs/legal/*`, `config/*`, `tools/spec_lint.py`;
- ADR 0001–0017; Gherkin на все AC; `spec_lint` зелёный.

Оценка: ~14 agent-hours; 5–6 часов wall clock при 5–6 параллельных агентах.
**CP0:** завершён 2026-12-11; пакет запушен в приватный репозиторий.

## Phase 1 — фактическое состояние

В `main` влиты T01–T09 (T09 — backend, API и UI), T11a–T11c, T11e и первый срез T11d,
UI-шелл T07/T07b и Playwright-пак T07. Спецификация v1.8.1, схема — миграции `0001–0007`,
один head. Бизнес-потоки отпусков, больничных, найма и увольнения работают на
API/application-границе; UI покрывает кабинет, заявки, календари, inbox менеджера,
trace viewer, ledger, P03 resignation и P09 offboarding board.

### Сводка

| Состояние | Задачи |
|---|---|
| **Готово** | T01, T02, T03, T07 (+T07b, e2e-пак), T09 (backend + UI, без документов) |
| **Готово на API/домене, follow-up вынесен** | T08 (UI — T17, evidence — T19) |
| **Условно готово** | T04, T05, T06 (финальная проверка AC — T16) |
| **Условно готово** | T11 (9 из 15 tools; T11d remainder, T20, T21, T22) |
| **Частично** | T12, T13, T14, T23, T24, T25 |
| **Не начато** | T10, T15, T16, T17, T19, T20, T21, T22 |

### Статус задач

| ID | Объём | Статус | Evidence / что осталось |
|---|---|---|---|
| T01 | Scaffold, uv, app factory, DDD layout, compose, Makefile, CI, coverage | **Готово** | PR #1 |
| T02 | Домен, schema v2, mappers, Alembic, seed `2.2.0`, clock, audit/outbox | **Готово** | PR #9, #11, #15–#28 |
| T03 | Auth/session, RBAC/ABAC, SoD, delegation, admin API, idempotency | **Готово** | PR #33–#35 |
| T04 | Availability, schedules, holidays, accrual, coverage, blackout | **Условно** | PR #29–#32; AC-02/03/13/16 — T16 |
| T05 | Policy engine, AST, versions, trace, replay, veto, alternatives | **Условно** | PR #37; API-bound evidence — T16 |
| T06 | Requests/approvals, reservations, outbox/DLQ, notifications, sick | **Условно** | PR #40–#42, #44; AC-02/03/16 — T16 |
| T07 | UI shell, cabinet, requests, calendars, inbox, trace, ledger | **Готово** | PR #55; T07b — #57; e2e-пак — #58 |
| T08 | Hiring: requisition → candidate → slots → scorecards → offer → hire | **Готово на API/домене** | PR #39; UI — T17, evidence — T19 |
| T09 | Offboarding, notice/compensation, checklist, date-X revocation, P03/P09 | **Готово** | PR #45, #47, #53, #54; документы — T10 |
| T10 | 4 семейства DOCX × 3 локали, dossier ZIP, pontaj/borderou | **Не начато** | Нет ни шаблонов, ни генератора; только ADR-0005 |
| T11 | AI layer, tool gateway, offline, resilience, evals | **Условно (9/15 tools)** | #46, #48–#52; нет `make_offer`, `accept_offer`, `initiate_resignation`, `complete_task`, `get_offboarding_status`, `export_payroll` |
| T12 | i18n complete, glossary, plural lint, DOCX labels | **Частично** | 897 ключей × 3, lint/plurals/glossary зелёные (T07); DOCX-метки ждут T10; `hiring.onboarding.task.*` используются как ключи задач, но не переведены в ru/ro/en |
| T13 | Observability, prod harness, backup/restore, runbook | **Частично** | `/healthz`, `/readyz`, `/metrics`, `/version`, compose.prod+migrate, backup/restore, audit-chain tests есть; нет JSON-конфигурации structlog и отдельного checkpoint |
| T14 | E2E, security, SBOM, release, README, AGENT_RUN | **Частично** | 133 e2e-теста (#58), SBOM/security/release workflows есть; нет e2e на hire/offboarding, rate limit на accept offer, финальных README/README.ru/AGENT_RUN |
| T15 | Видео ≤120 с, субтитры, озвучка | **Не начато** | — |
| T16 | Rebinding AC-02/03/13/16 на API-границу, accrual gate | **Не начато** | Acceptance-файлы AC-02/03/13/16 прямо помечены как domain-level |
| T17 | UI найма P08 + P13 | **Не начато** | Нет маршрутов/шаблонов hiring; `/hr/workspace` — демо-панель |
| T18 | Seed: Technology unit + Backend Developer position | **Готово** | PR #67: `TECH` + `POS-014`, seed `2.3.0`; AC-01 привязан к seeded ids |
| T19 | Hire decision evidence (AC-01) | **Не начато** | Трактовка не зафиксирована в SPEC/10 или ADR |
| T20 | Offboarding agent tools | **Не начато** | Tools не зарегистрированы |
| T21 | Payroll export, download token, make_offer/accept_offer + offer/CIM | **Не начато** | `export_payroll` и hiring offer tools отсутствуют |
| T22 | Agent tools acceptance evidence (AC-07/AC-12) | **Не начато** | — |
| T23 | Correlation foundation (`X-Request-ID`/`X-Correlation-ID`, middleware, problem details, structlog) | **Частично** | Есть только `X-Request-ID` middleware; `X-Correlation-ID` не валидируется/не эхо-ится, problem details содержат только `request_id` |
| T24 | Correlation persistence (audit/events/trace/outbox) | **Частично** | `audit_logs.correlation_id` (0007), `AuditRecord.correlation_id`; `DomainEvent` не несёт correlation/causation, event adapter их не пишет; нет join-теста audit+event+trace+outbox |
| T25 | Correlation в agent tools/LLM | **Частично** | Gateway audit и confirm-token хранят correlation; OpenAI adapter шлёт `X-Correlation-ID`; structlog-контекст и метрики не связаны |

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
- hiring API: requisition, candidate, CV-профиль с citations, слоты, слепые scorecards,
  offer и hire → Employee + contract + schedule + probation + accrual + onboarding (T08);
- agent tool gateway: 9 tools, two-phase confirm, idempotency, audit `actor=agent`;
  offline LLM, NL intake и deterministic explanations (T11a–c/e, T11d first slice);
- i18n ru/ro/en, dark theme, локализованные календари (T07/T07b).

### Чего не хватает для «видео без поддельных экранов»

1. **T10 документы.** Ни одного DOCX, dossier ZIP, pontaj/borderou; AC-11 не закрыт,
   offer/CIM-поля пустые. Это блокирует T17 (оффер), T21 (make_offer/accept_offer) и
   DOCX-часть T12.
2. **T17 UI найма.** Рекрутинг показывается только через API/тесты; нет P08a/P08b/P13.
3. **T14 финальный e2e.** Нет Playwright-сценариев hire и offboarding, нет rate limit
   10/мин на accept offer, README/README.ru/PROJECT и `AGENT_RUN.md` не финальные.
4. **T15 видео.** Нет записи, субтитров и озвучки.
5. **T16.** AC-02/03/13/16 всё ещё проверяются на доменном уровне, а не на API.
6. **T12/T13/T23–T25.** Открытые хвосты i18n, JSON-логов и сквозной корреляции.

## План до сдачи

### Волны

| Волна | Задачи | Условие старта | Выход |
|---|---|---|---|
| **0 — сейчас** | T10, T20, T19, T23; параллельно добить T13 | ничего не блокирует | документы и tools-фундамент; AC-01 evidence; correlation middleware |
| **1 — после T10** | T17, T21, T12, T24, T25; T22 после T20/T21 | T10 и T11-срезы влиты | hiring UI, offer/CIM и payroll tool, i18n complete, сквозная корреляция |
| **2 — перед записью** | T14 | T10/T12/T13 влиты; T17 и T22 готовы | e2e hire/offboarding, rate limit, security/SBOM, README/AGENT_RUN, `make verify-full` |
| **3 — сдача** | T16, затем T15 | T14 зелёный | AC-02/03/13/16 на API; видео, субтитры, озвучка |
| **Release** | `make verify-full`, release checkpoint, tag | T15 и T16 готовы | релизный checkpoint и демо |

### Порядок и параллельные треки

```
Product:  T10 ──► T17 ──► T14 ──► T16 ──► T15
AI/tools: T20 ──► T21 ──► T22 ────────────┘
Platform: T13, T12 (после T10)
Tracing:  T23 ──► T24 ──► T25
Small:    T19 (можно в любой момент)
```

Критический путь: **T10 → T17 → T14 → T16 → T15 ≈ 13 agent-hours** (T12/T13/T20–T25 идут
параллельно). Для сравнения: исходный план давал `T01 → T02 → T04 → T05 → T06 → T09 → T14 →
T15 ≈ 30,5 ч`; после влитых T01–T09 и T11a–e критический путь сместился на документы и UI найма.

### Оценка остатка

| Задача | Часы |
|---|---|
| T10 | 3 |
| T17 | 3 |
| T14 (остаток) | 2,5–3,5 |
| T15 | 3 |
| T12 (остаток) | 1,5–2,5 |
| T13 (остаток) | 1,5–3 |
| T16 | 0,5 |
| T19 | 1 |
| T20 + T21 + T22 | 4,5 |
| T23 + T24 + T25 | 4,5 |
| **Итого (номинал)** | **~29,0** |

Из 72,5 agent-hours исходного плана фактически закрыто ~43 ч. С учётом уже сделанной части
T12/T13/T14/T23–T25 реальный остаток ближе к **24–26 agent-hours**.

### Рекомендуемый следующий шаг

1. Взять **T10** (`feat/T10-documents`) — он разблокирует самый большой кусок демо.
2. Одновременно, отдельными ветками: **T20** (`feat/T20-agent-tools-offboarding`),
   **T19** (`docs/T19-hire-evidence`), **T23** (`feat/T23-correlation-foundation`).
3. После T10: **T17** (UI найма), **T21** (payroll export + offer/CIM), **T12**, **T24**.
4. Перед T14 закрыть **T22** и **T25**, затем **T14**, **T16**, **T15**.

### Definition of Ready перед стартом волны 0

- [ ] T10: спецификация `SPEC/16_DOCUMENTS.md` прочитана, шаблоны и 3 локали согласованы,
      выбран способ генерации DOCX (ADR-0005) и хранения immutable-документов.
- [ ] T20: Q-13…Q-21 закрыты (D-41–D-51); T09 use cases и `task_owner` scope доступны.
- [ ] T19: решение по AC-01 evidence зафиксировано в SPEC/10 или ADR до кода.
- [ ] T23: согласован `correlation_id` как UUID и единая точка middleware, чтобы не
      дублировать текущий ad-hoc `request.state.request_id` в API.

## Найденные расхождения при актуализации

| # | Расхождение | Влияние | Куда отнести |
|---|---|---|---|
| 1 | `SPEC/09_TASKS.yaml` — `spec_version: 1.8.0`, `SPEC/00_INDEX.md` — `1.8.1` | мелочь, spec-lint не ловит | ближайший spec patch |
| 2 | README.md/README.ru.md/`docs/PROJECT.md` описывают состояние T01–T04 | вводят в заблуждение ревьюера | T14 |
| 3 | `hiring.onboarding.task.*` из DoD T12 отсутствуют в каталогах и SPEC/07 | T12 нельзя закрыть буквально по DoD | T12: уточнить у lead, obsolete или missing |
| 4 | Нет `AGENT_RUN.md` (требуется SPEC/19 и T14) | release checkpoint неполный | T14 |
| 5 | Нет rate limit 10/мин на `POST /offers/{token}/accept` (DoD T14) | публичный endpoint без ограничения | T14 |
| 6 | Нет e2e на hire/offboarding (DoD T14) | «видео без поддельных экранов» не подтверждено | T14 |
| 7 | Нет JSON-конфигурации structlog (DoD T13) | логи не соответствуют OBSERVABILITY | T13 |
| 8 | `X-Correlation-ID` не является сквозным заголовком; в API местами `correlation_id = request.state.request_id` (hex, не UUID) | нарушает SPEC/20 §3–§4 | T23/T24 |
| 9 | `DomainEvent` не несёт `correlation_id`/`causation_id`, event adapter их не пишет | нет join audit↔event | T24 |
| 10 | AC-01 evidence (T19) не зафиксирован | AC-01 и e2e найма не воспроизводимы | T19 |
| 11 | Ветки `feat/T04a…c`, `feat/T11d-hiring-tools` и др. остались локальными после squash-merge | риск случайного повторного мержа | удалить после сверки |

## Контрольные точки

| Точка | Статус | Критерий / что осталось |
|---|---|---|
| CP0 | **пройдена** 2026-12-11 | spec_lint зелёный, все AC имеют feature/task |
| CP1 | **пройдена** фактически | T01/T02: каркас, домен, миграции, seed, clock, CI |
| CP2 | **пройдена** фактически | T04–T06 влиты; AC-02/03/16 ещё условно до T16 |
| CP3 | **частично** | T08/T09 готовы; T10 документов нет |
| CP4 | **частично** | T11 9/15 tools; T12/T13 частично |
| CP5 | **не пройдена** | T14: e2e hire/offboarding, rate limit, README/AGENT_RUN, `make verify-full` |
| CP6 | **не пройдена** | T15: видео и отправка |

Календарные даты CP1–CP3 из исходного плана больше не используются как критерий: пакет
переведён на гейты по артефактам, а не по дням недели.

## Cut-list (в порядке отрезания)

1. RO-озвучка и director's cut.
2. Dossier ZIP (оставить отдельные документы).
3. MCP-манифест, Telegram, симуляция политик, PDF.
4. OTel/Grafana, staging.
5. Mutation testing и nightly.
6. LLM-парсинг CV (оставить форму и ручной профиль).

**Never cut:** lifecycle core, HR-disabled anchor, offline demo, decision trace, coverage
gate, spec lint, idempotency, audit, health, public repo access and license. После текущей
актуализации в never-cut также входят **T10 (минимальные DOCX)**, **T17 (UI найма)** и
**T14 (e2e hire/offboarding)** — без них критерий видео не выполняется.

## Phase 2 — после сдачи

Tier-1: PDF через WeasyPrint, MCP-манифест, Telegram, симуляция политик и дашборд
экономии, evals-отчёт, 3 озвучки и director's cut, e-sign адаптер, расширенные графики,
exit-интервью. Публичный репозиторий и лицензия PolyForm Noncommercial 1.0.0 зафиксированы
(ADR-0017).

## Риски

| Риск | Мера |
|---|---|
| T10 на критическом пути и без начатого кода | взять первым; начать с одного семейства DOCX и контрактных тестов, dossier ZIP — по cut-list |
| T17 зависит от T10 и T07 | начать UI-каркас P08 сразу после шаблонов оффера; P13 — после offer-документа |
| T14 не успевает из-за e2e hire/offboarding | писать e2e параллельно T17, не после |
| README/AGENT_RUN расходятся с кодом | включить в DoD T14 и release checkpoint |
| Correlation/JSON-логи делаются в конце | T13/T23/T24 вести параллельно T10/T17, не после T14 |
| Coverage gate не подтверждён на main | прогнать `make coverage` перед волной 2 и зафиксировать числа |
| Публичный accept offer без rate limit | закрыть в T14 до релиза, контракт 429/Retry-After уже есть |
| RO-качество | глоссарий, native review, EN fallback |
| LLM-недетерминизм | Fakes, offline fallback, golden set |
| Видео | Playwright, virtual clock, сырые дубли после CP3; T15 не раньше T14 |
