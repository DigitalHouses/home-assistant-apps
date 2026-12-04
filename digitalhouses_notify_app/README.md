# DH Notify

DH Notify is an experimental Home Assistant OS App for delivering Home Assistant events to modern `notify.*` entities and Home Assistant Persistent Notifications. It uses a local SQLite queue and gives each recipient an independent FIFO, retry and delivery history. It requires access to HA Core. Ordinary delivery needs no MQTT broker, DH Sync, or DH System Globals.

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

MESSAGES supports history, recipient status, search, filters, copy and export, including while the dispatcher is disabled. Completed history is retained for 30 days and pending deliveries remain until delivered or explicitly cancelled. LOG contains local operational events. Message text, destinations and delivery settings are excluded from telemetry.

## Русский

DH Notify — экспериментальное приложение Home Assistant OS. Через событие HA `dh_notify` оно ставит сообщения в локальную очередь SQLite и доставляет их в `notify.*` и постоянные уведомления Home Assistant. Для обычной доставки достаточно HA Core.

Установите приложение с нуля, примите условия телеметрии в Supervisor и запустите приложение. Панель приложения открывает историю сообщений. Диспетчер по умолчанию выключен. Сначала выключите диспетчер уведомлений DH System Globals, затем откройте «Настройки» и включите диспетчер DH Notify, выберите получателей, сохраните настройки и отправьте тест. Одновременная работа двух диспетчеров может привести к дубликатам.

Перенос настроек и очереди и откат между приложениями отложены. Оставьте базы SQLite и WAL в хранилищах исходных приложений. Системные уведомления HA, MQTT, Zigbee2MQTT и System Ready остаются в DH System Globals.

Событие становится устойчивым к перезапуску после записи в SQLite. Ответ HA подтверждает выполнение действия, а не прочтение сообщения. При неизвестном результате повтор может создать дубликат. История, поиск и экспорт доступны в «СООБЩЕНИЯХ» при выключенном диспетчере. Завершённые записи хранятся 30 дней, ожидающие — до доставки или подтверждённой отмены.
