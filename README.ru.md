# StaffLoop

**Автоматизация HR-жизненного цикла для компании, которая должна работать, пока HR нет.**

StaffLoop закрывает один жизненный цикл сотрудника:

```
кандидат → интервью → оффер → сотрудник → отсутствия → уход → terminated → alumni
```

Тезис демо: HR-специалист уходит в декрет, её аккаунт отключён, а найм, отпуска и увольнения
продолжают работать через политики, делегирование и аудит.

> **Статус:** Phase 1 — три потока (найм, отсутствия, уход) работают на
> application/API-границе поверх PostgreSQL 16: документы DOCX, все 15 agent tools,
> hash-chain аудит, correlation ID, UI ru/ro/en и локальный production-like harness.
> UI найма (T17) и Playwright e2e (T14) готовы; видео (T15) не записано. Репозиторий
> публичный, лицензия PolyForm Noncommercial 1.0.0 (source-available, не OSI open source).

## Что показывает приложение

- **Найм:** вакансия → кандидат → профиль CV с цитатами → слоты интервью → слепые
  scorecards → оффер → принятие создаёт сотрудника, договор, график, испытательный срок,
  старт накопления отпуска и onboarding-чеклист.
- **Отсутствия:** ежегодный, больничный, за свой счёт, декрет, родительский; ввод фразой
  или формой; детерминированные проверки баланса, праздников, графика/FTE, покрытия,
  blackout, notice и документов; маршрутизация auto / manager / director; три
  ранжированных альтернативы; приказы, календарь и payroll mapping. Больничный не
  требует согласования.
- **Уход:** заявление и другие триггеры; preaviz и последний рабочий день; компенсация
  неиспользованного отпуска; чек-лист; handover; отзыв доступов и токенов в дату X;
  отмена/переадресация заявок; alumni.
- **Граница автоматизации:** машина проверяет, считает, готовит черновики и напоминает;
  человек решает и подписывает. LLM — только на границах. UI показывает, что сделала
  машина и что сделал человек.

## Архитектура

- Python 3.12, FastAPI, синхронный SQLAlchemy 2, Alembic, PostgreSQL 16.
- Jinja2 + HTMX + Tailwind/daisyUI; серверный рендеринг, без SPA.
- DDD-lite: bounded contexts, агрегаты, доменные события, ports & adapters.
- Политики как данные: типизированный AST и replayable `DecisionTrace`.
- Виртуальные часы для демо; offline-first без LLM-ключей.
- Документы: DOCX-шаблоны × RU/RO/EN, SHA-256, ZIP личного дела.
- Надёжность: idempotency keys, retry только для transient, circuit breaker для LLM/HTTP,
  transactional outbox, dead-letter.
- Observability: JSON-логи с request/trace ID, `/metrics`, `/healthz`, `/readyz`,
  `/version`, hash-chain аудит.
- Локальный production-like harness через Docker Compose.

## Карта репозитория

| Путь | Что внутри |
|---|---|
| [`SPEC/00_INDEX.md`](SPEC/00_INDEX.md) | нормативный индекс спецификаций |
| [`SPEC/01_PRD.yaml`](SPEC/01_PRD.yaml) | требования, скоуп, KPI |
| [`SPEC/02_DOMAIN.yaml`](SPEC/02_DOMAIN.yaml) | доменная модель и state machines |
| [`SPEC/11_DATA_MODEL.sql`](SPEC/11_DATA_MODEL.sql) | PostgreSQL DDL |
| [`SPEC/04_API.yaml`](SPEC/04_API.yaml) | REST-контракт |
| [`SPEC/12_AGENT_TOOLS.yaml`](SPEC/12_AGENT_TOOLS.yaml) | контракт агентских инструментов |
| [`SPEC/13_RBAC_MATRIX.md`](SPEC/13_RBAC_MATRIX.md) | роли, scopes, SoD, делегирование |
| [`specs/features/`](specs/features/) | исполняемые Gherkin-сценарии |
| [`docs/PROJECT.md`](docs/PROJECT.md) | продуктовый бриф (RU) |
| [`AGENT_RUN.md`](AGENT_RUN.md) | runbook ревьюера: pinned image, harness, потоки, правила токена, ограничения |
| [`docs/runbook.md`](docs/runbook.md) | runbook оператора prod harness |
| [`SECURITY.md`](SECURITY.md) | сообщения об уязвимостях, scope и контроли |
| [`docs/engineering/`](docs/engineering/) | DDD, spec flow, тесты, версии, ветки, CI/CD, надёжность, observability, prod harness |
| [`docs/agents/`](docs/agents/) | карта проекта для агента, промпт для задачи и playbook-и TDD/DDD/review |
| [`docs/operations/`](docs/operations/) | запуск, настройка и диагностика |
| [`docs/user/`](docs/user/) | руководство пользователя |
| [`docs/legal/`](docs/legal/) | заметки по Codul muncii и источники |
| [`docs/adr/`](docs/adr/) | архитектурные решения |
| [`config/`](config/) | календарь 2026, политика отпусков v1, i18n-глоссарий |

## Быстрый старт

```bash
docker compose up -d --build --wait
```

Команда собирает образ, запускает PostgreSQL, применяет миграции, заполняет пустую базу
демо-данными и ждёт готовности приложения. Откройте <http://127.0.0.1:8000> и используйте
demo-переключатель персон (пароли не хранятся). **Maria Ionescu** — HR-специалист, её
аккаунт отключён на время декрета, права делегированы директору **Andrei Rusu**.
**Cristina Borta** — сотрудник для заявок, календаря и документов.

Для локального демо не нужны `.env`, Python и LLM-ключи. Повторный запуск —
`docker compose up -d --wait`, остановка — `docker compose down`. Полная инструкция,
настройка и диагностика — в [руководстве по запуску](docs/operations/launch.md);
руководство пользователя — в [docs/user/README.md](docs/user/README.md).

Production-like harness (digest-pinned образ, one-shot migrate, только loopback):

```bash
make prod-up        # db + migrate + app на 127.0.0.1:8000
make demo-seed      # явный синтетический seed
make prod-smoke     # health/ready/version/metrics/login
make prod-down
```

Для разработки и проверок на хосте используются цели `Makefile`. Один раз выполните
`make setup` для зависимостей и `.env`; PostgreSQL должен быть доступен на
`localhost:5432`. `make verify` включает coverage:

```bash
make verify         # lint, type, test-quality, coverage 80/90/85, spec, i18n
make security       # bandit, pip-audit, CycloneDX SBOM (gitleaks — в CI)
make test-unit | make test-integration | make test-acceptance
make test-e2e       # Playwright против запущенного приложения
make verify-full    # verify + integration + e2e + security
```

CI прогоняет те же гейты на каждом PR и на `main`; текущее дерево собирает **1 218 unit**,
**386 integration**, **209 acceptance** и **148 e2e** тестов. Demo-режим не требует LLM-ключей (`OFFLINE=1` по умолчанию);
AI-режим использует OpenAI-compatible провайдера из локального `.env`, и модель не
оценивает правила согласования, балансы, preaviz, компенсации и право на отпуск.

## Как ставить задачу агентам

Для агента в репозитории есть карта проекта и готовый промпт:

- [`docs/agents/PROJECT_CONTEXT.md`](docs/agents/PROJECT_CONTEXT.md) объясняет, что есть
  в проекте, как устроены слои, куда смотреть под каждый тип задачи и как запускать и
  проверять изменения;
- [`docs/agents/TASK_PROMPT.md`](docs/agents/TASK_PROMPT.md) — шаблон промпта с полями
  «Задача», «Ожидаемый результат» и «Режим» (внести изменения или только исследовать).

Чтобы поручить задачу агенту, скопируйте блок из [TASK_PROMPT.md](docs/agents/TASK_PROMPT.md),
заполните эти поля и отправьте агенту первым сообщением. Промпт направляет его прочитать
карту проекта, `AGENTS.md`, `SPEC/00_INDEX.md`, нужную задачу/AC/feature и релевантные
тесты до начала правок. Если не хватает канонического имени, статуса, юридического
значения или AC, агент должен остановиться и перечислить пробел, а не придумывать его.
Не передавайте в задании секреты и реальные персональные данные.

## Юридическая оговорка

Параметры права — конфигурация с источниками и датой сверки, не юридическая консультация.
Сверено с Codul muncii RM (редакция 2026-10-28) на 2026-12-11: ежегодный отпуск 28
календарных дней без праздников; больничный 5 дней/эпизод работодателем, максимум 15
дней/год, далее CNAS; preaviz 14 календарных дней (1 месяц для руководителей/замов/
главбуха); компенсация всех неиспользованных дней; декрет 126/140/182; испытательный
срок до 6 месяцев; неоплачиваемый до 120 дней. Реформа 2028 (22 рабочих дня) —
одобренный правительством проект, не действующая норма. Подробно:
[`docs/legal/md-labor-code-notes.md`](docs/legal/md-labor-code-notes.md).

## Лицензия и доступ

Репозиторий публичный. Код, спецификации, документация, шаблоны и demo-ассеты —
© 2026 Dmitry Kovalchuk, лицензия [PolyForm Noncommercial 1.0.0](LICENSE):
source-available, **только некоммерческое использование**, не OSI open source. Коммерческое
использование, сублицензирование или передача прав требуют отдельного письменного разрешения.
Сторонние зависимости сохраняют свои лицензии; см. `uv.lock`. CycloneDX SBOM
(`sbom.cdx.json`) генерируется в CI и прикладывается к релизу.

Приватные GHCR-образы отделены от исходников: для pull нужен `read:packages` token, пока
package приватный.

## Язык документации

Нормативные спецификации — на английском. Продуктовые документы и юридические заметки —
на русском, с английскими summary там, где полезно. Код, идентификаторы и commit messages —
на английском.
