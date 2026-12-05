# DH Notify — reliable notifications for Home Assistant

![DH Notify](logo.png)

**Keep important notifications queued, retry failed deliveries and see what happened — all in one place.**

Free · Local-first · Home Assistant OS · Experimental

[Installation](#installation) · [Quick start](#quick-start) · [Features](#key-features) · [Русский](#русский)

Have you ever missed a Telegram notification because your internet connection was down? Received a flood of messages when it came back? Or spent time digging through logs to find out whether a notification was actually sent?

DH Notify gives Home Assistant a dedicated notification manager. It stores accepted messages locally, retries temporary delivery failures and provides a searchable history with the result for each recipient.

**Your automation decides what to report. DH Notify takes care of sending it.**

![DH Notify Message Viewer with example notifications from DigitalHouses products](docs/screenshots/messages.webp)

*Illustrative Message Viewer based on v0.1.14, with fictional messages and values. These are examples of notifications submitted by configured automations, not built-in monitoring features.*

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

## Already using a notification script?

This is how I use DH Notify in my own Home Assistant installation. All my automations call a common script, `script.write2log`. Instead of modifying every automation, I only changed that script to fire the `dh_notify` event.

```mermaid
flowchart LR
    A[Existing automations] --> B[script.write2log]
    B -->|dh_notify| C[DH Notify]
    C --> D[Configured recipients]
```

Here is a reusable Home Assistant package example based on my configuration:

```yaml
write2log_package:
  script:
    write2log:
      alias: Write2Log
      icon: mdi:math-log
      mode: queued
      max: 200
      fields:
        title: {}
        message:
          required: true
        source: {}
        severity: {}
      sequence:
        - event: dh_notify
          event_data:
            group_id: default
            title: "{{ title | default('', true) | string }}"
            message: "{{ message | string }}"
            source: "{{ source | default(none, true) }}"
            severity: "{{ severity | default(none, true) }}"
```

The example shows a named entry under `homeassistant.packages`. If you use `!include_dir_named` for packages, save the contents starting with `script:` in `write2log.yaml` instead.

Your automations can continue calling the script:

```yaml
- action: script.write2log
  data:
    title: "Home"
    message: "The laundry is done."
```

If you already have a notification script, keep its entity ID and compatible input fields, and replace only the delivery action. The example sends to the default group; it does not implement custom routing. Keep other existing routes and behavior separate if needed. Test the change before switching your notifications.

The queued script mode controls script execution; durable message storage and delivery retries are handled by DH Notify after SQLite acceptance. This approach is optional — firing the event directly also works.

## Supported delivery destinations

- Modern Home Assistant `notify.*` entities, including compatible Telegram and File notification entities when configured in Home Assistant.
- Home Assistant Persistent Notifications.

DH Notify calls the native Home Assistant actions `notify.send_message` and `persistent_notification.create`. Legacy notify services, arbitrary HA actions and direct provider APIs are not supported in this edition. Check that your intended destination is available as a compatible entity and use the recipient test before relying on it.

![Recipient settings for Telegram, local file logging and other destinations](docs/screenshots/recipients.webp)

*Example recipient settings: formatting, rate limits, internet dependency and backlog consolidation.*

## Keep a local notification log

I also keep a plain-text notification journal in my own Home Assistant installation. Telegram is useful for immediate alerts, while a local file makes it easy to review events later, search with any text editor or keep a separate archive.

DH Notify can deliver the same message to both destinations independently. A File recipient does not need internet access: it can continue writing while an internet-dependent Telegram recipient waits, provided Home Assistant Core and the file storage remain available.

### Set up file logging

1. Configure the native [Home Assistant File integration](https://www.home-assistant.io/integrations/file/) as a notification destination. Use an existing, permitted directory, for example `/config/notifications/`, and a file named `home-events.log`. Follow the integration documentation for `allowlist_external_dirs`.
2. Add the resulting `notify.*` entity as a recipient in DH Notify.
3. Choose single-line formatting and enable DH Notify's date/time prefix. Disable the File integration's own timestamp if you want to avoid two timestamps.
4. Leave **Requires Internet** unchecked for this local recipient. Send a test and inspect the file.

Example of a human-readable journal (illustrative data, not an actual household log):

```text
Home Assistant notifications
------------------------------------------------------------
01/12/26 07:30:12 🟢 Home Assistant | Available
01/12/26 07:30:18 🟢 MQTT | Connected
01/12/26 07:30:24 🟢 System | Ready
01/12/26 08:15:32 🏠🚪 Alex left home | Home is empty
01/12/26 09:42:16 🌡️⚠️ PVE CPU | 86°C, threshold 80°C
01/12/26 09:48:23 🌡️✅ PVE CPU | Temperature normal: 65°C
01/12/26 11:20:04 🌐⚠️ Internet | Connection lost
01/12/26 11:37:42 🌐✅ Internet | Restored after 17m 38s
01/12/26 14:05:21 💾⚠️ Storage | Usage 85%, threshold 80%
01/12/26 18:25:41 🏠✅ Alex arrived home | Home is occupied
01/12/26 18:26:03 📶✅ Wi-Fi | Phone connected
```

The heading is illustrative; the File integration controls the file itself. Actual output depends on your notification texts, formatting and timestamp settings. The listed events are examples of messages produced by your automations or connected systems, not additional monitoring functions of DH Notify.

The file is an optional archive, separate from the app's SQLite delivery history. Manage its size, retention, backups and access permissions independently; DH Notify's history limits and VACUUM do not manage this file. No separate logging script or direct file-write implementation is required.

## Works especially well with DH Internet

[**DH Internet App**](../digitalhouses_internet_app/README.md) monitors internet availability and outage history. DH Notify can discover its supported internet-status entity and recommend it when configuring an internet-dependent recipient.

![DH Internet App discovery and internet status sensor selection](docs/screenshots/internet.webp)

*Example Internet settings showing DH Internet App detection.*

Already have a suitable Home Assistant binary sensor? Use that instead. Select a sensor whose `on` state means the internet is available. DH Internet is recommended, not required, and DH Notify never silently replaces your existing sensor choice.

This combination helps DH Notify distinguish a detected internet outage from a temporary delivery-service error.

[Explore all DigitalHouses Apps and Agents](../README.md)

## Your notifications, in one place

![History retention and database maintenance settings](docs/screenshots/history.webp)

*Example history settings, with retention limits and SQLite statistics.*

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
| Must I rewrite my automations? | If you already use a common notification script, change only that script. Otherwise change the delivery action to fire `dh_notify`. |
| Can I send to multiple recipients? | Yes, within the single default group. |
| Can I use Telegram? | Yes, through compatible Home Assistant notification entities. |
| Can I send without HA Core? | No. This edition uses Home Assistant for delivery. |
| Is delivery to the final device guaranteed? | No. See the reliability limitations above. |

## Feedback and development

- [Report an issue or suggest an improvement](https://github.com/DigitalHouses/home-assistant-apps/issues)
- [Changelog](CHANGELOG.md) · [Technical documentation](DOCS.md) · [MIT License](../LICENSE)

Include the DH Notify version, expected and actual behavior, and relevant redacted logs. Do not share private messages, recipient identifiers or credentials.

## Support independent development

DH Notify is free. If it saves you time or helps you manage your home, you can support its independent development on Ko-fi. Donations are voluntary and do not unlock features.

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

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

### Уже используете общий скрипт уведомлений?

В своём Home Assistant я использую общий скрипт `script.write2log`. Все автоматизации обращаются к нему, поэтому для перехода на DH Notify достаточно изменить конечное действие отправки в одном скрипте, сохранив его имя и совместимые параметры.

[Пример пакета Write2Log](#already-using-a-notification-script) приведён в английской части README.

Вызов из автоматизации остаётся прежним:

```yaml
- action: script.write2log
  data:
    title: "Дом"
    message: "Стирка завершена."
```

Пример направляет сообщения в группу `default`. Если ваш прежний скрипт поддерживает другие маршруты, сохраните их отдельную обработку. Проверьте тестовую доставку перед переключением. Такой скрипт не обязателен: событие можно вызывать напрямую.

### Локальный журнал уведомлений в файле

В своём Home Assistant я также веду обычный текстовый журнал уведомлений. Telegram удобен для оперативных сообщений, а файл — для анализа событий и отдельного архива.

Подключите штатную интеграцию [File](https://www.home-assistant.io/integrations/file/) как получателя уведомлений, выберите разрешённый путь к файлу и добавьте созданную сущность `notify.*` в DH Notify. Для такого получателя выберите однострочный формат, включите дату и время в DH Notify (отключите дублирующую отметку времени в File) и оставьте Requires Internet выключенным. Проверьте тестовую запись.

[Пример текстового журнала](#keep-a-local-notification-log) приведён выше; все данные в нём вымышлены. Запись в локальный файл может продолжаться при отключении интернета, если HA Core и файловое хранилище доступны. Telegram при этом обслуживается независимо. Размер, глубина хранения и резервное копирование файла управляются отдельно от SQLite-истории DH Notify.

### Рекомендуем DH Internet

[DH Internet App](../digitalhouses_internet_app/README.md) контролирует доступность интернета и историю отключений. DH Notify обнаруживает совместимый источник состояния интернета и предлагает его в настройках. Если у вас уже есть подходящий `binary_sensor` (on означает доступный интернет), используйте его. DH Internet не является обязательной зависимостью.

### Важно знать

Приложение экспериментальное, предоставляется как есть. Для обычной доставки нужны HA Core и настроенные каналы; DH Sync, MQTT и System Globals не требуются. Устойчивость сообщения начинается только после записи в SQLite. Отключённое приложение или разрыв HA Event Bus могут привести к пропуску ещё не принятых событий. Успех HA action не означает прочтение сообщения; при неопределённом результате повтор может дать дубликат.

История по умолчанию — 10 000 сообщений и 90 дней после завершения доставки; хотя бы один настраиваемый лимит должен быть включён. Максимум — 100 000 записей и 365 дней для соответствующих включённых лимитов. Защита ожидающих и неопределённых доставок может временно увеличить число записей сверх лимита. VACUUM требует подтверждения и может временно приостановить работу очереди.

Содержимое уведомлений, получатели и настройки не передаются в телеметрию DigitalHouses. Данные хранятся локально, кроме отправки через выбранные вами сервисы и инициированных вами экспортов. Телеметрия предназначена для статистики установок, версий и стран; подробнее — в [политике](../docs/standards/PRODUCT_TELEMETRY_POLICY.md).

### Почему я создал DH Notify

Я столкнулся с потерей уведомлений при отключении интернета и растущей сложностью скриптов отправки в собственном умном доме. Такие же проблемы обсуждают другие пользователи Home Assistant — [пропущенные уведомления](https://community.home-assistant.io/t/how-would-i-log-actions-that-occur-during-an-internet-outage-and-send-notifications-to-my-mobile-once-internet-is-back-up/70755), [ограничения Telegram](https://community.home-assistant.io/t/automation-using-telegram-how-to-prevent-connection-pool-is-full-and-why-queued-script-is-not-actually-queued/445831), [история уведомлений](https://community.home-assistant.io/t/wth-notification-centre-what-was-that-message-again/1033530). Поэтому я решил поделиться своим решением.

[Все приложения DigitalHouses](../README.md) · [Сообщить об ошибке](https://github.com/DigitalHouses/home-assistant-apps/issues) · [История изменений](CHANGELOG.md) · [Лицензия MIT](../LICENSE)

### Поддержать разработку

DH Notify распространяется бесплатно. Если приложение оказалось полезным, вы можете добровольно поддержать развитие проекта на Ko-fi. Пожертвования не являются условием доступа к функционалу.

[![Поддержать DigitalHouses на Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)
