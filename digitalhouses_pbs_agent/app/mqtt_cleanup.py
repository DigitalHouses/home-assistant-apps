"""Explicit retained MQTT cleanup for one PBS Agent instance."""
from __future__ import annotations

import threading
import time

from .config import Config, PRODUCT_ID
from .mqtt import HA_TIMEZONE_TOPIC, instance_id


def namespace(config: Config) -> tuple[str, str]:
    ident = instance_id(config)
    return (f"DigitalHouses/Global/{PRODUCT_ID}/{ident}",
            f"homeassistant/device/dh_pbs_agent_{ident}/config")


def cleanup_mqtt(config: Config) -> bool:
    """Use the PVE initialize pattern, scoped to PBS's own topics."""
    import paho.mqtt.client as mqtt

    base, discovery = namespace(config)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         reconnect_on_failure=False)
    if config.mqtt_username:
        client.username_pw_set(config.mqtt_username, config.mqtt_password)
    client.connect_timeout = 5
    connected = threading.Event()
    subscribed = threading.Event()
    received = threading.Event()
    retained: set[str] = set()
    lock = threading.Lock()
    failed = False

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal failed
        failed = reason_code.is_failure
        if not failed:
            rc, _ = client.subscribe(base + "/#", qos=1)
            failed = rc != mqtt.MQTT_ERR_SUCCESS
        connected.set()

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal failed
        failed = failed or len(reason_codes) != 1 or any(r.is_failure for r in reason_codes)
        subscribed.set()

    def on_message(client, userdata, message):
        topic = message.topic
        if (message.retain and topic != HA_TIMEZONE_TOPIC
                and (topic == base or topic.startswith(base + "/"))):
            with lock:
                retained.add(topic)
            received.set()

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    started = False
    try:
        if client.connect(config.mqtt_host, config.mqtt_port,
                          config.mqtt_keepalive_seconds) != mqtt.MQTT_ERR_SUCCESS:
            return False
        client.loop_start()
        started = True
        if not connected.wait(5) or failed or not subscribed.wait(5) or failed:
            return False

        # No end-of-retained-list marker in MQTT: same bounded quiet window as PVE.
        deadline = time.monotonic() + 15
        while True:
            if deadline - time.monotonic() < 2:
                return False
            if not received.wait(2):
                break
            received.clear()
        if not client.is_connected():
            return False
        with lock:
            topics = sorted(retained)
        # Discovery first; broker acknowledgements are not HA acknowledgements.
        for topic in dict.fromkeys((discovery, *topics,
                                    *(base + "/" + suffix for suffix in
                                      ("availability", "state", "disks/state", "operation", "sync")))):
            info = client.publish(topic, payload="", qos=1, retain=True)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                return False
            info.wait_for_publish(timeout=5)
            if not info.is_published():
                return False
        return True
    except Exception:
        return False
    finally:
        try:
            client.disconnect()
        finally:
            if started:
                client.loop_stop()
