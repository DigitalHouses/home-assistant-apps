from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_required_root_files_exist():
    required = [
        "digitalhouses.app",
        "VERSION",
        "CHANGELOG.md",
        "requirements.txt",
        "app/__init__.py",
        "examples/digitalhouses_pve_agent.conf.example",
    ]
    missing = [name for name in required if not (ROOT / name).is_file()]
    assert not missing, f"missing required files: {missing}"


def test_public_identity_contract():
    assert (ROOT / "digitalhouses.app").read_text().strip() == "type = linux_agent"
    version = (ROOT / "VERSION").read_text().strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version)
