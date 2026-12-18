# Журнал решений StaffLoop

Статус: Phase 0. Здесь фиксируются только принятые решения и явные открытые вопросы.
Архитектурные решения с последствиями вынесены в [`docs/adr/`](adr/).

## 1. Принятые решения

| # | Решение | Почему | Следствие |
|---|---|---|---|
| D-01 | Продукт — сквозной жизненный цикл сотрудника, а не три отдельных модуля | Ценность в связях: найм создаёт сотрудника, отпуск потребляет баланс, уход закрывает цикл | Один event bus, один availability engine, один аудит |
| D-02 | Ядро детерминированное; LLM только на границах | Балансы, даты и юридические пороги нельзя доверять генерации | `DecisionTrace`, offline fallback, structured outputs |
| D-03 | Python 3.15 (ранее 3.12, ADR-0019) + FastAPI + синхронный SQLAlchemy 2 + Alembic + Pydantic v2 + PostgreSQL 16 | Стек ближе заказчику, быстрее с агентами, чем React/Next | См. ADR-0001; ADR-0019 |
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
| D-17 | Public GitHub repo; код под PolyForm Noncommercial 1.0.0 | Задание безоплатное, права не передавались; владелец сохраняет copyright и разрешает только некоммерческое использование | ADR-0017; `LICENSE`; не OSI open source |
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
| D-33 | Первый администратор — отдельная company-scoped кастомная роль, без системной роли `admin` | Шесть системных ролей — продуктовый baseline; `admin.*` не даётся owner по умолчанию, а admin API не должен бутстрапить сам себя | SPEC/13 §3.2/§14.6; D-28; T07 UI только при обоснованном объёме |
| D-34 | Outbox dispatcher/DLQ — T06; T03 пишет события в транзакции | Событие и аудит уже атомарны; dispatcher, retry и DLQ — отдельный reliability-слой, не часть auth/RBAC-среза | SPEC/04 x-audit; `docs/engineering/RELIABILITY.md`; T06 |
| D-35 | Agent tokens и scope enforcement — T11 | Схема `agent_tokens.scopes text[]` и модель effective scopes готовы в T02/T03; tool gateway, two-phase и revocation — T11 | SPEC/12; SPEC/13 §10; T11 |
| D-36 | Login rate limiting — process-local в Tier-0, общий store в T14 | Демо идёт одним процессом; контракт 5/мин/IP, 10/ч/account, demo switcher exempt и 429+Retry-After уже зафиксированы | SPEC/04 x-rate-limits; T14 hardening |
| D-37 | Публичный repo + PolyForm Noncommercial 1.0.0; copyright остаётся у Dmitry Kovalchuk | Задание безоплатное, права не передавались; публичный исходник нужен для портфолио/ревью, но коммерческое использование и передача прав не разрешены | ADR-0017; `LICENSE`; `LICENSE_STATUS.md`; SPEC/00 §2, SPEC/19 §1–2 |
| D-38 | Политики в T06 персистятся как `approval_policies` + `policy_rules`; replay загружает правила из БД по `code + version`, constants/veto/alternatives — из immutable config; seed-регенерация трасс — T07/T16 | В SPEC/11 нет колонок для constants/veto/alternatives; добавление схемы — нормативное изменение вне T06. `document_with_persisted_rules` заменяет config-каталог append-only строками БД, поэтому replay не зависит от текущего config; демо-трассы нужны trace viewer T07 | SPEC/15 §9.4; T06; T07; T16 |
| D-39 | Guard-rejection traces persist `GUARD:<reason_code>` in `matched_rule_id`; API/replay decode it to null | SPEC/15 разрешает null для guard rejection, но `0001` CHECK запрещает NULL/пусто. Маркер сохраняет append-only trace без миграции; nullable-column миграция — T14 hardening | SPEC/15 §9; SPEC/11 `decision_traces`; T06 |
| D-40 | Выбор альтернативы записывается в `request.approved` event + audit (`alternative_id`, `rank`); API принимает UUID из `AlternativeView`, пересчитывает даты/дни; отдельная DecisionTrace-запись — T16 | PE-8: human decisions append events, не переписывают policy trace; AC-03 просит «recorded in decision trace», это противоречие. Текущая запись сохраняет решение и rank в журнале; T16 выравнивает AC/спеку | SPEC/15 PE-8; AC-03; T16 |
| D-54 | P09 visible to assigned task owners in a scoped mode | F-14 requires the assigned owner to complete the task, but the P09 role list had only hr/director; hiding the form would leave manager/accountant owners without a UI path | HR/director see the full board; a non-HR owner sees only cases with an assigned task and no compensation; server-side task authorization is unchanged | SPEC/05; T09; AC-05 |
| D-52 | Withdrawal добавляет статус `cancelled` и `offboarding_cases.cancelled_at` (schema v6, SPEC_VERSION 1.7.0); employee возвращается `leaving → active`; API-роута withdrawal в Tier-0 нет | AC-05 требует «case cancelled», но канонический enum содержал только initiated…archived, а employee state machine не имел `leaving → active`. Tier-0 UI показывает 7-дневное окно read-only; сценарий выполняется application use case и тестом | AC-05; SPEC/02; SPEC/04; SPEC/05; SPEC/11; migration 0006 |
| D-53 | `position_kind` для notice rules выводится из RBAC-роли сотрудника: accountant → chief_accountant, manager/director → head_of_unit, остальные → employee; deputy пока недостижим через RBAC | В `positions` нет `position_kind`, а `notice_rules.position_kind` — отдельный словарь. Маппинг детерминирован для seed/AC-05 (head of unit = manager) и не добавляет колонку; deputy остаётся доменным значением для unit-тестов и будущего admin-поля | SPEC/02; SPEC/03; SPEC/15 §16; T09 |
| D-55 | AC-01 decision evidence — пара append-only audit-записей `offer.accept` (`entity_type=offer`, `entity_id=offer.id`) и `hire.accepted` (`entity_type=candidate`, `entity_id=candidate.id`), у обеих `after_state = decision_evidence {offer_no, candidate_id, employee_id, contract_id, scorecards[], dissent_detected}`; плюс доменные события offer/candidate/employee. Policy `DecisionTrace` у найма нет: policy engine — absence-only (T05/T06) | Новый агрегат/таблица не добавляет проверяемого AC-01 поведения; hash-chain audit уже immutable и проверяется в AC-10 | SPEC/10 AC-01; T19; AC-01 |
| D-56 | T16 depends_on `[T05, T06]`: T14 больше не гейтит API-bound evidence. Срез A (T16a): `RequestReadModel.annual_accrual_rule` читает активное effective-dated `accrual_rules` (`method=annual_grant`); facts считает `calculate_annual_accrual(hire_date, as_of=starts_on, used/pending из balance, fte)`; `annual.first_year_eligible` и `annual.entitlement_days` берутся из правила; `balance.remaining_amount = min(accrual.available, balance.available_days)`. Срез B (T16b): AC-02/03 rebinding, AC-13/16 acceptance на API, T04 checkpoint и снятие conditional note | T14 отвечает за e2e/README/security, а не за request API evidence. `accrual_rules` уже в схеме и seed, но не читался, поэтому статический entitlement мог выдать больше, чем accrued. SPEC/03 требует cap 12 месяцев на leave year, SPEC/15 §14.2 считает cumulative; per-year ledger — это cap, калькулятор и его golden vectors не меняются | SPEC/09 T16; SPEC/10 AC-13/AC-16; SPEC/15 §14/§15; T16a; AC-16 |
| D-57 | Scoped interviewer page for blind scorecards: the assigned interviewer gets `/hr/candidates?candidate_id=...` with exactly one candidate and their own F-12 form; no board, no other candidates, no other scorecard content. HR/director keep the board and see only the sealed state and dissent | D-55 needs two different assigned interviewers; HR is disabled and the second interviewer is not HR, so an API-only read path leaves no UI to submit the second blind card | The page is authorized by employee assignment through the existing `ListCandidates(candidate_id=...)` interviewer read path; an unassigned or unknown candidate returns 404 (no existence oracle); submit uses `SubmitScorecard` with CSRF and an idempotency key | SPEC/05 §5.8; SPEC/04 interviewer read path; T17; AC-01 |
| D-58 | Time-boxed Azure demo: one ACA app with app + ephemeral PostgreSQL sidecar, 0–1 replicas; public GHCR image; static Blob waiting page; manual GitHub CD/release; $2 budget with a best-effort guard | Owner requested a minimum-cost synthetic demo; public source makes a public image acceptable, and sidecar/ephemeral DB avoids persistent cost and cross-app wake-up | ADR-0018; T26; SPEC/19 §1.1a; CD is manual only, no deploy/release on merge; public-demo and public-image exception is limited to this demo |
| D-59 | Supported runtime upgraded from Python 3.12 to 3.15 (ADR-0019) | 3.12 left the bugfix window on 2025-04-02 and gets security fixes only until 2028-10-31; a Dockerfile-only bump breaks the virtualenv, so metadata, lockfile, CI, Docker and docs move together | ADR-0019; `pyproject.toml`, `uv.lock`, `.python-version`, `Dockerfile`, CI workflows and SPEC/00/18/19/VERSIONING §12 on 3.15; product minor release by the lead |
| D-60 | Product version is single-source in `[project].version`; Commitizen uses the PEP 621 provider, runtime reads `importlib.metadata`, and `APP_VERSION` is removed; the curated CHANGELOG is rolled by a release PR, never regenerated from commits; release tags are validated against the version and `main`; `/version` and OCI labels expose the canonical build identity (ADR-0020) | Release 0.2.0 needed manual edits in ten version declarations because `cz bump` only updated `[tool.commitizen].version` and rewrote the curated changelog; release drift was not caught by CI | ADR-0020; `pyproject.toml` `[tool.commitizen]`, `src/staffloop/__init__.py`, settings, env examples, compose, VERSIONING §1/§3/§4/§11, release tooling and `release.yml`; `/version` contract and OCI build identity implemented in the same series |

| D-41 | Agent-token management — admin API, не CLI | Нужны issue/list/revoke с RBAC/CSRF/audit; CLI не даёт проверить права и не покрывает demo-review | `POST/GET /admin/agent-tokens`, `POST /admin/agent-tokens/{id}/revoke`; permission `admin.agent_token.manage`; raw token возвращается один раз, в БД только sha256 |
| D-42 | `agent_tokens.scopes text[]` — каноническая схема | Фактическая БД после 0001/0002 и SPEC/12/13 уже используют array; join-table `agent_token_scopes` в SPEC/11 — дефект спеки | SPEC/11 патчится, join-table удаляется из спеки и `tools/spec_lint.py`; D-35 уточняется |
| D-43 | Одноразовый confirm token — таблица `agent_confirm_tokens` | SPEC/12 требует single-use, TTL 600 s и хранение только sha256, но таблицы не было | Миграция 0006, колонки token_hash/agent_token_id/tool/subject_user_id/arguments_hash/preview_hash/facts_hash/consumed_at/expires_at; spec patch SPEC/11 |
| D-44 | Preview извлекается из use case, без `dry_run`-флага | Один путь правил для API и agent tools; пропуск записи в конце use case слишком легко пропускает side effect | `preview()/evaluate()` в T06/T08 use case; confirm повторно валидирует и сравнивает hash; тесты на отсутствие записи в dry-run |
| D-45 | Agent audit — на gateway, domain audit — на use case | AC-12 проверяет факт вызова агентом; инвазивно менять все domain audit-строки на actor=agent | Gateway пишет preview/confirm/read audit с `correlation_id`, token, tool, hashes; use case пишет domain audit как user |
| D-46 | Идемпотентность agent tools — производный внутренний ключ | Транзакционно владелец строки — use case; отдельная agent-строка вне его транзакции ломает exactly-once | Gateway передаёт `token_id:tool:client_key`; use case хранит ответ; replay читается из store и оборачивается в agent-envelope; unique constraint с method/path — отдельная задача |
| D-47 | `accept_offer` — offer token как bearer только для этого tool | `candidate_token` не роль и не может быть выпущен как agent token; AC-12 требует tool | Gateway принимает offer token как bearer для `accept_offer`, `candidate_token` неявный, confirm token привязан к offer token hash, audit `public_token=true` |
| D-48 | NL intake — JSON `POST /api/v1/me/requests/assist`, explanations — детерминированные | В SPEC/04 не было маршрута; LLM не должен писать юридический текст | Application service + route (spec patch), draft preview без записи; explanations из DecisionTrace, LLM только NL/CV |
| D-49 | LLM-настройки и `LOG_LLM` как уровень | Нужен offline-first default и предсказуемая деградация; `LOG_LLM` должен управлять детализацией, не только вкл/выкл | `OFFLINE=1` в demo/tests/compose; `LLM_PROVIDER/BASE_URL/MODEL/API_KEY`; `LLM_TIMEOUT_SECONDS=60`, `LLM_MAX_CONCURRENCY=4`; `LOG_LLM` 0/1/2 с комментариями в `.env.example`; `httpx` runtime |
| D-50 | Сквозная корреляция — отдельная спека SPEC/20 и задачи T23–T25 | `request_id` заканчивается на HTTP; audit/events/outbox/agent/LLM нужно связать одним `correlation_id` | `SPEC/20_TRACING.md`; T23 foundation, T24 persistence, T25 agent/LLM; `audit_logs.correlation_id` миграцией |
| D-51 | T11 — вертикальные срезы T11a–T11e; T09/T10-зависимые tools — T20/T21, evidence — T22 | 4-часовой estimate не совместим с 400-строчным PR и зависимостями | SPEC/09, ROADMAP, SPEC_VERSION 1.7.0; порядок T11a→b→c→e→d, затем T20/T21/T22 |

## 2. Отменённые/уточнённые решения

| Было | Стало | Причина |
|---|---|---|
| Публичный GitHub + PolyForm Noncommercial | Private repo; лицензия отложена (2026-12-11) | Владелец кода ещё не определён; решение пересмотрено 2026-12-12 — см. D-37 |
| Полный DDD + CQRS/event sourcing | DDD-lite без CQRS/ES | Риск не успеть к демо; ценность в границах, а не в инфраструктуре |
| Fluent (.ftl) как основной i18n | JSON + Babel plural categories | Меньше зависимостей/риска; API `t()` остаётся тем же |
| Реальный staging + CD | Локальный production-like compose | Нет публичного демо и сервера; staging — Tier-1 |
| CodeQL и GitHub secret scanning в CI | gitleaks/bandit/semgrep/trivy + Dependabot | На private Free/Pro эти GitHub-функции недоступны |
| «Отгул» как законный баланс-влияющий тип | Policy-only `time_off` | В Кодексе нет общего типа; не выдаём за норму |
| `service_contract` как вид CIM | Вне скоупа | Гражданско-правовой договор — не трудовой |
| Лимит компенсации 2 года | Все неиспользованные дни | Ст. 119(1) Codul muncii |
| «3 дня» preaviz на испытательном | Ordin до окончания срока, без preaviz | Ст. 63(2) |

## 3. Открытые вопросы

Phase 1 baseline зафиксирован по спеке. Вопрос владения кодом (Q-02) решён 2026-12-12:
код принадлежит Dmitry Kovalchuk, репозиторий публичный, лицензия PolyForm Noncommercial
1.0.0; commercial reuse и передача прав требуют отдельного письменного разрешения.

| # | Вопрос | Решение Phase 1 | Источник |
|---|---|---|---|
| Q-01 | Дедлайн и формат сдачи | Tier-0 принимается по `make verify-full` и 2-минутному видео; артефакты — public repo, docs, local Docker и demo video; календарный дедлайн в репозитории не фиксируется | ROADMAP CP5/CP6, T15; SPEC/19 §1 |
| Q-02 | Владение кодом и лицензия | Решено 2026-12-12: публичный repo; copyright остаётся у Dmitry Kovalchuk; PolyForm Noncommercial 1.0.0 (source-available, не OSI open source); commercial reuse — только по письменному разрешению | ADR-0017; D-17/D-37; `LICENSE` |
| Q-03 | Синтетические данные | Только синтетические данные; реальные имена, CV, медицинские данные и документы не используются | AGENTS §10; SPEC/06 |
| Q-04 | Стек и LLM API | Python 3.15/FastAPI/Postgres фиксированы; offline — default; LLM опционален через OpenAI-compatible адаптер, ключи не требуются для Tier-0 | SPEC/00 §2; SPEC/08; ADR-0001; ADR-0019 |
| Q-05 | Нативная проверка RO и шаблоны | RO UI/субтитры идут по glossary; термины без native review помечаются `pending_native_ro`; native review и клиентские шаблоны — Tier-1; EN fallback | SPEC/07; `config/i18n/glossary.yaml` |
| Q-06 | Язык видео/озвучки | RU voiceover + RU/RO/EN SRT — Tier-0; RO voiceover — Tier-1 | SPEC/17 D-17.2/D-17.3 |
| Q-07 | Публичный demo URL | Не нужен; local Docker Compose + видео; публичный деплой не заявляется | D-12; SPEC/19 |
| Q-08 | E-sign/API и число сотрудников | E-sign adapter — Tier-1; payroll/e-sign вне Tier-0; KPI считаются по seed/ledger, отдельный ввод employee count не требуется | SPEC/01 out_of_scope; SPEC/17 §5 |
| Q-09 | GitHub org/имя репозитория | `DKovalchuk/StaffLoop` (текущий remote) | README; git remote |
| Q-10 | GitHub plan | Free private: branch protection и CodeQL/secret scanning недоступны; действует fallback из BRANCHING; environments создаются вручную, `CD_ENABLED=false` до runner | `docs/engineering/BRANCHING.md`; SPEC/19 |
| Q-11 | ~~SSO в demo~~ | Решено: схема/порт; демо — email + пароль (D-27) | ADR-0011 |
| Q-12 | ~~Отдельный экран админки~~ | Решено: нет; API T03, UI T07 при необходимости (D-28) | D-28 |
| Q-13 | ~~Как выпускается agent token в Tier-0?~~ | **Решено (D-41).** Admin API: `POST /admin/agent-tokens` (issue, raw token returned once), `GET /admin/agent-tokens`, `POST /admin/agent-tokens/{id}/revoke`; permission `admin.agent_token.manage`; CLI не добавляем. | SPEC/04 §auth.agent_tokens, SPEC/12 `token_model`, SPEC/06 `not_seeded` |
| Q-14 | ~~Где хранить одноразовый confirm token?~~ | **Решено (D-43).** Таблица `agent_confirm_tokens` + миграция 0006; single-use, TTL 600 s, SHA-256 at rest; binding token_id/tool/subject/args/preview. | SPEC/12 `protocol.confirm_token`, SPEC/11 |
| Q-15 | ~~Как получать preview для mutating tools?~~ | **Решено (D-44).** Извлечь `preview()/evaluate()` из T06/T08 use case; dry-run и confirm вызывают один и тот же путь; confirm сравнивает `preview_hash`/`facts_hash`. | SPEC/12 `protocol.steps`, `docs/engineering/PATTERNS.md` §5 |
| Q-16 | ~~Кто пишет audit для agent call?~~ | **Решено (D-45).** Gateway пишет tool-level audit (`actor=agent`, `on_behalf_of`, token, tool, preview/confirm, `correlation_id`); use case сохраняет domain audit как user. Сквозная трассировка — SPEC/20, T23–T25. | SPEC/12 `audit_model`, SPEC/20, AC-12 |
| Q-17 | ~~Транспорт NL intake и «explanations» в T11?~~ | **Решено (D-48).** JSON `POST /api/v1/me/requests/assist` (spec patch) + application service; explanations — детерминированный рендер DecisionTrace, LLM только для NL/CV. | SPEC/05 §5.2, SPEC/03 `explanations`, T11 DoD |
| Q-18 | ~~Какие LLM-настройки и зависимости?~~ | **Решено (D-49).** `OFFLINE=1` в demo/tests/compose; `LLM_PROVIDER=none|openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_TIMEOUT_SECONDS=60`, `LLM_MAX_CONCURRENCY=4`; `LOG_LLM` — уровень 0/1/2 с комментариями; `httpx` в runtime. | SPEC/08 `run_profiles`/`offline_guard`, PROD_HARNESS, pyproject |
| Q-19 | ~~Как согласовать scope идемпотентности agent tools с `idempotency_keys`?~~ | **Решено (D-46).** Gateway передаёт в use case производный внутренний ключ `token_id:tool:client_key`; use case остаётся владельцем строки идемпотентности; отдельная hardening-задача — unique constraint с method/path. | SPEC/12 `idempotency_model`, SPEC/04 `x-idempotency`, SPEC/11 |
| Q-20 | ~~Как аутентифицировать `accept_offer`?~~ | **Решено (D-47).** Для `accept_offer` gateway принимает offer token как bearer; `candidate_token` неявный scope; confirm token привязан к хэшу offer token; audit `public_token=true`, subject=null. | SPEC/12 `accept_offer`, SPEC/13 §4/§10, SPEC/04 §auth |
| Q-21 | ~~`agent_tokens.scopes` или `agent_token_scopes`?~~ | **Решено (D-42).** Array `agent_tokens.scopes` канонический; SPEC/11 и `tools/spec_lint.py` правятся, join-table удаляется из спеки; D-35 уточняется. | SPEC/11, SPEC/12 `token_model`, SPEC/13 §4, D-35 |

## 4. ADR

- [ADR-0001](adr/0001-python-fastapi-postgres.md) — Python/FastAPI/Postgres.
- [ADR-0002](adr/0002-server-rendered-htmx.md) — Jinja/HTMX/Tailwind.
- [ADR-0003](adr/0003-policy-as-data-trace.md) — политики как данные + trace.
- [ADR-0004](adr/0004-virtual-clock-offline-demo.md) — виртуальные часы и offline.
- [ADR-0005](adr/0005-documents-first-docx.md) — DOCX и immutable documents.
- [ADR-0006](adr/0006-private-repo-license-deferred.md) — private repo, IP TBD (superseded by ADR-0017).
- [ADR-0017](adr/0017-public-repo-polyform-noncommercial.md) — public repo, PolyForm Noncommercial 1.0.0.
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
- [ADR-0019](adr/0019-python-runtime-upgrade.md) — Python 3.12 → 3.15 runtime upgrade.
- [ADR-0020](adr/0020-single-source-versioning.md) — single-source product version, curated release PR, tag validation and build identity.
