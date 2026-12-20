"""Explicit retained MQTT cleanup for PBS Agent instances on this broker."""
from __future__ import annotations

from contextlib import contextmanager
import re
import threading
import time

from .config import Config, PRODUCT_ID
from .mqtt import HA_TIMEZONE_TOPIC, instance_id

ROOT = f"DigitalHouses/Global/{PRODUCT_ID}"
DISCOVERY_PREFIX = "homeassistant/device/dh_pbs_agent_"
INSTANCE = re.compile(r"[a-z0-9_-]{1,63}")


def namespace(config: Config) -> tuple[str, str]:
    ident = instance_id(config)
    return f"{ROOT}/{ident}", f"{DISCOVERY_PREFIX}{ident}/config"


def _owner(topic: str) -> str | None:
    if topic == HA_TIMEZONE_TOPIC:
        return None
    if topic.startswith(ROOT + "/"):
        ident = topic[len(ROOT) + 1:].split("/", 1)[0]
    elif topic.startswith(DISCOVERY_PREFIX) and topic.endswith("/config"):
        ident = topic[len(DISCOVERY_PREFIX):-len("/config")]
    else:
        return None
    return ident if INSTANCE.fullmatch(ident) else None


class Inventory:
    def __init__(self):
        self.lock = threading.Lock()
        self.topics: dict[str, set[str]] = {}
        self.availability: dict[str, str] = {}
        self.live: set[str] = set()

    def status(self, ident: str) -> str:
        # Live publications take precedence over an older offline marker.
        if ident in self.live or self.availability.get(ident) == "online":
            return "online"
        if self.availability.get(ident) == "offline":
            return "offline"
        return "unknown"

    def statuses(self) -> dict[str, str]:
        with self.lock:
            return {ident: self.status(ident) for ident in sorted(self.topics.keys() | self.availability.keys() | self.live)}


@contextmanager
def _scan(config: Config):
    """Read retained topics and observe live publishers; never delete in this step."""
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    if config.mqtt_username:
        client.username_pw_set(config.mqtt_username, config.mqtt_password)
    client.connect_timeout = 5
    connected = threading.Event()
    subscribed = threading.Event()
    received = threading.Event()
    inventory = Inventory()
    failed = False
    filters = [(ROOT + "/#", 1), ("homeassistant/device/+/config", 1)]

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal failed
        failed = reason_code.is_failure
        if not failed:
            rc, _ = client.subscribe(filters)
            failed = rc != mqtt.MQTT_ERR_SUCCESS
        connected.set()

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal failed
        failed = failed or len(reason_codes) != len(filters) or any(r.is_failure for r in reason_codes)
        subscribed.set()

    def on_message(client, userdata, message):
        topic = message.topic
        ident = _owner(topic)
        if ident is None:
            return
        base = f"{ROOT}/{ident}"
        with inventory.lock:
            if not message.payload:
                if topic == base + "/availability":
                    inventory.availability.pop(ident, None)
                return
            if message.retain:
                inventory.topics.setdefault(ident, set()).add(topic)
                received.set()
            if topic == base + "/availability":
                availability = message.payload.decode("utf-8", errors="replace")
                inventory.availability[ident] = availability
                if not message.retain and availability == "online":
                    inventory.live.add(ident)
            elif not message.retain and not topic.startswith((base + "/command/", base + "/set/")):
                # Commands/settings from HA are not evidence that the agent is alive.
                inventory.live.add(ident)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    started = False
    try:
        if client.connect(config.mqtt_host, config.mqtt_port,
                          config.mqtt_keepalive_seconds) != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError("MQTT inventory connection failed")
        client.loop_start()
        started = True
        if not connected.wait(5) or failed or not subscribed.wait(5) or failed:
            raise RuntimeError("MQTT inventory connection or subscription failed")
        # MQTT has no end-of-retained-list marker: bounded quiet window as in PVE.
        deadline = time.monotonic() + 15
        while True:
            if deadline - time.monotonic() < 2:
                raise RuntimeError("MQTT retained inventory did not finish")
            if not received.wait(2):
                break
            received.clear()
        if not client.is_connected():
            raise RuntimeError("MQTT disconnected during inventory")
        yield client, inventory
    finally:
        try:
            client.disconnect()
        finally:
            if started:
                client.loop_stop()


def scan_instances(config: Config) -> dict[str, str]:
    with _scan(config) as (_, inventory):
        return inventory.statuses()


def cleanup_mqtt(config: Config, approved_offline: set[str]) -> bool:
    """Clear current and explicitly approved, still-offline instances only."""
    current = instance_id(config)
    try:
        # Re-scan after stopping the local agent. Never add a newly discovered
        # old instance to the operator's already confirmed removal list.
        with _scan(config) as (client, inventory):
            for ident in (current, *sorted(approved_offline - {current})):
                with inventory.lock:
                    if ident != current and inventory.status(ident) != "offline":
                        print(f"Preserved {ident}: no longer confirmed offline")
                        continue
                    if ident == current and ident in inventory.live:
                        print(f"MQTT cleanup cancelled: live publications from {ident}")
                        return False
                    base = f"{ROOT}/{ident}"
                    discovery = f"{DISCOVERY_PREFIX}{ident}/config"
                    availability = base + "/availability"
                    # Discovery first; availability last. Clear all observed
                    # retained data, including arbitrary old per-instance topic names.
                    topics = sorted(inventory.topics.get(ident, set()) - {discovery, availability})
                known = (base + "/state", base + "/disks/state", base + "/operation", base + "/sync")
                for topic in dict.fromkeys((discovery, *topics, *known, availability)):
                    with inventory.lock:
                        if ident in inventory.live or (ident != current and inventory.status(ident) != "offline"):
                            print(f"MQTT cleanup interrupted: {ident} became active or unknown")
                            return False
                    info = client.publish(topic, payload="", qos=1, retain=True)
                    if info.rc != 0:
                        return False
                    info.wait_for_publish(timeout=5)
                    if not info.is_published():
                        return False
                print(f"Cleared MQTT: {ident}")
        return True
    except Exception:
        return False
