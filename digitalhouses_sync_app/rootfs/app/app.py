"""DigitalHouses Sync App: MQTT-only catalog, GitHub dashboard/package sync."""
from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

from catalog_web import make_server
from discovery_contract import DiscoveryError, ProductSources, parse_sync_topic
from resource_preview import PreviewCatalog
from local_audit import LocalAuditor
from auto_sync import AutoSync
from event_journal import EventJournal
from dashboard_runtime import DashboardPublisher
from ha_core import CoreAPI
from ha_timezone import HATimezone, HAFormatter
from telemetry import TelemetryRunner
from dh_lib_runtime import latest_release, version_status
from dh_lib_ha import SupervisorAPI

PRODUCT_ID = "digitalhouses_sync_app"
BASE = "DigitalHouses/Global/" + PRODUCT_ID
DISCOVERY = "homeassistant/device/" + PRODUCT_ID + "/config"
STARTED_AT = datetime.now(timezone.utc).isoformat()
VERSION = os.environ.get("APP_VERSION", "0.6.13-local")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOG = logging.getLogger("dh_sync")


def device_discovery() -> dict:
    return {
        "device": {
            "identifiers": [PRODUCT_ID],
            "name": "DigitalHouses Sync",
            "manufacturer": "DigitalHouses",
            "model": "Sync App",
            "sw_version": VERSION,
        },
        "origin": {"name": "DigitalHouses Sync App", "sw_version": VERSION},
        "components": {
            "version": {
                "platform": "sensor",
                "unique_id": "dh_sync_app_version_id",
                "default_entity_id": "sensor.dh_sync_app_version",
                "name": "Version",
                "entity_category": "diagnostic",
                "state_topic": BASE + "/diagnostics",
                "value_template": "{{ value_json.version }}",
            },
            "card": {
                "platform": "sensor",
                "unique_id": "dh_sync_app_card_id",
                "default_entity_id": "sensor.dh_sync_app_card",
                "name": "Status",
                "entity_category": "diagnostic",
                "state_topic": BASE + "/card/state",
                "value_template": "{{ value_json.state }}",
                "json_attributes_topic": BASE + "/card/state",
            },
            "latest_version": {
                "platform": "sensor",
                "unique_id": "dh_sync_app_latest_version_id",
                "default_entity_id": "sensor.dh_sync_app_latest_version",
                "name": "Latest version",
                "entity_category": "diagnostic",
                "state_topic": BASE + "/version/status",
                "value_template": "{{ value_json.latest_version or 'unknown' }}",
            },
            "update_available": {
                "platform": "binary_sensor",
                "unique_id": "dh_sync_app_update_available_id",
                "default_entity_id": "binary_sensor.dh_sync_app_update_available",
                "name": "Update available",
                "entity_category": "diagnostic",
                "state_topic": BASE + "/version/status",
                "value_template": "{{ 'ON' if value_json.update_available == true else ('OFF' if value_json.update_available == false else 'unknown') }}",
            },
            "refresh": {
                "platform": "button",
                "unique_id": "dh_sync_app_refresh_id",
                "default_entity_id": "button.dh_sync_app_refresh",
                "name": "Synchronize",
                "command_topic": BASE + "/refresh/set",
                "payload_press": "PRESS",
            },
            "check_updates": {
                "platform": "button",
                "unique_id": "dh_sync_app_check_updates_id",
                "default_entity_id": "button.dh_sync_app_check_updates",
                "name": "Check updates",
                "command_topic": BASE + "/check_updates/set",
                "payload_press": "PRESS",
            },
            "restart_required": {
                "platform": "binary_sensor",
                "unique_id": "dh_sync_app_restart_required_id",
                "default_entity_id": "binary_sensor.dh_sync_app_restart_required",
                "name": "HA restart required",
                "device_class": "problem",
                "entity_category": "diagnostic",
                "state_topic": BASE + "/restart_required/state",
                "payload_on": "ON",
                "payload_off": "OFF",
            },
            "restart_event": {
                "platform": "event",
                "unique_id": "dh_sync_app_restart_event_id",
                "default_entity_id": "event.dh_sync_app_restart_event",
                "name": "Package change",
                "state_topic": BASE + "/restart_required/event",
                "event_types": ["restart_required"],
            },
            "started": {
                "platform": "sensor",
                "unique_id": "dh_sync_app_started_at_id",
                "default_entity_id": "sensor.dh_sync_app_started_at",
                "name": "Started at",
                "entity_category": "diagnostic",
                "device_class": "timestamp",
                "state_topic": BASE + "/diagnostics",
                "value_template": "{{ value_json.started_at }}",
            },
        },
        "availability": [{
            "topic": BASE + "/availability",
            "payload_available": "online",
            "payload_not_available": "offline",
        }],
    }


def create_mqtt_client():
    """Use Paho 2 callback API where supported; retain Alpine Paho 1.x support.

    HAOS base image's apk py3-paho-mqtt can predate CallbackAPIVersion.
    Do not assume the host's Paho version matches CI's pip installation.
    """
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="digitalhouses-sync-app",
        )
    return mqtt.Client(client_id="digitalhouses-sync-app")


def on_connect(client, userdata, flags, reason_code, properties=None):
    """Accept MQTT callback shape from Paho 1.x (4 args) or 2.x (5 args)."""
    if reason_code != 0:
        LOG.error("MQTT connect failed: %s", reason_code)
        return
    client.publish(DISCOVERY, json.dumps(device_discovery()), qos=1, retain=True)
    client.publish(
        BASE + "/diagnostics",
        json.dumps({"version": VERSION, "started_at": STARTED_AT}),
        qos=1, retain=True,
    )
    client.publish(BASE + "/availability", "online", qos=1, retain=True)
    client.publish(
        BASE + "/sync",
        json.dumps({
            "schema": 1,
            "product_id": PRODUCT_ID,
            "type": "app",
            "version": VERSION,
            "repository": "https://github.com/DigitalHouses/home-assistant-apps",
            "product_path": "digitalhouses_sync_app",
        }),
        qos=1, retain=True,
    )
    client.subscribe("DigitalHouses/Global/+/sync", qos=1)
    client.subscribe("DigitalHouses/Global/+/+/sync", qos=1)
    LOG.info("Subscribed to retained product metadata (auto-sync)")


def notify_package_changes(client, journal, changed, *, core_factory=CoreAPI):
    """One non-retained machine event and optional site notification per batch."""
    if not changed:
        return
    paths = sorted({item["path"] for item in changed})
    client.publish(BASE + "/restart_required/event",
                   json.dumps({"event_type": "restart_required", "packages": paths}, ensure_ascii=False),
                   qos=1, retain=False)
    journal.record("ha_restart_required", level="warning", notify=True)
    try:
        core_factory(timeout=8).call_service("script", "write2admins", {
            "title": "DH Sync: требуется перезапуск HA",
            "message": "Изменены пакеты: " + ", ".join(paths) + ". Перезапустите Home Assistant."
        })
    except Exception:
        journal.record("admin_notification_unavailable", level="warning")


def main() -> None:
    # Policy v3: Home Assistant App requires explicit consent before activation.
    if os.environ.get("TELEMETRY_ENABLED", "false").strip().lower() != "true":
        LOG.error("Telemetry/privacy terms not accepted; DH Sync cannot activate. "
                  "Enable telemetry_enabled in the App configuration.")
        raise SystemExit(1)

    telemetry_runner = TelemetryRunner(enabled=True, version=VERSION)
    sources = ProductSources()  # In-memory only; MQTT is the registry.
    # Publish YAML files and register the DigitalHouses panel over HA API.
    # No direct .storage edits, HA restart, or operator interaction.
    health = {"ha": "unknown", "mqtt": "unknown", "language": None,
              "versions": version_status(VERSION)}
    def resolve_timezone():
        try:
            config = CoreAPI().config()
            health["ha"] = "ok" if config.get("state") == "RUNNING" else "warning"
            language = config.get("language")
            if isinstance(language, str):
                health["language"] = language
            return config.get("time_zone")
        except Exception:
            health["ha"] = "unknown"
            return None

    ha_timezone = HATimezone(resolve_timezone)
    for handler in logging.getLogger().handlers:
        handler.setFormatter(HAFormatter(ha_timezone))
    ha_timezone.refresh()
    journal = EventJournal(debug=os.environ.get("LOG_LEVEL", "info").lower() == "debug")
    journal.backend.start(VERSION)
    auto = AutoSync(journal=journal)
    auto.publisher = DashboardPublisher(auto.root, auto.data, journal=journal)
    auto.reloader = lambda: CoreAPI().reload_configuration()
    client = create_mqtt_client()
    def publish_runtime():
        client.publish(BASE + "/card/state", json.dumps(auto.operations.snapshot()["card"]), qos=1, retain=True)
        client.publish(BASE + "/version/status", json.dumps(health["versions"]), qos=1, retain=True)

    def check_version(*, foreground=True):
        with auto.lock:
            if foreground and not auto.operations.begin("check"):
                return
            if foreground:
                publish_runtime()
            try:
                latest = latest_release(PRODUCT_ID)
                native = None
                try:
                    value = SupervisorAPI().app_info().get("update_available")
                    native = value if type(value) is bool else None
                except Exception:
                    pass
                health["versions"] = version_status(VERSION, latest, supervisor_update_available=native)
                if foreground:
                    auto.operations.finish("check")
            except Exception:
                health["versions"] = version_status(VERSION)
                if foreground:
                    auto.operations.finish("check", error="Release check unavailable")
            publish_runtime()

    last_restart_state = None
    def publish_restart(*, force=False):
        nonlocal last_restart_state
        value = "ON" if auto.restart.snapshot() else "OFF"
        if force or value != last_restart_state:
            client.publish(BASE + "/restart_required/state", value, qos=1, retain=True)
            last_restart_state = value

    def check_restart():
        with auto.lock:
            try:
                cleared = auto.restart.confirm(CoreAPI())
                if cleared:
                    journal.record("ha_restart_confirmed", level="success")
                publish_restart()
            except Exception:
                LOG.warning("Unable to confirm HA restart; pending state retained")
            if auto.operations.tick():
                publish_runtime()

    def run_sync(*, refresh=False):
        with auto.lock:
            if refresh:
                if not auto.operations.begin("refresh"):
                    return auto.status()
                publish_runtime()
            ha_timezone.refresh()
            before = {item["transaction"] for item in auto.restart.snapshot()}
            try:
                result = auto.sync(sources.snapshot(), refresh=refresh)
            except Exception:
                if refresh:
                    auto.operations.finish("refresh", error="Synchronization failed")
                    publish_runtime()
                raise
            changed = [item for item in auto.restart.snapshot() if item["transaction"] not in before]
            publish_restart()
            notify_package_changes(client, journal, changed)
            if refresh:
                auto.operations.finish("refresh", error="Synchronization incomplete" if result["issues"] else None)
                publish_runtime()
            check_restart()
            return auto.status()

    wake = threading.Event()
    requests_lock = threading.Lock()
    requested = set()

    def enqueue(command):
        with requests_lock:
            requested.add(command)
        wake.set()

    def health_snapshot():
        return {**health, "versions": dict(health["versions"]), "telemetry": telemetry_runner.client.delivery_status}
    def ingress_sync():
        try:
            return run_sync(refresh=True)
        finally:
            wake.set()

    ingress = make_server(
        sources, version=VERSION, port=8099, auto_status=auto.status,
        auto_sync=ingress_sync, journal=journal,
        timezone_source=ha_timezone.snapshot, health_source=health_snapshot,
    )
    threading.Thread(target=ingress.serve_forever, daemon=True,
                     name="dh-sync-ingress").start()
    LOG.info("DH Sync v%s automatic Ingress ready on 8099", VERSION)

    def auto_loop() -> None:
        first = True
        next_sync = 0.0
        while True:
            # Never synchronize before the first MQTT subscription.
            interval = 5 if auto.operations.snapshot()["card"]["state"] == "success" else 15 if auto.restart.snapshot() else 3600
            timeout = None if first else max(0, min(interval, next_sync-time.monotonic()))
            wake.wait(timeout=timeout)
            if first:
                time.sleep(8)
            initial = first
            first = False
            with requests_lock:
                commands = set(requested)
                requested.clear()
                wake.clear()
            if "check" in commands:
                check_version()
            if "refresh" in commands:
                run_sync(refresh=True)
                next_sync = time.monotonic() + 3600
            elif "sync" in commands or time.monotonic() >= next_sync:
                run_sync()
                next_sync = time.monotonic() + 3600
            elif auto.restart.snapshot():
                check_restart()
            if initial:
                check_version(foreground=False)
            if auto.operations.tick():
                publish_runtime()

    threading.Thread(target=auto_loop, daemon=True,
                     name="dh-sync-auto").start()

    username = os.environ.get("MQTT_USER") or None
    if username:
        client.username_pw_set(username, os.environ.get("MQTT_PASSWORD", ""))
    client.will_set(BASE + "/availability", "offline", qos=1, retain=True)

    seen = {}

    def on_message(client, userdata, message):
        if message.topic in (BASE + "/refresh/set", BASE + "/check_updates/set"):
            if not message.retain and message.payload == b"PRESS":
                enqueue("refresh" if message.topic.endswith("/refresh/set") else "check")
            return
        if message.topic.endswith("/sync"):
            try:
                if sources.apply(message.topic, message.payload):
                    LOG.info("MQTT product registry changed: %s", message.topic)
                    product, instance = parse_sync_topic(message.topic)
                    identity = product + '/' + instance
                    current = sources.snapshot().get(identity)
                    previous = seen.get(identity)
                    if current is None:
                        seen.pop(identity, None)
                        journal.record('product_removed', identity, product=product)
                    elif previous != current:
                        seen[identity] = current
                        event = 'product_detected' if previous is None else 'product_changed'
                        detail = identity + ' · ' + str(current.get('version', ''))
                        if previous and previous.get('version') != current.get('version'):
                            event = 'product_version_changed'
                            detail = identity + ' · ' + str(previous.get('version')) + ' → ' + str(current.get('version'))
                        journal.record(event, detail, product=product)
                    enqueue("sync")
            except DiscoveryError as exc:
                LOG.warning("Rejected MQTT source (%s): %s", message.topic, exc)
                journal.record("mqtt_rejected", str(exc), level="warning")
            return
    def subscribed(client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            # Rebuild from the broker's retained /sync set on every reconnect.
            sources.reset()
            enqueue("sync")
        on_connect(client, userdata, flags, reason_code, properties)
        if reason_code == 0:
            health["mqtt"] = "ok"
            client.subscribe(BASE + "/refresh/set", qos=1)
            client.subscribe(BASE + "/check_updates/set", qos=1)
            publish_restart(force=True)
            publish_runtime()
        else:
            health["mqtt"] = "error"
        journal.record('mqtt_connected' if reason_code == 0 else 'mqtt_connect_failed',
                       str(reason_code), level='info' if reason_code == 0 else 'error')

    def disconnected(client, userdata, *args):
        health["mqtt"] = "error"
        journal.record('mqtt_disconnected', level='warning')

    client.on_disconnect = disconnected
    client.on_connect = subscribed
    client.on_message = on_message
    client.connect_async(
        os.environ["MQTT_HOST"],
        int(os.environ.get("MQTT_PORT", "1883")),
        keepalive=60,
    )
    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    telemetry_runner.start()
    try:
        client.loop_forever(retry_first_connection=True)
    except SystemExit:
        journal.backend.stop()
        raise
    except Exception:
        journal.backend.error("app_failed")
        raise
    else:
        journal.backend.stop()
    finally:
        telemetry_runner.stop()


if __name__ == "__main__":
    main()
