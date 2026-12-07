from __future__ import annotations

from pathlib import Path
from typing import Any

from validators.common import fail, require_files


def _require_text(path: Path, expected: tuple[str, ...], label: str) -> None:
    text = path.read_text(encoding="utf-8")
    for value in expected:
        if value not in text:
            fail(f"DH PVE {label} contract changed: {value}")


def validate_digitalhouses_pve_agent(
    root: Path,
    app: Path,
    context: dict[str, Any],
) -> None:
    require_files(
        root,
        [
            app / "VERSION",
            app / "requirements.txt",
            app / "bin/digitalhouses-pve-agent-update-runner",
            app / "systemd/digitalhouses_pve_agent-update.service",
            app / "systemd/digitalhouses_pve_agent-update-recover.service",
            app / "bin/pve-pci-inventory",
            app / "examples/digitalhouses_pve_agent.conf.example",
            app / "examples/dh_pve_agent_dashboard.yaml",
            app / "examples/dh_pve_agent_ups_dashboard.yaml",
            app / "examples/dh_pve_agent_shutdown_readiness_card.yaml",
            app / "examples/packages/dh_pve_agent_package.yaml",
            app / "examples/packages/dh_pve_agent_notification_local_package.yaml",
            app / "examples/packages/locales/ru/dh_pve_agent_notification_local_package.yaml",
            app / "systemd/digitalhouses_pve_agent.service",
            app / "uninstall.sh",
            app / "dh-pve-agent.txt",
        ],
    )

    if context.get("type") != "linux_agent":
        fail("DH PVE must remain a linux_agent")

    legacy_ui_package = app / "examples/packages/dh_pve_agent_ui_package.yaml"
    if legacy_ui_package.exists():
        fail("DH PVE HA helpers must be consolidated into dh_pve_agent_package.yaml")

    version = (app / "VERSION").read_text(encoding="utf-8").strip()
    if context.get("version") != version:
        fail(f"DH PVE release version must match VERSION ({version})")

    _require_text(
        app / "app/main.py",
        (
            "DEFAULT_TELEMETRY_STATE_FILE",
            "_telemetry_state_file(state_dir)",
            "TelemetryClient(",
            "TelemetryRunner(",
            "telemetry_runner.start()",
            "telemetry_runner.stop()",
            "--uninstall-mqtt-cleanup",
            "cleanup_mqtt(config, identity)",
        ),
        "telemetry and uninstall runtime wiring",
    )

    installer = (app / "install.sh").read_text(encoding="utf-8")
    for expected in (
        'PRODUCT_ID="digitalhouses_pve_agent"',
        'APP_NAME="${PRODUCT_ID}"',
        'SOURCE_PRODUCT_DIR="${PRODUCT_ID}"',
        'SERVICE_NAME="${PRODUCT_ID}.service"',
        'APP_DIR="/opt/digitalhouses/${PRODUCT_ID}"',
        'CONFIG_DIR="/etc/${PRODUCT_ID}"',
        'CONFIG_FILE="${CONFIG_DIR}/${PRODUCT_ID}.conf"',
        'STATE_DIR="/var/lib/${PRODUCT_ID}"',
        'TELEMETRY_STATE_DIR="/var/lib/digitalhouses/${PRODUCT_ID}"',
        'ROOT_GUIDE="/root/dh-pve-agent.txt"',
        'LEGACY_APP_NAME="dh_pve_app"',
        'LEGACY_SERVICE_NAME="${LEGACY_APP_NAME}.service"',
        'LEGACY_TOPIC_PREFIX="DigitalHouses/Global/dh_pve_app"',
        'CANONICAL_TOPIC_PREFIX="DigitalHouses/Global/digitalhouses_pve_agent"',
        'INSTALL_MODE="${DIGITALHOUSES_INSTALL_MODE:-production}"',
        'SOURCE_REF="${DIGITALHOUSES_SOURCE_REF:-}"',
        'EXPECTED_SOURCE_REF="${PRODUCT_ID}-v${SOURCE_VERSION}"',
        "--migration-mqtt-cleanup",
        'PREPARED_CONFIG="${tmp_dir}/native.conf"',
        "--non-interactive",
        "--mqtt-password-stdin",
        '-m app.install_config',
        'install -o root -g root -m 0750 "${APP_DIR}/bin/dh-pve-agent" /usr/local/bin/dh-pve-agent',
        'mv -fT -- "${guide_tmp}" "${ROOT_GUIDE}"',
        "nano /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf",
        "--check-config",
        'chmod 0755 "${APP_DIR}/uninstall.sh"',
        'cat "${APP_DIR}/dh-pve-agent.txt"',
    ):
        if expected not in installer:
            fail(f"DH PVE installer contract changed: {expected}")

    for forbidden in (
        "digitalhouses-proxmox-mqtt.sh",
        "/etc/cron.d/digitalhouses-proxmox-mqtt",
    ):
        if forbidden in installer:
            fail(f"DH PVE installer must not touch obsolete pre-product migration artifacts: {forbidden}")

    for forbidden in (
        "canonical_clean_reinstall",
        "--uninstall-mqtt-cleanup",
    ):
        if forbidden in installer:
            fail(f"DH PVE canonical MQTT cleanup must remain uninstall-only: {forbidden}")
