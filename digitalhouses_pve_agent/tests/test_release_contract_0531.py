from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "digitalhouses_pve_agent"
VALIDATOR = ROOT / "scripts" / "validators" / "products" / "pve_agent.py"


def test_0531_release_is_recorded():
    changelog = (APP / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.5.31" in changelog
    assert "Canonicalize Home Assistant automation aliases" in changelog


def test_0531_home_assistant_automation_aliases_are_canonical():
    packages = APP / "examples" / "packages"
    base = (packages / "dh_pve_agent_package.yaml").read_text(encoding="utf-8")
    notifications = (
        (packages / "dh_pve_agent_notification_local_package.yaml").read_text(encoding="utf-8"),
        (packages / "locales" / "ru" / "dh_pve_agent_notification_local_package.yaml").read_text(encoding="utf-8"),
    )

    for text in notifications:
        assert "alias: DH PVE Agent · Notifications" in text
        assert "alias: DH PVE · Notifications" not in text

    assert "alias: DH PVE Agent · Close UPS Trigger editor after successful Apply" in base
    assert "alias: DH PVE · Close UPS Trigger editor after successful Apply" not in base
