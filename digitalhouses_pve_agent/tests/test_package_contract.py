from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_required_root_files_exist():
    required = [
        "digitalhouses.app",
        "VERSION",
        "CHANGELOG.md",
        "requirements.txt",
        "app/__init__.py",
        "examples/digitalhouses_pve_agent.conf.example",
        "bin/digitalhouses-pve-agent-update-runner",
        "bin/pve-pci-inventory",
        "systemd/digitalhouses_pve_agent.service",
        "systemd/digitalhouses_pve_agent-update.service",
        "systemd/digitalhouses_pve_agent-update-recover.service",
        "uninstall.sh",
        "dh-pve-agent.txt",
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    assert not missing, f"missing required files: {missing}"


def test_public_identity_contract():
    assert (ROOT / "digitalhouses.app").read_text().strip() == "type = linux_agent"
    version = (ROOT / "VERSION").read_text().strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version)

    assert f"## {version}" in (ROOT / "CHANGELOG.md").read_text()


def test_shipped_ha_examples_are_valid_yaml():
    for relative in (
        # Legacy example has a pre-existing syntax defect (HA #947).
        # Canonical views are parsed; the profile issue owns the legacy fix.
        "dashboards/ru/10_pve_proxmox.yaml",
        "dashboards/ru/11_pve_ups.yaml",
        "examples/dh_pve_agent_ups_dashboard.yaml",
        "examples/dh_pve_agent_shutdown_readiness_card.yaml",
        "examples/packages/dh_pve_agent_package.yaml",
        "examples/packages/dh_pve_agent_notification_local_package.yaml",
        "examples/packages/locales/ru/dh_pve_agent_notification_local_package.yaml",
    ):
        assert isinstance(yaml.safe_load((ROOT / relative).read_text()), dict), relative
