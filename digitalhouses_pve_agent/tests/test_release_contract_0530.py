from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "digitalhouses_pve_agent"
VALIDATOR = ROOT / "scripts" / "validators" / "products" / "pve_agent.py"


def test_0530_release_is_recorded():
    changelog = (APP / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.5.30" in changelog
    assert "controlled legacy-to-canonical runtime migration" in changelog


def test_0530_home_assistant_package_layout():
    packages = APP / "examples" / "packages"
    base = packages / "dh_pve_agent_package.yaml"
    en = packages / "dh_pve_agent_notification_local_package.yaml"
    ru = packages / "locales" / "ru" / "dh_pve_agent_notification_local_package.yaml"

    assert base.is_file()
    assert en.is_file()
    assert ru.is_file()

    assert not (packages / "dh_pve_agent_notification_package.yaml").exists()
    assert not (
        packages / "locales" / "ru" / "dh_pve_agent_notification_package.yaml"
    ).exists()
    assert not (packages / "dh_pve_agent_ui_package.yaml").exists()

    for notification in (en, ru):
        text = notification.read_text(encoding="utf-8")
        assert "trigger: event.received" in text
        assert "condition: trigger" in text
        assert "trigger.to_state.attributes" in text
        assert "event: dh_pve_agent_notification" not in text
        assert "notification_schema_version" not in text
        assert "contract_error" not in text


def test_0530_operational_guide_contract():
    guide = (APP / "dh-pve-agent.txt").read_text(encoding="utf-8")
    for required in (
        "INSTALL / REINSTALL",
        "MANAGEMENT",
        "systemctl status digitalhouses_pve_agent",
        "/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf",
    ):
        assert required in guide


def test_0530_installer_uses_canonical_source_and_legacy_runtime_identity():
    installer = (APP / "install.sh").read_text(encoding="utf-8")

    assert 'PRODUCT_ID="digitalhouses_pve_agent"' in installer
    assert 'SOURCE_PRODUCT_DIR="${PRODUCT_ID}"' in installer
    assert 'APP_NAME="${PRODUCT_ID}"' in installer
    assert 'SOURCE_APP="${tmp_dir}/repo/${SOURCE_PRODUCT_DIR}"' in installer
    assert 'APP_DIR="/opt/digitalhouses/${PRODUCT_ID}"' in installer
    assert 'LEGACY_APP_NAME="dh_pve_app"' in installer
