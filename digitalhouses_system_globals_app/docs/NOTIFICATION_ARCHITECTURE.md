# DH System Globals — Notification Manager

**Дата архитектурного решения:** 2026-12-01.
**Статус:** целевая архитектура Free, одна группа (Issue #855, решение 2026-12-02); checkpoint 3: SQLite core + HA Event Bus + Ingress settings реализованы в Draft PR; HAOS приёмка и релиз не выполнены.
**Область:** локальная подсистема доставки уведомлений в DH System Globals. Установленные системы и локальные Packages не изменяются без отдельной миграции.

## 1. Назначение

Единое настраиваемое управление доставкой уведомлений дома: одна группа получателей из Home Assistant, постоянная очередь, независимая доставка, восстановление после отказов и консолидация накопленных сообщений. Telegram — один из штатных каналов, а не отдельная архитектура.

System Globals сохраняет существующие независимые модули System Modes, System Profiles, System Gates и System Lifecycle. Notification Manager — дополнительный функциональный модуль, не обязательная зависимость других продуктов.

**Native HA · Cache First · Event Driven · Offline First · Minimum Configuration.**

## 2. Границы ответственности

```mermaid
flowchart TD
    A[DH Apps / Agents] -->|existing machine Events| B[HA automations / local Packages]
    C[Other HA automations] --> B
    B -->|direct native delivery| D[Native HA notification]
    B -->|native HA event dh_notify| E[System Globals Notification Manager]
    E --> F[(SQLite persistent queue)]
    F --> G[Independent delivery per recipient]
    G --> H[DH Lib HA / shared WebSocket]
    H --> I[notify.send_message]
    H --> J[persistent_notification.create]
```

- DH Apps и Agents публикуют только машинные события; текущие Event Discovery, схемы, QoS 1 / retain false, порядок публикации и state contracts не меняются. Работоспособность продуктов не зависит от System Globals.
- Локальная HA-автоматизация определяет интересующие события, язык, заголовок и текст. Сохраняется `event.received → trigger.id → choose → final action`.
- System Globals — опциональная конечная служба локальной доставки. Внутреннее принятие команды и очередь не являются вторым публичным Machine Event или Notification Envelope. Не создавать универсальный межпродуктовый MQTT-протокол уведомлений, вторичные события или DH Lib Notify.
- Публичные канонические Packages других продуктов продолжают работать без System Globals, через штатное действие HA. Локальная установка может выбрать конечным действием событие `dh_notify` (или собственный script-адаптер); не менять DH Sync ради этого.
- Штатные интеграции HA владеют токенами, чатами, авторизацией и фактическим транспортом. Не реализовывать собственный Telegram Bot API.

Нормативные документы: [Events & Notifications](../../docs/standards/EVENTS_AND_NOTIFICATIONS_STANDARD.md), [Contract Data](../../docs/standards/CONTRACT_DATA_POLICY.md), [DH Sync](../../docs/standards/DH_SYNC_DEVELOPER_STANDARD.md), [Engineering Architecture](../../docs/standards/ENGINEERING_ARCHITECTURE.md).

## 3. Получатели — одна группа

Получатель (channel) — одна конкретная сущность HA `notify.*`, либо специальный встроенный канал HA Persistent Notification. Каталог автоматически получается из HA через DH Lib HA, без чтения secrets.yaml и без настройки токенов/Chat ID в приложении. Telegram-чаты и группы выбираются как уже существующие отдельные notify entities. Имена и entity IDs в примерах условные, не конфигурация конкретного объекта.

Поддерживаются только:
- `notify.send_message` с конкретной `notify.*` entity (включая Telegram, File, другие современные notify integrations);
- `persistent_notification.create`.

Legacy notify services, произвольные HA Actions, собственные транспортные клиенты и специальные Telegram Actions вне scope первого релиза. Не предполагать, что legacy mobile app action является notify entity. Возможности заголовка и ограничения конкретного канала учитываются явно; при отсутствии отдельного title сохранить его в тексте.

Одна фиксированная группа `default`, один список выбранных получателей, без искусственного ограничения количества получателей. Нет создания второй группы, admins-маршрута, скрытого многогруппового механизма или лицензирования внутри System Globals. Никакие личные получатели не назначаются автоматически. Стабильные ключи получателей; дубликаты назначения исключаются. Расширенное управление группами находится вне данного продукта.

| Настройка | Уровень |
| --- | --- |
| HA entity, имя, включённость | Получатель |
| Требуется интернет | Получатель |
| Консолидация накопленных сообщений | Получатель |
| Название дома (необязательно), добавление времени, однострочный/многострочный формат | Получатель |
| Максимальная длина итогового сообщения | Получатель |
| Тестовая отправка | Получатель |

Название дома настраивается локально. Не выдумывать название, время события, severity или другие отсутствующие факты. Нет enabled-получателей — явный отказ приёма. Неизвестный маршрут и `admins` отклоняются; запрещена автоматическая переадресация в default.

При недоступности HA каталог может показываться как stale только для UI; отправка использует актуальные данные. Переименование entity отслеживать по стабильному registry identity, если доступно; удалённый/заменённый получатель — явная ошибка конфигурации, без автоматической подмены. Исключить собственные входные notify entities и потенциальные циклы; в первом релизе не публиковать собственный MQTT Notify Discovery без необходимости.

## 4. Локальный интерфейс HA

Вход — штатный HA Event Bus, через одну подписку на `dh_notify` в DH Lib HA 2.1.0. Ни REST, ни MQTT-команды, ни обязательный Package не вводятся.

```yaml
actions:
  - event: dh_notify
    event_data:
      group_id: default
      title: "🌐 Интернет восстановлен"
      message: "Соединение доступно."
```

Доступно в HA Automation (Fire manual event) и Developer Tools → Events. Непустой message обязателен; title, source, severity и message_id необязательны. group_id необязателен, по умолчанию default; остальные группы отклоняются. Другие поля, в том числе route и admins, отклоняются. Используется оригинальный HA time_fired; отдельно фиксируется время SQLite commit. Без message_id каждому полученному событию присваивается локальный UUID. При явном повторе идентификатора с полностью совпадающим содержимым и временем — deduplication; другое содержимое или время — конфликт. Это локальный вход конечной доставки, не публичный producer protocol.

**Delivery guarantee:** Event Bus не durable. HA не ждёт SQLite commit и не получает подтверждения принятия. Отключённый App, WebSocket disconnect, промежуток переподписки (включая сохранение настроек), overflow публичной очереди библиотеки (1024 события) могут приводить к пропуску до SQLite. После commit сообщение сохраняется в очереди и восстанавливается после сбоя. Диагностика accepted/rejected/dropped не включает содержимое. Новых ACK/повторов на HA стороне нет по принятому решению.

Для HOME возможен локальный адаптер существующего `script.write2log`; `script.write2admins` остаётся независимым. Free → Pro: только один активный подписчик-диспетчер; сначала выключить Free, затем включить Pro; автоматизации не изменяются. Миграция старой очереди отдельно, без удаления или параллельного drain.

## 5. Persistent Queue / Crash Recovery

Одна локальная SQLite DB в `/data/notifications.sqlite3`, отдельная от существующих настроек профилей и технического Journal. Не хранить полный backlog в retained MQTT, HA entity attributes или Recorder. Логическая модель: messages, deliveries со snapshot получателя, batches с замороженным payload и частями, channel_progress. Никаких таблиц маршрутов. Настройки списка получателей хранятся в отдельном атомарном JSON. Прогресс части фиксируется отдельно от внешнего вызова.

- Атомарно принять сообщение и создать независимые задачи доставки для всех выбранных получателей. Подтверждение принятия только после commit.
- Сохранить получателя и необходимый snapshot назначения/форматирования; правки конфигурации не должны незаметно перенаправлять уже принятые сообщения.
- Один владелец изменения очереди / транзакции SQLite, без stale read-modify-write. FIFO по конкретному получателю. Не блокировать других получателей из-за сбоя одного.
- Перед внешним вызовом фиксировать in-flight состояние и состав batch; при успехе атомарно фиксировать только действительно обработанные задачи/части.
- При запуске проверить сохранённое состояние, восстановить незавершённые задачи, не переотправлять подтверждённые. Продолжить с места остановки.
- Если сбой произошёл после исполнения HA action, но до commit, результат неопределён. Предпочесть контролируемую повторную попытку возможной потере сообщения, явно показывать риск дубля; exactly-once не обещать.
- Статусы: queued/waiting, sending, retry, sent, failed/blocked, outcome unknown. Sent означает успешный результат HA Action, не доказательство доставки на устройство/прочтения.
- Не удалять принятые сообщения только из-за числа ошибок или переполнения очереди. При исчерпании ресурсов отказ приёма должен быть видимым; история завершённых записей может очищаться по отдельной ограниченной политике. Очистка pending — только явное подтверждённое действие администратора с согласованием in-flight.
- Не очищать DB при обычном restart/update. Схема мигрируется без потери pending; проверить backup/restore и integrity failures.

## 6. Доступность и повторные попытки

Notification Manager независим от общей System Ready и Zigbee2MQTT. Нужны только зависимости конкретной операции.

| Условие | Поведение |
| --- | --- |
| Internet offline | Ожидают только интернет-зависимые получатели |
| HA недоступен | Доставка через HA приостановлена, принятая очередь сохранена |
| MQTT недоступен | Возможность нового приёма зависит от ingress; принятая очередь сохранена, HA delivery может работать |
| Z2M / System Ready OFF | Не блокирует доступную доставку |
| Интернет online, Telegram/другой сервис ошибается | Независимый retry этого получателя |
| App restart/crash | Восстановление durable progress, продолжение обработки |

Источник состояния интернета — выбранная HA binary_sensor, без обязательной зависимости от DH Internet. Unknown/unavailable не означает online или доказанный offline: интернет-зависимый получатель ждёт подтверждённого online; локальные каналы продолжают работать.

Используется один существующий HA client через DH Lib HA 2.1.0. Reconnect/status/state callbacks и таймер ближайшей задачи; не блокировать MQTT, Modes, Gates, WebSocket reader. Нет постоянного polling получателей и отдельных запросов к Telegram. Ошибка одного получателя не останавливает другие.

Retry/backoff автоматически, с ограниченным максимальным интервалом и учётом доступных transport hints. Предлагаемая последовательность 5/15/30/60/120/300 s, затем 300 s; точные интервалы — implementation parameter, не пользовательская настройка. Различать временную ошибку, ошибку конфигурации и неопределённый исход; постоянная ошибка видима и ожидает исправления/явного retry. Учитывать, что HA Action error не всегда доказывает отсутствие side effects. Не создавать рекурсивные уведомления об ошибках самого Dispatcher.

## 7. Консолидация и ограничение длины

При восстановлении интернета или любого ранее недоступного получателя с включённой консолидацией обработать накопленные сообщения batches, вместо лавины отдельных отправок. Обычная одиночная доставка не ждёт искусственного накопления.

1. Выбрать backlog конкретного получателя в FIFO порядке; не смешивать разные получатели и несовместимые настройки/назначения.
2. Сформировать итоговый текст, сохранив оригинальный title/message, время возникновения/приёма с явной семантикой, префиксы и разделители. Не сворачивать события, не обрезать, не удалять повторяющийся текст.
3. Контролировать максимальную длину **итогового payload** до вызова HA. Для Telegram сохранить безопасный бюджет 4000 при известном лимите 4096; для иных каналов учитывать их собственные ограничения. Учитывать title, timestamp, home prefix, separator, нумерацию частей и Unicode/emoji. Не рассчитывать на то, что HA сам корректно обрежет сообщение.
4. Если следующий блок не помещается — отправить текущий batch; блок остаётся первым в следующем. Если один блок превышает лимит — разделить без потерь на части с проверкой каждой части, сохранив Unicode и последовательность.
5. Зафиксировать состав и прогресс до отправки, commit только успешно отправленных задач/частей. При отказе продолжить с неподтверждённого места; не пересобирать частично подтверждённый batch так, чтобы потерять данные.
6. Ограничить скорость отправки и учитывать возможный rate limit; ошибки форматирования не должны вызывать бесконечный быстрый цикл. Не добавлять специальный Telegram transport для parse_mode в первом релизе: проверить Unicode и обычный текст через штатный notify.send_message.

Максимальный размер обязателен, в том числе для одиночных сообщений. Для канала без подтверждённого ограничения использовать консервативный задокументированный лимит; точные единицы подсчёта и поведение конкретных HA integrations проверить в тестах.

## 8. UI и диагностика

Административный Ingress, RU/EN, Light/Dark/Auto, общие DH Lib UI controls и Entity Picker с фильтром notify.*. Минимальная страница Notifications без дерева фиктивных групп; сохранение не сбрасывает фокус/черновик. Existing Day/Night, readiness, lifecycle, LOG и другие контракты не менять.

Разделы: получатели, очередь, базовая история доставки, общие настройки. Создание/редактирование/удаление с подтверждением там, где затрагиваются pending; поиск получателей, тест получателя с явным результатом; форматирование с предпросмотром. Показать статус HA, интернета, каждого получателя, число pending, причину ожидания/ошибки, время следующего retry и результат последней попытки. Настройки внутренних retry/backoff и алгоритма batch не выносить в обычный UI.

Технические переходы и ошибки через DH Lib Journal, без двойного хранения полного содержимого уведомлений в журнале по умолчанию. История доставки в локальной SQLite с ограниченным сроком хранения завершённых записей; точные лимиты/retention согласовать. Данные уведомлений, получатели, home name, credentials и содержимое очереди не входят в telemetry, /sync или публичные примеры. Экспорт/просмотр чувствительного содержимого только авторизованным локальным администратором. Не добавлять HA permissions без отдельной причины.

## 9. Границы первого релиза

В scope: одна группа и получатели, современный HA Notify и HA Persistent Notification, тестовая отправка, локальный ingress, persistent queue, восстановление, независимые retry, batch и длина, UI/диагностика, совместимость локальных скриптов и контролируемая миграция.

Не в scope: многогрупповая маршрутизация, расширенная профессиональная логика, TTS, управление громкостью/Day-Night/DND, эскалации, правила presence/severity, произвольные HA Actions, legacy notify, прямой Telegram API, новая библиотека уведомлений, переписывание машинных Events других продуктов. Существующие голосовые параметры Global Profiles дают основу для возможного будущего расширения, но не изменяют доставку первого релиза.

## 10. Миграция и критерии приёмки

Исходная локальная реализация: notification_global_package.yaml (write2log, write2admins), dh_telegram_dispatcher_global_package.yaml (retained MQTT, single writer, client/admins, FIFO, batching, удаление после отправки, rolling buffer 50). Переносит полезную семантику, устраняет silent loss, зависимость от общей readiness, возможный блокирующий канал и превышение длины первого блока. Частные пакеты не включаются в публичный репозиторий.

- DEV: unit/integration/UI tests, fault injection на commit boundaries, retry isolation, ID deduplication, invalid route, disabled/deleted recipient, stale catalog, HA/MQTT disconnects, internet recovery, service failure при online, FIFO, batch boundary 4000, Unicode, oversized single message, restart in-flight и partial fragments, storage failure/overflow, privacy, отсутствие новых polling loops.
- Регрессии существующих Modes/Profiles/Gates/Lifecycle, telemetry, Sync, Journal и MQTT contracts. Не менять runtime release version на стадии документации.
- Независимое review ingress/persistence migration и security boundary согласно Engineering Architecture. Реальная HAOS приёмка с выбранными современными notify entities, штатным HA UI и реальным Telegram-чатом; имитировать HA/Internet/Telegram failure без утраты pending.
- HOME migration только отдельно авторизованным действием: остановить старый drain, зафиксировать только client backlog и назначения, импортировать с исходным qid и временем, проверить count/IDs, переключить входной script, исключить одновременно работающие dispatcher и повторный импорт. Продумать входящие во время переключения, rollback и неопределённые in-flight записи. Не удалять старую retained queue до подтверждения успешной миграции client и сохранности административных записей; admins dispatcher продолжает независимую работу. Не менять CORE автоматически.
- Проверить вызов из существующей HA automation DH Internet/PVE Agent без изменения producer. Публичный пакет по-прежнему работает без System Globals. Доставка через HA не считается подтверждением прочтения.
- Открытые до релиза решения: retention/storage budget и backup/restore, безопасный план cutover и полевая приёмка. Это не блокирует фиксацию целевой архитектуры, но блокирует утверждение соответствующих гарантий и релиз без тестов.

## 11. SQLite Notification Core — checkpoint 2

Модуль `rootfs/app/notification_core.py`: только стандартная библиотека Python и SQLite, без HA/MQTT/UI, без worker thread и без самостоятельного runtime. Linux advisory owner lock предотвращает параллельное восстановление активной очереди. WAL + synchronous=FULL, versioned schema, проверка SQLite/foreign keys, атомарная запись message + per-recipient deliveries. ID deduplication сохраняет первоначальную fanout даже после изменения конфигурации. Конфликт содержимого для того же ID явно отклоняется.

Внутренний API: enqueue, pending, claim, complete, fail, retry_blocked, status, waiting_reason, next_due. Claim фиксирует batch/parts до внешнего действия. Подтверждение complete продвигает offsets атомарно; после сбоя in-flight получает unknown и retry с признаком возможного дубля, включая сохранение признака в истории завершённых deliveries.

Технические defaults этого checkpoint: 10000 pending deliveries на DB, максимальный текст отдельного поля 262144 UTF-16 code units, получатель 2..4000 units (по умолчанию 4000), пауза между успешными отправками одного получателя 1 s, retry 5/15/30/60/120/300 s. Это защитные параметры реализации, не коммерческие ограничения и не обрезка: при превышении capacity явный отказ до принятия. Длинное сообщение разбивается по code points, не по UTF-16 surrogate pairs; полная исходная последовательность сохраняется, граница grapheme cluster не гарантируется. Заголовок включён в итоговый текст для универсальной доставки. Префикс и время входят в бюджет; при отсутствии event_at используется явно обозначенное время принятия. Понижение лимита ниже длины уже замороженного batch блокирует его с диагностикой, не изменяет потенциально отправленный текст.

Само ядро не зависит от HA; runtime интегрирован в checkpoint 3. Предстоящие gates: согласованная retention/backup/restore, UI и полевые проверки на реальном HAOS. История в этом checkpoint не очищается автоматически, чтобы не потерять deduplication evidence; retention и storage budget должны быть решены до релиза. Не утверждать readiness к эксплуатации по одному core checkpoint.

## 12. Checkpoint 3 — HA Event Bus + Settings

- DH Lib HA `dh-lib-ha-v2.1.0`, commit `d28866e4ac251ae486cf5b12106315fd145c054e`, Library Standard 1.16.0. Exact vendored pin.
- `notifications.py`: опциональный runtime, единственный HAClient, подписка `subscribe_event("dh_notify", ...)`; callback принимает только подтверждённый SQLite commit. Не создаются дополнительные MQTT, REST transports или обязательный HA package. UI использует существующий ingress /api/command, не является публичным входом автоматизаций.
- По умолчанию disabled. В disabled не создаются SQLite/worker, подписки и таймеры. Выключение отменяет новые приёмы, отписывает три callback, завершает текущий HA-вызов, останавливает worker и закрывает SQLite. Настройки и ранее принятая очередь на диске не удаляются. Общий HAClient продолжает работать; его библиотечный lazy FIFO dispatcher может остаться в состоянии ожидания до stop самого HAClient (без notification subscriptions). При повторном включении очередь возобновляется. При сохранении настроек включённого модуля выполняется корректный stop/start; входящие события в этот короткий интервал не гарантируются.
- Получатели — только свежий HA registry + `notify.*` и штатный persistent_notification.create; Entity Picker в Settings. Совпадение стабильного registry id и entity_id проверяется перед отправкой; переименование пока явно блокирует старый snapshot, не перенаправляет автоматически. При удалении получателя pending остаётся в SQLite и отображается отдельным счётчиком, повторный выбор той же идентичности возобновляет очередь. Недоступный интернет блокирует только зависимые получатели; unknown не online. Выбор binary_sensor: on = online.
- Worker: event wakeup + ближайший deadline, последовательный обход получателей; отказ не останавливает остальные, но один текущий HA-вызов может задержать следующий на свой timeout. HAUnavailable — retry; HAError/неопределённый исход — unknown с риском дубля. Локальные сообщения независимы от System Ready / MQTT / Z2M.
- Ingress RU/EN, существующая тема, независимая карточка Settings, draft не сбрасывается при polling, тест получателя и всех через ту же persistent queue. Тест доступен только по сохранённой конфигурации; pending и sent различаются, причина ожидания показана отдельно. Journal содержит только технические коды без payload/получателей.
- Реальный HAOS/Telegram, backup/restore и завершённая история/retention, обработка переименований, процедура перехода HOME/Pro и полная exact-revision Quality Gate остаются отдельными этапами. Релиз не публиковать до приёмки.

## 13. Checkpoint 4 — remediation after independent review

The three P1 reproductions from Issue #855 are covered by targeted regression tests.

- Shutdown: close admission immediately; remove event registration and other callbacks; serialize final HA dispatch handoff with a dedicated lock. Recheck closing only after final cache and Internet checks. An action already reserved at the handoff is in-flight and may complete; close waits for it and closes SQLite after worker exit. A blocked pre-handoff check cannot start a new action once shutdown is requested.
- Stable recipients: validate actual 32-hex HA registry ID for configured notify recipients. Use native HA WebSocket `execute_script` with a single fixed `notify.send_message` action targeted by registry UUID, not mutable entity_id. Original message passed as a variable into a constant mapping template, never interpolated into template source. No persisted script, new protocol, permissions, credentials or HA integration. Direct `persistent_notification.create` remains unchanged. Source basis: HA Core 2026.11.3 `websocket_api/commands.py`, `helpers/service.py`, `helpers/entity_registry.py`, `helpers/script.py`; native script resolves UUID inside HA. The existing Supervisor Core API identity is already admin in that version (`components/hassio/__init__.py`); no permission escalation or fallback to mutable entity_id on refusal. Local identity checks still block known changes, and deleted UUID fails native resolution. Native HAOS acceptance (including service result, missing UUID, literal message rendering and permission) is required; loopback fixture is not actual Core. Do not claim the external HA API provides an atomic recipient-identity transaction.
- Subscription rejection: independent review found a race in the initial consumer retry: a reconnect could activate a new subscription just before the consumer removed the old listener. **DH Lib HA 2.1.1** fixes this in the shared reader/lock, preserving the original listener token and cancelling stale deadlines on disconnect or last unsubscribe. Pin `dh-lib-ha-v2.1.1`, commit `b72ee4626815a191a63800787e830c21a56b97f0`, Library Standard 1.17.0. The consumer no longer owns retry, polling, or subscription replacement; existing status callbacks wake the worker and Journal records failure/recovery. Native HA event subscription is still best-effort before SQLite.
- Old DEV + existing mandatory GitHub CI while new managed DEV is being provisioned (owner decision 2026-12-02). Do not waive the existing branch/release protections. Field test, history policy and backup/restore remain open. No HOME/CORE deployment.

## 14. Backup / restore verification boundary

The queue uses SQLite WAL. An online snapshot must include committed WAL
transactions (SQLite Online Backup API or equivalent consistent snapshot);
copying the main database alone while the App is running is not a supported
backup. For a stopped App, preserve the complete notification settings and
database state together. Never start two dispatchers against the same logical
backlog. Restore to a separate, disabled TEST instance first and validate
recipient identity before enabling delivery. In-flight batches from the
snapshot are recovered as unknown, with the documented possible-duplicate
marker; later activity after the snapshot is not represented by that backup.
Completed deliveries and partial fragment offsets must survive restoration.

A local regression exercises SQLite online backup into a separate database,
restores completed/pending/partially delivered messages and checks deduplication
and frozen-batch recovery. This is database-level evidence, not proof of a
native HAOS backup/restore procedure. Native HAOS acceptance and completed
history retention/storage limits remain release gates.

## 15. Согласованная политика хранения и отмены (2026-12-04)

- 30 суток после завершения последней доставки сообщения (успех либо явная отмена). При наличии хотя бы одной незавершённой доставки всё сообщение и доказательство дедупликации сохраняются независимо от возраста.
- При включённом Notification Manager очистка выполняется при старте, затем раз в сутки в существующем worker независимо от HA/MQTT/интернета. При выключенном Manager нет worker и обращения к БД. SQLite повторно использует освобождённые страницы; автоматический VACUUM не выполняется. Дедупликация завершённых ID ограничена сроком хранения.
- Лимит pending 10000 доставок: новое сообщение отклоняется атомарно, ранее принятые не удаляются; ошибки/отклонения видны в Journal и runtime. Это лимит количества, не гарантия заданного объёма диска.
- Локальный администратор может явно отменить всю текущую очередь. Подтверждение привязано к точному снимку ID и прогресса, изменение очереди требует повторного подтверждения. При активной отправке отмена отклоняется. Отмена не отзывает ранее доставленные фрагменты. Успешные доставки не изменяются; отменённые записи и ID сохраняются как терминальная история 30 дней, чтобы повтор не восстановил отменённую очередь.
- SQLite schema 2: sent=0 pending, sent=1 confirmed, sent=2 cancelled, sent_at — время терминального состояния. Миграция schema 1 сохраняет строки/offset/batches; старый runtime отказывается открывать schema 2. Для rollback требуется согласованный cold backup до миграции, не понижение user_version.
- Реальная приёмка native HAOS backup/restore и Telegram всё ещё обязательна.

## 16. Experimental 0.1.26 — полевая приёмка

Владелец прямо запросил выпуск через новый локальный pipeline для штатной установки обновления в HAOS. Не считать полевую приёмку завершённой. Manager выключен по умолчанию; существующий legacy dispatcher и очередь не изменяются. Релиз требует прохождения всех локальных проверок и проверки AMD64/ARM64 в GHCR перед merge; native Telegram/HAOS backup/restore и перенос legacy очереди остаются открытыми в #855. Не закрывать Issue при merge.

## 17. 0.1.28 — форматирование и системные события
Настройки формата per-recipient, layout single_line/multiline, include_time, необязательный home (изначально пустой). При чтении прежнего JSON сохраняются identity/target/enable/internet/consolidate/max_length и исходный общий include_time. Старый общий home не переносится в новые префиксы по решению владельца. Уже принятые SQLite payload, offsets, format_key и frozen batches не переписываются. Время исходного HA события, либо локального приёма, переводится в существующую cached timezone HA; UTC если timezone неизвестна. Формат %d/%m/%y %H:%M:%S, без Accepted. Single-line сворачивает переносы внутри записи, title | message, batch separator newline; multiline сохраняет текст и отделяет записи пустой строкой. Префикс только если явно указан получателем.
Системные события по умолчанию OFF по каждой категории. Внутренний producer использует существующие service snapshots, HA cache/lifecycle, MQTT session и обнаруженные bridge state; не посылает HA Event Bus при недоступном HA. Первое известное состояние baseline, затем только изменения; исчезновение bridge при MQTT disconnect не означает offline каждого bridge. Потеря HA-соединения не доказательство остановки Core. Явные lifecycle состояния сообщаются отдельно, неизвестность не маскируется. Доставка ждёт HA и интернет там, где он нужен. Переходы во время выключенного manager/перезапуска приложения не реконструируются. Новые библиотеки, capability discovery, межсервисный transport для Pro, Sync ACK — отдельная задача dh-app-libraries#13, без изменения library pins.

## 18. 0.1.29 — настройки получателей
Название интеграции берётся из актуального HA Entity Registry, без догадок по entity_id; при недоступном каталоге отображается неизвестная интеграция. Persistent Notification — Home Assistant. Необязательная заметка (до 1024 UTF-16 units) хранится только в JSON-настройках и не включается в очередь/сообщение. При обновлении заметки пустые. Консолидация доступна и применяется только при requires_internet=true; отключение требования выключает её, повторное включение оставляет её выключенной до явного выбора. Уже сформированные frozen batches не меняются; несформированные локальные deliveries отправляются по одному. Существующие identity/format/home/time/system flags сохраняются.

## 19. 0.1.31 — read-only Message Viewer
DH Lib Journal 2.2.0 provides the opt-in MESSAGES page; the product adapter reads the existing notifications.sqlite3 using on-demand SQLite mode=ro/query_only transactions. No NotificationQueue construction, schema migration, owner lock, extra worker, duplicate storage, or writes to notification records. Native SQLite WAL coordination files may be needed. Missing/unreadable history is unavailable, not empty. History remains viewable with the manager disabled. Per-recipient state is projected from deliveries and exact batch membership; sent means HA action confirmed, not proof of human receipt. Internet wait remains pending. Community group is default. Stable opaque IDs include message identity and acceptance fingerprint, not rowid alone. Indexed bounded keyset pages (up to 50), bounded recent activity fingerprints, complete original content in details, filtered export up to 8 MiB. Recipient options include configured destinations and bounded recent history (50 messages, at most 256 options); older removed destinations remain searchable by target. No clearing or mutation routes in viewer; existing retention and queue controls unchanged. Same authorized Ingress, no-store, RU/EN and effective theme; HA timezone or explicit UTC fallback. No message text in technical LOG/telemetry. Other library pins unchanged.

## 20. 0.1.32 — shared library adoption
Unified Development Standard v1.2: all used stable libraries checked before release. UI 0.8.6, Sync 1.1.0, Telemetry 1.1.0; Journal 2.2.0, HA 2.1.1, Runtime 1.2.0 already current. No exceptions. Toast uses shared library palette (#BFDBFE background, #0F172A text) across Light/Dark/Auto. No local Toast palette override. Product navigation wraps on narrow screens. Existing HAOS Sync wire and telemetry identity/state/consent behavior preserved. Other consumers unchanged.
