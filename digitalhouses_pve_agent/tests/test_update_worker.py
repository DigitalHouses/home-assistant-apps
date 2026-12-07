"""Exercise the updater's backup, rollback and independent NUT preflight safely."""
import json
import runpy
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "digitalhouses-pve-agent-update-runner"


def sandbox(tmp_path):
    values = runpy.run_path(str(SCRIPT), run_name="updater_under_test")
    scope = values["rollback"].__globals__
    paths = {
        "ROOT": tmp_path / "opt" / "agent",
        "STATE": tmp_path / "var",
        "CONFIG": tmp_path / "etc" / "agent.conf",
        "UNIT": tmp_path / "etc" / "agent.service",
        "UPDATE_UNIT": tmp_path / "etc" / "update.service",
        "RECOVERY_UNIT": tmp_path / "etc" / "recover.service",
        "RUNNER": tmp_path / "bin" / "runner",
        "ROOT_GUIDE": tmp_path / "root" / "guide",
        "LEGACY_GUIDE": tmp_path / "root" / "legacy-guide",
        "BACKUP": tmp_path / "var" / "update-backup",
        "LOCK": tmp_path / "var" / "update.lock",
    }
    paths["STATE"].mkdir(parents=True, exist_ok=True)
    for name, path in paths.items():
        scope[name] = path
    scope["FILES"] = {
        "config": paths["CONFIG"], "service": paths["UNIT"],
        "update_unit": paths["UPDATE_UNIT"],
        "recovery_unit": paths["RECOVERY_UNIT"],
        "runner": paths["RUNNER"], "guide": paths["ROOT_GUIDE"],
        "legacy_guide": paths["LEGACY_GUIDE"],
    }
    return values, scope, paths


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def test_rollback_restores_original_runtime_units_config_and_guide(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    write(paths["ROOT"] / "VERSION", "0.5.46\n")
    write(paths["ROOT"] / "app" / "main.py", "old code\n")
    write(paths["CONFIG"], "secret config\n")
    write(paths["UNIT"], "old unit\n")
    write(paths["RUNNER"], "old runner\n")
    write(paths["ROOT_GUIDE"], "old guide\n")
    calls = []
    scope["run"] = lambda cmd, **kw: calls.append(cmd)
    values["backup_files"]()
    assert (paths["BACKUP"] / "pending").exists()
    write(paths["ROOT"] / "VERSION", "0.5.47\n")
    write(paths["CONFIG"], "modified config\n")
    write(paths["UNIT"], "modified unit\n")
    write(paths["UPDATE_UNIT"], "brand new unit\n")
    values["rollback"](restart=False)
    assert (paths["ROOT"] / "VERSION").read_text().strip() == "0.5.46"
    assert (paths["ROOT"] / "app" / "main.py").read_text().strip() == "old code"
    assert paths["CONFIG"].read_text().strip() == "secret config"
    assert paths["UNIT"].read_text().strip() == "old unit"
    assert paths["RUNNER"].read_text().strip() == "old runner"
    assert paths["ROOT_GUIDE"].read_text().strip() == "old guide"
    assert not paths["UPDATE_UNIT"].exists()
    assert not (paths["BACKUP"] / "pending").exists()
    assert calls == [["systemctl", "daemon-reload"]]


def test_recovery_skips_when_no_incomplete_transaction(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    assert values["recover"]() == 0
    assert not paths["BACKUP"].exists()


@pytest.mark.parametrize("raw", [
    "ups.status: OB DISCHRG\n",
    "ups.status: OL FSD\n",
    "ups.status: OL\nbattery.charger.status: discharging\n",
    "ups.status: \n",
])
def test_direct_nut_guard_blocks_unsafe_power(tmp_path, raw):
    values, scope, paths = sandbox(tmp_path)
    write(paths["STATE"] / "ups_selection.json", json.dumps({"selected_name": "ups"}))
    write(paths["CONFIG"], "[ups]\nhost = 127.0.0.1\nport = 3493\n")
    scope["run"] = lambda cmd, **kw: SimpleNamespace(stdout=raw)
    with pytest.raises(RuntimeError, match="UPS power not confirmed safe"):
        values["guard_ups"]()


def test_direct_nut_guard_allows_only_confirmed_line_power(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    write(paths["STATE"] / "ups_selection.json", json.dumps({"selected_name": "ups"}))
    write(paths["CONFIG"], "[ups]\nhost = 127.0.0.1\nport = 3493\n")
    calls = []
    def fake(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(stdout="ups.status: OL\nbattery.charger.status: charging\n")
    scope["run"] = fake
    values["guard_ups"]()
    assert calls == [["upsc", "ups@127.0.0.1:3493"]]


def test_no_selected_ups_requires_no_nut_process(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    scope["run"] = lambda cmd, **kw: pytest.fail("No NUT call for unconfigured host")
    values["guard_ups"]()


def test_updater_allows_missing_nut_for_diagnostics(tmp_path, capsys):
    values, scope, paths = sandbox(tmp_path)
    write(paths["STATE"] / "ups_selection.json", json.dumps({"selected_name": "ups"}))
    write(paths["CONFIG"], "[ups]\nhost = 192.0.2.222\nport = 3493\n")
    calls = []
    def unavailable(cmd, **kw):
        calls.append(cmd)
        raise subprocess.CalledProcessError(1, cmd, stderr="Connection refused")
    scope["run"] = unavailable
    values["guard_ups"]()
    assert calls == [["upsc", "ups@192.0.2.222:3493"]]
    assert "NUT/UPS unavailable" in capsys.readouterr().err


def test_updater_preserves_fsd_block_when_nut_is_unavailable(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    write(paths["STATE"] / "ups_selection.json", json.dumps({"selected_name": "ups"}))
    write(paths["STATE"] / "shutdown_history.json", json.dumps({"current_boot": {"fsd_at": "now"}}))
    scope["run"] = lambda *args, **kwargs: pytest.fail("NUT query must not run after FSD")
    with pytest.raises(RuntimeError, match="UPS shutdown committed"):
        values["guard_ups"]()


def setup_runtime(paths, *, consent=False):
    write(paths["ROOT"] / "VERSION", "0.5.107\n")
    write(paths["ROOT"] / "app" / "main.py", "old code\n")
    write(paths["CONFIG"], "[mqtt]\nhost=broker\n" +
          ("[telemetry]\nenabled=true\n# DigitalHouses Telemetry Policy 3 accepted via installer\n" if consent else ""))
    write(paths["UNIT"], "old unit\n")


def test_automatic_consent_block_does_not_download_backup_or_restart(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths)
    tag = "digitalhouses_pve_agent-v0.6.0"
    write(paths["STATE"] / "update_request.json", json.dumps({"tag": tag, "version": "0.6.0"}))
    scope["source_installer"] = lambda *a, **kw: pytest.fail("no installer download")
    scope["backup_files"] = lambda *a, **kw: pytest.fail("no backup")
    scope["run"] = lambda *a, **kw: pytest.fail("no restart")
    assert values["update"]() == 20
    status = json.loads((paths["STATE"] / "update_worker.json").read_text())
    assert status["state"] == "consent_required" and status["target"] == tag
    assert (paths["ROOT"] / "VERSION").read_text() == "0.5.107\n"


def test_manual_refusal_before_mutation_leaves_existing_runtime(tmp_path, monkeypatch):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths)
    original = paths["CONFIG"].read_bytes()
    scope["guard_ups"] = lambda: None
    scope["service_is_active"] = lambda: True
    calls = []
    def fake(cmd, **kw):
        calls.append(cmd)
        if cmd[:2] == ["systemctl", "is-enabled"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="enabled")
        if cmd[0] == "bash":
            return subprocess.CompletedProcess(cmd, 20)
        pytest.fail("unexpected host mutation")
    monkeypatch.setattr(subprocess, "run", fake)
    scope["backup_files"] = lambda *a, **kw: pytest.fail("no backup")
    assert values["manual_update"]("digitalhouses_pve_agent-v0.6.0", tmp_path / "install.sh", []) == 20
    assert paths["CONFIG"].read_bytes() == original
    assert not paths["BACKUP"].exists()
    assert len(calls) == 2


def test_prepared_failure_discards_backup_without_restart(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths)
    values["backup_files"](phase="prepared", was_active=True)
    scope["run"] = lambda *a, **kw: pytest.fail("no rollback/restart before mutation")
    assert values["fail_transaction"](RuntimeError("preflight denied"), "digitalhouses_pve_agent-v0.6.0") == 1
    assert not (paths["BACKUP"] / "pending").exists()
    status = json.loads((paths["STATE"] / "update_worker.json").read_text())
    assert status["state"] == "error" and status["next_attempt_at"] > 0
    assert (paths["ROOT"] / "VERSION").read_text() == "0.5.107\n"


def test_mutating_failure_restores_prior_active_service(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths)
    values["backup_files"](phase="mutating", was_active=True)
    write(paths["ROOT"] / "VERSION", "0.6.0\n")
    calls = []
    scope["run"] = lambda cmd, **kw: calls.append(cmd)
    assert values["fail_transaction"](RuntimeError("install failed"), "digitalhouses_pve_agent-v0.6.0") == 1
    assert (paths["ROOT"] / "VERSION").read_text() == "0.5.107\n"
    assert calls == [["systemctl", "stop", scope["SERVICE"]], ["systemctl", "daemon-reload"],
                     ["systemctl", "start", scope["SERVICE"]], ["systemctl", "is-active", scope["SERVICE"]]]
    assert not (paths["BACKUP"] / "pending").exists()


def test_manual_transaction_success_verifies_version_and_commit(tmp_path, monkeypatch):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths, consent=True)
    scope["guard_ups"] = lambda: None
    scope["service_is_active"] = lambda: True
    scope["run"] = lambda *a, **kw: SimpleNamespace(stdout="123")
    monkeypatch.setattr(scope["time"], "sleep", lambda _: None)
    tag = "digitalhouses_pve_agent-v0.6.0"
    def fake(cmd, **kw):
        if cmd[:2] == ["systemctl", "is-enabled"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="enabled")
        assert cmd[0] == "bash"
        env = kw["env"]
        monkeypatch.setenv("DH_UPDATE_LOCK_FD", env["DH_UPDATE_LOCK_FD"])
        monkeypatch.setenv("DIGITALHOUSES_SOURCE_REF", tag)
        assert values["begin_mutation"]() == 0
        write(paths["ROOT"] / "VERSION", "0.6.0\n")
        write(paths["ROOT"] / "BUILD_INFO", "version = 0.6.0\nsource = " + tag + "\ncommit = " + "a"*40 + "\n")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(subprocess, "run", fake)
    assert values["manual_update"](tag, tmp_path / "install.sh", []) == 0
    assert not (paths["BACKUP"] / "pending").exists()
    assert json.loads((paths["STATE"] / "update_worker.json").read_text())["state"] == "completed"


@pytest.mark.parametrize("kind", ["original", "translated", "modified", "unrelated", "symlink", "unowned"])
def test_retire_only_verified_old_product_guide(tmp_path, monkeypatch, kind):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths)
    old = paths["ROOT"]
    tag = "digitalhouses_pve_agent-v0.5.107"
    sha = "a" * 40
    metadata = f"version = 0.5.107\nsource = {tag}\ncommit = {sha}\n"
    write(old / "BUILD_INFO", metadata)
    template = "Old product guide\n"
    write(old / "digitalhouses_pve_agent.txt", template)
    title = ("DIGITALHOUSES PVE AGENT — INSTALLED BUILD" if kind == "translated"
             else "DIGITALHOUSES PVE AGENT — УСТАНОВЛЕННАЯ СБОРКА")
    content = title + "\n===================================\n" + metadata + "\n" + template
    legacy = paths["LEGACY_GUIDE"]
    if kind == "symlink":
        target = tmp_path / "user-file"
        write(target, content)
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.symlink_to(target)
        values["retire_owned_legacy_guide"]()
        assert legacy.is_symlink() and target.read_text() == content
        return
    if kind == "modified":
        content += "Personal note\n"
    elif kind == "unrelated":
        content = "User notes\n"
    write(legacy, content)
    values["backup_files"](phase="mutating", was_active=True)
    real_stat = Path.stat
    from unittest.mock import Mock
    def stat(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        if path == legacy:
            return Mock(wraps=result, st_uid=1000 if kind == "unowned" else 0, st_mode=result.st_mode)
        return result
    monkeypatch.setattr(Path, "stat", stat)
    values["retire_owned_legacy_guide"]()
    if kind in {"original", "translated"}:
        assert not legacy.exists()
        scope["run"] = lambda *a, **kw: None
        values["rollback"](restart=False)
        assert legacy.read_text() == content
    else:
        assert legacy.read_text() == content


def test_current_manual_install_noop_and_explicit_repair(tmp_path, monkeypatch, capsys):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths, consent=True)
    version = "0.5.107"
    tag = "digitalhouses_pve_agent-v" + version
    write(paths["ROOT"] / ".venv/bin/python", "fixture")
    calls = []
    scope["stable_tag_commit"] = lambda tag: "a"*40
    def fake(cmd, **kw):
        calls.append(cmd)
        assert "--check-current" in cmd and cmd[-1] == "a"*40
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(subprocess, "run", fake)
    scope["execute"] = lambda *args: pytest.fail("healthy same version must not mutate")
    assert values["manual_update"](tag, tmp_path / "install.sh", []) == 0
    assert "ALREADY CURRENT" in capsys.readouterr().out
    assert len(calls) == 1
    scope["execute"] = lambda tag, version, script, lock, args: 0 if args == ["--reinstall"] else 2
    assert values["manual_update"](tag, tmp_path / "install.sh", ["--reinstall"]) == 0
    assert len(calls) == 1

@pytest.mark.parametrize("lines, expected", [
    ([("a"*40, "")], "a"*40),
    ([("a"*40, ""), ("b"*40, "^{}")], "b"*40),
    ([("b"*40, "^{}")], None),
    ([("invalid", "")], None),
    ([("a"*40, ""), ("b"*40, "")], None),
])
def test_stable_tag_commit_requires_exact_remote_provenance(tmp_path, lines, expected):
    values, scope, _ = sandbox(tmp_path)
    tag = "digitalhouses_pve_agent-v0.7.2"
    ref = "refs/tags/" + tag
    scope["run"] = lambda *args, **kw: SimpleNamespace(
        stdout="".join(f"{sha}\t{ref}{suffix}\n" for sha, suffix in lines))
    assert values["stable_tag_commit"](tag) == expected


def test_unverified_tag_never_skips_protected_repair(tmp_path):
    values, scope, paths = sandbox(tmp_path)
    setup_runtime(paths, consent=True)
    write(paths["ROOT"] / ".venv/bin/python", "fixture")
    scope["stable_tag_commit"] = lambda tag: None
    scope["execute"] = lambda *args: 37
    assert values["manual_update"]("digitalhouses_pve_agent-v0.5.107", tmp_path / "install.sh", []) == 37
