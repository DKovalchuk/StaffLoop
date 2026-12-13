# Roadmap StaffLoop

> **Актуализировано:** 2026-12-13 по `origin/main` `0482ea3` (`SPEC_VERSION 1.8.4`;
> T10 документы, T18 и сквозная корреляция T23–T25 влиты).
>
> Проверено на этой базе в CI `main` (run 49132701059) и E2E: `lint`, `type`, `spec-lint`,
> `i18n-lint` и `security` — зелёные; `unit` — **1169 passed**; `integration` — **275 passed**;
> `acceptance` — **104 passed**; E2E — зелёный. Coverage-гейт зелёный на PR #85–#90:
> overall ≥ 80%, domain ≥ 90%, changed lines ≥ 85%.
>
> `make verify-full` в этой сессии не запускался; его результат не заявляется как зелёный.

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

В `main` влиты T01–T10 (T09 — backend, API и UI; T10 — документы, dossier и экспорты),
T11a–T11c, T11e и первый срез T11d, T18, T23–T25, UI-шелл T07/T07b и Playwright-пак T07.
Спецификация v1.8.4, схема — миграции `0001–0007`, один head (T10 добавил код и шаблоны,
но не миграцию). Бизнес-потоки отпусков, больничных, найма и увольнения работают на
API/application-границе; документы генерируются, скачиваются и собираются в dossier;
UI покрывает кабинет, заявки, календари, inbox менеджера, trace viewer, ledger, P03
resignation и P09 offboarding board.

### Сводка

| Состояние | Задачи |
|---|---|
| **Готово** | T01, T02, T03, T07 (+T07b, e2e-пак), T09 (backend + UI), T10, T18, T23–T25 |
| **Готово на API/домене, follow-up вынесен** | T08 (UI — T17, evidence — T19) |
| **Условно готово** | T04, T05, T06 (финальная проверка AC — T16) |
| **Условно готово** | T11 (9 из 15 tools; T11d remainder — T20/T21, T22) |
| **Частично** | T12, T13, T14 |
| **Не начато** | T15, T16, T17, T19, T20, T21, T22 |

### Статус задач

| ID | Объём | Статус | Evidence / что осталось |
|---|---|---|---|
| T01 | Scaffold, uv, app factory, DDD layout, compose, Makefile, CI, coverage | **Готово** | PR #1 |
| T02 | Домен, schema v2, mappers, Alembic, seed `2.2.0`, clock, audit/outbox | **Готово** | PR #9, #11, #15–#28 |
| T03 | Auth/session, RBAC/ABAC, SoD, delegation, admin API, idempotency | **Готово** | PR #33–#35 |
| T04 | Availability, schedules, holidays, accrual, coverage, blackout | **Условно** | PR #29–#32; T16a: accrual gate; T16b: AC-02/03/13/16 API rebinding |
| T05 | Policy engine, AST, versions, trace, replay, veto, alternatives | **Условно** | PR #37; API-bound evidence — T16 |
| T06 | Requests/approvals, reservations, outbox/DLQ, notifications, sick | **Условно** | PR #40–#42, #44; AC-02/03/16 — T16 |
| T07 | UI shell, cabinet, requests, calendars, inbox, trace, ledger | **Готово** | PR #55; T07b — #57; e2e-пак — #58 |
| T08 | Hiring: requisition → candidate → slots → scorecards → offer → hire | **Готово на API/домене** | PR #39; UI — T17, evidence — T19 |
| T09 | Offboarding, notice/compensation, checklist, date-X revocation, P03/P09 | **Готово** | PR #45, #47, #53, #54; документы — T10 |
| T10 | 4 семейства DOCX × 3 локали, dossier ZIP, pontaj/borderou | **Готово** | PR #60, #83, #84, #63–#66, #68–#73, #75–#79, #81–#82; AC-11 закрыт; native RO review — DOC-P2 |
| T11 | AI layer, tool gateway, offline, resilience, evals | **Условно (9/15 tools)** | #46, #48–#52; нет `make_offer`, `accept_offer`, `initiate_resignation`, `complete_task`, `get_offboarding_status`, `export_payroll` |
| T12 | i18n complete, glossary, plural lint, DOCX labels | **Частично** | Каталоги ru/ro/en, lint/plurals/glossary зелёные (T07); DOCX-метки закрыты T10 (AC-11); `hiring.onboarding.task.*` остаются ключами задач без перевода ru/ro/en |
| T13 | Observability, prod harness, backup/restore, runbook | **Частично** | `/healthz`, `/readyz`, `/metrics`, `/version`, compose.prod+migrate, backup/restore, audit-chain tests есть; нет JSON-конфигурации structlog и отдельного checkpoint |
| T14 | E2E, security, SBOM, release, README, AGENT_RUN | **Частично** | 133 e2e-теста (#58), SBOM/security/release workflows есть; нет e2e на hire/offboarding, rate limit на accept offer, финальных README/README.ru/AGENT_RUN |
| T15 | Видео ≤120 с, субтитры, озвучка | **Не начато** | — |
| T16 | Rebinding AC-02/03/13/16 на API-границу, accrual gate | **В работе (A1)** | T16a: accrual-гейт и 5/6-месячный API-тест; T16b: AC-02/03/13/16 acceptance rebinding и T04 checkpoint |
| T17 | UI найма P08 + P13 | **Не начато** | Нет маршрутов/шаблонов hiring; `/hr/workspace` — демо-панель |
| T18 | Seed: Technology unit + Backend Developer position | **Готово** | PR #67: `TECH` + `POS-014`, seed `2.3.0`; AC-01 привязан к seeded ids |
| T19 | Hire decision evidence (AC-01) | **Не начато** | Трактовка не зафиксирована в SPEC/10 или ADR |
| T20 | Offboarding agent tools | **Не начато** | Tools не зарегистрированы |
| T21 | Payroll export, download token, make_offer/accept_offer + offer/CIM | **Не начато** | `export_payroll` и hiring offer tools отсутствуют |
| T22 | Agent tools acceptance evidence (AC-07/AC-12) | **Не начато** | — |
| T23 | Correlation foundation (`X-Request-ID`/`X-Correlation-ID`, middleware, problem details, structlog) | **Готово** | PR #80: два middleware, валидация/эхо заголовков, `Problem.correlation_id`, structlog-контекст, spec patch (1.8.3) |
| T24 | Correlation persistence (audit/events/trace/outbox) | **Готово** | PR #85: correlation/causation в `DomainEvent`, запись event/outbox, dispatcher-контекст и join-тест audit+event+trace+outbox |
| T25 | Correlation в agent tools/LLM | **Готово** | PR #88: `agent_call_id`, confirm-token correlation для preview/replay/consumed/expired, LLM-логи `LOG_LLM 0/1/2`, correlation в assist audit |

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
  `X-Document-SHA256`, dossier ZIP с `metadata.json`/`audit.csv`/`documents/*.docx`,
  pontaj/borderou CSV и offer/CIM в ответах найма (AC-11);
- hiring API: requisition, candidate, CV-профиль с citations, слоты, слепые scorecards,
  offer и hire → Employee + contract + schedule + probation + accrual + onboarding (T08);
- agent tool gateway: 9 tools, two-phase confirm, idempotency, audit `actor=agent`;
  offline LLM, NL intake и deterministic explanations (T11a–c/e, T11d first slice);
- i18n ru/ro/en, dark theme, локализованные календари (T07/T07b).

### Чего не хватает для «видео без поддельных экранов»

1. **T17 UI найма.** Рекрутинг показывается только через API/тесты; нет P08a/P08b/P13.
   T10 больше не блокирует: offer/CIM-документы готовы, UI-контракты T07b переиспользуются.
2. **T14 финальный e2e.** Нет Playwright-сценариев hire и offboarding, нет rate limit
   10/мин на accept offer, README/README.ru/PROJECT и `AGENT_RUN.md` не финальные.
3. **T15 видео.** Нет записи, субтитров и озвучки.
4. **T16.** AC-02/03/13/16 всё ещё проверяются на доменном уровне, а не на API.
5. **T12/T13/T20–T22.** Открытые хвосты i18n, JSON-логов и agent-tools; сквозная
   корреляция T23–T25 закрыта и влита в `main`.

## План до сдачи

### Волны

| Волна | Задачи | Условие старта | Выход |
|---|---|---|---|
| **0 — сейчас** | T17, T21, T20, T19; параллельно T13 | T10 влит; ничего не блокирует | hiring UI и offer/CIM, payroll/offboarding tools, AC-01 evidence |
| **1 — после T17** | T12, T22; T14 параллельно | T10/T17 и T11-срезы влиты | i18n complete, tools-фундамент, e2e hire/offboarding |
| **2 — перед записью** | T14 | T10/T12/T13 влиты; T17 и T22 готовы | e2e hire/offboarding, rate limit, security/SBOM, README/AGENT_RUN, `make verify-full` |
| **3 — сдача** | T16, затем T15 | T14 зелёный | AC-02/03/13/16 на API; видео, субтитры, озвучка |
| **Release** | `make verify-full`, release checkpoint, tag | T15 и T16 готовы | релизный checkpoint и демо |

### Порядок и параллельные треки

```
Product:  T17 ──► T14 ──► T16 ──► T15
AI/tools: T20 ──► T21 ──► T22 ────────────┘
Platform: T13, T12 (T10 влит)
Tracing:  T23 ✅ ──► T24 ✅ ──► T25 ✅
Small:    T19 (можно в любой момент)
```

Критический путь: **T17 → T14 → T16 → T15 ≈ 9,5–10 agent-hours** (T12/T13/T20–T22 идут
параллельно). Для сравнения: исходный план давал `T01 → T02 → T04 → T05 → T06 → T09 → T14 →
T15 ≈ 30,5 ч`; после влитых T01–T10, T11a–e и T23–T25 критический путь сместился на UI найма и e2e.

### Оценка остатка

| Задача | Часы |
|---|---|
| T17 | 3 |
| T14 (остаток) | 2,5–3,5 |
| T15 | 3 |
| T12 (остаток) | 1,5–2,5 |
| T13 (остаток) | 1,5–3 |
| T16 | 0,5 |
| T19 | 1 |
| T20 + T21 + T22 | 4,5 |
| T24 + T25 | 0 (влиты) |
| **Итого (номинал)** | **~21,5** |

Из 72,5 agent-hours исходного плана фактически закрыто ~50,5 ч. С учётом уже сделанной части
T12/T13/T14 реальный остаток ближе к **18–20 agent-hours**.

### Рекомендуемый следующий шаг

1. Взять **T17** (`feat/T17-hiring-ui`) — T10 уже разблокировал offer/CIM-документы.
2. Одновременно, отдельными ветками: **T21** (payroll export + make_offer/accept_offer),
   **T20** (`feat/T20-agent-tools-offboarding`), **T19** (`docs/T19-hire-evidence`) и
   остаток **T13**.
3. После T17: **T12**, **T22**, затем **T14**.
4. Перед релизом: **T16**, **T15**.

### Definition of Ready перед стартом волны 0

- [ ] T17: P08a/P08b/P13 спецификация и состояния прочитаны; offer/CIM-документы из T10
      доступны, UI-контракты T07b переиспользуются.
- [ ] T20: Q-13…Q-21 закрыты (D-41–D-51); T09 use cases и `task_owner` scope доступны.
- [ ] T19: решение по AC-01 evidence зафиксировано в SPEC/10 или ADR до кода.
- [x] T24: единая точка записи correlation/causation в event/outbox и join-контракт
      audit+event+trace+outbox согласованы (PR #85).

## Найденные расхождения при актуализации

| # | Расхождение | Влияние | Куда отнести |
|---|---|---|---|
| 1 | README.md/README.ru.md/`docs/PROJECT.md` описывают состояние T01–T04 | вводят в заблуждение ревьюера | T14 |
| 2 | `hiring.onboarding.task.*` из DoD T12 отсутствуют в каталогах и SPEC/07 | T12 нельзя закрыть буквально по DoD | T12: уточнить у lead, obsolete или missing |
| 3 | Нет `AGENT_RUN.md` (требуется SPEC/19 и T14) | release checkpoint неполный | T14 |
| 4 | Нет rate limit 10/мин на `POST /offers/{token}/accept` (DoD T14) | публичный endpoint без ограничения | T14 |
| 5 | Нет e2e на hire/offboarding (DoD T14) | «видео без поддельных экранов» не подтверждено | T14 |
| 6 | Нет JSON-конфигурации structlog (DoD T13) | логи не соответствуют OBSERVABILITY | T13 |
| 7 | `DomainEvent` не несёт `correlation_id`/`causation_id`, event adapter их не пишет | нет join audit↔event | закрыто T24 (PR #85) |
| 8 | AC-01 evidence (T19) не зафиксирован | AC-01 и e2e найма не воспроизводимы | T19 |
| 9 | `docs/checkpoints/F-t10-documents-2026-12-13.md` утверждает, что стек не влит | устаревший статус после мержа #60–#84 | post-merge note в checkpoint |
| 10 | T16 (accrual gate + AC-13/16 rebinding) не влезает в один PR ≤400 строк | срез A и срез B идут отдельными PR | T16a/T16b |

## Контрольные точки

| Точка | Статус | Критерий / что осталось |
|---|---|---|
| CP0 | **пройдена** 2026-12-11 | spec_lint зелёный, все AC имеют feature/task |
| CP1 | **пройдена** фактически | T01/T02: каркас, домен, миграции, seed, clock, CI |
| CP2 | **пройдена** фактически | T04–T06 влиты; T16a: accrual gate; AC-02/03/13/16 API rebinding — T16b |
| CP3 | **пройдена** | T08/T09/T10 готовы: документы, dossier, экспорты, offer/CIM (AC-11) |
| CP4 | **частично** | T11 9/15 tools; T12/T13 частично |
| CP5 | **не пройдена** | T14: e2e hire/offboarding, rate limit, README/AGENT_RUN, `make verify-full` |
| CP6 | **не пройдена** | T15: видео и отправка |

Календарные даты CP1–CP3 из исходного плана больше не используются как критерий: пакет
переведён на гейты по артефактам, а не по дням недели.

## Cut-list (в порядке отрезания)

1. RO-озвучка и director's cut.
2. MCP-манифест, Telegram, симуляция политик, PDF.
3. OTel/Grafana, staging.
4. Mutation testing и nightly-расширения.
5. LLM-парсинг CV (оставить форму и ручной профиль).

**Never cut:** lifecycle core, HR-disabled anchor, offline demo, decision trace, coverage
gate, spec lint, idempotency, audit, health, public repo access and license. В never-cut
остаются **T17 (UI найма)** и **T14 (e2e hire/offboarding)** — без них критерий видео не
выполняется; T10 (минимальные DOCX) уже влит.

## Phase 2 — после сдачи

Tier-1: PDF через WeasyPrint, MCP-манифест, Telegram, симуляция политик и дашборд
экономии, evals-отчёт, 3 озвучки и director's cut, e-sign адаптер, расширенные графики,
exit-интервью. Публичный репозиторий и лицензия PolyForm Noncommercial 1.0.0 зафиксированы
(ADR-0017).

## Риски

| Риск | Мера |
|---|---|
| T17 зависит от T07 и готовых offer/CIM-документов | T10 влит; начать UI-каркас P08 сразу, P13 — после оффер-документа |
| T14 не успевает из-за e2e hire/offboarding | писать e2e параллельно T17, не после |
| README/AGENT_RUN расходятся с кодом | включить в DoD T14 и release checkpoint |
| Correlation/JSON-логи делаются в конце | T13 вести параллельно T17; T23–T25 уже в `main` |
| Coverage gate не подтверждён на `main` | гейт зелёный на PR #82; прогнать `make coverage` перед волной 2 и зафиксировать числа |
| Публичный accept offer без rate limit | закрыть в T14 до релиза, контракт 429/Retry-After уже есть |
| RO-качество | глоссарий, native review, EN fallback |
| LLM-недетерминизм | Fakes, offline fallback, golden set |
| Видео | Playwright, virtual clock, сырые дубли после CP3; T15 не раньше T14 |
