"""Localized operational event codes without delivery content."""

LOCALES = {
    "ru": {
        "notification_vacuum": "VACUUM: размер до {before} байт, после {after} байт",
        "notification_accepted": "Уведомление принято",
        "notification_rejected": "Уведомление отклонено",
        "notification_test_accepted": "Тестовое уведомление принято",
        "notification_retry": "Повтор доставки уведомления",
        "notification_subscription_failed": "HA отклонил подписку на уведомления; повтор по backoff",
        "notification_subscription_restored": "Подписка на уведомления восстановлена",
        "notification_sent": "HA подтвердил отправку уведомления",
        "notification_queue_cancelled": "Неотправленные уведомления отменены администратором",
        "notification_queue_full": "Очередь уведомлений заполнена; новое уведомление отклонено",
        "notification_storage_failure": "Ошибка хранилища уведомлений",
    },
    "en": {
        "notification_vacuum": "VACUUM: size before {before} bytes, after {after} bytes",
        "notification_accepted": "Notification accepted",
        "notification_rejected": "Notification rejected",
        "notification_test_accepted": "Test notification accepted",
        "notification_retry": "Notification retry",
        "notification_subscription_failed": "HA notification subscription rejected; backoff retry",
        "notification_subscription_restored": "Notification subscription restored",
        "notification_sent": "HA confirmed notification action",
        "notification_queue_cancelled": "Pending notifications cancelled by administrator",
        "notification_queue_full": "Notification queue full; new notification rejected",
        "notification_storage_failure": "Notification storage failure",
    },
}
