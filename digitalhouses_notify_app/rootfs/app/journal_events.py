"""Localized operational event codes without delivery content."""

def format_bytes(size):
    """Decimal KB/MB for presentation; stored/API sizes remain bytes."""
    divisor, unit = (10000, "MB") if size >= 1000000 else (10, "KB")
    hundredths = (size + divisor // 2) // divisor
    return f"{hundredths // 100}.{hundredths % 100:02d} {unit}"


LOCALES = {
    "ru": {
        "notification_manager_enabled": "Диспетчер уведомлений включён",
        "notification_manager_disabled": "Диспетчер уведомлений выключен",
        "notification_settings_saved": "Настройки сохранены",
        "notification_recipient_added": "Добавлено получателей: {count}",
        "notification_recipient_removed": "Удалено получателей: {count}",
        "notification_internet_unconfigured": "Мониторинг интернета не настроен",
        "notification_internet_available": "Интернет доступен",
        "notification_internet_lost": "Интернет недоступен",
        "notification_internet_restored": "Интернет восстановлен",
        "notification_internet_unknown": "Состояние интернета неизвестно",
        "notification_backlog_delivered": "Накопленные уведомления отправлены",
        "notification_vacuum": "VACUUM: размер до {before} байт, после {after} байт",
        "notification_vacuum_size": "VACUUM: размер до {before}, после {after}",
        "notification_accepted": "Уведомление принято",
        "notification_rejected": "Уведомление отклонено",
        "notification_test_accepted": "Тестовое уведомление принято",
        "notification_retry": "Повтор доставки уведомления",
        "notification_subscription_failed": "HA отклонил подписку на уведомления; повтор по backoff",
        "notification_subscription_restored": "Подписка на уведомления восстановлена",
        "notification_sent": "HA подтвердил отправку уведомления",
        "notification_queue_cancelled": "Неотправленные уведомления отменены администратором",
        "notification_queue_full": "Достигнут лимит очереди или хранилища; новое уведомление отклонено",
        "notification_event_loss": "Диспетчер событий HA: пропущено {dropped}, ошибок обработчика {errors}; возможна потеря уведомлений до записи в очередь",
        "notification_event_gap": "Подписка HA прервана; события во время разрыва не воспроизводятся",
        "notification_storage_failure": "Ошибка хранилища уведомлений",
        "notification_storage_restored": "Хранилище уведомлений восстановлено",
    },
    "en": {
        "notification_manager_enabled": "Notification Manager enabled",
        "notification_manager_disabled": "Notification Manager disabled",
        "notification_settings_saved": "Settings saved",
        "notification_recipient_added": "Recipient added: {count}",
        "notification_recipient_removed": "Recipient removed: {count}",
        "notification_internet_unconfigured": "Internet monitoring is not configured",
        "notification_internet_available": "Internet connection available",
        "notification_internet_lost": "Internet connection lost",
        "notification_internet_restored": "Internet connection restored",
        "notification_internet_unknown": "Internet status unavailable",
        "notification_backlog_delivered": "Queued messages delivered",
        "notification_vacuum": "VACUUM: size before {before} bytes, after {after} bytes",
        "notification_vacuum_size": "VACUUM: size before {before}, after {after}",
        "notification_accepted": "Notification accepted",
        "notification_rejected": "Notification rejected",
        "notification_test_accepted": "Test notification accepted",
        "notification_retry": "Notification retry",
        "notification_subscription_failed": "HA notification subscription rejected; backoff retry",
        "notification_subscription_restored": "Notification subscription restored",
        "notification_sent": "HA confirmed notification action",
        "notification_queue_cancelled": "Pending notifications cancelled by administrator",
        "notification_queue_full": "Queue or storage limit reached; new notification rejected",
        "notification_event_loss": "HA event dispatcher: dropped {dropped}, callback errors {errors}; notifications may have been lost before queue acceptance",
        "notification_event_gap": "HA subscription interrupted; events during the gap are not replayed",
        "notification_storage_failure": "Notification storage failure",
        "notification_storage_restored": "Notification storage recovered",
    },
}
