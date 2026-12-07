from pathlib import Path
import re

import pytest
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


# Exercise each shipped YAML independently, including newly added examples,
# both view locales, nested previews and packages. No historical exceptions.
SHIPPED_YAML = sorted(
    path.relative_to(ROOT)
    for directory in ("dashboards", "examples", "packages")
    for path in (ROOT / directory).rglob("*")
    if path.is_file() and path.suffix in {".yaml", ".yml"}
)


@pytest.mark.parametrize("relative", SHIPPED_YAML, ids=str)
def test_shipped_ha_examples_are_valid_yaml(relative):
    assert isinstance(yaml.safe_load((ROOT / relative).read_text(encoding="utf-8")), dict)
