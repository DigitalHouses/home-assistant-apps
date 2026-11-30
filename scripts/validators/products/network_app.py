"""Product-specific pilot contract for the Ingress-only Network App."""
from __future__ import annotations

import struct
from pathlib import Path

from validators.common import fail, load_yaml, require_files


def validate_network(root: Path, app: Path, context: dict) -> None:
    config = context["config"]
    if config.get("name") != "DigitalHouses Network App":
        fail("Network App canonical display name changed")
    expected_stage = "experimental" if context["version"] == "0.1.32" else "stable"
    if config.get("stage") != expected_stage:
        fail(f"Network App {context['version']} requires stage {expected_stage}")
    if config.get("ingress") is not True or config.get("ingress_port") != 0:
        fail("Network App requires dynamically assigned Supervisor Ingress port")
    if config.get("panel_admin") is not True:
        fail("Network App settings require an HA administrator")
    if context["version"] == "0.1.32":
        if config.get("image"):
            fail("Historical Network App 0.1.32 uses a Supervisor source build")
    elif config.get("image") != "ghcr.io/digitalhouses/digitalhouses_network_app":
        fail("Network App requires the canonical immutable GHCR image")
    if (config.get("full_access") or config.get("docker_api")
            or config.get("host_pid")
            or config.get("host_dbus") or config.get("apparmor") is False
            or config.get("map")
            or config.get("ports") or config.get("ports_description")):
        fail("Foundation preview cannot request host privileges or expose ports")
    if context["version"] not in {"0.1.32", "0.1.33", "0.1.34", "0.1.35", "0.1.36", "0.1.37"}:
        fail("Network App pilot security policy requires review for every new version")
    if config.get("homeassistant_api") is not True:
        fail("Network App requires HA Core API via Supervisor proxy")
    if config.get("options", {}).get("poll_interval_seconds") != 60:
        fail("Network App default polling interval must be 60 seconds")
    if config.get("host_network") is not True or config.get("privileged") != ["NET_RAW"]:
        fail("Network App 0.1.30 permits only host networking and NET_RAW for on-link ARP")
    if config.get("options", {}).get("scan_interval_seconds") != 180:
        fail("LAN ARP interval must default to 180 seconds")
    if config.get("options", {}).get("mdns_interval_seconds") != 300:
        fail("mDNS interval must default to 300 seconds")
    if config.get("options", {}).get("ssdp_interval_seconds") != 300:
        fail("SSDP interval must default to 300 seconds")
    if config.get("options", {}).get("wsd_interval_seconds") != 300:
        fail("WSD interval must default to 300 seconds")
    if config.get("services") != ["mqtt:want"]:
        fail("Network App MQTT event publisher must remain optional")
    if config.get("options", {}).get("telemetry_enabled") is not False:
        fail("Network App telemetry consent must default to false")
    if config.get("schema", {}).get("telemetry_enabled") != "bool":
        fail("Network App must expose one boolean telemetry consent option")
    if context["version"] in {"0.1.33", "0.1.34", "0.1.35", "0.1.36", "0.1.37"}:
        for language in ("en", "ru"):
            path = app / "translations" / f"{language}.yaml"
            fields = load_yaml(path, root).get("configuration")
            if not isinstance(fields, dict) or fields.keys() != config["schema"].keys():
                fail(f"Network App {language} translations must cover the Supervisor schema")
            for key, field in fields.items():
                if not isinstance(field, dict) or not all(
                    isinstance(field.get(part), str) and field[part].strip()
                    for part in ("name", "description")
                ):
                    fail(f"Network App {language} translation for {key} requires a name and description")
    launcher = (app / "rootfs/run.sh").read_text(encoding="utf-8")
    if context["version"] in {"0.1.34", "0.1.35", "0.1.36", "0.1.37"}:
        gate = "if ! bashio::config.true 'telemetry_enabled'; then"
        if (
            gate not in launcher
            or "exit 1" not in launcher
            or 'export DH_TELEMETRY_ENABLED="true"' not in launcher
            or launcher.count("python3 /app/telemetry.py &") != 1
            or launcher.count("python3 /app/mqtt_events.py &") != 1
            or "exec /usr/local/bin/dh-network" not in launcher
            or launcher.index(gate) > launcher.index("python3 /app/telemetry.py &")
            or launcher.index("exit 1") > launcher.index("python3 /app/mqtt_events.py &")
        ):
            fail("Network App requires the single Policy 3 activation gate before runtime")
    elif (
        "bashio::config.true 'telemetry_enabled'" not in launcher
        or 'export DH_TELEMETRY_ENABLED="false"' not in launcher
        or 'if [[ "${DH_TELEMETRY_ENABLED}" == "true" ]]' not in launcher
        or "python3 /app/telemetry.py &" not in launcher
        or "exec /usr/local/bin/dh-network" not in launcher
        or "Statistics collection consent not granted. Stopping application." in launcher
    ):
        fail("Historical Network App opt-in telemetry must never block normal network discovery")
    require_files(root, [
        app / "icon.png", app / "logo.png",
        app / "go.mod",
        app / "cmd/dh-network/main.go",
        app / "cmd/dh-network/monitoring_config.go",
        app / "cmd/dh-network/mdns_dns.go",
        app / "cmd/dh-network/mdns_network.go",
        app / "cmd/dh-network/store_mdns.go",
        app / "cmd/dh-network/mdns_test.go",
        app / "cmd/dh-network/events_ipv4.go",
        app / "cmd/dh-network/ssdp_network.go",
        app / "cmd/dh-network/store_ssdp.go",
        app / "cmd/dh-network/ssdp_test.go",
        app / "cmd/dh-network/store_local_interface.go",
        app / "cmd/dh-network/wsd_network.go",
        app / "cmd/dh-network/store_wsd.go",
        app / "cmd/dh-network/wsd_test.go",
        app / "cmd/dh-network/wsd_metadata.go",
        app / "cmd/dh-network/wsd_metadata_test.go",
        app / "cmd/dh-network/device_births.go",
        app / "cmd/dh-network/device_births_test.go",
        app / "cmd/dh-network/reset.go",
        app / "cmd/dh-network/reset_test.go",
        app / "cmd/dh-network/diagnostics.go",
        app / "cmd/dh-network/ipv4_evidence.go",
        app / "cmd/dh-network/retention.go",
        app / "cmd/dh-network/retention_test.go",
        app / "cmd/dh-network/ipv4_evidence_test.go",
        app / "cmd/dh-network/diagnostics_test.go",
        app / "cmd/dh-network/lan_arp_linux.go",
        app / "cmd/dh-network/lan_poll.go",
        app / "cmd/dh-network/store_lan.go",
        app / "cmd/dh-network/security.go",
        app / "cmd/dh-network/lan_arp_test.go",
        app / "cmd/dh-network/collector.go",
        app / "cmd/dh-network/store.go",
        app / "cmd/dh-network/collector_test.go",
        app / "cmd/dh-network/main_test.go",
        app / "cmd/dh-network/ui/index.html",
        app / "tests/ui_sort.test.cjs",
        app / "rootfs/app/mqtt_events.py",
        app / "rootfs/app/telemetry.py",
        app / "tests/test_telemetry.py",
        app / "rootfs/app/monitoring.py",
        app / "tests/test_monitoring.py",
        app / "rootfs/app/preflight.py",
        app / "tests/test_mqtt_events.py",
        app / "tests/test_preflight.py",
    ])
    for filename, dims in (("icon.png", (128,128)), ("logo.png", (250,100))):
        data = (app / filename).read_bytes()[:24]
        if len(data) != 24 or data[:8] != bytes.fromhex("89504e470d0a1a0a"):
            fail(f"Network App {filename} is not a valid PNG")
        if struct.unpack(">II", data[16:24]) != dims:
            fail(f"Network App {filename} has incorrect dimensions")
