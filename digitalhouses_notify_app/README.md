# DH Notify

DH Notify is an experimental Home Assistant OS App for delivering Home Assistant events to modern `notify.*` entities and Home Assistant Persistent Notifications. It uses a local SQLite queue and gives each recipient an independent FIFO, retry and delivery history. It requires access to HA Core. Ordinary delivery needs no MQTT broker, DH Sync, or DH System Globals.

## Why I created DH Notify

Like many Home Assistant users, I wanted to know what was happening in my smart home, even when I was away.

Initially, I used Home Assistant's built-in notification mechanisms. I set up automations, sent messages to Telegram, logged events to a file and created persistent notifications in Home Assistant.

Over time, however, I ran into a number of problems. For example, when the internet connection went down, a message might not reach Telegram. Even after connectivity was restored, I could remain unaware of an event that had occurred at home.

Reading discussions in the Home Assistant community, I realized I was not alone:

- [Notifications can be missed during an internet outage](https://community.home-assistant.io/t/how-would-i-log-actions-that-occur-during-an-internet-outage-and-send-notifications-to-my-mobile-once-internet-is-back-up/70755).
- Temporary notification service failures can interrupt delivery.
- [A burst of events can cause Telegram connection and rate-limit errors](https://community.home-assistant.io/t/automation-using-telegram-how-to-prevent-connection-pool-is-full-and-why-queued-script-is-not-actually-queued/445831).
- [It can be difficult to tell what was sent, to whom, and with what result](https://community.home-assistant.io/t/wth-notifying-people-is-hard/1030879/29).
- [A centralized notification history would make it easier to find missed messages later](https://community.home-assistant.io/t/wth-notification-centre-what-was-that-message-again/1033530).
- Changing recipients may require updating automations or maintaining extra scripts.

At first, I tried to solve these problems within Home Assistant using my own scripts and packages. As time went on, notification management became increasingly complex and required more maintenance, distracting me from the real task of automating my home.

That is how DH Notify came about.

The idea behind the app is simple: **an automation should decide what to report, not how to deliver the message.**

DH Notify handles recipient management, local message storage, internet availability, retries, formatting and notification history.

When the internet is temporarily unavailable, messages accepted into the local queue for internet-dependent recipients are retained and sent after the connection is restored. Notifications delayed by a detected outage can carry an offline marker.

The app uses Home Assistant's existing notification mechanisms and complements them with centralized management and visibility into the sending process.

I originally created DH Notify for myself. Realizing that other Home Assistant users faced similar problems, I decided to make it publicly available.

## Fresh install

1. Install DH Notify from the DigitalHouses Store and accept the [telemetry policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) in Supervisor configuration. Start the app and open its Ingress panel.
2. Make sure the DH System Globals notification dispatcher is disabled before enabling the DH Notify dispatcher. Both listen to `dh_notify`. Running both can deliver messages twice.
3. The Ingress panel opens the message history. Open Settings to enable the dispatcher, add recipients, save, and send a test. For internet-dependent recipients, select a Home Assistant binary sensor whose `on` state reports internet availability.

The dispatcher defaults to disabled. R01 supports only fresh installation. Leave Globals settings, queued messages and administrative routes in Globals. Migration and rollback between applications are deferred. Keep each application's database and WAL in its own app storage. Globals HA lifecycle and connectivity, MQTT, Zigbee2MQTT and System Ready transition notifications remain in Globals.

## Send an event

Fire the following action in a Home Assistant automation or fire `dh_notify` in Developer Tools using the event data below.

```yaml
- event: dh_notify
  event_data:
    group_id: default
    title: "Home"
    message: "The laundry is done."
```

The `default` group is optional in the event and is the only supported group. See the [event contract](../docs/standards/EVENTS_AND_NOTIFICATIONS_STANDARD.md). Home Assistant's event bus provides no durable acceptance before the app commits the event to SQLite. Events fired while the dispatcher is off or disconnected can be missed. A successful HA action confirms service execution, while read receipts are outside the contract. A restart or a lost response after HA receives an action can leave the outcome unknown and a retry can deliver a duplicate.

MESSAGES supports history, recipient status, search, filters, copy and export, including while the dispatcher is disabled. History defaults to 10,000 messages and 90 days after final delivery, with configurable limits (up to 100,000 messages and 365 days, or unlimited days). Pending deliveries remain until delivered or explicitly cancelled. Parameters → History also provides manual VACUUM to reclaim unused database space. LOG contains local operational events. Message text, destinations and delivery settings are excluded from telemetry.

## Русский

### История создания DH Notify

Как и многие пользователи Home Assistant, я хотел знать, что происходит в моём умном доме, даже когда меня нет рядом.

Изначально для этого я использовал стандартные механизмы уведомлений Home Assistant. Настраивал автоматизации, отправлял сообщения в Telegram, записывал события в файл и создавал уведомления в интерфейсе Home Assistant.

Однако в процессе эксплуатации я столкнулся с рядом проблем. Например, при отсутствии интернета сообщение могло не дойти до Telegram, а после восстановления соединения я так и не узнавал о событии, произошедшем в моём доме.

Изучая обсуждения в сообществе Home Assistant, я обнаружил, что не одинок в этом:

- [Уведомления могут теряться при отсутствии интернета](https://community.home-assistant.io/t/how-would-i-log-actions-that-occur-during-an-internet-outage-and-send-notifications-to-my-mobile-once-internet-is-back-up/70755).
- Временная недоступность сервиса уведомлений может приводить к ошибкам отправки.
- [При одновременном возникновении большого количества событий возникают ограничения частоты отправки сообщений](https://community.home-assistant.io/t/automation-using-telegram-how-to-prevent-connection-pool-is-full-and-why-queued-script-is-not-actually-queued/445831).
- [Сложно понять, какие сообщения были отправлены, каким получателям и с каким результатом](https://community.home-assistant.io/t/wth-notifying-people-is-hard/1030879/29).
- [Не хватает единой истории уведомлений, в которой можно найти нужное сообщение спустя несколько дней](https://community.home-assistant.io/t/wth-notification-centre-what-was-that-message-again/1033530).
- При изменении получателей приходится корректировать автоматизации или поддерживать дополнительные скрипты.

Первоначально я попытался решить эти проблемы средствами самого Home Assistant, используя собственные скрипты и пакеты. Но со временем логика управления уведомлениями становилась всё сложнее, требовала сопровождения и отвлекала от основной задачи — автоматизации умного дома.

Так появилась идея создания DH Notify.

В основе приложения лежит простой принцип: **автоматизация должна определять, о чём сообщить, а не заботиться о том, как доставить сообщение.**

DH Notify берёт на себя управление получателями, локальное хранение сообщений, контроль доступности интернета, повторные попытки отправки, форматирование и ведение истории уведомлений.

Если интернет временно недоступен, принятые в локальную очередь сообщения для получателей, которым требуется интернет, сохраняются и отправляются после восстановления соединения. Сообщения, задержанные из-за обнаруженного отсутствия интернета, могут содержать специальный маркер.

Приложение использует существующие механизмы уведомлений Home Assistant, дополняя их централизованным управлением и контролем процесса отправки.

Я создавал DH Notify прежде всего для себя. Но поскольку с подобными проблемами сталкиваются и другие пользователи Home Assistant, решил сделать приложение общедоступным.

### Установка и использование

DH Notify — экспериментальное приложение Home Assistant OS. Через событие HA `dh_notify` оно ставит сообщения в локальную очередь SQLite и доставляет их в `notify.*` и постоянные уведомления Home Assistant. Для обычной доставки достаточно HA Core.

Установите приложение с нуля, примите условия телеметрии в Supervisor и запустите приложение. Панель приложения открывает историю сообщений. Диспетчер по умолчанию выключен. Сначала выключите диспетчер уведомлений DH System Globals, затем откройте «Настройки» и включите диспетчер DH Notify, выберите получателей, сохраните настройки и отправьте тест. Одновременная работа двух диспетчеров может привести к дубликатам.

Перенос настроек и очереди и откат между приложениями отложены. Оставьте базы SQLite и WAL в хранилищах исходных приложений. Системные уведомления HA, MQTT, Zigbee2MQTT и System Ready остаются в DH System Globals.

Событие становится устойчивым к перезапуску после записи в SQLite. Ответ HA подтверждает выполнение действия, а не прочтение сообщения. При неизвестном результате повтор может создать дубликат. История, поиск и экспорт доступны в «СООБЩЕНИЯХ» при выключенном диспетчере. По умолчанию история ограничена 10 000 сообщений и 90 днями после завершения доставки; параметры настраиваются (до 100 000 сообщений и 365 дней или без ограничения дней). Ожидающие сохраняются до доставки или подтверждённой отмены. В параметрах истории доступен ручной VACUUM для освобождения места.
