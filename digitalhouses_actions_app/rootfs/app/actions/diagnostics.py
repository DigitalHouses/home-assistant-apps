"""Append-only diagnostics; never an authority for action dispatch or confirmation."""
from dh_lib_journal import Journal

LOCALES = {
    "ru": {
        "mqtt_connected": "MQTT подключён",
        "mqtt_disconnected": "MQTT отключён",
        "mqtt_connect_failed": "Ошибка подключения MQTT (код {rc})",
        "scan_completed": "Сканирование: {count} устройств, проблем {problems}",
        "scan_failed": "Сканирование не выполнено",
        "refresh_completed": "Данные обновлены",
        "refresh_failed": "Обновление данных не выполнено",
    },
    "en": {
        "mqtt_connected": "MQTT connected",
        "mqtt_disconnected": "MQTT disconnected",
        "mqtt_connect_failed": "MQTT connection failed (code {rc})",
        "scan_completed": "Scan: {count} devices, {problems} problems",
        "scan_failed": "Scan failed",
        "refresh_completed": "Data refreshed",
        "refresh_failed": "Data refresh failed",
    },
}


def make_journal(path):
    return Journal(path, product="digitalhouses_actions_app",
                   product_name="DH Actions", locales=LOCALES)
