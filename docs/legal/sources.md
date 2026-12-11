# Источники правовых значений StaffLoop — Phase 0

**Статус:** рабочий юридический реестр Phase 0, не юридическое заключение.
**Юрисдикция:** Республика Молдова (MD), часовой пояс `Europe/Chisinau`.
**Дата сверки:** 2026-12-11.
**Версия законодательства:** e-Lex `2026-10-28` (зафиксирована в Phase 0 brief).
**Нормативные артефакты:** [`SPEC/03_POLICIES.yaml`](../../SPEC/03_POLICIES.yaml),
[`config/calendars/md-2026.yaml`](../../config/calendars/md-2026.yaml).
**Пояснения по статьям:** [`md-labor-code-notes.md`](md-labor-code-notes.md).

> Это конфигурационные значения и инженерная спецификация, а не юридическая
> консультация. Перед production-использованием нужна проверка юристом.

## 1. Иерархия источников

1. **Официальный источник:** `legis.md` (портал законодательства) и `Monitorul Oficial`.
   Именно они каноничны; e-Lex сам на них ссылается.
2. **Неофициальная консолидация:** `e-Lex` (`e-lex.md`). Удобна для ссылок на статьи, но
   имеет статус `unofficial` и предупреждает о возможных ошибках. В Phase 0 используется
   версия `2026-10-28`, зафиксированная брифом.
3. **Официальные разъяснения и услуги:** CNAS (`cnas.gov.md`) — для разделения оплаты
   больничного работодателем и CNAS.
4. **Новости и проект:** TV8, Monitorul Fiscal, `particip.gov.md` — только для
   `pending_reform` (22 рабочих дня с 2028), не как действующее право.
5. **Клиентский контекст:** `documentexpert.md` — только продуктовый контекст, не право.
6. **Внутренние источники:** Phase 0 brief и продуктовые решения — не право; используются
   для продуктовых порогов и пометки `verify: true`.

## 2. Реестр источников

| ID | Источник | Тип | Ссылка | Версия / дата | Доступ | Использование |
|---|---|---|---|---|---|---|
| `SRC-CM-ACT` | Codul muncii, запись акта на официальном портале | official | [legis.md, doc_id=155518](https://www.legis.md/cautare/getResults?doc_id=155518&lang=ro), [PDF](https://www.legis.md/cautare/downloadpdf/155518) | e-Lex 2026-10-28 | 2026-12-11, автоматический fetch → HTTP 403 | Каноническая ссылка; вручную открыть в браузере |
| `SRC-ELI` | e-Lex, консолидация Codul muncii | unofficial_consolidation | [e-Lex 2026-10-28](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28) | 2026-10-28 | 2026-12-11 | Ссылки на статьи и версия |
| `SRC-MONITORUL` | Monitorul Oficial al Republicii Moldova | official | [monitorul.gov.md](https://monitorul.gov.md/) | — | 2026-12-11 | Каноническая публикация |
| `SRC-CM-60` | Codul muncii, art. 60 — perioada de probă | unofficial_consolidation | [e-Lex, art. 60](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_2__art_60) | 2026-10-28 | 2026-12-11 | Испытательный срок |
| `SRC-CM-63` | Codul muncii, art. 63 — rezultatul perioadei de probă | unofficial_consolidation | [e-Lex, art. 63](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_2__art_63) | 2026-10-28 | 2026-12-11 | Провал испытательного срока |
| `SRC-CM-85` | Codul muncii, art. 85 — demisia | unofficial_consolidation | [e-Lex, art. 85](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_5__art_85) | 2026-10-28 | 2026-12-11 | Preaviz, отзыв заявления |
| `SRC-CM-111` | Codul muncii, art. 111 — zilele de sărbătoare nelucrătoare | unofficial_consolidation | [e-Lex, art. 111](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_2__art_111) | 2026-10-28 | 2026-12-11, страница вычитана | Праздники и переносы выходных |
| `SRC-CM-113` | Codul muncii, art. 113 — durata concediului de odihnă anual | unofficial_consolidation | [e-Lex, art. 113](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_113) | 2026-10-28 | 2026-12-11 | 28 календарных дней |
| `SRC-CM-115` | Codul muncii, art. 115 — modul de acordare | unofficial_consolidation | [e-Lex, art. 115](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_115) | 2026-10-28 | 2026-12-11 | 6 месяцев, часть ≥14 дней, ordin |
| `SRC-CM-119` | Codul muncii, art. 119 — compensarea concediilor | unofficial_consolidation | [e-Lex, art. 119](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_119) | 2026-10-28 | 2026-12-11 | Компенсация всех неиспользованных дней |
| `SRC-CM-120` | Codul muncii, art. 120 — concediul neplătit | unofficial_consolidation | [e-Lex, art. 120](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_120) | 2026-10-28 | 2026-12-11 | 120 дней, 14 дней для родителей |
| `SRC-CM-124` | Codul muncii, art. 124 — concediul de maternitate | unofficial_consolidation | [e-Lex, art. 124](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_4__art_124) | 2026-10-28 | 2026-12-11 | 126 / 140 / 182 дня |
| `SRC-CM-126` | Codul muncii, art. 126 — concediul pentru îngrijirea copilului | unofficial_consolidation | [e-Lex, art. 126](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_4__art_126) | 2026-10-28 | 2026-12-11 | Оплачиваемый до 3 лет, неоплачиваемый 3–4 |
| `SRC-CNAS-SICK` | CNAS — indemnizația pentru incapacitatea temporară de muncă | official | [cnas.gov.md, услуга](https://cnas.gov.md/ro/servicii/servicii/indemnizatii/indemnizatie-pentru-incapacitate-temporara-de-munc%C4%83) | живая страница | 2026-12-11, поисковая выдача | Сплит: 5 дней работодатель, далее CNAS |
| `SRC-CNAS-FAQ` | CNAS — FAQ по временной нетрудоспособности | official | [cnas.gov.md, FAQ](https://cnas.gov.md/ro/media/intrebari-frecvente/indemnizatia-pentru-incapacitatea-temporara-de-munca) | живая страница | 2026-12-11, поисковая выдача | Вторичный источник по сплиту |
| `SRC-REFORM-TV8` | TV8: Guvernul a aprobat proiectul de lege | news | [tv8.md, 2026-12-07](https://tv8.md/2026/12/07/video-concediile-ar-urma-sa-fie-calculate-in-zile-lucratoare-incepand-cu-2028-guvernul-a-aprobat-proiectul-de-lege/313953) | 2026-12-07 | 2026-12-11, поисковая выдача | 22 рабочих дня с 2028; не закон |
| `SRC-REFORM-FISC` | Monitorul Fiscal: изменения с 1 января 2028 | news | [monitorul.fisc.md](https://monitorul.fisc.md/concediul-de-odihna-anual-in-zile-lucratoare-modificarile-corespunzatoare-la-codul-muncii-vor-intra-in-vigoare-din-1-ianuarie-2028/) | без даты в URL | 2026-12-11, поисковая выдача | Подтверждение даты 2028 |
| `SRC-REFORM-PARTICIP` | Nota de fundamentare к проекту | official_draft | [particip.gov.md, attachment 46198](https://particip.gov.md/ro/download_attachment/46198) | проект | 2026-12-11, поисковая выдача | 22 рабочих дня; прочие детали не приняты |
| `SRC-CLIENT-DOCEXPERT` | Document Expert — cetățenie română / dosare | client | [documentexpert.md](https://documentexpert.md/), [Despre noi](https://documentexpert.md/despre-noi/) | живой сайт | 2026-12-11, поисковая выдача | Клиентский контекст; не право |
| `SRC-BRIEF` | StaffLoop internal Phase 0 brief (not committed) | internal | — | 2026-12-11 | internal | Provenance only; locked values mirrored in `SPEC/03_POLICIES.yaml` and `SPEC/00_INDEX.md` §6 |
| `SRC-PRODUCT-POLICY` | Продуктовые пороги StaffLoop | internal | — | 2026-12-11 | — | Пороговые значения, не право |

## 3. Статьи Codul muncii: карта ссылок

Все ссылки привязаны к версии `2026-10-28` через `@2026-10-28`. Это важно: e-Lex
показывает более новую версию `2026-12-09` как действующую, а бриф фиксирует `2026-10-28`.

| Статья | Тема | Ссылка | Что зафиксировано в Phase 0 |
|---|---|---|---|
| 60 | Perioada de probă | [art. 60](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_2__art_60) | Максимум 6 месяцев; 30 календарных дней для неквалифицированных; больничный не входит; один раз; пункт в CIM; seed 3 месяца |
| 63(2) | Rezultatul perioadei de probă | [art. 63](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_2__art_63) | Приказ до окончания срока; без выходного пособия, preaviz и мотивировки |
| 85 | Demisia | [art. 85](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_III__chp_5__art_85) | 14 календарных дней; 1 месяц для руководителя подразделения, заместителей, главбуха; 7 дней на отзыв; сокращённые сроки по art. 85(2) |
| 111 | Zilele de sărbătoare nelucrătoare | [art. 111](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_2__art_111) | Перечень праздников; переносы по art. 111(5) |
| 113(1) | Durata concediului de odihnă anual | [art. 113](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_113) | Минимум 28 календарных дней; праздники не включаются |
| 115 | Modul de acordare | [art. 115](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_115) | 6 месяцев в первый год; одна часть ≥14 дней; приказ работодателя |
| 119 | Compensarea concediilor nefolosite | [art. 119](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_119) | Компенсация всех неиспользованных дней; отпуск с последующим увольнением; без двухлетнего лимита |
| 120 | Concediul neplătit | [art. 120](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_3__art_120) | До 120 календарных дней с согласия; ≥14 дней в год для родителей 2+ детей до 14 или ребёнка с инвалидностью |
| 124 | Concediul de maternitate | [art. 124](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_4__art_124) | 126 (70+56); 140 при осложнениях/двойне; 182 при 3+ плодах/многоплодной; уведомление о возврате 15 рабочих дней |
| 126 | Concediul pentru îngrijirea copilului | [art. 126](https://e-lex.md/eli/md/cod/2003/154/ro@2026-10-28#tit_IV__chp_4__art_126) | Частично оплачиваемый до 3 лет; неоплачиваемый 3–4 года |

**Смежная статья, не использованная как основание:** art. 123 «Concediul medical» есть в
оглавлении e-Lex, но Phase 0 brief не привязывает больничный к статье и прямо отвергает
art. 126 для этой цели. Значение сплита взято из CNAS; вопрос об article-level цитате —
`OQ-LEGAL-01` в [`SPEC/03_POLICIES.yaml`](../../SPEC/03_POLICIES.yaml).

## 4. Больничные: что подтверждено и что нет

- **Подтверждено CNAS:** работодатель оплачивает первые пять календарных дней временной
  нетрудоспособности, но не более годового лимита; далее — CNAS.
- **Из брифа:** лимит работодателя — 15 календарных дней суммарно за календарный год;
  больничный не требует согласования; медицинский документ обязателен.
- **Не подтверждено article-level:** конкретная статья Codul muncii для сплита. В
  `SPEC/03_POLICIES.yaml` стоит `verify: true` и `source_id: SRC-CNAS-SICK`, без выдуманной
  статьи.
- **Не проверено на полной странице:** страницы CNAS просмотрены через поисковую выдачу, а
  не вычитаны целиком; перед production нужна ручная сверка.

## 5. Реформа ежегодного отпуска (pending reform)

- Правительство одобрило проект 2026-12-07: минимум **22 рабочих дня** с **1 января 2028**
  (TV8; Monitorul Fiscal).
- Официальное обоснование проекта: 22 рабочих дня для пятидневной недели; в проекте есть и
  другие изменения, которые Phase 0 brief **не** принимает.
- **В 2026 году не действует.** В `SPEC/03_POLICIES.yaml` это `pending_reform` и fixture
  `leave_approval@2` для AC-15, а не действующая норма.
- **Расхождение:** e-Lex показывает будущую версию с `2027-01-01`, а новости и бриф говорят
  о 2028. В Phase 0 оставлен 2028 по брифу; см. `OQ-LEGAL-14`.
- **Точная этапность** («staged from 2028») в брифе не раскрыта; `OQ-LEGAL-12`.

## 6. Клиентский контекст

`documentexpert.md` — компания по румынскому гражданству и сопровождению досье (Кишинёв),
а не document-workflow/e-sign вендор. Это соответствует Phase 0 brief. Сайт используется
только для продуктового контекста (dossier-first, чек-листы, статусы, сроки, приёмы); он не
является источником права.

## 7. Внутренние источники

- Internal Phase 0 brief: not committed. Locked values are mirrored in
  [`SPEC/03_POLICIES.yaml`](../../SPEC/03_POLICIES.yaml) and
  [`SPEC/00_INDEX.md`](../../SPEC/00_INDEX.md), §6. The brief is provenance only, not a public
  source and not required to read this package.
- Продуктовые пороги (например, 3 дня авто-одобрения, 14 дней для manager-маршрута
  неоплачиваемого отпуска, квота time-off 16 часов) помечены `source_id:
  SRC-PRODUCT-POLICY` и не выдаются за закон.

## 8. Журнал доступа и ограничения

| Дата | Действие | Результат |
|---|---|---|
| 2026-12-11 | e-Lex, art. 111, полная страница | Прочитана; список праздников совпадает с брифом |
| 2026-12-11 | e-Lex, метаданные версии | `2026-10-28` закреплена; `2026-12-09` указана как действующая |
| 2026-12-11 | `legis.md` запись акта | Автоматический fetch → HTTP 403; нужна ручная проверка |
| 2026-12-11 | CNAS, услуга и FAQ | Поисковая выдача; полная страница не вычитана |
| 2026-12-11 | TV8 / Monitorul Fiscal / particip.gov.md | Поисковая выдача; даты и тезисы совпадают |
| 2026-12-11 | `documentexpert.md` | Поисковая выдача; домен и профиль подтверждены |
| 2026-12-11 | `dateutil.easter(2026, EASTER_ORTHODOX)` | `2026-04-12`; совпало с Meeus Julian + 13 дней |

**Ограничения:**

- e-Lex — неофициальная консолидация; канонический текст — `legis.md` / Monitorul Oficial.
- `legis.md` блокирует автоматический fetch (403); ссылка сохранена, но текст вручную не
  сверялся.
- Юридические значения взяты из Phase 0 brief, а не выведены заново.
- Постатейная сверка всех десяти статей в W1 не выполнялась; art. 111 проверен
  дополнительно.

## 9. Что не использовано

- Румынский Codul muncii (`codulmuncii.ro`, `rubinian.com`) — другая юрисдикция.
- Блоги, Wikipedia, форумы и пересказы — не основание для значений.
- `lex.md` / MoldLex — не использован, чтобы не смешивать редакции.
- Комментарии из чат-экспорта — не нормативный источник.

## 10. Открытые вопросы

См. `open_questions` в [`SPEC/03_POLICIES.yaml`](../../SPEC/03_POLICIES.yaml). Ключевые:

- `OQ-LEGAL-01` — статья для сплита больничного.
- `OQ-LEGAL-02` — границы вариантов 140/182 и статья про 15 рабочих дней возврата.
- `OQ-LEGAL-03` — сокращённые сроки art. 85(2).
- `OQ-LEGAL-07` — переносы выходных 2026.
- `OQ-LEGAL-08` — местный hram.
- `OQ-LEGAL-13` — расхождение версий e-Lex `2026-10-28` / `2026-12-09`.
- `OQ-LEGAL-14` — 2027 или 2028 в будущей версии e-Lex.

## 11. Порядок обновления

1. Открыть статью на `legis.md` (канонический текст) и на e-Lex (удобная ссылка).
2. Сверить значение с [`SPEC/03_POLICIES.yaml`](../../SPEC/03_POLICIES.yaml) и
   [`md-labor-code-notes.md`](md-labor-code-notes.md).
3. Обновить `version`, `verified_on`, `source_version` и, при необходимости, `verify`.
4. При изменении нормы — новая версия политики с `effective_from`, а не правка старой.
5. Записать изменение в журнал ниже.

## 12. Изменения

| Версия | Дата | Изменение |
|---|---|---|
| 1.0.0 | 2026-12-11 | Первичный реестр: 10 статей Codul muncii, CNAS, реформа 2028, клиентский контекст, журнал доступа |
