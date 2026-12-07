"""Append-only diagnostics; never an authority for action dispatch or confirmation."""
from dh_lib_journal import Journal
from .event_log import elapsed_ms

LOCALES = {
    "ru": {
        "ha_connected": "HA: подписка готова (поколение {generation})",
        "ha_disconnected": "HA: соединение потеряно · {reason}",
        "ha_projection_failed": "HA: ошибка обработки состояния",
        "ha_resource_error": "HA: ресурс {resource} недоступен · {reason}",
        "ha_event_overflow": "HA: переполнение очереди, восстановление снимка",
        "adaptive_paused": "Adaptive CCT: приостановлено · {reason}",
        "adaptive_resumed": "Adaptive CCT: планировщик возобновлён",
        "action_input": "{device} · {action}",
        "action_sent": "{device} · {action} → {entity}: {before} ⇢ {desired} · отправлено",
        "action_accepted": "{device} · {action} → {entity}: {desired} · принято, состояние не подтверждено",
        "action_confirmed": "{device} · {action} → {entity}: {before} → {observed} · состояние подтверждено",
        "action_skipped": "{device} · {action} → {entity}: пропущено · {reason}",
        "action_timeout": "{device} · {action} → {entity}: {desired} · нет подтверждения · {reason}",
        "action_superseded": "{device} · {action} → {entity}: заменено новой командой",
        "action_result": "{device} · {action}: {reason}",
        "mqtt_connected": "MQTT подключён",
        "mqtt_disconnected": "MQTT отключён",
        "mqtt_connect_failed": "Ошибка подключения MQTT (код {rc})",
        "scan_completed": "Сканирование: {count} устройств, проблем {problems}",
        "scan_failed": "Сканирование не выполнено",
        "refresh_completed": "Данные обновлены",
        "refresh_failed": "Обновление данных не выполнено",
    },
    "en": {
        "ha_connected": "HA: subscription ready (generation {generation})",
        "ha_disconnected": "HA: connection lost · {reason}",
        "ha_projection_failed": "HA: state projection failed",
        "ha_resource_error": "HA: resource {resource} unavailable · {reason}",
        "ha_event_overflow": "HA: event queue overflow, resynchronizing snapshot",
        "adaptive_paused": "Adaptive CCT: paused · {reason}",
        "adaptive_resumed": "Adaptive CCT: scheduler resumed",
        "action_input": "{device} · {action}",
        "action_sent": "{device} · {action} → {entity}: {before} ⇢ {desired} · sent",
        "action_accepted": "{device} · {action} → {entity}: {desired} · accepted, state not confirmed",
        "action_confirmed": "{device} · {action} → {entity}: {before} → {observed} · state confirmed",
        "action_skipped": "{device} · {action} → {entity}: skipped · {reason}",
        "action_timeout": "{device} · {action} → {entity}: {desired} · no confirmation · {reason}",
        "action_superseded": "{device} · {action} → {entity}: superseded by a newer command",
        "action_result": "{device} · {action}: {reason}",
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


def record_action_change(journal, row, previous):
    """Project ledger transitions into common LOG, never replay or emit Toast."""
    context = {key: row[key] for key in ("network", "device", "action")}
    context["action_id"] = row["id"]
    old_reason, old_status = previous if previous is not None else (None, {})
    if previous is None:
        journal.record("info", "action_input", **context, targets=list(row["targets"]))
    levels = {"sent": "info", "accepted": "info", "confirmed": "success",
              "skipped": "warning", "timeout": "warning", "superseded": "warning"}
    for eid, target in row["targets"].items():
        status = target["status"]
        if status not in levels or old_status.get(eid) == status:
            continue
        fields = {**context, "entity": eid,
                  "before": target.get("before") or "?",
                  "desired": target.get("desired") or "?",
                  "observed": target.get("observed") or "?",
                  "reason": target.get("reason") or "—"}
        for key in ("parameters", "observed_parameters", "expected_parameters"):
            if target.get(key):
                fields[key] = target[key]
        dispatch = elapsed_ms(row["at"], target.get("sent_at"))
        if dispatch is not None:
            fields["dispatch_ms"] = dispatch
        if status == "confirmed":
            delay = elapsed_ms(target.get("sent_at"), target.get("observed_at"))
            if delay is not None:
                fields["confirmation_ms"] = delay
        journal.record(levels[status], "action_" + status, **fields)
    if row.get("reason") and row["reason"] != old_reason:
        journal.record("info", "action_result", **context, reason=row["reason"])
