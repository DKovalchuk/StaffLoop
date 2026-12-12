# Журнал решений StaffLoop

Статус: Phase 0. Здесь фиксируются только принятые решения и явные открытые вопросы.
Архитектурные решения с последствиями вынесены в [`docs/adr/`](adr/).

## 1. Принятые решения

| # | Решение | Почему | Следствие |
|---|---|---|---|
| D-01 | Продукт — сквозной жизненный цикл сотрудника, а не три отдельных модуля | Ценность в связях: найм создаёт сотрудника, отпуск потребляет баланс, уход закрывает цикл | Один event bus, один availability engine, один аудит |
| D-02 | Ядро детерминированное; LLM только на границах | Балансы, даты и юридические пороги нельзя доверять генерации | `DecisionTrace`, offline fallback, structured outputs |
| D-03 | Python 3.12 + FastAPI + синхронный SQLAlchemy 2 + Alembic + Pydantic v2 + PostgreSQL 16 | Стек ближе заказчику, быстрее с агентами, чем React/Next | См. ADR-0001 |
| D-04 | Jinja2 + HTMX + Tailwind/daisyUI, без SPA | За 2 дня быстрее и надёжнее; серверный рендеринг проще тестировать | Ассеты вендорятся локально; CSS собирается в образе |
| D-05 | DDD-lite: модульный монолит, 5–6 контекстов, агрегаты/инварианты/события, без CQRS/ES | Дисциплина без церемоний, которые не окупаются за 2 дня | См. ADR-0008 и `docs/engineering/DDD.md` |
| D-06 | Spec-first + исполняемые Gherkin-сценарии через pytest-bdd | Трассируемость AC → feature → task → тест | См. ADR-0009 и `docs/engineering/SPEC_FLOW.md` |
| D-07 | Политики — данные с типизированным AST и версиями | Объяснимость, replay, effective dating, никакого `eval` | `ApprovalPolicy`, `PolicyRule`, `DecisionTrace`; см. ADR-0003 |
| D-08 | Виртуальные часы `Clock.now()` и demo-режим | За 120 секунд показать preaviz, accrual и дедлайны | Запрет `datetime.now()`/`date.today()`; см. ADR-0004 |
| D-09 | Offline-first: демо работает без LLM-ключей | Проверяющий должен запустить без секретов | `OFFLINE=1`, формы вместо NL, баннер деградации |
| D-10 | Документы first-class: DOCX через docxtpl, 4 семейства × 3 локали, SHA-256 | HR-треки заканчиваются приказом/договором/справкой | Immutable storage, dossier ZIP; PDF — Tier-1 |
| D-11 | i18n: JSON-каталоги + Babel plural categories, не Fluent | Меньше рантайм-риска, нет шага компиляции, CLDR-плюралы для RU/RO | См. ADR-0007 |
| D-12 | Локальный production-like compose, без реального staging | Не нужен публичный деплой; проверяющий запускает локально | `compose.prod.yaml`, backup/restore, smoke, runbook |
| D-13 | Observability Tier-0: JSON-логи, request/trace ID, `/metrics`, health | Достаточно для демо и CI; OTel/Grafana — Tier-1 | Audit log отдельно, hash chain |
| D-14 | Надёжность: idempotency, retry только transient, circuit breaker для LLM/HTTP, outbox/DLQ | Требование заказчика и защита демо от сбоев | Fault-injection тесты; см. `docs/engineering/RELIABILITY.md` |
| D-15 | Coverage gate: domain 90% branch, overall 80%, changed 85%, все AC | Качество не должно деградировать после сдачи | CI блокирует merge; ratchet |
| D-16 | Trunk-based, короткие ветки, squash, защищённый `main` | Малые PR лучше для агентов и ревью | См. `docs/engineering/BRANCHING.md` |
| D-17 | Private GitHub repo; license/IP отложены | Пока неизвестно, кому принадлежит код | Нет публичных open-source claim; см. ADR-0006 |
| D-18 | Проверяющий: read-only collaborator + fine-grained PAT | Нужен доступ к коду и приватным GHCR-образам | `AGENT_RUN.md`, 7-дневный токен, revoke; fallback bundle |
| D-19 | Юридические параметры — конфиг с источниками и датой сверки | Право меняется, ошибка в норме дороже | `verify: true`, `pending_reform`, disclaimer |
| D-20 | Никаких авто-отказов кандидатам и авто-увольнений | Решения о людях остаются за людьми | Human-in-the-loop, аудит, подпись |
| D-21 | T01 использует workspace-local `UV_CACHE_DIR`/`UV_PYTHON_INSTALL_DIR` и `DOCKER_CONFIG` | Домашние cache-каталоги в среде агента read-only; иначе `uv`/buildx не работают | Кэши в `.gitignore`; Makefile экспортирует пути; Dockerfile делает файлы читаемыми для UID 10001 |
| D-22 | Паттерны архитектуры и кода зафиксированы нормативно в `docs/engineering/PATTERNS.md` | «Лучшие практики» без проверяемых формулировок нельзя ни реализовать, ни отревьюить | Правила слоёв, каталог паттернов, naming, запрещённые анти-паттерны, enforcement через import-linter и architecture tests; AGENTS и RULES ссылаются на файл |
| D-23 | Контакт человека, аккаунт и идентичности входа разделены; SSO — через `auth_identities` | Один email на две роли создаёт дрейф и блокирует корпоративный вход; смена почты не должна ломать аккаунт | ADR-0011; `people.email` nullable, `users` без email/пароля/роли, `auth_identities`, `local_credentials`, `user_sessions`; миграция 0002 |
| D-24 | Роли и permissions — данные в БД, проверка — в коде | Админ должен настраивать роли без релиза, но permission, который никто не проверяет, — ложная безопасность | ADR-0012; `permissions` — seed-каталог, `roles`/`role_permissions`/`user_role_assignments` — конфигурация; SoD и ABAC в domain service |
| D-25 | Справочные названия — в `reference_labels`, UI-строки — в JSON, документы — в шаблонах | Смешивание типов контента ломает либо ревью, либо immutability, либо админку | ADR-0013; `locales` + `reference_labels`; никаких `name_ru/ro/en`; fallback en; кэш и outbox-инвалидация |
| D-26 | Индекс — под запрос, с доказательством через EXPLAIN | Слепое индексирование замедляет запись и миграции, не ускоряя нужные пути | ADR-0014; FK-индексы, partial для горячих подмножеств, covering только по EXPLAIN; пересмотр `pg_stat_user_indexes` |
| D-27 | SSO только схемой и портом; демо — email + пароль | Нужен работающий демо-вход без внешнего IdP, но модель не должна переделываться при подключении OIDC | ADR-0011; `auth_identities` с provider/issuer/subject; `local_credentials` Argon2id; demo credentials генерируются при seed и не коммитятся |
| D-28 | Отдельного экрана админки в Tier-0 нет | Пока неясен объём функций; перегруженная админка хуже её отсутствия | Роли/назначения/справочники — API T03; UI T07 только при обоснованном объёме |
| D-29 | Законодательные absence types — только через релиз/политику; админ меняет параметры и переводы | Новый statutory тип без кода и политики — ложная юридическая функция | `absence_types` не расширяется админом; `reference_labels` переводит названия; policy-only типы — по политике |
| D-30 | Trunk-based без `develop`; контуры — окружения; build once → promote by digest; прод локально | Долгоживущая `develop` создаёт два источника истины и замедляет CD; ветка не заменяет staging/production | ADR-0015; `main` + короткие ветки + опциональный `release/x.y`; `compose.staging`/`compose.prod`; CI собирает образ на main, release продвигает digest; `CD_ENABLED` для будущего runner |
| D-31 | `UserSession` — самостоятельный aggregate root, а не член `User` | Сессия создаётся на логин и трогается на каждый запрос; загрузка всех сессий с пользователем даёт N+1 и contention на `users.version`, а хеши попадают в каждый read | ADR-0016; `UserSession` с `user_id`, загрузка по token hash; отзыв сессий при disable — в одной UoW; SPEC/02 исправлен |
| D-32 | `events.aggregate_type` — свободный текст; CHECK удалён в миграции 0004 | Словарь агрегатов принадлежит домену, а не БД (`RULES.md` §8); T03 добавляет `role`, `user_role_assignment` и `reference_label`, и старый allowlist блокировал бы их | Миграция 0004 удаляет `ck_events_aggregate_type`; downgrade не восстанавливает CHECK, чтобы не падать на существующих событиях и не удалять историю; `SPEC/11_DATA_MODEL.sql` обновлён |

## 2. Отменённые/уточнённые решения

| Было | Стало | Причина |
|---|---|---|
| Публичный GitHub + PolyForm Noncommercial | Private repo; лицензия отложена | Владелец кода ещё не определён (D-17) |
| Полный DDD + CQRS/event sourcing | DDD-lite без CQRS/ES | Риск не успеть к демо; ценность в границах, а не в инфраструктуре |
| Fluent (.ftl) как основной i18n | JSON + Babel plural categories | Меньше зависимостей/риска; API `t()` остаётся тем же |
| Реальный staging + CD | Локальный production-like compose | Нет публичного демо и сервера; staging — Tier-1 |
| CodeQL и GitHub secret scanning в CI | gitleaks/bandit/semgrep/trivy + Dependabot | На private Free/Pro эти GitHub-функции недоступны |
| «Отгул» как законный баланс-влияющий тип | Policy-only `time_off` | В Кодексе нет общего типа; не выдаём за норму |
| `service_contract` как вид CIM | Вне скоупа | Гражданско-правовой договор — не трудовой |
| Лимит компенсации 2 года | Все неиспользованные дни | Ст. 119(1) Codul muncii |
| «3 дня» preaviz на испытательном | Ordin до окончания срока, без preaviz | Ст. 63(2) |

## 3. Открытые вопросы

| # | Вопрос | Кому | Влияние |
|---|---|---|---|
| Q-01 | Точный дедлайн и формат сдачи | заказчик | Планирование видео и объём Tier-1 |
| Q-02 | Кому принадлежит код; публикация/лицензия | заказчик | Лицензия, public repo, README claims |
| Q-03 | Подтвердить синтетические данные | заказчик | Seed и приватность |
| Q-04 | Ограничения по стеку и LLM API | заказчик | AI-слой, egress, ключи |
| Q-05 | Нативная проверка RO и их шаблоны | заказчик | Качество i18n/документов |
| Q-06 | Язык видео/озвучки | заказчик | Монтаж и TTS |
| Q-07 | Нужен ли публичный demo URL | заказчик | Delivery |
| Q-08 | E-sign/API и число сотрудников | заказчик | Tier-1, KPI-модель |
| Q-09 | GitHub org/имя репозитория | владелец | По умолчанию `DKovalchuk/StaffLoop` |
| Q-10 | GitHub plan (Free/Pro/Team) | владелец | CodeQL, минуты Actions, branch protection; текущий Free private не даёт protection — fallback в `docs/engineering/BRANCHING.md`, попытка 2026-12-11 вернула 403. Environments `staging`/`production` создаются вручную; `CD_ENABLED=false` до появления runner |
| Q-11 | ~~Нужен ли SSO в demo~~ | решено 2026-12-12 | Схема/порт; демо — email + пароль (D-27) |
| Q-12 | ~~Отдельный экран админки~~ | решено 2026-12-12 | Пока нет; API T03, UI T07 при необходимости (D-28) |

## 4. ADR

- [ADR-0001](adr/0001-python-fastapi-postgres.md) — Python/FastAPI/Postgres.
- [ADR-0002](adr/0002-server-rendered-htmx.md) — Jinja/HTMX/Tailwind.
- [ADR-0003](adr/0003-policy-as-data-trace.md) — политики как данные + trace.
- [ADR-0004](adr/0004-virtual-clock-offline-demo.md) — виртуальные часы и offline.
- [ADR-0005](adr/0005-documents-first-docx.md) — DOCX и immutable documents.
- [ADR-0006](adr/0006-private-repo-license-deferred.md) — private repo, IP TBD.
- [ADR-0007](adr/0007-i18n-json-babel.md) — JSON + Babel plural categories.
- [ADR-0008](adr/0008-ddd-lite-modular-monolith.md) — DDD-lite.
- [ADR-0009](adr/0009-spec-first-pytest-bdd.md) — spec-first и pytest-bdd.
- [ADR-0010](adr/0010-quality-ci-reliability-observability.md) — quality gates, CI/CD, reliability, observability, prod harness.
- [ADR-0011](adr/0011-identity-auth-separation.md) — person/account/auth identities.
- [ADR-0012](adr/0012-database-backed-rbac.md) — DB-backed RBAC, code-owned enforcement.
- [ADR-0013](adr/0013-reference-data-i18n.md) — reference labels in DB, UI catalogs in JSON.
- [ADR-0014](adr/0014-index-strategy.md) — query-driven index policy.
- [ADR-0015](adr/0015-branching-environments-promotion.md) — trunk-based branches, environments, build-once promotion.
- [ADR-0016](adr/0016-session-aggregate-root.md) — sessions as an independent aggregate.
