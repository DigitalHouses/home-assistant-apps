"""DH Sync product metadata; serialization delegates to the pinned library."""
from __future__ import annotations

import json

from dh_lib_sync import build_announcement

PRODUCT_ID = "digitalhouses_pve_agent"
REPOSITORY = "https://github.com/DigitalHouses/home-assistant-apps"
PRODUCT_PATH = "digitalhouses_pve_agent"


def build_sync_payload(version: str, instance_id: str | None = None) -> str:
    _, payload = build_announcement(
        product_id=PRODUCT_ID, version=version, repository=REPOSITORY,
        product_path=PRODUCT_PATH, instance_id=instance_id,
    )
    return json.dumps(payload, separators=(",", ":"))
