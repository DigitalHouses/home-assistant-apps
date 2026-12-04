"""System Globals domain event catalog; no secrets or raw requests."""
import time

LOCALES = {
    "ru": {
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
        "mqtt_connected": "MQTT подключён",
        "mqtt_disconnected": "MQTT · соединение потеряно",
        "mqtt_unavailable": "MQTT недоступен",
        "gate_ready": "{gate} → ON",
        "gate_not_ready": "{gate} → OFF · {reason}",
        "bridge_ready": "Zigbee2MQTT · {bridge} → ON",
        "bridge_not_ready": "Zigbee2MQTT · {bridge} → OFF",
        "night_mode_on": "Ночной режим включён",
        "night_mode_off": "Дневной режим включён",
        "night_mode_unset": "Режим дома не задан",
        "config_changed": "Расписание / конфигурация изменены",
        "profiles_changed": "Профили освещения и звука изменены",
        "ha_core_state": "HA Core · {state}",
        "ha_connection_lost": "Связь с HA потеряна",
        "ha_connection_restored": "Связь с HA восстановлена",
        "ha_stopping": "HA останавливается",
        "ha_stopped": "Остановка HA подтверждена",
        "ha_started": "Запуск HA подтверждён",
        "operation_started": "Операция начата · {operation}",
        "operation_success": "Операция завершена · {operation}",
        "operation_failed": "Ошибка операции · {operation}",
        "command_rejected": "Некорректная команда отклонена",
        "restart_requested_by_user": "Запрошен перезапуск приложения",
        "restart_accepted": "Supervisor принял запрос перезапуска (не подтверждение завершения)",
        "restart_unconfirmed": "Перезапуск не подтверждён",
        "restart_dispatch_failed": "Не удалось отправить запрос перезапуска",
        "release_check_failed": "Не удалось проверить версию GitHub",
        "supervisor_check_failed": "Не удалось проверить версию Supervisor",
        "supervisor_state_inconsistent": "Несогласованное состояние версии Supervisor",
        "command_applied": "Изменение применено движком",
    },
    "en": {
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
        "mqtt_connected": "MQTT connected",
        "mqtt_disconnected": "MQTT connection lost",
        "mqtt_unavailable": "MQTT unavailable",
        "gate_ready": "{gate} → ON",
        "gate_not_ready": "{gate} → OFF · {reason}",
        "bridge_ready": "Zigbee2MQTT · {bridge} → ON",
        "bridge_not_ready": "Zigbee2MQTT · {bridge} → OFF",
        "night_mode_on": "Night mode enabled",
        "night_mode_off": "Day mode enabled",
        "night_mode_unset": "House mode not configured",
        "config_changed": "Schedule / configuration changed",
        "profiles_changed": "Light and sound profiles changed",
        "ha_core_state": "HA Core · {state}",
        "ha_connection_lost": "HA connection lost",
        "ha_connection_restored": "HA connection restored",
        "ha_stopping": "HA stopping",
        "ha_stopped": "HA shutdown confirmed",
        "ha_started": "HA startup confirmed",
        "operation_started": "Operation started · {operation}",
        "operation_success": "Operation completed · {operation}",
        "operation_failed": "Operation failed · {operation}",
        "command_rejected": "Invalid command rejected",
        "restart_requested_by_user": "App restart requested",
        "restart_accepted": "Supervisor accepted restart request (completion not confirmed)",
        "restart_unconfirmed": "Restart unconfirmed",
        "restart_dispatch_failed": "Restart dispatch failed",
        "release_check_failed": "GitHub version check failed",
        "supervisor_check_failed": "Supervisor version check failed",
        "supervisor_state_inconsistent": "Supervisor version state inconsistent",
        "command_applied": "Change applied by domain engine",
    },
}

PRODUCT_NAME = "DigitalHouses System Globals"
ICONS = {"night_mode_on":"🌙", "night_mode_off":"☀️"}
VALUE_LOCALES = {
    "ru": {
        "reason": {
            "awaiting_probe":"ожидание проверки",
            "required_components":"ожидание обязательных компонентов",
            "bridge_not_ready":"ожидание готовности Zigbee2MQTT",
            "no_bridges_discovered":"мосты Zigbee2MQTT не обнаружены",
            "ha_probe_not_confirmed":"проверка HA не подтверждена",
            "ha_offline":"HA сообщил об отключении",
            "ha_online":"HA подключён, ожидание проверки",
            "ha_probe_timeout":"истекло время проверки HA",
            "roundtrip_timeout":"истекло время проверки MQTT",
            "probe_expired":"подтверждение готовности устарело",
            "ready":"готов",
        },
        "operation":{"refresh":"обновление состояния","check":"проверка версии"},
        "state":{"RUNNING":"работает","STARTING":"запускается","STOPPING":"останавливается","NOT_RUNNING":"не запущен","STOPPED":"остановлен"},
    },
    "en": {
        "reason": {
            "awaiting_probe":"awaiting probe",
            "required_components":"awaiting required components",
            "bridge_not_ready":"awaiting Zigbee2MQTT readiness",
            "no_bridges_discovered":"no Zigbee2MQTT bridges discovered",
            "ha_probe_not_confirmed":"HA probe not confirmed",
            "ha_offline":"HA reported offline",
            "ha_online":"HA online, awaiting probe",
            "ha_probe_timeout":"HA probe timed out",
            "roundtrip_timeout":"MQTT round-trip timed out",
            "probe_expired":"readiness confirmation expired",
            "ready":"ready",
        },
        "operation":{"refresh":"refresh state","check":"check version"},
        "state":{"RUNNING":"running","STARTING":"starting","STOPPING":"stopping","NOT_RUNNING":"not running","STOPPED":"stopped"},
    },
}
STARTUP_GRACE_SECONDS = 20

GATE_NAMES = {"mqtt_ready":"MQTT Ready", "ha_ready":"HA Ready", "zigbee_ready":"Zigbee Ready", "system_ready":"System Ready"}

class GlobalsJournal:
    """Observe meaningful changes to an already computed service snapshot."""
    def __init__(self, journal, clock=time.monotonic):
        self.journal = journal
        self.previous = None
        self.clock = clock
        self.startup_deadline = clock() + STARTUP_GRACE_SECONDS
        self.ready_seen = set()
        self.gate_levels = {}
        self.bridge_levels = {}

    def observe(self, view):
        j = self.journal
        old = self.previous
        self.previous = view
        if old is None or old["mqtt_connected"] != view["mqtt_connected"]:
            if view["mqtt_connected"]:
                j.success("mqtt_connected",notify=old is not None)
            elif old is not None:
                j.warning("mqtt_disconnected",notify=True)
        initializing = self.clock() < self.startup_deadline
        for key, ready in view["gates"].items():
            d = view["diagnostics"].get(key, {})
            level = "success" if ready else "pending" if initializing and key not in self.ready_seen else "warning"
            if ready:
                self.ready_seen.add(key)
            if old is None or self.gate_levels.get(key) != level or old["gates"].get(key) != ready or (not ready and (old["diagnostics"].get(key,{}) or {}).get("reason")!=d.get("reason")):
                j.record(level,
                         "gate_ready" if ready else "gate_not_ready", gate=GATE_NAMES.get(key,key),
                         reason=d.get("reason","required_components"),notify=level!="pending" and old is not None)
            self.gate_levels[key] = level
        for base, bridge in view["zigbee_bridges"].items():
            ready=bridge.get("ready",False)
            previous=(old or {}).get("zigbee_bridges",{}).get(base)
            key = ("bridge", base)
            level = "success" if ready else "pending" if initializing and key not in self.ready_seen else "warning"
            if ready:
                self.ready_seen.add(key)
            if previous is None or previous.get("ready") != ready or self.bridge_levels.get(base) != level:
                j.record(level,"bridge_ready" if ready else "bridge_not_ready",bridge=base,notify=level!="pending" and old is not None)
            self.bridge_levels[base] = level
        state=view["state"]
        before=(old or {}).get("state",{})
        if old is None or before.get("night_mode") != state["night_mode"]:
            j.info("night_mode_"+(state["night_mode"] or "unset"),notify=old is not None)
        for key in ("config","profiles"):
            if old is not None and before.get(key)!=state[key]:
                j.info(key+"_changed",previous=before.get(key),current=state[key],notify=True)
        life=view["lifecycle"].get("ha_core_state")
        if life is not None and life!=(old or {}).get("lifecycle",{}).get("ha_core_state"):
            j.info("ha_core_state",state=life,notify=old is not None)
        card=view["card"]
        previous=(old or {}).get("card",{})
        if (card.get("state"),card.get("started_at"))!=(previous.get("state"),previous.get("started_at")):
            kind={"running":("pending","operation_started"),"success":("success","operation_success"),"error":("error","operation_failed")}.get(card.get("state"))
            if kind:
                j.record(*kind,operation=card.get("operation"),duration=card.get("duration_seconds"),reason=card.get("error"),notify=True)
