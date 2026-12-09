"""Canonical DH Sync announcements for HAOS Apps and Linux Agents; no owned transport."""
import json
import re

VERSION = "1.1.0"

__all__ = ["VERSION", "build_announcement", "publish_sync"]


def build_announcement(*, product_id: str, version: str, repository: str,
                       product_path: str, instance_id: str | None = None) -> tuple[str, dict]:
    """Return the canonical topic and JSON-compatible payload (no I/O)."""
    if not isinstance(product_id, str) or not re.fullmatch(r"digitalhouses_[a-z0-9_]+_(app|agent)", product_id):
        raise ValueError("Invalid product_id")
    product_type = product_id.rsplit("_", 1)[-1]
    if instance_id is not None and (product_type != "agent" or not isinstance(instance_id, str)
                                    or not re.fullmatch(r"[a-z0-9][a-z0-9_]*", instance_id)):
        raise ValueError("Invalid agent instance_id")
    instance_path = "" if instance_id is None else f"/{instance_id}"
    if not isinstance(version, str) or not version.strip() or any(ord(c) < 32 for c in version):
        raise ValueError("Invalid running version")
    if not isinstance(repository, str) or not re.fullmatch(
        r"https://github\.com/DigitalHouses/[A-Za-z0-9_.-]+", repository
    ) or repository.rsplit("/", 1)[-1] in (".", ".."):
        raise ValueError("Expected canonical DigitalHouses GitHub repository")
    if not isinstance(product_path, str) or (product_path != "." and not all(
        re.fullmatch(r"[A-Za-z0-9_.-]+", part) and part not in (".", "..")
        for part in product_path.split("/")
    )):
        raise ValueError("Expected relative canonical product path")
    return (
        f"DigitalHouses/Global/{product_id}{instance_path}/sync",
        {"schema": 1, "product_id": product_id, "type": product_type,
         "version": version, "repository": repository, "product_path": product_path},
    )


def publish_sync(*, client, product_id: str, version: str, repository: str,
                 product_path: str, instance_id: str | None = None):
    """Enqueue one retained QoS 1 announcement; return native publish result.

    Call from the App's successful connect/reconnect path. The App owns
    error handling and connection state; no wait, retry or disconnect here.
    """
    topic, payload = build_announcement(
        product_id=product_id, version=version, repository=repository,
        product_path=product_path, instance_id=instance_id,
    )
    return client.publish(topic, json.dumps(payload, separators=(",", ":")),
                          qos=1, retain=True)
