"""Repository integration checks specific to DH Notify."""
from struct import unpack

from validators.common import fail, require_files


def validate_notify(root, app, context):
    require_files(root, [
        app / "icon.png",
        app / "logo.png",
        app / "release.sh",
        app / "tests/gate.sh",
    ])
    for filename in ("icon.png", "logo.png"):
        header = (app / filename).read_bytes()[:24]
        if (len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n"
                or header[12:16] != b"IHDR"):
            fail(f"{app.name}/{filename}: expected PNG")
        if filename == "icon.png" and unpack(">II", header[16:]) != (128, 128):
            fail(f"{app.name}/icon.png: expected 128 × 128 pixels")

    config = context["config"]
    if config.get("boot") != "manual" or config.get("options", {}).get("telemetry_enabled") is not False:
        fail(f"{app.name}: fresh installs require manual start and explicit telemetry consent")
    if not config.get("homeassistant_api") or not config.get("ingress") or not config.get("panel_admin"):
        fail(f"{app.name}: HA Core access and admin Ingress are required")
    if "mqtt:need" in config.get("services", []):
        fail(f"{app.name}: dispatch must be possible without MQTT")
