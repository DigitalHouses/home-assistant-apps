from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_systemd_unit_uses_canonical_paths_and_root_is_documented():
    text = (ROOT / "systemd" / "digitalhouses_pve_agent.service").read_text()
    assert "User=root" in text
    assert "SMART" in text
    assert "WorkingDirectory=/opt/digitalhouses/digitalhouses_pve_agent" in text
    assert (
        "ExecStart=/opt/digitalhouses/digitalhouses_pve_agent/.venv/bin/python "
        "-m app.main --config /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf "
        "--state-dir /var/lib/digitalhouses_pve_agent"
    ) in text
    assert "Restart=on-failure" in text


def test_installer_preserves_config_and_migrates_legacy_runtime():
    text = (ROOT / "install.sh").read_text()
    assert 'PRODUCT_ID="digitalhouses_pve_agent"' in text
    assert 'APP_DIR="/opt/digitalhouses/${PRODUCT_ID}"' in text
    assert 'CONFIG_DIR="/etc/${PRODUCT_ID}"' in text
    assert 'SERVICE_NAME="${PRODUCT_ID}.service"' in text
    assert 'TELEMETRY_STATE_DIR="/var/lib/digitalhouses/${PRODUCT_ID}"' in text
    assert 'CONFIG_FILE="${CONFIG_DIR}/${PRODUCT_ID}.conf"' in text
    assert 'STATE_DIR="/var/lib/${PRODUCT_ID}"' in text
    assert 'LEGACY_SERVICE_NAME="${LEGACY_APP_NAME}.service"' in text
    assert 'LEGACY_APP_NAME="dh_pve_app"' in text
    assert 'LEGACY_TOPIC_PREFIX="DigitalHouses/Global/dh_pve_app"' in text
    assert 'CANONICAL_TOPIC_PREFIX="DigitalHouses/Global/digitalhouses_pve_agent"' in text
    assert 'PREPARED_CONFIG="${tmp_dir}/native.conf"' in text
    assert 'cp -p "${CONFIG_FILE}" "${PREPARED_CONFIG}"' in text
    assert "--migration-mqtt-cleanup" in text
    assert "--uninstall-mqtt-cleanup" not in text
    assert "canonical_clean_reinstall" not in text
    assert "nano /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf" in text
    assert "/etc/machine-id" in text
    for token in (
        "digitalhouses-proxmox-mqtt.sh",
        "/etc/cron.d/digitalhouses-proxmox-mqtt",
        "crontab -r",
    ):
        assert token not in text



def test_installer_uses_canonical_product_identity_and_explicit_legacy_bridge():
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert 'PRODUCT_ID="digitalhouses_pve_agent"' in text
    assert 'APP_NAME="${PRODUCT_ID}"' in text
    assert 'SOURCE_PRODUCT_DIR="${PRODUCT_ID}"' in text
    assert 'SOURCE_APP="${tmp_dir}/repo/${SOURCE_PRODUCT_DIR}"' in text
    assert 'INSTALL_MODE="${DIGITALHOUSES_INSTALL_MODE:-production}"' in text
    assert 'SOURCE_REF="${DIGITALHOUSES_SOURCE_REF:-}"' in text
    assert 'install -o root -g root -m 0750 "${APP_DIR}/bin/dh-pve-agent" /usr/local/bin/dh-pve-agent' in text

def test_installer_does_not_echo_mqtt_password_after_entry():
    text = (ROOT / "install.sh").read_text()
    assert 'CONFIG_SETTINGS+=("mqtt_password=-")' in text
    assert 'mqtt_password="' not in text
    assert 'echo "${mqtt_password}"' not in text


def test_installer_validates_proxmox_and_configuration_before_service_restart():
    text = (ROOT / "install.sh").read_text()
    assert "command -v pveversion" in text
    check_pos = text.index("--check-config")
    restart_pos = text.index('systemctl restart "${SERVICE_NAME}"')
    assert check_pos < restart_pos


def test_installer_restores_uninstaller_executable_mode():
    installer_text = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert 'chmod 0755 "${APP_DIR}/uninstall.sh"' in installer_text


def test_static_policy_helper_is_directly_executable_and_installer_restores_mode():
    helper = ROOT / "bin" / "digitalhouses-pve-agent-ups-policy-cmd"
    helper_text = helper.read_text(encoding="utf-8")
    installer_text = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert helper.is_file()
    assert helper.stat().st_mode & 0o111
    assert helper_text.startswith("#!/")
    assert 'chmod 0755 "${APP_DIR}/bin/digitalhouses-pve-agent-ups-policy-cmd"' in installer_text


def test_installer_deploys_root_quick_reference_with_build_metadata():
    guide = ROOT / "dh-pve-agent.txt"
    installer_text = (ROOT / "install.sh").read_text(encoding="utf-8")

    assert guide.is_file()
    guide_text = guide.read_text(encoding="utf-8")
    assert not any("\u0400" <= char <= "\u04ff" for char in guide_text)
    assert "DIGITALHOUSES PVE AGENT" in installer_text
    for token in (
        "INSTALL / REINSTALL",
        "MANAGEMENT",
        "systemctl status digitalhouses_pve_agent",
        "/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf",
    ):
        assert token in guide_text

    assert 'ROOT_GUIDE="/root/dh-pve-agent.txt"' in installer_text
    assert 'cat "${APP_DIR}/dh-pve-agent.txt"' in installer_text
    assert 'mv -fT -- "${guide_tmp}" "${ROOT_GUIDE}"' in installer_text
    assert "main/digitalhouses_pve_agent/install.sh" in guide_text
    assert "TAG=digitalhouses_pve_agent-v" not in guide_text
    assert "Version : %s" in installer_text
    assert "Source  : %s" in installer_text
    assert "Commit  : %s" in installer_text


def test_english_guide_matches_shared_section_order_and_has_no_secrets():
    text = (ROOT / "dh-pve-agent.txt").read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line in {
        "MANAGEMENT", "INSTALL / REINSTALL", "AUTO UPDATE", "CONFIGURATION",
        "TELEMETRY", "DIAGNOSTICS", "PATHS", "DOCUMENTATION"}]
    assert headings == ["MANAGEMENT", "INSTALL / REINSTALL", "AUTO UPDATE",
                        "CONFIGURATION", "TELEMETRY", "DIAGNOSTICS", "PATHS", "DOCUMENTATION"]
    assert not (ROOT / "digitalhouses_pve_agent.txt").exists()
    assert "cat /etc/" not in text
    assert "192.168.11." not in text
    assert "--purge" not in text
    assert "DIGITALHOUSES_INSTALL_MODE=development" not in text
    assert "https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_pve_agent" in text
    assert "set mqtt_password=" not in text
    assert len(text.splitlines()) <= 60
    assert text.isascii()


def test_rendered_guide_includes_verified_build_metadata(tmp_path):
    import subprocess
    installer = (ROOT / "install.sh").read_text()
    block = installer.split('# Render the verified installed build metadata and atomically publish the guide.\n', 1)[1].split('\necho\necho "DigitalHouses PVE Agent', 1)[0]
    block = block.replace('/root/.dh-pve-agent-guide.XXXXXX', str(tmp_path / '.guide.XXXXXX'))
    block = block.replace('chown root:root "${guide_tmp}"', ':')
    out = tmp_path / "dh-pve-agent.txt"
    env = dict(APP_DIR=str(ROOT), ROOT_GUIDE=str(out), VERSION="0.6.0",
               SOURCE_REF="digitalhouses_pve_agent-v0.6.0", SOURCE_SHA="a"*40)
    import os
    subprocess.run(["bash", "-euc", block], env={**os.environ, **env}, check=True)
    text = out.read_text()
    assert text.startswith("DIGITALHOUSES PVE AGENT\n======================\nVersion : 0.6.0\nSource  : digitalhouses_pve_agent-v0.6.0\nCommit  : " + "a"*40 + "\n\n")
    assert text.endswith((ROOT / "dh-pve-agent.txt").read_text())
    assert out.stat().st_mode & 0o777 == 0o600
