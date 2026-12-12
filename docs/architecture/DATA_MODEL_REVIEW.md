# Аудит модели данных и платформенных решений

Дата: 2026-12-12. Статус: проект решения, на ревью у владельца продукта.
Основание: замечания владельца по DDL (`SPEC/11_DATA_MODEL.sql`), T02a.
Нормативные решения после согласования: ADR-0011…0014 и новая ревизия `SPEC/11_DATA_MODEL.sql`.

## 0. Короткие выводы

| # | Вопрос | Решение |
|---|---|---|
| 1 | Дублирование email | Разделить контакт человека (`people.email`) и идентичность входа (`auth_identities`). `users` — аккаунт без email, пароля и роли. |
| 2 | Корпоративная аутентификация | Одна таблица идентичностей с `provider/issuer/subject`: local, OIDC, SAML, LDAP. Корпоративные пароли не храним. В Tier-0 — demo role switcher; SSO — задел без реализации. |
| 3 | Роли и permissions | `roles`, `permissions`, `role_permissions`, `user_role_assignments` (scope + срок действия). Permissions — seed-каталог, роли — настраиваемые. SoD — в коде. |
| 4 | Пароли | Argon2id, PHC-строка, соль внутри хеша. Отдельная колонка соли не нужна и вредна. Сессии — в БД, хранится хеш токена. |
| 5 | Справочники и i18n | `locales` + `reference_labels(namespace, item, locale)`; настраиваемые наборы — отдельные таблицы. UI-строки — JSON-каталоги, не БД. Никаких `name_ru/name_ro/name_en`. |
| 6 | Бизнес-логика в БД | Убрать CHECK бизнес-правил; оставить структурную целостность, FK, уникальность, append-only. Правила — в domain/policy. |
| 7 | Индексы | FK-индексы, partial для горячих подмножеств, composite для inbox/календаря, covering только по EXPLAIN. Список — §6. |
| 8 | TDD | Качественная матрица тестов, а не только проценты. Нормативно: `docs/engineering/TEST_QUALITY.md`, tools и skills — §8. |

Все решения совместимы с [`PATTERNS.md`](../engineering/PATTERNS.md) и не требуют
микросервисов. Разрезание на сервисы остаётся инженерной возможностью, не архитектурным
решением этого этапа (см. §6).

## 1. Идентичность, email и аутентификация

### 1.1 Что не так сейчас

- `people.email` и `users.email` — два источника истины; при смене почты неизбежен дрейф.
- `users.email` одновременно логин и контакт. Корпоративная почта меняется (домен, фамилия,
  перевод), а аккаунт и история должны остаться.
- Один email = один аккаунт. Нельзя иметь личный и корпоративный вход, нельзя подключить
  OIDC/LDAP, нельзя оставить аккаунт при смене почты.
- `users.password_hash` лежит в широкой таблице, которая читается для профилей и списков.
- `users.role` — одно значение; нет permissions, нет scope, нет срока действия.

### 1.2 Предлагаемая модель

```text
people (человек) 1 ─── 0..1 users (аккаунт)
users 1 ─── 0..n auth_identities (local | oidc | saml | ldap)
users 1 ─── 0..1 local_credentials (только local)
users 1 ─── 0..n user_sessions
```

- **`people`** — человек и контакт. `email` становится nullable (человек может существовать
  без почты: бумажный найм, родственник, кандидат без email). Уникальность — частичная:
  `UNIQUE (organization_id, lower(email)) WHERE email IS NOT NULL`. Для кандидата email
  обязателен на уровне use case, не БД.
- **`users`** — аккаунт: `person_id`, `organization_id`, `status`, `preferred_locale`,
  `is_demo`, `last_login_at`, `deactivated_at/reason`, `version`. Уникально
  `(organization_id, person_id)`.
- **`auth_identities`** — `organization_id`, `user_id`, `provider` (FK на `auth_providers`),
  `issuer`, `subject`, `email_at_provider`, `email_verified`, `created_at`, `last_used_at`.
  Уникально `(provider, issuer, subject)`; уникально `(user_id, provider, issuer)`.
  `subject` — стабильный идентификатор у провайдера (OIDC `sub`, LDAP `entryUUID`).
  Для `local` провайдера `email_at_provider` — логин, поэтому добавляется частичный
  уникальный индекс `(organization_id, lower(email_at_provider)) WHERE provider = 'local'`.
  Для OIDC/SAML/LDAP email — атрибут, не ключ: один человек может иметь несколько
  корпоративных идентичностей, а смена почты не должна ломать вход.
- **`local_credentials`** — `user_id PK`, `password_hash`, `password_algo`,
  `password_updated_at`, `must_change`, `failed_attempts`, `locked_until`. Отдельная таблица:
  секреты не попадают в выборки профилей; можно ограничить права и аудит.
- **`user_sessions`** — `id`, `token_hash`, `user_id`, `csrf_hash`, `created_at`,
  `last_seen_at`, `idle_expires_at`, `absolute_expires_at`, `revoked_at`, `ip`, `user_agent`.
  В cookie — случайный токен, в БД — SHA-256. Это даёт server-side logout и мгновенную
  инвалидацию при disable, чего подписанная cookie сама по себе не даёт.

### 1.3 Корпоративная аутентификация

Рекомендация по приоритету:

1. **OIDC** (Entra ID, Keycloak, Google Workspace) — лучший вариант: стабильный `sub`,
   подписанные токены, JWKS, стандартный logout. Провайдер реализуется адаптером
   `OidcProvider` за портом `IdentityProvider`.
2. **SAML 2.0** — только через проверенный брокер (Keycloak/Auth0), не писать свой XML-парсер.
3. **LDAP bind** — последний вариант: нет MFA, пароль корпоративный, сложные таймауты.
   Если LDAP неизбежен — bind + чтение атрибутов, без хранения пароля.

Правила:

- корпоративный пароль никогда не сохраняется и не логируется;
- JIT-провижининг выключен по умолчанию; первый вход — только по приглашению или после
  подтверждения администратором;
- связывание с существующим `people` — по verified email **и** явному решению (админ или
  одноразовый токен приглашения), иначе это account takeover;
- роли из IdP в Tier-0 не синхронизируются; маппинг групп — отдельная конфигурация
  (`identity_group_mappings`) в T03+;
- `OFFLINE=1` не делает внешних вызовов; demo работает на role switcher.

Tier-0 **не реализует** SSO. Схема и порт готовы, чтобы T03 не переделывать модель.

### 1.4 Миграция

`0001` уже влит и неизменяем. Новая ревизия `0002`:

1. создаёт `locales`, `auth_providers`, `auth_identities`, `local_credentials`, `user_sessions`;
2. добавляет `users.status`, `preferred_locale`, `is_demo`;
3. переносит `users.email` в `auth_identities` (provider `local`, issuer `staffloop`,
   subject = user id) — идемпотентно, с проверкой дублей;
4. удаляет `users.email`, `users.password_hash`, `users.role`;
5. ослабляет `people.email` до nullable, меняет уникальный индекс на частичный.

FYI: в demo-БД данных ещё нет, но миграция пишется идемпотентно и тестируется на строке-фикстуре.

## 2. Роли, permissions и административная панель

### 2.1 Модель

```sql
permissions(code PK, resource, action, description_key, is_system)
roles(id, organization_id, code, scope_kind, rank, is_system, version,
      UNIQUE (organization_id, code))
role_permissions(role_id, permission_code, PRIMARY KEY (role_id, permission_code))
user_role_assignments(id, user_id, role_id, scope_type, scope_id,
                      valid_from, valid_to, granted_by_user_id, reason, version)
agent_token_scopes(agent_token_id, scope_code)
```

- **Permissions — каталог, а не пользовательские данные.** Код проверяет
  `permission_code`; админ не может создать новый permission, который никто не проверяет.
  Поэтому `permissions` заполняется миграцией/seed и доступен в админке только для чтения.
- **Roles — настраиваемые.** Админ создаёт роль, выбирает permissions, назначает scope и
  срок. Системные роли (`employee`, `manager`, `director`, `hr`, `accountant`, `owner`)
  помечены `is_system` и не удаляются; их permissions можно менять только с подтверждением
  и аудитом.
- **Scope** — `self`, `org_unit_subtree`, `company`, `finance`, `assignment`. Scope
  хранится в назначении, а не в роли: одна роль `manager` может быть выдана на разные
  подразделения.
- **Срок действия** — `valid_from/valid_to`; просроченное назначение не действует без
  фоновой чистки.
- **Agent scopes** — отдельная таблица, а не `text[]` с CHECK: это ссылочная целостность и
  нормальная админка.
- **Delegation** остаётся отдельным механизмом бизнес-полномочий; её scope — справочник,
  не роль.

### 2.2 Permission naming

`resource.action[.qualifier]`, lower snake case:

```text
employee.read, employee.read_compensation, employee.terminate
leave.request.create, leave.request.read_own, leave.request.read_team,
leave.request.decide, leave.request.veto
absence.read, absence.read_medical
hiring.requisition.manage, hiring.candidate.read, hiring.scorecard.submit
offboarding.initiate, offboarding.task.complete, offboarding.access.revoke
document.generate, document.download, dossier.download
payroll.export, audit.verify, policy.override
admin.role.manage, admin.assignment.manage, admin.reference.manage
demo.control
```

Каталог (~40 permissions) фиксируется в `SPEC/13_RBAC_MATRIX.md`; seed выдаёт их ролям.
Проверка — в коде, на каждом route/tool; БД не знает бизнес-правил.

### 2.3 SoD и ABAC

- SoD (self-approval, director→owner, HR→director, delegation) — доменный сервис
  `AuthorizationService`, не constraint и не триггер.
- ABAC subtree — по `org_units.path`, как сейчас.
- Роли не дают прав «по названию»; effective permissions = объединение назначений,
  пересечённое с delegation и token scopes, затем SoD.
- Кэш: `role_id → permissions` версионируется; изменение роли пишет outbox-событие и
  инвалидирует кэш. В запросе — один резолв, без N+1.

### 2.4 Админка

Новый ограниченный контекст `administration` (не «бог-панель»):

- роли, permissions-матрица (read-only), назначения с scope и сроком;
- справочники и переводы (labels), absence types (только параметры/переводы, не новые
  законодательные типы), календари, политики;
- все мутации — с idempotency key, аудитом, optimistic locking и правом
  `admin.*`;
- UI — T07, API и модель — T03. Задачи T02/T03 обновляются.

## 3. Пароли и сессии

- **Алгоритм:** Argon2id (`argon2-cffi`, MIT; обёртка `pwdlib[argon2]` допустима).
  Минимальные параметры: `m=19456 KiB, t=2, p=1`; для demo/prod harness — `m=65536, t=3,
  p=4` при доступной памяти. Параметры хранятся в PHC-строке, а не в отдельных колонках.
- **Соль:** 16+ случайных байт **на каждый пароль**, генерируется библиотекой и входит в
  строку:
  `$argon2id$v=19$m=65536,t=3,p=4$<base64-salt>$<base64-hash>`.
  Отдельная колонка `salt` не нужна: она уже лежит рядом с хешем и не может рассинхронизироваться.
  Общая соль на всех — уязвимость (радужные таблицы, одинаковые хеши).
- **Pepper (опционально):** серверный секрет из env, HMAC перед Argon2id; не в БД.
  Ротация pepper требует перехеширования при следующем входе.
- **Rehash on login:** если параметры/алгоритм устарели — перехешировать после успешной
  проверки.
- **Проверка:** всегда выполняем verify, даже для несуществующего пользователя (dummy hash),
  чтобы не давать тайминговый оракул; ответы не различают «нет пользователя» и «неверный
  пароль».
- **Lockout:** `failed_attempts`, `locked_until`, экспоненциальная задержка; rate limit на
  `/auth/login` уже в API.
- **Сессии:** cookie `HttpOnly`, `SameSite=Lax`, `Secure` на HTTPS; id ротируется при login;
  logout/disable инвалидирует строку `user_sessions`; idle 30 мин, absolute 8 ч.
- **Seed:** паролей нет. Demo — role switcher; локальный вход нужен только для тестов T03 и
  создаётся фикстурой, не коммитится.
- **Agent tokens:** SHA-256 допустим, потому что токен — 256-битная случайность, а не
  человеческий пароль; в БД только хеш, в API — один раз.

## 4. Справочники и многоязычность

### 4.1 Три разных вида строк

| Вид | Где хранить | Почему |
|---|---|---|
| UI-строки (кнопки, ошибки, плюралы) | JSON-каталоги `config/i18n/{ru,ro,en}.json` | версионируются с кодом, ревьюятся, проверяются линтом, не меняются админом |
| Названия справочников (роли, статусы, типы отсутствий) | БД, `reference_labels` | админ должен менять перевод без релиза; join и админка |
| Содержимое документов (DOCX) | шаблоны по локалям | юридический текст, версия и SHA-256 |

Смешивать нельзя: UI-строка в БД ломает code review и i18n-lint; юридический текст в БД
ломает immutability документов.

### 4.2 Модель переводов

```sql
locales(code PK, bcp47, is_default, fallback_code, sort_order)
reference_namespaces(code PK, is_extensible boolean, description)
reference_labels(namespace_code, item_code, locale_code,
                 label, description,
                 PRIMARY KEY (namespace_code, item_code, locale_code))
```

- **`reference_labels`** — реестр переводов по натуральному ключу `(namespace, item)`, а не
  полиморфная `translations(entity_type, entity_id)`. Нет потери FK на локаль, нет EAV на
  бизнес-сущности, удобно для админки.
- **Настраиваемые наборы** (`absence_types`, `roles`, `permissions`, `pay_codes`,
  `document_families`) остаются типизированными таблицами; их `label` берётся из
  `reference_labels`. Добавление нового absence type — только если это разрешено политикой
  (`is_extensible`); законодательные типы не редактируются.
- **Статусы** (`request.status`, `employee.status` и т.п.) — enum в коде, текст в БД без
  CHECK. Labels — в `reference_labels` (namespace `request_status` и т.д.), но **добавлять
  новые статусы через админку нельзя**: это сломает state machine. `is_extensible=false`.
- **Fallback:** запрошенная локаль → `en` → код. Пустой label запрещён; отсутствие
  перевода — ошибка seed/линта, в рантайме — лог `i18n.missing_label` и код вместо пустой
  строки.
- **API:** отдаёт `code` + `label` для запрошенной локали; админ — все локали. `Accept-Language`
  и `?lang=` уже описаны в API.
- **Кэш:** reference data маленькая (сотни строк), кэшируется в процессе с версией/ETag;
  изменение — outbox-событие `reference.updated`, инвалидация. Не кэшировать «навсегда».
- **Поиск/сортировка** по label — в приложении для малых наборов; для людей/кандидатов
  позже `pg_trgm`, не для справочников.

### 4.3 Что убрать из схемы

- `absence_types.name_key` → заменить на `reference_labels` (namespace `absence_type`).
- Любые будущие `name_ru/name_ro/name_en` — запрещены линтом (см. `tools/check_schema.py`).
- `document_templates` уже хранит `locale` и версию — правильно; label не нужен.
- `holiday_calendars.name`, `org_units.name`, `positions.title` — имена собственные, не
  переводятся; это данные, а не справочник.

## 5. Бизнес-правила и границы контекстов

### 5.1 Что остаётся в БД

- PK/FK, `NOT NULL`, `UNIQUE`, типы, `timestamptz`, `numeric`, `version`.
- Технические проверки: формат SHA-256, `period_month = date_trunc(...)`, `step_no > 0`,
  `ends_at > starts_at` (структурная непротиворечивость), append-only триггеры.
- Частичные уникальные индексы (один текущий контракт, одна активная заявка на оффер) —
  это целостность, а не бизнес-правило.

### 5.2 Что убрать из БД

- календарные/юридические пороги (28 дней, 126/140/182, 120 дней, 14 дней split, 6 месяцев,
  5/15 sick cap, notice 14/30);
- state-machine переходы (какие статусы допустимы из каких);
- SoD и маршрутизацию согласования;
- расчёт баланса и покрытия;
- `ck_requests_absence_shape`, `ck_absence_types_sick_no_approval`,
  `ck_leave_balances_no_overdraw` и подобные.

Это правила домена/политик; дублирование в CHECK приводит к «двум правдам» и мешает
effective-dated политике и 2028 reform.

### 5.3 Границы

- Один контекст — один набор таблиц (карта владения в `docs/engineering/DDD.md`).
- Никаких cross-context repository/ORM-моделей; только ID, application ports и события.
- Cross-context FK в Tier-0 оставляем для целостности, но помечаем как «extraction seam»:
  при выносе контекста они заменяются на ID + валидацию/события. Перечень фиксируется в карте владения таблицами.
- Никаких бизнес-триггеров; append-only/audit — техническая защита.
- `administration` — отдельный контекст, а не свалка в `platform`.

### 5.4 Заглядывая вперёд (без ADR)

Чтобы модульный монолит резался:

- события — публичный контракт контекста, версионируются;
- read models для экранов — query services, не joins через контексты;
- ID — UUID, глобально уникальные; никаких auto-increment, которые придётся мержить;
- outbox — единственный способ публикации; dual-write только через outbox;
- при выносе: strangler по route-группам, dual-read для чтения, сверка, затем cutover.
  Это инженерные заметки, не решение текущего этапа.

## 6. Индексы

### 6.1 Принципы

1. Индексируем **запрос**, а не колонку. Каждый индекс — под конкретный путь из API/воркера.
2. FK-колонка получает индекс, если она не является левым префиксом существующего composite.
3. Partial index для горячих подмножеств: pending, unread, active, due, open.
4. Composite: equality-колонки первыми, диапазон/сортировка последними.
5. Covering (`INCLUDE`) — только после `EXPLAIN (ANALYZE, BUFFERS)` на seed-данных; в PR
   приложить до/после.
6. Не индексируем низкокардинальные поля в одиночку (`status`, `is_active`).
7. Индекс на запись стоит денег: 41 таблица ≠ 100 индексов. Целевой прирост — 25–30
   индексов, часть существующих заменить.
8. Имена: `ix_<table>_<cols>`, `uq_<table>_<cols>`, `ix_<table>_<cols>_partial` не нужен —
   суффикс не обязателен, но комментарий в миграции обязателен.
9. Для больших таблиц в будущем — `CREATE INDEX CONCURRENTLY` вне транзакции (Alembic
   `autocommit_block`); в demo — обычный.
10. Ежемесячно смотреть `pg_stat_user_indexes`: неиспользуемые — удалять после 30 дней.

### 6.2 Предлагаемые индексы

| # | Запрос / сценарий | Индекс | Тип |
|---|---|---|---|
| 1 | Роли пользователя | `user_role_assignments (user_id) WHERE valid_to IS NULL` | partial |
| 2 | Участники роли (админка) | `user_role_assignments (role_id)` | btree |
| 3 | Влияние permission | `role_permissions (permission_code)` | btree |
| 4 | Идентичности аккаунта | `auth_identities (user_id)` | btree |
| 5 | Активные сессии пользователя | `user_sessions (user_id) WHERE revoked_at IS NULL` | partial |
| 6 | Поиск сессии по токену | `user_sessions (token_hash)` UNIQUE | btree |
| 7 | Команда/покрытие | `employees (organization_id, org_unit_id) WHERE status IN ('active','on_leave')` | partial |
| 8 | FK-колонки сотрудника | `employees (position_id)`, `(schedule_id)`, `(current_contract_id)` | btree |
| 9 | Истекающие срочные договоры | `employment_contracts (organization_id, end_date) WHERE term_type = 'fixed_term' AND end_date IS NOT NULL` | partial |
| 10 | Активные делегирования | `delegation_rules (delegate_user_id, starts_at, ends_at) WHERE is_active AND revoked_at IS NULL` | partial |
| 11 | Календарь на год | `holiday_calendars (organization_id, country_code, year)` UNIQUE | btree |
| 12 | «Мои заявки» | `requests (requested_by_user_id, created_at DESC)` | btree |
| 13 | Календарь/покрытие по диапазону | `requests (organization_id, status, starts_on) WHERE status IN ('approved','materialized','auto_approved')` | partial |
| 14 | Inbox согласующего | `requests (current_approver_user_id, status, created_at DESC) INCLUDE (subject_employee_id, absence_type_id, starts_on, ends_on)` | partial + covering |
| 15 | Календарь компании | `absences (organization_id, starts_on, ends_on) WHERE status IN ('planned','active')` | partial |
| 16 | История согласований | `approvals (request_id, created_at)` | btree |
| 17 | Один scorecard на интервьюера | `scorecards (interview_id, interviewer_user_id)` UNIQUE | btree |
| 18 | Один активный оффер | `offers (candidate_id) WHERE status IN ('draft','sent')` | partial unique |
| 19 | Истечение офферов | `offers (status, expires_at) WHERE status = 'sent'` | partial |
| 20 | Один открытый offboarding | `offboarding_cases (employee_id) WHERE status NOT IN ('terminated','archived')` | partial unique |
| 21 | Inbox задач | `lifecycle_tasks (assigned_user_id, status, due_at)` | btree |
| 22 | Досье сотрудника | `documents (employee_id, created_at DESC)` | btree |
| 23 | Непрочитанные уведомления | `notifications (recipient_user_id, created_at DESC) INCLUDE (related_entity_type, related_entity_id) WHERE read_at IS NULL` | partial + covering |
| 24 | Трассировка | `events (correlation_id)`, `audit_logs (trace_id)` | btree |
| 25 | Диспетчер outbox | `outbox_events (available_at) WHERE status IN ('pending','failed')` | partial |
| 26 | Зависшие outbox | `outbox_events (locked_at) WHERE status = 'processing'` | partial |
| 27 | Payroll по сотруднику | `payroll_export_rows (employee_id, period_month)` | btree |
| 28 | Дедупликация кандидатов | `candidates (organization_id, lower(email))` | btree |
| 29 | Календарь интервью | `interviews (organization_id, scheduled_at)` | btree |
| 30 | Админские списки | `positions (organization_id, is_active)`, `work_schedules (organization_id, kind, is_active)` | btree |
| 31 | Экспорт переводов | `reference_labels (locale_code, namespace_code)` | btree |

### 6.3 Замены и удаления

- `ix_requests_status` + `ix_requests_pending_approver` → заменить на #13/#14 (проверить
  `EXPLAIN` на списках; не удалять, пока не подтверждено).
- `ix_notifications_recipient (recipient_user_id, read_at)` → #23 для unread + отдельный
  `(recipient_user_id, created_at DESC)` для полного списка.
- `audit_logs (entity_type, entity_id)` → `(entity_type, entity_id, chain_seq DESC)` для
  истории сущности.
- `events (aggregate_type, aggregate_id, occurred_at DESC)` уже хорош; добавить `(organization_id, occurred_at DESC)` только если реально фильтруем по org (Tier-0 одна org — пока нет).
- BRIN на `audit_logs.occurred_at` / `events.occurred_at` — только при росте >10M строк,
  не сейчас.
- `ix_employees_hire_date` — оставить для отчётов, но не считать горячим.

### 6.4 Проверка

- `EXPLAIN (ANALYZE, BUFFERS)` на seed-данных для: inbox, team calendar, balance lookup,
  audit replay, document dossier.
- В PR — план до/после и размер индекса.
- `pg_stat_statements` включить в prod harness (T13), а не в demo.

## 7. Паттерны и чистая архитектура

- Сервисный слой: один use case = один класс = одна транзакция; контроллеры тонкие.
- Репозиторий — на aggregate, без query DSL; чтение — query services/DTO.
- Провайдеры: LLM, identity provider, DOCX, email, clock — только через порты; выбор
  реализации в bootstrap.
- Unit of Work, data mapper, optimistic locking, outbox — как в `PATTERNS.md`.
- Новый контекст `administration`: свои агрегаты (`Role`, `PermissionAssignment`,
  `ReferenceLabel`), свои use cases; не лезет в `people/absences` напрямую.
- Authorization — доменный сервис, не SQL и не FastAPI dependency с бизнес-логикой.
- Админские мутации идемпотентны и аудируются; изменения ролей инвалидируют кэш.

## 8. TDD и качество

Количественные гейты остаются, но недостаточны. Вводится качественная матрица:

| Тип поведения | Обязательные тесты |
|---|---|
| Публичный use case | happy, negative, границы, ошибка прав, audit/event |
| Калькулятор/дата | happy, min/max, високосный год, DST, праздники, property-based |
| State machine | каждый допустимый переход, каждый запрещённый, идемпотентный повтор |
| Права | allow/deny для каждой роли/scope, self-approval, delegation, disabled |
| Мутация | replay с тем же ключом, конфликт payload, параллельный дубль |
| Персистентность | mapper round-trip, optimistic lock, constraint violation |
| Миграция | upgrade с 0001, backfill, downgrade на пустой, single head |
| i18n | все локали, fallback, плюралы 1/2/5/19/20/101, glossary |
| Offline | `OFFLINE=1`, отключённый провайдер, fallback-форма |

Нормативно: [`TEST_QUALITY.md`](../engineering/TEST_QUALITY.md). В PR — заполненная матрица,
а не только проценты. Инструменты: `make test-quality`, `tools/check_test_quality.py`,
`tools/check_clock.py`; skills для агентов — `docs/agents/skills/`.

## 9. План внедрения

### 9.1 T02 — ревизия данных (после согласования)

1. `SPEC/11_DATA_MODEL.sql` v2: auth, RBAC, i18n-справочники, снятие бизнес-CHECK, индексы.
2. `SPEC/02_DOMAIN.yaml`: `User`, `AuthIdentity`, `LocalCredential`, `UserSession`, `Role`,
   `Permission`, `UserRoleAssignment`, `ReferenceLabel`, `Locale`; контекст `administration`.
3. `SPEC/13_RBAC_MATRIX.md`: permission-каталог, role→permission, scope, admin.
4. `SPEC/07_I18N.yaml`: DB labels vs JSON catalogs, fallback, admin edit, lint.
5. `SPEC/09_TASKS.yaml`: T02 (модель + seed), T03 (auth/RBAC/admin API), T07 (admin UI).
6. Alembic `0002`, тест миграции и backfill.
7. Seed: 6 системных ролей, permissions, 3 локали, labels, 14 пользователей через
   `auth_identities`/`user_role_assignments`, демо-аккаунты без паролей.

Оценка: +2,5–3 ч к T02, +1,5 ч к T03.

### 9.2 T03 — аутентификация и авторизация

- локальный вход (Argon2id), demo switcher, сессии в БД, CSRF;
- AuthorizationService: roles→permissions→scope→delegation→SoD;
- admin API для ролей/назначений/справочников (без UI);
- тесты: каждая роль × каждое право, negative, self-approval, disabled, delegation.

### 9.3 T07 — админка

- матрица ролей, назначения, справочники/переводы, календари;
- аудит каждого изменения, optimistic locking, empty/error states.

## 10. Открытые вопросы к владельцу

1. **SSO в demo:** схему и порт делаем, реализацию — нет. Подтвердить, что Tier-0 остаётся
   на role switcher.
2. **Админка:** достаточно ли T03 (API) + T07 (UI), или нужен отдельный экран только для
   ролей/справочников?
3. **Расширяемость absence types:** разрешаем добавлять только policy-типы (`time_off`) или
   любые не-законодательные? Законодательные — только через релиз/политику.
4. **Permissions:** согласен ли каталог ~40 permissions в `SPEC/13` как единственный
   источник? Новые permissions — только с кодом, который их проверяет.
5. **Сессии в БД:** нужен ли «выйти на всех устройствах» в Tier-0? Схема готова, UI — T07.
6. **Историчность ролей:** хранить ли полную историю назначений (да, cheap) и показывать ли
   её в админке (T07)?
