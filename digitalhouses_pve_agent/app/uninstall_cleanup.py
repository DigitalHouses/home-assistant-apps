from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from .config import AppConfig, DEFAULT_TOPIC_PREFIX
from .identity import HostIdentity
from .topics import build_topics, build_ups_topics

log = logging.getLogger(__name__)

LEGACY_TOPIC_PREFIX = "DigitalHouses/Global/dh_pve_app"


def _default_client(client_id: str):
    import paho.mqtt.client as mqtt

    return mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id,
        reconnect_on_failure=False,
    )


def _publish_retained(
    client: Any,
    topic: str,
    payload: str,
    *,
    timeout_seconds: float,
) -> bool:
    try:
        info = client.publish(topic, payload=payload, qos=1, retain=True)
        if getattr(info, "rc", 1) != 0:
            return False
        info.wait_for_publish(timeout=timeout_seconds)
        is_published = getattr(info, "is_published", None)
        return bool(is_published()) if callable(is_published) else False
    except Exception:
        log.exception("MQTT retained cleanup publish failed: %s", topic)
        return False


def cleanup_mqtt(
    config: AppConfig,
    identity: HostIdentity,
    *,
    client_factory: Callable[[], Any] | None = None,
    timeout_seconds: float = 5.0,
    scan_seconds: float = 2.0,
    include_legacy_namespaces: bool = False,
) -> bool:
    """Delete all retained MQTT data owned by one PVE Agent instance."""

    topics = build_topics(config.mqtt, identity)
    ups_topics = build_ups_topics(config.mqtt, identity)
    bases = {topics.base}
    if include_legacy_namespaces:
        # Migration cleanup is scoped to exact known product prefixes and the
        # same instance ID. A different instance may still be active.
        bases.update(
            f"{prefix}/{identity.instance_id}"
            for prefix in (DEFAULT_TOPIC_PREFIX, LEGACY_TOPIC_PREFIX)
        )
    filters = [(f"{base}/#", 1) for base in sorted(bases)]
    client = (
        client_factory()
        if client_factory is not None
        else _default_client(f"{topics.device_id}_uninstall")
    )

    if config.mqtt.username:
        client.username_pw_set(config.mqtt.username, config.mqtt.password)

    client.connect_timeout = timeout_seconds
    connected = threading.Event()
    subscribed = threading.Event()
    retained_received = threading.Event()
    retained_lock = threading.Lock()
    retained_topics: set[str] = set()
    connection_failed = False
    subscription_failed = False

    def on_message(client, userdata, message) -> None:
        if not bool(getattr(message, "retain", False)):
            return
        topic = str(getattr(message, "topic", ""))
        if not any(topic == base or topic.startswith(f"{base}/") for base in bases):
            return
        with retained_lock:
            retained_topics.add(topic)
        retained_received.set()

    def on_connect(client, userdata, flags, reason_code, properties) -> None:
        nonlocal connection_failed, subscription_failed
        connection_failed = bool(getattr(reason_code, "is_failure", False))
        if not connection_failed:
            try:
                result = client.subscribe(filters)
                rc = result[0] if isinstance(result, tuple) else getattr(result, "rc", result)
                subscription_failed = rc not in (None, 0)
            except Exception:
                log.exception("MQTT cleanup subscribe failed")
                subscription_failed = True
        connected.set()

    def on_subscribe(client, userdata, mid, reason_codes, properties) -> None:
        nonlocal subscription_failed
        subscription_failed = (
            len(reason_codes) != len(filters)
            or any(code.is_failure for code in reason_codes)
        )
        subscribed.set()

    client.on_message = on_message
    client.on_connect = on_connect
    client.on_subscribe = on_subscribe

    loop_started = False
    try:
        rc = client.connect(
            config.mqtt.host,
            config.mqtt.port,
            config.mqtt.keepalive_seconds,
        )
        if rc not in (None, 0):
            log.error("MQTT retained cleanup connect returned rc=%s", rc)
            return False

        client.loop_start()
        loop_started = True
        if not connected.wait(timeout_seconds):
            log.error("MQTT retained cleanup connection timed out")
            return False
        if connection_failed:
            log.error("MQTT retained cleanup connection was rejected")
            return False
        if subscription_failed or not subscribed.wait(timeout_seconds) or subscription_failed:
            log.error("MQTT cleanup subscription was rejected or timed out")
            return False

        if scan_seconds > 0:
            # MQTT has no end-of-retained-list signal. Wait for a quiet
            # window after SUBACK instead of starting the timer at connect.
            deadline = time.monotonic() + max(15.0, 5 * scan_seconds)
            while True:
                remaining = deadline - time.monotonic()
                if remaining < scan_seconds:
                    log.error("MQTT retained scan did not finish")
                    return False
                if not retained_received.wait(scan_seconds):
                    break
                retained_received.clear()

        with retained_lock:
            machine_topics = sorted(retained_topics)

        # Remove Discovery before clearing JSON state topics. Preserve the
        # broker's publication order; HA is not an MQTT PUBACK participant.
        discoveries = (
            topics.discovery,
            ups_topics.discovery,
            *topics.legacy_discoveries,
            *ups_topics.legacy_discoveries,
        )
        data_topics = (
            *machine_topics,
            topics.availability,
            ups_topics.availability,
            topics.sync,
        )
        for topic in dict.fromkeys((*discoveries, *data_topics)):
            if not _publish_retained(client, topic, "", timeout_seconds=timeout_seconds):
                log.error("MQTT retained cleanup not acknowledged: %s", topic)
                return False
        return True
    except Exception:
        log.exception("MQTT retained cleanup failed before completion")
        return False
    finally:
        try:
            client.disconnect()
        except Exception:
            log.exception("MQTT retained cleanup disconnect failed")
        if loop_started:
            try:
                client.loop_stop()
            except Exception:
                log.exception("MQTT retained cleanup loop stop failed")
