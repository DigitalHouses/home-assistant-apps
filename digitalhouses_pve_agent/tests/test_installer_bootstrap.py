from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install.sh"


def _installer_text() -> str:
    return INSTALLER.read_text(encoding="utf-8")


def test_installer_checks_python3_venv_package_not_only_venv_help():
    text = _installer_text()

    assert 'dpkg-query' in text
    assert 'python3-venv' in text
    assert 'python3 -m venv --help >/dev/null 2>&1 || need_apt=1' not in text


def test_installer_repairs_existing_venv_when_pip_is_missing():
    text = _installer_text()

    assert '"${APP_DIR}/.venv/bin/python" -m pip --version' in text
    assert 'python3 -m venv --clear "${APP_DIR}/.venv"' in text


def test_installer_uses_codeload_for_exact_commit_without_git_clone():
    text = _installer_text()

    assert '[[ "${ARCHIVE_REF}" =~ ^[0-9a-fA-F]{40}$ ]]' in text
    assert 'https://codeload.github.com/DigitalHouses/home-assistant-apps/tar.gz/${ARCHIVE_REF}' in text
    assert 'tar -xzf "${archive}" --strip-components=1 -C "${tmp_dir}/repo"' in text
    assert 'SOURCE_SHA="${ARCHIVE_REF}"' in text

def test_installer_prepares_native_configuration_before_services():
    text = _installer_text()
    assert '-m app.install_config' in text
    assert text.index('-m app.install_config') < text.index('systemctl stop')
    assert '--commit "${PREPARED_CONFIG}" "${CONFIG_FILE}"' in text


def test_installer_uses_native_port_validation():
    from app.config import ConfigError
    from app.install_config import prepare
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'config'
        path.write_text('[mqtt]\nhost=broker\n')
        for port in ('0', '65536', 'text'):
            try:
                prepare(path, ['mqtt_port=' + port], non_interactive=True)
            except ConfigError:
                pass
            else:
                raise AssertionError('invalid port accepted')
        assert path.read_text() == '[mqtt]\nhost=broker\n'

import io
import json
import sys
from unittest.mock import patch

import pytest


def resolve_fixture(tmp_path, pages, *, installed=None):
    source = _installer_text().split("<<'PYRELEASE'\n", 1)[1].split("\nPYRELEASE", 1)[0]
    path = tmp_path / "VERSION"
    if installed is not None:
        path.write_text(installed)
    replies = [io.BytesIO(json.dumps(page).encode()) for page in pages]
    with patch.object(sys, "argv", ["resolver", "digitalhouses_pve_agent", str(path)]), patch("urllib.request.urlopen", side_effect=replies) as opener:
        exec(compile(source, "embedded-install-resolver", "exec"), {})
        return opener.call_count


def release(tag, **changes):
    return dict(tag_name=tag, draft=False, prerelease=False, published_at="2026-11-30") | changes


def test_embedded_resolver_product_pagination_semver(tmp_path, capsys):
    a = release("digitalhouses_pve_agent-v0.5.99")
    filler = release("digitalhouses_plex_agent-v99.0.0")
    pages = [[a] + [filler] * 99, [
        release("digitalhouses_pve_agent-v0.5.110"),
        release("digitalhouses_pve_agent-v9.0.0", draft=True),
        release("digitalhouses_pve_agent-v8.0.0", prerelease=True),
        release("digitalhouses_pve_agent-v7.0.0", published_at=None),
        release("digitalhouses_pve_agent-v6.0.0-rc.1"),
        filler]]
    assert resolve_fixture(tmp_path, pages) == 2
    assert capsys.readouterr().out.strip() == "digitalhouses_pve_agent-v0.5.110"


@pytest.mark.parametrize("pages,installed", [
    ([[]], None),
    ([[release("digitalhouses_pve_agent-v0.5.109", prerelease=True)]], None),
    ([[release("digitalhouses_pve_agent-v0.5.109")]], "0.5.110"),
    ([{"message": "rate limit"}], None),
])
def test_embedded_resolver_fails_closed(tmp_path, capsys, pages, installed):
    with pytest.raises(SystemExit) as e:
        resolve_fixture(tmp_path, pages, installed=installed)
    assert e.value.code == 1
    result = capsys.readouterr()
    assert not result.out and "ERROR:" in result.err


def test_resolver_passes_arguments_to_pinned_installer():
    text = _installer_text()
    assert 'INSTALL_ARGS=("$@")' in text
    assert 'bash "${bootstrap_dir}/install.sh" "${INSTALL_ARGS[@]}"' in text
    assert 'https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/refs/tags/${SOURCE_REF}/${SOURCE_PRODUCT_DIR}/install.sh' in text

def test_bootstrap_forwards_arguments_and_protected_stdin(tmp_path):
    import subprocess
    text = _installer_text()
    block = text[text.index('case "${INSTALL_MODE}" in'):text.index('# Product Telemetry Policy 3: consent')]
    runner = tmp_path / "bootstrap.sh"
    runner.write_text("""set -euo pipefail
PRODUCT_ID=digitalhouses_pve_agent
SOURCE_PRODUCT_DIR=$PRODUCT_ID
APP_DIR=/nonexistent
STATE_DIR=/nonexistent
CONFIG_FILE=/nonexistent/config
UNIT_FILE=/nonexistent/unit
SOURCE_REF=""
INSTALL_MODE=production
INSTALL_ARGS=("$@")
python3() { cat >/dev/null; printf '%s\n' digitalhouses_pve_agent-v0.5.110; }
curl() {
    local output=""
    while [[ $# -gt 0 ]]; do
        if [[ "$1" == "-o" ]]; then output="$2"; shift; fi
        shift
    done
    cat > "$output" <<'PINNED'
#!/usr/bin/env bash
set -euo pipefail
printf 'REF=%s\n' "$DIGITALHOUSES_SOURCE_REF"
printf 'ARG=%s\n' "$@"
IFS= read -r secret
[[ "$secret" == 'test-protected-stdin' ]] && echo STDIN_OK
PINNED
}
""" + block)
    result = subprocess.run(["bash", str(runner), "--non-interactive", "--set", "mqtt_host=broker", "--mqtt-password-stdin"],
                            input="test-protected-stdin\n", text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "Latest stable release: digitalhouses_pve_agent-v0.5.110",
        "REF=digitalhouses_pve_agent-v0.5.110",
        "ARG=--non-interactive", "ARG=--set", "ARG=mqtt_host=broker",
        "ARG=--mqtt-password-stdin", "STDIN_OK"]
    assert 'test-protected-stdin' not in result.stdout


def test_existing_install_uses_target_release_runner_not_old_installed_worker(tmp_path):
    import subprocess
    text = _installer_text()
    block = text[text.index('case "${INSTALL_MODE}" in'):text.index('# Product Telemetry Policy 3: consent')]
    app = tmp_path / "existing"
    app.mkdir()
    (app / "VERSION").write_text("0.5.107\n")
    config = tmp_path / "config"
    config.write_text("existing")
    unit = tmp_path / "unit"
    unit.write_text("existing")
    script = tmp_path / "bootstrap.sh"
    script.write_text(f"""set -euo pipefail
PRODUCT_ID=digitalhouses_pve_agent
SOURCE_PRODUCT_DIR=$PRODUCT_ID
APP_DIR={app}
STATE_DIR={tmp_path / 'state'}
CONFIG_FILE={config}
UNIT_FILE={unit}
SOURCE_REF=""
INSTALL_MODE=production
INSTALL_ARGS=("$@")
""" + r'''
python3() {
    if [[ "$1" == "-" ]]; then
        cat >/dev/null
        printf '%s\n' digitalhouses_pve_agent-v0.6.0
    else
        printf 'TARGET_RUNNER=%s\n' "$(basename "$1")"
        shift
        printf 'ARG=%s\n' "$@"
        IFS= read -r protected
        [[ "$protected" == "fixture" ]] && echo STDIN_OK
    fi
}
curl() {
    local output=""
    while [[ $# -gt 0 ]]; do
        if [[ "$1" == "-o" ]]; then output="$2"; shift; fi
        shift
    done
    printf '#!/usr/bin/env bash\n' > "$output"
}
''' + block)
    result = subprocess.run(["bash", str(script), "--non-interactive", "--mqtt-password-stdin"],
                            input="fixture\n", text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert "TARGET_RUNNER=update-runner" in result.stdout
    assert "ARG=--manual" in result.stdout
    assert "ARG=digitalhouses_pve_agent-v0.6.0" in result.stdout
    assert "ARG=--mqtt-password-stdin" in result.stdout
    assert "STDIN_OK" in result.stdout
    assert config.read_text() == "existing"


@pytest.mark.parametrize("mode,ref,version,expected", [
    ("production", "digitalhouses_pve_agent-v0.7.3", "0.7.3", 0),
    ("production", "digitalhouses_pve_agent-v0.7.2", "0.7.3", 1),
    ("production", "digitalhouses_pbs_agent-v0.7.3", "0.7.3", 1),
    ("production", "digitalhouses_pve_agent-v0.7.3", "", 1),
    ("development", "a" * 40, "0.7.3", 0),
])
def test_release_source_version_matches_requested_tag(tmp_path, mode, ref, version, expected):
    # Execute only the read-only source validation block, not the installer.
    import subprocess
    source = _installer_text()
    block = source[source.index('SOURCE_VERSION="$(tr'):source.index('# Preflight before replacing')]
    (tmp_path / "VERSION").write_text(version)
    result = subprocess.run(["bash", "-euc", block], env={
        "PATH": "/usr/bin:/bin", "SOURCE_APP": str(tmp_path),
        "PRODUCT_ID": "digitalhouses_pve_agent", "INSTALL_MODE": mode,
        "SOURCE_REF": ref, "SOURCE_SHA": "a" * 40,
    }, capture_output=True, text=True, timeout=5)
    assert result.returncode == expected, result.stdout + result.stderr
    assert ("Release source selected:" in result.stdout) == (expected == 0)
