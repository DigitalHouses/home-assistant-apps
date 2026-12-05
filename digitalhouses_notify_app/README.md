# DH Notify — reliable notifications for Home Assistant

![DH Notify](logo.png)

**Keep important notifications queued, retry failed deliveries and see what happened — all in one place.**

Free · Local-first · Home Assistant OS · Experimental

[Installation](#installation) · [Quick start](#quick-start) · [Features](#key-features) · [Русский](#русский)

Have you ever missed a Telegram notification because your internet connection was down? Received a flood of messages when it came back? Or spent time digging through logs to find out whether a notification was actually sent?

DH Notify gives Home Assistant a dedicated notification manager. It stores accepted messages locally, retries temporary delivery failures and provides a searchable history with the result for each recipient.

**Your automation decides what to report. DH Notify takes care of sending it.**

## Key features

| Feature | What it means for you |
| --- | --- |
| Persistent message queue | Accepted messages survive app restarts. |
| Automatic retries | Temporary delivery failures do not immediately discard your messages. |
| Internet outage recovery | Internet-dependent recipients wait until connectivity returns. Local recipients can continue receiving messages when their dependencies are available. |
| Message consolidation | Combine accumulated messages instead of receiving a flood after an outage. Original messages remain in history. |
| Rate limiting | Set an optional messages-per-minute limit for each recipient. |
| Centralized recipients | Change destinations in one place instead of editing every automation. |
| Delivery history | See pending, confirmed, blocked, uncertain and other delivery states for individual recipients. |
| Search, filters and export | Find past notifications and inspect delivery details, even when the dispatcher is disabled. |
| History management | Configure record-count and age limits; reclaim unused database space with manual VACUUM. |
| Native Home Assistant delivery | Use existing compatible notification entities; no separate DH messaging account. |

English and Russian interface · Light, dark and automatic themes.

## What happens when the internet goes down?

Imagine your backup fails while your internet connection is unavailable. Your automation fires a notification, but Telegram cannot be reached.

With DH Notify, the message is first committed to the local queue. The Telegram delivery waits for connectivity, while an available local recipient can receive its own copy. After recovery, the dispatcher attempts the queued delivery again. If consolidation is enabled, accumulated messages can be sent together within the configured length limit.

Messages delayed by a confirmed internet outage can carry the 🛜🚫 marker. The history retains the original messages and their individual delivery results.

## How it works

```mermaid
flowchart TD
    A[Home Assistant automation] -->|dh_notify event| B[DH Notify]
    B --> C[(Local SQLite queue and history)]
    C --> D[Independent delivery per recipient]
    D --> E[Existing HA notify entities]
    D --> F[HA Persistent Notification]
    C --> G[Message Viewer]
    D -->|Temporary failure| C
```

One local default group can contain several recipients. DH Notify uses the notification services you already configure in Home Assistant. It does not replace them or require you to enter their credentials again.

## Installation

For Home Assistant OS on amd64 or aarch64.

[![Add DigitalHouses Store to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDigitalHouses%2Fhome-assistant-apps)

Alternatively, open **Settings → Apps → App store → Repositories** and add:

```text
https://github.com/DigitalHouses/home-assistant-apps
```

1. Find **DigitalHouses Notify App** and install it.
2. Review the [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and accept the required participation terms in Supervisor configuration before activation.
3. Start the app and open its web interface.
4. In Settings, enable the dispatcher, add your recipients, save and send a test notification. The dispatcher is initially disabled.

If you previously used the experimental Notification Manager in DH System Globals, read [Upgrading from System Globals](#upgrading-from-system-globals) before enabling DH Notify.

## Quick start

Replace the notification action in an existing Home Assistant automation with:

```yaml
- event: dh_notify
  event_data:
    title: "Home"
    message: "The laundry is done."
```

The same event can be tested in Home Assistant Developer Tools → Events using event type `dh_notify` and this event data:

```yaml
title: "Home"
message: "Test from Home Assistant"
```

Check **MESSAGES** to see the notification and delivery results. Recipient changes are handled in DH Notify, without changing this automation again.

`message` is required. `title` is optional. The optional `group_id: default` refers to the single supported group.

## Supported delivery destinations

- Modern Home Assistant `notify.*` entities, including compatible Telegram and File notification entities when configured in Home Assistant.
- Home Assistant Persistent Notifications.

DH Notify calls the native Home Assistant actions `notify.send_message` and `persistent_notification.create`. Legacy notify services, arbitrary HA actions and direct provider APIs are not supported in this edition. Check that your intended destination is available as a compatible entity and use the recipient test before relying on it.

## Works especially well with DH Internet

[**DH Internet App**](../digitalhouses_internet_app/README.md) monitors internet availability and outage history. DH Notify can discover its supported internet-status entity and recommend it when configuring an internet-dependent recipient.

Already have a suitable Home Assistant binary sensor? Use that instead. Select a sensor whose `on` state means the internet is available. DH Internet is recommended, not required, and DH Notify never silently replaces your existing sensor choice.

This combination helps DH Notify distinguish a detected internet outage from a temporary delivery-service error.

[Explore all DigitalHouses Apps and Agents](../README.md)

## Your notifications, in one place

The application opens directly into **MESSAGES**. Search the history, inspect the delivery status for each recipient and copy or export records. **LOG** provides operational diagnostics.

In **Parameters → History**, configure the maximum number of records and/or retention days. At least one history limit must be active. Defaults are 10,000 messages and 90 days after final delivery; configurable limits are 1–100,000 records and 1–365 days, with either individual limit optionally disabled. A 100,000-record system ceiling remains, subject to protection of pending and uncertain deliveries. The total can temporarily exceed limits while such messages are protected.

Manual VACUUM can reclaim unused SQLite space without deleting retained messages; it requires confirmation and can temporarily pause queue processing.

## Reliability and limitations

DH Notify is an experimental, as-is application, not a guaranteed emergency notification service.

- Persistence begins when a message is committed to SQLite. Home Assistant's event bus does not provide durable acceptance; events fired while the app is stopped, disabled or disconnected can be missed.
- Delivery requires a working HA Core and the dependencies of the chosen recipient. The app cannot independently send notifications through Telegram while HA Core is down.
- A successful Home Assistant action confirms service execution, not receipt or reading by the end user. An ambiguous result or interruption can lead to a duplicate during retry.
- Pending and uncertain deliveries are protected from normal history cleanup; permanent errors and resource limits may require operator intervention. Pending messages can be explicitly cancelled.
- For ordinary delivery, MQTT, DH Sync and DH System Globals are not required.

## Upgrading from System Globals

DH Notify is a separate application with its own storage. System Globals 0.1.33 removed the experimental Notification Manager; older Globals versions can still contain it.

Do not enable both dispatchers for the same `dh_notify` event. Before upgrading or switching from an older Globals installation, take a backup and review any queued messages and settings. Automatic transfer of the old queue, configuration, administrative routes or system-transition notification rules is not provided. Do not copy a live SQLite database or WAL between applications.

For a clean DH Notify installation, no System Globals configuration is needed.

## Privacy and telemetry

Message content, recipient destinations, notification settings and message history remain in the app's local storage, except for delivery to your chosen notification services and any exports you initiate. They are not included in DigitalHouses product telemetry.

Product telemetry is used for installation and version statistics and country-level adoption. It uses a pseudonymous product-scoped installation identifier; the underlying machine ID is not transmitted. Review the [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) for data, participation, timing, retention and rights. No mandatory DH cloud service is involved in notification delivery.

## Why I created DH Notify

I originally built DH Notify for my own smart home. I wanted to know what had happened even when I was away, but internet outages, temporary service failures and growing sets of notification scripts made that harder than it needed to be.

These are not unusual problems. Other Home Assistant users have discussed [notifications missed during an internet outage](https://community.home-assistant.io/t/how-would-i-log-actions-that-occur-during-an-internet-outage-and-send-notifications-to-my-mobile-once-internet-is-back-up/70755), [Telegram rate limits and queued scripts](https://community.home-assistant.io/t/automation-using-telegram-how-to-prevent-connection-pool-is-full-and-why-queued-script-is-not-actually-queued/445831), [difficulty notifying people](https://community.home-assistant.io/t/wth-notifying-people-is-hard/1030879) and [the need for notification history](https://community.home-assistant.io/t/wth-notification-centre-what-was-that-message-again/1033530).

I decided to share the solution rather than maintain another collection of private scripts.

## FAQ

| Question | Answer |
| --- | --- |
| Is it free? | Yes. This app is provided free of charge under the MIT license. |
| Do I need another DigitalHouses app? | No. DH Internet is optional. |
| Do I need MQTT? | No, not for ordinary notification delivery. |
| Must I rewrite my automations? | No. Change the delivery action to fire `dh_notify`. |
| Can I send to multiple recipients? | Yes, within the single default group. |
| Can I use Telegram? | Yes, through compatible Home Assistant notification entities. |
| Can I send without HA Core? | No. This edition uses Home Assistant for delivery. |
| Is delivery to the final device guaranteed? | No. See the reliability limitations above. |

## Feedback and development

- [Report an issue or suggest an improvement](https://github.com/DigitalHouses/home-assistant-apps/issues)
- [Changelog](CHANGELOG.md) · [Technical documentation](DOCS.md) · [MIT License](../LICENSE)
- [Support independent development on Ko-fi](https://ko-fi.com/digitalhouses) (optional)

Include the DH Notify version, expected and actual behavior, and relevant redacted logs. Do not share private messages, recipient identifiers or credentials.

---

## Русский

### DH Notify — надёжные уведомления для Home Assistant

**Автоматизация определяет, о чём сообщить. DH Notify отвечает за отправку.**

Бесплатное локальное приложение для Home Assistant OS с постоянной очередью, автоматическими повторными попытками и единой историей доставки.

При временном отключении интернета принятые в SQLite сообщения для интернет-зависимых получателей сохраняются в очереди. После восстановления соединения приложение повторяет отправку; накопленные уведомления можно объединять. Доступные локальные получатели продолжают обслуживаться независимо.

### Основные возможности

- Локальная SQLite-очередь с восстановлением после перезапуска, независимая доставка и Retry / Backoff.
- Консолидация накопленных сообщений, маркировка задержки из-за подтверждённого отключения интернета и ограничение частоты отправки по получателям.
- Одна группа с несколькими получателями; управление назначениями без изменения всех автоматизаций.
- Единая история сообщений, статусы по каждому получателю, поиск, фильтрация, копирование, экспорт и просмотр деталей.
- Настраиваемая история: по количеству записей и/или дням, с сохранением ожидающих и неопределённых доставок; ручной VACUUM.
- Современные сущности HA `notify.*`, включая совместимые Telegram и File, и постоянные уведомления HA.
- Русский и английский интерфейс, светлая, тёмная и автоматическая темы.

### Установка и первый запуск

[![Добавить DigitalHouses Store](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDigitalHouses%2Fhome-assistant-apps)

Или добавьте репозиторий `https://github.com/DigitalHouses/home-assistant-apps` в магазин приложений Home Assistant. Установите **DigitalHouses Notify App**, ознакомьтесь с [политикой телеметрии](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) и подтвердите необходимые условия участия в настройках Supervisor, запустите приложение. В настройках включите диспетчер, добавьте получателей, сохраните и отправьте тест. По умолчанию диспетчер выключен.

В автоматизации замените действие отправки на:

```yaml
- event: dh_notify
  event_data:
    title: "Дом"
    message: "Стирка завершена."
```

Смотрите результат в разделе «СООБЩЕНИЯ». При изменении получателя не нужно переписывать автоматизацию.

### Рекомендуем DH Internet

[DH Internet App](../digitalhouses_internet_app/README.md) контролирует доступность интернета и историю отключений. DH Notify обнаруживает совместимый источник состояния интернета и предлагает его в настройках. Если у вас уже есть подходящий `binary_sensor` (on означает доступный интернет), используйте его. DH Internet не является обязательной зависимостью.

### Важно знать

Приложение экспериментальное, предоставляется как есть. Для обычной доставки нужны HA Core и настроенные каналы; DH Sync, MQTT и System Globals не требуются. Устойчивость сообщения начинается только после записи в SQLite. Отключённое приложение или разрыв HA Event Bus могут привести к пропуску ещё не принятых событий. Успех HA action не означает прочтение сообщения; при неопределённом результате повтор может дать дубликат.

Если вы использовали Notification Manager в System Globals до 0.1.33, сделайте резервную копию и проверьте очередь перед переходом. Не запускайте два диспетчера одновременно. Автоматического переноса старой очереди, настроек и системных уведомлений нет.

История по умолчанию — 10 000 сообщений и 90 дней после завершения доставки; хотя бы один настраиваемый лимит должен быть включён. Максимум — 100 000 записей и 365 дней для соответствующих включённых лимитов. Защита ожидающих и неопределённых доставок может временно увеличить число записей сверх лимита. VACUUM требует подтверждения и может временно приостановить работу очереди.

Содержимое уведомлений, получатели и настройки не передаются в телеметрию DigitalHouses. Данные хранятся локально, кроме отправки через выбранные вами сервисы и инициированных вами экспортов. Телеметрия предназначена для статистики установок, версий и стран; подробнее — в [политике](../docs/standards/PRODUCT_TELEMETRY_POLICY.md).

### Почему я создал DH Notify

Я столкнулся с потерей уведомлений при отключении интернета и растущей сложностью скриптов отправки в собственном умном доме. Такие же проблемы обсуждают другие пользователи Home Assistant — [пропущенные уведомления](https://community.home-assistant.io/t/how-would-i-log-actions-that-occur-during-an-internet-outage-and-send-notifications-to-my-mobile-once-internet-is-back-up/70755), [ограничения Telegram](https://community.home-assistant.io/t/automation-using-telegram-how-to-prevent-connection-pool-is-full-and-why-queued-script-is-not-actually-queued/445831), [история уведомлений](https://community.home-assistant.io/t/wth-notification-centre-what-was-that-message-again/1033530). Поэтому я решил поделиться своим решением.

[Все приложения DigitalHouses](../README.md) · [Сообщить об ошибке](https://github.com/DigitalHouses/home-assistant-apps/issues) · [История изменений](CHANGELOG.md) · [Лицензия MIT](../LICENSE)
