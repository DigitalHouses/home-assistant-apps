from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from .config import AppConfig, DEFAULT_TOPIC_PREFIX, INSTANCE_ID_RE
from .identity import HostIdentity
from .topics import build_topics, build_ups_topics

log = logging.getLogger(__name__)

LEGACY_TOPIC_PREFIX = "DigitalHouses/Global/dh_pve_app"
_DISCOVERY_PREFIXES = (
    "dh_pve_agent_ups_", "dh_app_pve_ups_", "dh_pve_ups_", "dh_ups_",
    "dh_pve_agent_", "dh_app_pve_", "dh_pve_", "digitalhouses_proxmox_",
)
_COMMANDS = {
    "refresh", "restart", "update/check", "update/install", "ups/scan",
    "ups/refresh", "ups/policy/apply", "ups/test/standard",
    "ups/test/quick", "ups/test/deep", "ups/test/stop",
}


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


class _Inventory:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.machine: dict[str, set[str]] = {}
        self.discovery: dict[str, set[str]] = {}
        self.availability: dict[str, dict[str, str]] = {}
        self.live: set[str] = set()
        self.deleting: set[str] = set()

    def status(self, ident: str) -> str:
        values = self.availability.get(ident, {}).values()
        if ident in self.live or "online" in values:
            return "online"
        if values and all(value == "offline" for value in values):
            return "offline"
        return "unknown"

    def statuses(self) -> dict[str, str]:
        with self.lock:
            ids = set(self.machine) | set(self.availability) | self.live
            for owners in self.discovery.values():
                ids.update(owners)
            return {ident: self.status(ident) for ident in sorted(ids)}


def _machine_owner(topic: str, roots: tuple[str, ...],
                   current: str, broad: bool) -> tuple[str, str, str] | None:
    for root in roots:
        if not topic.startswith(root + "/"):
            continue
        ident, _, suffix = topic[len(root) + 1:].partition("/")
        if not INSTANCE_ID_RE.fullmatch(ident):
            return None
        # Only canonical and historical PVE roots establish ownership of other
        # instances. A custom configured prefix grants access to this instance.
        if ident != current and (
            not broad or root not in (DEFAULT_TOPIC_PREFIX, LEGACY_TOPIC_PREFIX)
        ):
            return None
        return ident, f"{root}/{ident}", suffix
    return None


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _discovery_owners(topic: str, payload: bytes, prefix: str,
                      roots: tuple[str, ...], current: str) -> set[str]:
    start = prefix + "/device/"
    if not topic.startswith(start) or not topic.endswith("/config"):
        return set()
    device = topic[len(start):-len("/config")]
    candidates = {
        device[len(p):] for p in _DISCOVERY_PREFIXES
        if device.startswith(p) and INSTANCE_ID_RE.fullmatch(device[len(p):])
    }
    if len(candidates) <= 1:
        return candidates
    # An UPS device ID may also be a valid PVE instance name (ups_<id>).
    # Disambiguate only from actual machine topics in the Discovery payload.
    try:
        facts = json.loads(payload)
    except (ValueError, UnicodeError):
        return candidates
    evidence = {
        owner[0] for value in _strings(facts)
        if (owner := _machine_owner(value, roots, current, True)) is not None
    } & candidates
    return evidence if len(evidence) == 1 else candidates


@contextmanager
def _scan(
    config: AppConfig, identity: HostIdentity, *,
    broad: bool, include_legacy_namespaces: bool,
    client_factory: Callable[[], Any] | None = None,
    timeout_seconds: float = 5.0, scan_seconds: float = 2.0,
):
    """Observe the broker on one connection, including live publications."""
    current = identity.instance_id
    configured_root = config.mqtt.topic_prefix.rstrip("/")
    roots = {configured_root}
    if include_legacy_namespaces or broad:
        roots.update((DEFAULT_TOPIC_PREFIX, LEGACY_TOPIC_PREFIX))
    roots = tuple(sorted(roots, key=lambda root: (-len(root), root)))
    prefix = config.mqtt.discovery_prefix.strip("/")
    filters = [
        (f"{root}/#" if broad and root in (DEFAULT_TOPIC_PREFIX, LEGACY_TOPIC_PREFIX)
         else f"{root}/{current}/#", 1)
        for root in roots
    ]
    if broad:
        filters.append((f"{prefix}/device/+/config", 1))
    client = client_factory() if client_factory is not None else _default_client(
        f"{build_topics(config.mqtt, identity).device_id}_uninstall"
    )
    if config.mqtt.username:
        client.username_pw_set(config.mqtt.username, config.mqtt.password)
    client.connect_timeout = timeout_seconds
    connected = threading.Event()
    subscribed = threading.Event()
    received = threading.Event()
    inventory = _Inventory()
    failed = False

    def on_connect(client, userdata, flags, reason_code, properties):
        nonlocal failed
        failed = bool(getattr(reason_code, "is_failure", False))
        if not failed:
            try:
                rc, _ = client.subscribe(filters)
                failed = rc != 0
            except Exception:
                failed = True
        connected.set()

    def on_subscribe(client, userdata, mid, reason_codes, properties):
        nonlocal failed
        failed = failed or len(reason_codes) != len(filters) or any(
            code.is_failure for code in reason_codes
        )
        subscribed.set()

    def on_message(client, userdata, message):
        topic = str(message.topic)
        owner = _machine_owner(topic, roots, current, broad)
        if owner is None:
            if not broad:
                return
            owners = _discovery_owners(topic, message.payload, prefix, roots, current)
            if not owners:
                return
            with inventory.lock:
                if message.payload:
                    if message.retain:
                        inventory.discovery[topic] = owners
                        received.set()
                    else:
                        inventory.live.update(owners)
                elif topic not in inventory.deleting:
                    inventory.discovery.pop(topic, None)
            return
        ident, base, suffix = owner
        with inventory.lock:
            if not message.payload:
                if suffix == "availability" and topic not in inventory.deleting:
                    inventory.availability.setdefault(ident, {})[base] = "unknown"
                return
            if message.retain:
                inventory.machine.setdefault(ident, set()).add(topic)
                received.set()
            if suffix == "availability":
                state = message.payload.decode("utf-8", errors="replace")
                inventory.availability.setdefault(ident, {})[base] = state
                if not message.retain and state == "online":
                    inventory.live.add(ident)
            elif (not message.retain and suffix not in _COMMANDS
                  and not suffix.endswith("/set") and not suffix.startswith("command/")):
                inventory.live.add(ident)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_message
    started = False
    try:
        if client.connect(config.mqtt.host, config.mqtt.port,
                          config.mqtt.keepalive_seconds) != 0:
            raise RuntimeError("MQTT inventory connection failed")
        client.loop_start()
        started = True
        if (not connected.wait(timeout_seconds) or failed
                or not subscribed.wait(timeout_seconds) or failed):
            raise RuntimeError("MQTT inventory connection or subscription failed")
        if scan_seconds > 0:
            # There is no end-of-retained-list marker; use the existing bounded
            # quiet window, not a second periodic collector.
            deadline = time.monotonic() + max(15.0, 5 * scan_seconds)
            while True:
                if deadline - time.monotonic() < scan_seconds:
                    raise RuntimeError("MQTT retained inventory did not finish")
                if not received.wait(scan_seconds):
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


def scan_instances(config: AppConfig, identity: HostIdentity) -> dict[str, str]:
    with _scan(config, identity, broad=True, include_legacy_namespaces=True) as (_, inventory):
        return inventory.statuses()


def cleanup_mqtt(
    config: AppConfig,
    identity: HostIdentity,
    *,
    client_factory: Callable[[], Any] | None = None,
    timeout_seconds: float = 5.0,
    scan_seconds: float = 2.0,
    include_legacy_namespaces: bool = False,
    approved_offline: set[str] | None = None,
) -> bool:
    """Uninstall this instance, or initialize with explicitly approved offline IDs."""
    current = identity.instance_id
    broad = approved_offline is not None
    try:
        # Re-scan after local stop; do not extend the operator's approved list.
        with _scan(
            config, identity, broad=broad,
            include_legacy_namespaces=include_legacy_namespaces,
            client_factory=client_factory, timeout_seconds=timeout_seconds,
            scan_seconds=scan_seconds,
        ) as (client, inventory):
            for ident in (current, *sorted((approved_offline or set()) - {current})):
                with inventory.lock:
                    if ident != current and inventory.status(ident) != "offline":
                        print(f"Preserved {ident}: no longer confirmed offline")
                        continue
                    if broad and (ident in inventory.live or inventory.status(ident) == "online"):
                        print(f"MQTT cleanup cancelled: {ident} is active")
                        return False
                    owner = replace(identity, instance_id=ident)
                    topics = build_topics(config.mqtt, owner)
                    ups_topics = build_ups_topics(config.mqtt, owner)
                    if broad:
                        # Only delete Discovery objects actually observed and
                        # unambiguously owned. An absent name can be created
                        # by another instance after the initial inventory.
                        for topic, owners in sorted(inventory.discovery.items()):
                            if ident in owners and owners != {ident}:
                                print(f"Preserved ambiguous Discovery: {topic}")
                        discoveries = tuple(
                            topic for topic, owners in inventory.discovery.items()
                            if owners == {ident}
                        )
                    else:
                        discoveries = (topics.discovery, ups_topics.discovery,
                                       *topics.legacy_discoveries, *ups_topics.legacy_discoveries)
                    machine = set(inventory.machine.get(ident, set()))
                    if ident == current and not broad:
                        machine.update((topics.availability, ups_topics.availability, topics.sync))
                    availability = sorted(t for t in machine if t.endswith("/availability"))
                    data = sorted(machine - set(availability))
                # Discovery first, then state, then availability. Broker ACK
                # is not HA ACK and MQTT has no atomic cross-client delete.
                for topic in dict.fromkeys((*discoveries, *data, *availability)):
                    with inventory.lock:
                        if broad and (inventory.status(ident) == "online" or (
                            ident != current and inventory.status(ident) != "offline"
                        )):
                            print(f"MQTT cleanup interrupted: {ident} became active or unknown")
                            return False
                        inventory.deleting.add(topic)
                    if not client.is_connected() or not _publish_retained(
                        client, topic, "", timeout_seconds=timeout_seconds
                    ):
                        log.error("MQTT retained cleanup not acknowledged: %s", topic)
                        return False
                if broad:
                    with inventory.lock:
                        if ident in inventory.live:
                            print(f"MQTT cleanup interrupted: {ident} became active")
                            return False
                    print(f"Cleared MQTT: {ident}")
        return True
    except Exception:
        log.exception("MQTT retained cleanup failed before completion")
        return False
