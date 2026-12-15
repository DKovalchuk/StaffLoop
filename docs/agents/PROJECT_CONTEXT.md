# StaffLoop: карта проекта для агента

> Это ненормативный ориентир для нового агента. Если этот файл расходится с
> [`AGENTS.md`](../../AGENTS.md) или [`SPEC/`](../../SPEC/), правы они. Цель файла — за
> несколько минут понять, что есть в проекте, как он устроен и куда смотреть под задачу.

Готовый промпт для передачи задачи лежит в [TASK_PROMPT.md](TASK_PROMPT.md).

## Что такое StaffLoop

StaffLoop — демо-приложение для HR-жизненного цикла:

```
candidate → interview → offer → employee → absences → leaving → terminated → alumni
```

Главный тезис: машина проверяет факты, считает балансы, применяет политику, готовит
черновики и напоминает; человек принимает решения и подписывает. LLM используется только
на границах (разбор текста, профиль CV, сводки), а не для правил согласования, баланса,
сроков или компенсаций.

Проект Phase 1: часть потоков реализована, часть запланирована. Текущее состояние смотри в
[`SPEC/00_INDEX.md`](../../SPEC/00_INDEX.md) и [`CHANGELOG.md`](../../CHANGELOG.md), а не
только в README или [`docs/PROJECT.md`](../PROJECT.md): описательные документы могут
отставать от кода. Наличие задачи в [`SPEC/09_TASKS.yaml`](../../SPEC/09_TASKS.yaml) не
означает, что она уже реализована.

Демо-данные синтетические: почта на `.invalid`, реальные персональные данные, CV,
медицинские сведения и документы запрещены.

## Источники истины

- [`AGENTS.md`](../../AGENTS.md) — контракт агента: правила, гейты, ownership, stop
  conditions. Читается целиком до изменений.
- [`SPEC/00_INDEX.md`](../../SPEC/00_INDEX.md) — нормативная карта спецификации и текущий
  статус.
- [`SPEC/09_TASKS.yaml`](../../SPEC/09_TASKS.yaml) — задачи T01…; у задачи есть AC,
  зависимости, DoD и `spec_refs`.
- [`SPEC/10_ACCEPTANCE.md`](../../SPEC/10_ACCEPTANCE.md) и
  [`specs/features/`](../../specs/features/) — критерии и исполняемая Gherkin-часть.
- [`docs/engineering/RULES.md`](../engineering/RULES.md) — обязательные правила и DoR/DoD;
  [`PATTERNS.md`](../engineering/PATTERNS.md) и [`DDD.md`](../engineering/DDD.md) — слои и
  паттерны.
- Код и тесты — то, что реально исполняется. Если спецификация и код спорят, не исправляй
  одно молча другим: остановись и сообщи о конфликте (если задача явно не про spec patch).

Не придумывай юридические значения, коды статусов, маршруты, имена таблиц, роли, названия
инструментов и AC. Их ищут в `SPEC/` и существующем коде. Английские идентификаторы и
термины сохраняй как есть.

## Карта репозитория

| Путь | Что там и когда смотреть |
|---|---|
| `src/staffloop/domain/` | Чистая доменная модель: агрегаты, value objects, инварианты, события, политики, бизнес-правила. Здесь нет БД, HTTP и шаблонов |
| `src/staffloop/application/` | Use cases, команды, запросы, порты, UoW-контракты, сборка фактов, рабочие процессы заявок и увольнения |
| `src/staffloop/infrastructure/` | Адаптеры: SQLAlchemy, репозитории, mappers, audit, events/outbox, policy loader, LLM, часы, безопасность, календарь |
| `src/staffloop/interfaces/` | Входящие адаптеры: REST API `/api/v1` и серверный веб-интерфейс Jinja2 + HTMX |
| `src/staffloop/bootstrap/` | Composition root: `create_app`, Settings, seed, outbox CLI, виртуальные часы, wiring зависимостей |
| `src/staffloop/core/` | `Clock` и общие низкоуровневые вещи |
| `src/staffloop/i18n/` | Загрузка каталогов, форматирование, i18n-lint |
| `templates/`, `static/` | Страницы, partials, компоненты, CSS/JS; UI на русском/румынском/английском |
| `config/` | Политики (`config/policies/*.yaml`), календарь праздников, i18n-каталоги и глоссарий |
| `migrations/` | Alembic-ревизии и тесты миграций |
| `SPEC/` | Нормативная спецификация: домен, API, UI, NFR, RBAC, данные, agent tools, acceptance |
| `specs/features/` | Gherkin-сценарии AC-01…AC-16 |
| `tests/unit/` | Быстрые изолированные тесты домена, application, bootstrap, infrastructure |
| `tests/integration/` | Тесты с PostgreSQL, API, репозиториями, миграциями и веб-формами |
| `tests/acceptance/` | pytest-bdd сценарии на границе application/API |
| `tests/e2e/` | Playwright-сценарии живого интерфейса |
| `docs/engineering/` | Инженерные правила, тестирование, надёжность, наблюдаемость, миграции, CI/CD, prod harness |
| `docs/user/`, `docs/operations/` | Пользовательское руководство и руководство по запуску/эксплуатации |
| `docs/adr/`, `docs/DECISIONS.md` | Архитектурные решения и история компромиссов |
| `tools/` | `spec_lint.py`, `checkpoint.py`, проверки качества тестов и часов |
| `compose.yaml`, `Dockerfile`, `Makefile` | Локальный запуск, сборка и команды проверки |
| `.env.example`, `.env.*.example` | Синтетические примеры конфигурации; реальные `.env` не коммитятся |

Читай не всё подряд. Минимальный маршрут для задачи: этот файл → `AGENTS.md` →
`SPEC/00_INDEX.md` → задача/AC/feature → релевантные `SPEC` и `docs/engineering` → код и
тесты по таблице ниже.

## Как устроено приложение

Архитектура — DDD-lite modular monolith, ports & adapters:

```
interfaces (web, API) ──> application (use cases, queries, ports) ──> domain
                                      ▲
                                      └── infrastructure (SQLAlchemy, policy files,
                                          LLM, audit, outbox, sessions)

bootstrap/app.py собирает всё вместе
```

Направление зависимостей важно: домен не знает о прикладном слое, инфраструктуре и интерфейсах;
application не импортирует infrastructure/interfaces/bootstrap. Это закреплено в
`pyproject.toml` (import-linter) и `AGENTS.md`.

Что происходит с типичным HTTP-запросом:

1. `interfaces` принимает HTTP, разбирает форму/JSON, проверяет сессию, CSRF и права.
2. Use case в `application` открывает unit of work, загружает агрегат через порт,
   применяет доменное правило, сохраняет изменения.
3. Домен фиксирует события и инварианты; при необходимости пишутся audit, outbox и
   `DecisionTrace`.
4. `infrastructure` выполняет SQL, шифрование, чтение файлов политик, вызовы LLM,
   уведомления и т. п.
5. `bootstrap/app.py` собирает зависимости и регистрирует роутеры; настройки приходят из
   `bootstrap/settings.py`.

Полезные следствия для работы:

- Бизнес-логика живёт в `domain`, а не в шаблоне или FastAPI-роутере. Роутер обычно тонкий.
- Время для бизнес-решений берётся через `staffloop.core.clock.Clock.now()`, а не через
  системные `datetime.now()` в обход часов. В демо есть виртуальные часы.
- Политики — данные: YAML в `config/policies`, факты собираются в application, правила
  исполняет `domain/policy`, решение сохраняется как trace. Интерфейс не пересчитывает
  решение сам.
- Сессии, CSRF, права и SoD проверяются на сервере. Скрыть кнопку в UI недостаточно.
- Внешние вызовы и LLM по умолчанию выключены (`OFFLINE=1`); должен работать офлайн-путь
  без ключей.
- Outbox/audit/идемпотентность — часть контракта изменяющих операций. Проверяй, как это
  сделано в соседнем use case, прежде чем добавлять новую мутацию.
- Автоматические задания не обязательно запущены самим HTTP-процессом. Проверяй фактическую
  точку вызова: часть use case доступна только из кода/CLI. Outbox, например, имеет
  `staffloop outbox dispatch`; не считай, что планировщик уже работает.

## Где искать под задачу

| Тип задачи | Сначала смотреть |
|---|---|
| Веб-страница, форма, подпись, HTMX-фрагмент | `src/staffloop/interfaces/web/*_pages.py`, `templates/pages/`, `templates/partials/`, `config/i18n/*.json`, `tests/e2e/` |
| REST endpoint | `src/staffloop/interfaces/api/*.py`, схемы и обработчики ошибок, `SPEC/04_API.yaml`, API-тесты |
| Бизнес-правило, новый сценарий, изменение статуса | `SPEC/02_DOMAIN.yaml`, `SPEC/03_POLICIES.yaml`, `specs/features/`, `domain/` и `application/` соответствующего контекста |
| Политика согласования/факт/объяснение | `config/policies/*.yaml`, `domain/policy/`, `application/absences/facts.py`, trace и replay-тесты |
| Доступ, роли, сессии, делегирование, SoD | `domain/identity_access/`, `application/identity/`, `interfaces/api/auth.py`, `SPEC/13_RBAC_MATRIX.md` |
| Найм | `domain/hiring/`, `application/hiring/`, `interfaces/api/hiring.py`, веб-страницы `interfaces/web/hiring_pages.py` и `templates/pages/hiring/` |
| Заявки, больничные, согласования, календарь | `application/absences/`, `domain/absences/`, `domain/availability/`, `domain/policy/`, `interfaces/web/request_pages.py`, `manager_pages.py`, `calendar_pages.py` |
| Увольнение | `domain/offboarding/`, `application/offboarding/`, `interfaces/web/offboarding_pages.py`, `SPEC/15_POLICY_ENGINE.md` и acceptance AC-05/AC-06 |
| Документы, оффер и публичное принятие | `interfaces/web/document_pages.py`, `templates/pages/document.html`, `application/hiring/`; проверь, что ссылка одноразовая |
| Агентские инструменты | `SPEC/12_AGENT_TOOLS.yaml`, `application/agent_tools/`, `interfaces/api/agent_tools_api.py`, токены и confirm-токены |
| Таблица, миграция, репозиторий | `SPEC/11_DATA_MODEL.sql`, `migrations/`, `infrastructure/db/tables/`, `mappers/`, `repositories/`, `uow.py` |
| Сид и демо-пользователи | `src/staffloop/bootstrap/seed/`, `SPEC/06_SEED.yaml`, `config/` |
| Наблюдаемость, здоровье, версия | `interfaces/api/health.py`, `docs/engineering/OBSERVABILITY.md`, логи и метрики |
| Новая строка интерфейса | `config/i18n/{ru,ro,en}.json`, `config/i18n/glossary.yaml`, `docs/agents/skills/i18n.md` |

Конкретный пример: `/manager/inbox` → `interfaces/web/manager_pages.py` → use cases
`ListManagerInbox` / `DecideRequest` в `application/absences/` → правила и последствия в
`domain/policy/` и `domain/absences/` → сохранение через `infrastructure/db/repositories/`
→ при отказе/вето/согласовании проверить audit, events/outbox и trace.

## Что реально, а что демо-витрина

В интерфейсе есть две категории экранов. Не путай их:

- **Рабочий процесс с сохранением:** вход и сессии, заявки и больничные, «Входящие»
  руководителя, календари, подбор, увольнение, журнал демо, обоснование решения и
  принятие оффера. Проверяй путь до use case и БД.
- **Демонстрационная витрина:** часть страниц `templates/pages/workspace/` рисуется из
  `interfaces/web/mock_data.py`. Их данные не меняют backend и не являются
  кадровыми/расчётными. В демо-режиме есть общий баннер «Демо-режим: синтетические данные,
  виртуальные часы», но отдельная страница может не иметь собственной пометки; проверяй
  её по коду и по отсутствию use case/записи в БД.

Перед выводом «эта функция есть» проверь, есть ли за роутером use case и запись в БД. Перед
выводом «это баг» проверь, не витрина ли это и не является ли поведение ожидаемым.

## Запуск и конфигурация

Основной локальный запуск:

```bash
docker compose up -d --build --wait
```

Compose поднимает `db`, применяет миграции (`migrate`), заполняет **пустую** базу
демо-данными (`seed`) и запускает `app`. Повторный запуск не перезаписывает изменения в
демо. Адрес: <http://127.0.0.1:8000>. Демо-вход не требует пароля; `DEMO_MODE=1` и
`OFFLINE=1` включены по умолчанию. `.env` не обязателен для compose; он нужен для
переопределений и команд на хосте.

Полезные команды:

- `docker compose ps -a`, `docker compose logs -f app`, `docker compose logs migrate seed`;
- `docker compose exec app python -m staffloop.bootstrap.seed --reset` — необратимый сброс
  демо-данных (только демо);
- `make run` — приложение на хосте с автоперезагрузкой (нужны `make setup` и запущенная БД);
- `make demo-reset`, `make migrate`, `make seed` — хостовые команды для разработки.

Staging и production-like контур используют отдельные compose-файлы и env-файлы; их
устройство и ограничения описаны в
[`docs/engineering/PROD_HARNESS.md`](../engineering/PROD_HARNESS.md).

Не запускай `seed --reset` и `docker compose down -v` на данных, которые должны сохраниться.
Не публикуй локальный стенд наружу с `DEMO_MODE=1`.

## Тесты и проверки

Перед изменениями посмотри `Makefile` (фактические цели) и
[`docs/engineering/TESTING.md`](../engineering/TESTING.md) (что и зачем запускается).
Если команда в документе не находится в `Makefile`, считай ориентиром `Makefile`. Основное:

```bash
make test-unit
make test-integration
make test-acceptance
make test-e2e
make verify
make verify-full
make spec
make i18n
make security
```

Что важно знать:

- unit-тесты быстрые и изолированные; integration и acceptance требуют PostgreSQL 16 и
  поднимают схему;
- acceptance — pytest-bdd на границе application/API, не по UI-селекторам;
- e2e — Playwright; нужен запущенный seeded app и `BASE_URL` (без него тесты пропускаются);
  см. `tests/e2e/conftest.py` и `make e2e-prepare`;
- `make verify` — обычный гейт перед сдачей; `make verify-full` добавляет интеграционный,
  e2e и security-контуры;
- не ослабляй тесты и не снижай гейты покрытия; домен ≥ 90% branch, общий ≥ 80%, изменения
  ≥ 85%; качественная матрица важнее процента;
- для точечной проверки используй `uv run pytest путь/к/тесту.py -q`, а перед завершением
  прогоняй требуемые гейты;
- тесты не должны дружить с внешней сетью или LLM-ключом.

## Как безопасно менять проект

1. Сопоставь задачу с `SPEC/09_TASKS.yaml`, AC, feature-файлом и `spec_refs`. Проверь DoR:
   если нет AC, ownership, legal values или границ — остановись и сообщи, что нужно.
2. Найди запись по карте и пройди путь от интерфейса до домена и БД. Посмотри соседние
   тесты и существующий шаблон, а не изобретай новый.
3. Для изменения поведения сначала напиши/обнови падающий тест, зафиксируй причину
   падения, затем реализуй минимальное изменение.
4. Держи изменения в рамках одной задачи. Не делай drive-by рефакторинг, не меняй
   несвязанные файлы и не подменяй спецификацию кодом.
5. Соблюдай контракт, даже если кажется, что «так проще»: слои, `Clock`, идемпотентность,
   audit/outbox, i18n, миграции, безопасность, changelog.
6. Перед ответом проверь diff на секреты/PII, недоделанные ветки и лишние файлы.

Коротко о том, что чаще всего ломают:

- **Слои.** Не тяни SQLAlchemy или FastAPI в домен; не импортируй infrastructure из
  application.
- **Время.** Бизнес-даты — только через `Clock`; иначе ломаются виртуальные часы и тесты.
- **i18n.** Любая видимая строка должна быть в `ru`, `ro`, `en`; термины — из глоссария.
- **Миграции.** Не редактируй уже влитую ревизию; нужен новый файл и один Alembic head.
- **Права.** Проверяй авторизацию на сервере, SoD и делегирование; не ограничивайся
  скрытием элемента.
- **Секреты и PII.** Никаких ключей, `.env`, реальных данных, содержимого документов в
  коде, тестах, логах и отчётах.

## Если не хватает информации

Спрашивай человека, только если решение действительно принадлежит ему: юридическое
значение, каноническое имя/статус/маршрут, отсутствующий AC, конфликт спецификаций,
неясная граница задачи или ownership. Не спрашивай, где лежит код или как устроена
текущая реализация — это можно выяснить по репозиторию.

Если задача исследовательская, файлы не меняй: дай выводы, ссылки на файлы/строки и
перечень открытых вопросов. Если задача на изменения, в финале перечисли изменённые файлы,
принятые решения, команды проверки и их результат, а также всё, что осталось не сделано.
Удобный стартовый промпт для человека — [TASK_PROMPT.md](TASK_PROMPT.md).
