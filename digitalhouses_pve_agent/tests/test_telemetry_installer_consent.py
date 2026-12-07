"""Exercise the exact Bash consent block in isolation; no PVE/system mutations."""
from pathlib import Path
import shlex
import subprocess

import pytest

SOURCE = (Path(__file__).resolve().parents[1] / "install.sh").read_text()
BLOCK = SOURCE[SOURCE.index("# Product Telemetry Policy 3: consent"):SOURCE.index('tmp_dir="$(mktemp -d)"')]


def run_consent(tmp_path, *, response=None, non_interactive=False, existing=False, accepted=False, enabled=True, explicit=()):
    app = tmp_path / "app"
    app.mkdir(parents=True)
    config = tmp_path / "native.conf"
    unit = tmp_path / "agent.service"
    if existing:
        (app / "VERSION").write_text("0.5.107\n")
        config.write_text("[telemetry]\nenabled=" + str(enabled).lower() + "\n"
                          + ("# DigitalHouses Telemetry Policy 3 accepted via installer\n" if accepted else ""))
        unit.touch()
    args = " ".join(shlex.quote(s) for s in explicit)
    shell = "\n".join([
        "set -euo pipefail",
        f"NON_INTERACTIVE={int(non_interactive)}",
        f"CONFIG_FILE={shlex.quote(str(config))}",
        f"UNIT_FILE={shlex.quote(str(unit))}",
        f"APP_DIR={shlex.quote(str(app))}",
        f"LEGACY_CONFIG_FILE={shlex.quote(str(tmp_path / 'old.conf'))}",
        f"LEGACY_UNIT_FILE={shlex.quote(str(tmp_path / 'old.service'))}",
        f"LEGACY_APP_DIR={shlex.quote(str(tmp_path / 'old-app'))}",
        f"CONFIG_SETTINGS=({args})",
        BLOCK,
        'printf "RESULT=%s\\n" "$TELEMETRY_MODE"',
    ])
    script = tmp_path / "consent.sh"
    script.write_text(shell)
    command = ["bash", str(script)]
    if response is not None:
        command = ["script", "-qefc", shlex.join(command), "/dev/null"]
    return subprocess.run(command, input=response or "", text=True, capture_output=True, timeout=10,
                          start_new_session=True)


@pytest.mark.parametrize("response", ["N\n", "n\n", "\n", "yes\nn\n", "Y \nn\n"])
def test_interactive_refusal_before_changes(tmp_path, response):
    result = run_consent(tmp_path, response=response)
    assert result.returncode != 0
    assert "RESULT=" not in result.stdout
    assert "installation cancelled before changes" in result.stdout + result.stderr
    assert not (tmp_path / "native.conf").exists()


@pytest.mark.parametrize("response", ["y\n", "Y\n"])
def test_only_y_accepts(tmp_path, response):
    result = run_consent(tmp_path, response=response)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "RESULT=accept" in result.stdout


def test_unattended_fresh_and_automatic_legacy(tmp_path):
    fresh = run_consent(tmp_path / "fresh", non_interactive=True)
    assert fresh.returncode == 0 and "RESULT=accept" in fresh.stdout
    old = run_consent(tmp_path / "old", existing=True)
    assert old.returncode != 0 and "RESULT=" not in old.stdout
    assert "Existing service was not stopped" in old.stderr
    accepted = run_consent(tmp_path / "accepted", existing=True, accepted=True)
    assert accepted.returncode == 0 and "RESULT=preserve" in accepted.stdout
    disabled = run_consent(tmp_path / "disabled", existing=True, accepted=True, enabled=False)
    assert disabled.returncode != 0
    explicit = run_consent(tmp_path / "explicit", existing=True, non_interactive=True, enabled=False)
    assert explicit.returncode == 0 and "RESULT=accept" in explicit.stdout


def test_missing_terminal_and_explicit_refusal(tmp_path):
    fresh = run_consent(tmp_path / "fresh")
    assert fresh.returncode != 0 and "RESULT=" not in fresh.stdout
    refused = run_consent(tmp_path / "refused", non_interactive=True, explicit=("telemetry_enabled=false",))
    assert refused.returncode != 0 and "RESULT=" not in refused.stdout


def test_consent_precedes_mutations():
    start = SOURCE.index("# Product Telemetry Policy 3: consent")
    for operation in ("apt-get update", 'tmp_dir="$(mktemp -d)"', "systemctl stop", 'install -d -o root'):
        assert start < SOURCE.index(operation)


@pytest.mark.parametrize("response", ["garbage\ny\n", "yes\nY\n", "Y \ny\n"])
def test_invalid_telemetry_answer_retries_without_implicit_consent(tmp_path, response):
    result = run_consent(tmp_path, response=response)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("Accept telemetry Policy 3?") == 2
    assert "Please enter y or n." in result.stdout
    assert "RESULT=accept" in result.stdout
