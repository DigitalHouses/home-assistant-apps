"""Installer flow tests with an actual controlling PTY and private scratch paths."""
from pathlib import Path
import shlex
import subprocess
import sys
from unittest.mock import Mock, patch

import pytest

from app import install_config
from app.auto_update import AutoUpdatePreference

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "install.sh").read_text()
YES_NO = SOURCE[SOURCE.index("ask_yes_no() {"):SOURCE.index("telemetry_notice() {")]
CHOICE = SOURCE[SOURCE.index("# First-install auto-update preference:"):SOURCE.index("need_apt=0")]


def run_choice(tmp_path, *, input_text=None, explicit="", existing=False, saved=False, legacy=False):
    config = tmp_path / "config"
    old = tmp_path / "legacy"
    state = tmp_path / "state"
    old_state = tmp_path / "legacy-state"
    if existing:
        config.touch()
    if legacy:
        old.touch()
    if saved:
        AutoUpdatePreference(old_state if legacy else state).set(False)
    script = tmp_path / "choice.sh"
    script.write_text("set -euo pipefail\n" + "\n".join(
        f"{k}={shlex.quote(str(v))}" for k, v in {
            "CONFIG_FILE": config, "LEGACY_CONFIG_FILE": old, "STATE_DIR": state,
            "LEGACY_STATE_DIR": old_state, "SOURCE_APP": ROOT,
            "AUTO_UPDATE_MODE": explicit, "NON_INTERACTIVE": int(input_text is None),
        }.items()
    ) + "\n" + YES_NO + CHOICE + '\nprintf "CHOICE=%s\\n" "$AUTO_UPDATE_CHOICE"\n')
    command = ["bash", str(script)]
    if input_text is not None:
        command = ["script", "-qefc", shlex.join(command), "/dev/null"]
    return subprocess.run(command, input=input_text or "", capture_output=True, text=True,
                          start_new_session=True, timeout=10)


@pytest.mark.parametrize("reply, expected", [("\n", "on"), ("y\n", "on"), ("n\n", "off"),
                                           ("bad\nno\n", "off")])
def test_interactive_auto_update_choice(tmp_path, reply, expected):
    result = run_choice(tmp_path, input_text=reply + "y\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Enable automatic updates? [Y/n]" in result.stdout
    assert f"CHOICE={expected}" in result.stdout
    assert not (tmp_path / "state").exists()


@pytest.mark.parametrize("explicit, expected", [("", "on"), ("on", "on"), ("off", "off")])
def test_noninteractive_choice(tmp_path, explicit, expected):
    result = run_choice(tmp_path, explicit=explicit)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Enable automatic updates?" not in result.stdout
    assert f"CHOICE={expected}" in result.stdout


@pytest.mark.parametrize("existing, legacy", [(True, False), (False, True), (False, False)])
def test_preserve_existing_or_interrupted_preference(tmp_path, existing, legacy):
    result = run_choice(tmp_path, explicit="off", existing=existing, legacy=legacy, saved=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CHOICE=\n" in result.stdout
    assert not AutoUpdatePreference(tmp_path / ("legacy-state" if legacy else "state")).enabled()


def test_reject_explicit_change_of_existing_preference(tmp_path):
    result = run_choice(tmp_path, explicit="on", existing=True, saved=True)
    assert result.returncode == 2
    assert "existing auto-update preference is preserved" in result.stderr
    assert not AutoUpdatePreference(tmp_path / "state").enabled()


def test_cancel_after_choice_does_not_persist(tmp_path):
    result = run_choice(tmp_path, input_text="n\nn\n")
    assert result.returncode == 21
    assert not (tmp_path / "state").exists()
    assert "CHOICE=" not in result.stdout


def test_no_prompt_on_update_preserves_default(tmp_path):
    result = run_choice(tmp_path, input_text="y\n", existing=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Enable automatic updates?" not in result.stdout
    assert "Update DigitalHouses PVE Agent?" in result.stdout
    assert not (tmp_path / "state").exists()


def test_all_initial_questions_precede_package_install_and_persist_before_start():
    assert SOURCE.index("-m app.install_config") < SOURCE.index("apt-get update")
    assert SOURCE.index("--mqtt-probe") < SOURCE.index("apt-get update")
    assert SOURCE.index("Enable automatic updates?") < SOURCE.index("apt-get update")
    assert SOURCE.index("Install DigitalHouses PVE Agent?") < SOURCE.index("apt-get update")
    assert SOURCE.index("AutoUpdatePreference(Path(sys.argv[1])).set") < SOURCE.index('systemctl restart "${SERVICE_NAME}"')


@pytest.mark.parametrize("rejected", [False, True])
def test_mqtt_probe_checks_connack_without_publishing(tmp_path, rejected):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=broker\nusername=user\npassword=hidden\n")
    client = Mock()
    client.loop.side_effect = lambda **kw: (client.on_connect(
        client, None, None, type("Reason", (), {"is_failure": rejected})(), None), 0)[1]
    with patch("paho.mqtt.client.Client", return_value=client):
        assert install_config.mqtt_probe(path) is (not rejected)
    client.username_pw_set.assert_called_once_with("user", "hidden")
    client.connect.assert_called_once_with("broker", 1883, 60)
    client.disconnect.assert_called_once()
    client.publish.assert_not_called()
    client.subscribe.assert_not_called()
    client.will_set.assert_not_called()


def test_mqtt_probe_offline(tmp_path):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=broker\n")
    client = Mock()
    client.connect.side_effect = ConnectionRefusedError
    with patch("paho.mqtt.client.Client", return_value=client):
        assert install_config.mqtt_probe(path) is False
    client.disconnect.assert_called_once()


def test_final_report_only_uses_current_verified_evidence(tmp_path, capsys):
    import app.cli
    import app.runtime_status
    AutoUpdatePreference(tmp_path).set(False)
    good = {"version": "0.7.1", "commit": "a"*40,
            "mqtt": {"state": "CONNECTED", "last_ack": "now", "publication_state": "acknowledged"}}
    with patch.object(app.cli, "service_info", return_value={"ActiveState": "active"}), \
         patch.object(app.runtime_status, "read_status", return_value=(good, True)):
        install_config.report_runtime(tmp_path, "0.7.1", "a"*40)
    assert capsys.readouterr().out.splitlines() == [
        "Service: RUNNING", "MQTT: CONNECTED", "MQTT publication: ACKNOWLEDGED", "Auto-update: DISABLED"]
    with patch.object(app.cli, "service_info", return_value={"ActiveState": "inactive"}):
        install_config.report_runtime(tmp_path, "0.7.1", "a"*40)
    assert capsys.readouterr().out.splitlines() == [
        "Service: INACTIVE", "MQTT: NOT VERIFIED", "MQTT publication: NOT VERIFIED", "Auto-update: DISABLED"]


def test_installer_persists_explicit_off_before_service_start(tmp_path):
    app_dir = tmp_path / "app"
    interpreter = app_dir / ".venv/bin/python"
    interpreter.parent.mkdir(parents=True)
    interpreter.symlink_to(sys.executable)
    (app_dir / "app").symlink_to(ROOT / "app", target_is_directory=True)
    state = tmp_path / "state"
    start = SOURCE.index('if [[ -n "${AUTO_UPDATE_CHOICE}" ]]; then')
    end = SOURCE.index("\nfi", start) + len("\nfi")
    block = SOURCE[start:end]
    env = {
        "APP_DIR": str(app_dir), "STATE_DIR": str(state), "AUTO_UPDATE_CHOICE": "off",
    }
    result = subprocess.run(["bash", "-eu", "-c", block], env=env,
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert not AutoUpdatePreference(state).enabled()

def run_broker_flow(tmp_path, response, *, non_interactive=False, succeed_after=1):
    # Run the real shell decision block, substituting only network and edit I/O.
    config = tmp_path / "config"
    config.write_text("[mqtt]\nhost=fixture-broker\nport=1884\nusername=fixture-user\npassword=secret-fixture\n")
    block = SOURCE[SOURCE.index("# Broker login before system changes"):SOURCE.index("# First-install auto-update preference:")]
    script = tmp_path / "probe.sh"
    assignments = {
        "CONFIG_FILE": tmp_path / "absent", "LEGACY_CONFIG_FILE": tmp_path / "legacy",
        "SOURCE_APP": ROOT, "PREPARED_CONFIG": config, "APP_DIR": tmp_path,
        "tmp_dir": tmp_path, "NON_INTERACTIVE": int(non_interactive), "succeed_after": succeed_after,
    }
    script.write_text("set -euo pipefail\n" + "\n".join(
        f"{k}={shlex.quote(str(v))}" for k, v in assignments.items()
    ) + "\n" + """
probe_count=0
python3() {
    if [[ "$1" == -c && "$2" == 'from paho.mqtt.client import CallbackAPIVersion' ]]; then
        return 0
    elif [[ "$1" == -m && "$3" == --edit-mqtt ]]; then
        printf 'EDIT_ALLOWED\\n'
        sed -i 's/fixture-broker/edited-broker/' "$4"
        return 0
    fi
    command python3 "$@"
}
timeout() {
    ((probe_count+=1))
    printf 'PROBE_ALLOWED %s\\n' "$probe_count"
    [[ "$probe_count" -ge "$succeed_after" ]]
}
""" + block + "\nprintf 'FINISHED\\n'\n")
    command = ["bash", str(script)]
    if not non_interactive:
        command = ["script", "-qefc", shlex.join(command), "/dev/null"]
    return subprocess.run(command, input=response, capture_output=True, text=True,
                          start_new_session=True, timeout=10)


@pytest.mark.parametrize("reply, expected", [("q\n", 21), ("n\n", 21), ("no\n", 21), ("bad\n\ny\n", 0)])
def test_mqtt_destination_confirmed_before_any_probe(tmp_path, reply, expected):
    result = run_broker_flow(tmp_path, reply)
    assert result.returncode == expected, result.stdout + result.stderr
    assert "fixture-broker" in result.stdout and "1884" in result.stdout
    assert "secret-fixture" not in result.stdout
    assert ("PROBE_ALLOWED" in result.stdout) == (expected == 0)


def test_edit_destination_before_first_probe(tmp_path):
    result = run_broker_flow(tmp_path, "e\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.index("EDIT_ALLOWED") < result.stdout.index("edited-broker") < result.stdout.index("PROBE_ALLOWED")


@pytest.mark.parametrize("answer, expected, probes, edits", [
    ("bad\n\nr\n", 0, 2, 0), ("e\ny\n", 0, 2, 1),
    ("c\n", 0, 1, 0), ("q\n", 21, 1, 0),
])
def test_failed_mqtt_probe_choices(tmp_path, answer, expected, probes, edits):
    result = run_broker_flow(tmp_path, "y\n" + answer, succeed_after=2)
    assert result.returncode == expected, result.stdout + result.stderr
    assert result.stdout.count("PROBE_ALLOWED") == probes
    assert result.stdout.count("EDIT_ALLOWED") == edits
    assert "secret-fixture" not in result.stdout
    if edits:
        assert result.stdout.index("edited-broker") < result.stdout.rindex("PROBE_ALLOWED")


def test_noninteractive_failed_probe_does_not_prompt(tmp_path):
    result = run_broker_flow(tmp_path, "", non_interactive=True, succeed_after=2)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PROBE_ALLOWED 1" in result.stdout
    assert "Edit MQTT settings" not in result.stdout
    assert "FINISHED" in result.stdout


def test_invalid_install_confirmation_retries(tmp_path):
    result = run_choice(tmp_path, input_text="n\ninvalid\ny\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Install DigitalHouses PVE Agent?") == 2
    assert "CHOICE=off" in result.stdout


def test_same_version_dev_commit_is_not_stable_current(tmp_path):
    import app.cli
    import app.runtime_status
    from app.config import POLICY3_ACCEPTANCE
    from types import SimpleNamespace
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=broker\n[telemetry]\nenabled=true\n" + POLICY3_ACCEPTANCE + "\n")
    local = "b"*40
    with patch.object(app.runtime_status, "load_build_info", return_value=SimpleNamespace(version="0.7.2", commit=local)), \
         patch.object(app.runtime_status, "read_status", return_value=({"version":"0.7.2","commit":local},True)), \
         patch.object(app.cli, "service_info", return_value={}):
        assert not install_config.current_installation(path, "0.7.2", "a"*40)
        assert install_config.current_installation(path, "0.7.2", local)


def test_invalid_update_confirmation_retries(tmp_path):
    result = run_choice(tmp_path, input_text="invalid\ny\n", existing=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Update DigitalHouses PVE Agent?") == 2
    assert "Enable automatic updates?" not in result.stdout
