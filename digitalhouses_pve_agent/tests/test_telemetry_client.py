import json
import uuid
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import main
from app.config import load_config, POLICY3_ACCEPTANCE, LEGACY_RUNTIME
from app.install_config import prepare
from app.telemetry import TelemetryClient, TelemetryRunner, is_released_build
from dh_lib_telemetry import derive_identity, linux_machine_id

MACHINE = "0123456789abcdef0123456789abcdef"
VERSION = "0.6.0"
OLD_ID = "ddfcf12e-c19e-4d4c-8c44-4dbaf3bd0790"
OLD_TOKEN = "ab" * 32


def config(tmp_path, enabled=False, accepted=False, legacy=False):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=broker\n[telemetry]\nenabled=" + str(enabled).lower() + "\n"
                    + (POLICY3_ACCEPTANCE + "\n" if accepted else "")
                    + (LEGACY_RUNTIME + "\n" if legacy else ""))
    return path


def build(tmp_path, source=None):
    path = tmp_path / "BUILD_INFO"
    path.write_text(f"version = {VERSION}\nsource = {source or 'digitalhouses_pve_agent-v' + VERSION}\n"
                    "commit = 0123456789abcdef0123456789abcdef01234567\n")
    return path


def client(tmp_path, monkeypatch, *, enabled=True, accepted=True, source=None,
           transport=None, machine=lambda: MACHINE, monotonic=lambda: 0):
    build(tmp_path, source)
    monkeypatch.setattr(main, "APP_ROOT", tmp_path)
    monkeypatch.setattr(main, "_version", lambda: VERSION)
    monkeypatch.setattr(main, "linux_machine_id", machine)
    cfg = load_config(config(tmp_path, enabled=enabled, accepted=accepted))
    c = main._telemetry_client(cfg, tmp_path)
    c._transport = transport or Mock(return_value=204)
    c._monotonic = monotonic
    return c


def test_migration_preserves_credentials_until_204(tmp_path, monkeypatch):
    state = tmp_path / "telemetry.json"
    old = {"schema_version": 1, "installation_id": OLD_ID, "installation_token": OLD_TOKEN,
           "last_success_epoch": 1000, "last_reported_version": "0.5.107"}
    state.write_text(json.dumps(old))
    original = state.read_bytes()
    clock = [0]
    transport = Mock(return_value=503)
    c = client(tmp_path, monkeypatch, transport=transport, monotonic=lambda: clock[0])
    assert c.tick() is False
    assert state.read_bytes() == original
    identifier, token = derive_identity(MACHINE, "digitalhouses_pve_agent")
    payload, actual_token, file_token = transport.call_args.args
    assert payload == {"schema": 2, "telemetry_policy_version": 3, "product": "digitalhouses_pve_agent",
                       "version": VERSION, "generated_id": identifier, "file_id": OLD_ID}
    assert actual_token == token and file_token == OLD_TOKEN
    assert uuid.UUID(identifier).version == 8
    clock[0] = 3599
    assert not c.tick() and transport.call_count == 1
    clock[0] = 3600
    transport.return_value = 204
    assert c.tick()
    result = json.loads(state.read_text())
    assert result["installation_id"] == identifier and result["installation_token"] == token
    assert state.stat().st_mode & 0o777 == 0o600
    assert result["last_reported_version"] == VERSION
    clock[0] += 86399
    assert not c.tick()
    clock[0] += 1
    assert c.tick() and transport.call_count == 3
    assert transport.call_args.args[2] is None


@pytest.mark.parametrize("enabled,accepted,source", [(False, False, None), (True, False, None),
                                                        (False, True, None), (True, True, "main"),
                                                        (True, True, "a"*40)])
def test_no_unauthorized_or_development_transmission(tmp_path, monkeypatch, enabled, accepted, source):
    transport = Mock(return_value=204)
    c = client(tmp_path, monkeypatch, enabled=enabled, accepted=accepted, source=source, transport=transport)
    assert not c.tick()
    transport.assert_not_called()
    assert not (tmp_path / "telemetry.json").exists()


@pytest.mark.parametrize("error", [ValueError("invalid identity"), OSError("missing identity")])
def test_identity_failure_preserves_existing_state(tmp_path, monkeypatch, error):
    state = tmp_path / "telemetry.json"
    state.write_text(json.dumps({"installation_id": OLD_ID, "installation_token": OLD_TOKEN}))
    original = state.read_bytes()
    transport = Mock(return_value=204)
    c = client(tmp_path, monkeypatch, transport=transport, machine=Mock(side_effect=error))
    assert not c.tick()
    transport.assert_not_called()
    assert state.read_bytes() == original


def test_network_failure_preserves_state_and_worker_survives(tmp_path, monkeypatch):
    state = tmp_path / "telemetry.json"
    state.write_text(json.dumps({"installation_id": OLD_ID, "installation_token": OLD_TOKEN}))
    original = state.read_bytes()
    c = client(tmp_path, monkeypatch, transport=Mock(side_effect=OSError("offline")))
    assert not c.tick()
    assert state.read_bytes() == original
    wrapped = Mock()
    wrapped.tick.side_effect = [RuntimeError("unexpected"), True]
    runner = TelemetryRunner(wrapped, check_seconds=0.001)
    import time
    runner.start()
    try:
        limit = time.monotonic() + 1
        while wrapped.tick.call_count < 2 and time.monotonic() < limit:
            time.sleep(0.002)
        assert wrapped.tick.call_count >= 2
    finally:
        runner.stop()


def test_canonical_release_gate_and_provider(tmp_path, monkeypatch):
    assert is_released_build(VERSION, build(tmp_path))
    assert not is_released_build(VERSION, build(tmp_path, "main"))
    assert not is_released_build(VERSION, build(tmp_path, "a"*40))
    build(tmp_path).write_bytes(b"\xff")
    assert not is_released_build(VERSION, tmp_path / "BUILD_INFO")
    raw = tmp_path / "machine-id"
    raw.write_text(MACHINE.upper() + "\n")
    assert linux_machine_id(raw) == MACHINE
    assert main._telemetry_state_file(main.DEFAULT_STATE_DIR) == Path("/var/lib/digitalhouses/digitalhouses_pve_agent/telemetry.json")


@pytest.mark.parametrize("non_interactive", [False, True])
def test_new_install_authorizes_existing_single_switch(tmp_path, non_interactive):
    path = config(tmp_path)
    prepare(path, [], non_interactive=non_interactive, telemetry_mode="accept")
    c = load_config(path).telemetry
    assert c.enabled and c.policy3_accepted and c.activation_allowed


@pytest.mark.parametrize("enabled", [False, True])
def test_automatic_upgrade_rejects_legacy_without_mutating_config(tmp_path, enabled):
    path = config(tmp_path, enabled=enabled, legacy=True)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="Policy 3 acceptance required"):
        prepare(path, [], non_interactive=False, telemetry_mode="preserve")
    assert path.read_bytes() == original
    assert not load_config(path).telemetry.activation_allowed


def test_explicit_existing_migration_and_followup_update(tmp_path):
    path = config(tmp_path, enabled=False, legacy=True)
    prepare(path, [], non_interactive=True, telemetry_mode="accept")
    c = load_config(path).telemetry
    assert c.enabled and c.policy3_accepted and c.activation_allowed
    assert LEGACY_RUNTIME not in path.read_text()
    prepare(path, [], non_interactive=False, telemetry_mode="preserve")
    assert load_config(path).telemetry == c


@pytest.mark.parametrize("enabled,accepted,legacy", [
    (False, False, False), (True, False, True), (False, True, True), (True, False, False),
])
def test_unaccepted_runtime_and_systemd_gate(tmp_path, monkeypatch, enabled, accepted, legacy):
    path = config(tmp_path, enabled=enabled, accepted=accepted, legacy=legacy)
    assert not load_config(path).telemetry.activation_allowed
    args = ["agent", "--config", str(path), "--state-dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", args)
    run = Mock()
    monkeypatch.setattr(main, "run", run)
    assert main.main() == 0
    run.assert_not_called()
    monkeypatch.setattr("sys.argv", args + ["--check-telemetry-consent"])
    assert main.main() == 1
    run.assert_not_called()


def test_authorized_runtime_and_systemd_gate(tmp_path, monkeypatch):
    path = config(tmp_path, enabled=True, accepted=True)
    args = ["agent", "--config", str(path), "--state-dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", args + ["--check-telemetry-consent"])
    run = Mock(return_value=0)
    monkeypatch.setattr(main, "run", run)
    assert main.main() == 0
    run.assert_not_called()
    monkeypatch.setattr("sys.argv", args)
    assert main.main() == 0
    run.assert_called_once()


def test_refusal_does_not_authorize(tmp_path):
    path = config(tmp_path)
    with pytest.raises(ValueError):
        prepare(path, ["telemetry_enabled=false"], non_interactive=True, telemetry_mode="accept")
    assert not load_config(path).telemetry.activation_allowed


def test_purge_no_longer_removes_telemetry_identity():
    source = (Path(__file__).resolve().parents[1] / "uninstall.sh").read_text()
    assert not any("rm -rf" in line and "TELEMETRY_STATE_DIR" in line for line in source.splitlines())
    assert not hasattr(TelemetryClient, "delete")


def test_runtime_starts_and_stops_telemetry_without_host_io(tmp_path, monkeypatch):
    # Exercise actual orchestration, replace all host/service/network boundaries.
    # Stop before the first polling iteration using the registered signal callback.
    from unittest.mock import Mock, call
    cfg = load_config(config(tmp_path, enabled=True, accepted=True))
    bridge, runtime, runner, client, monitor = (Mock() for _ in range(5))
    timeline = Mock()
    timeline.attach_mock(runner, "telemetry")
    timeline.attach_mock(bridge, "bridge")
    for name in (
        "_shutdown_tracker", "UpsDebugRecorder", "UpsSetupManager",
        "UpdateManager", "AgentCard", "BackupHistory", "StateStore",
        "MachineEventOutbox", "BackupReader", "ThreadPoolExecutor",
        "MemoryDiagnostics", "NfsFailureMonitor", "FanCalibrationManager",
        "FanCalibrationRegistry", "BeelinkIt8613FanAdapter",
        "HwmonPwmFanAdapter", "AsrockAst2500PassiveFanAdapter",
        "HostIdentity", "RuntimeStatus", "load_build_info", "AgentProcessCpu",
        "AgentCpuPresentation", "resolve_identity",
    ):
        monkeypatch.setattr(main, name, Mock())
    monkeypatch.setattr(main, "collect_fans", Mock(return_value=[]))
    scanner = Mock()
    scanner.selected_name.return_value = None
    monkeypatch.setattr(main, "build_ups_scanner", Mock(return_value=scanner))
    monkeypatch.setattr(main, "build_runtime", Mock(return_value=(bridge, runtime)))
    monkeypatch.setattr(main, "build_ups_runtime", Mock(return_value=None))
    monkeypatch.setattr(main, "_telemetry_client", Mock(return_value=client))
    monkeypatch.setattr(main, "TelemetryRunner", Mock(return_value=runner))
    monkeypatch.setattr(main, "PveGuestEventMonitor", Mock(return_value=monitor))
    handlers = {}
    monkeypatch.setattr(main.signal, "signal", lambda sig, handler: handlers.update({sig: handler}))
    monitor.start.side_effect = lambda: handlers[main.signal.SIGTERM](main.signal.SIGTERM, None)

    assert main.run(cfg, state_dir=tmp_path, config_path=tmp_path / "config") == 0
    main._telemetry_client.assert_called_once_with(cfg, tmp_path)
    main.TelemetryRunner.assert_called_once_with(client)
    runner.start.assert_called_once_with()
    runner.stop.assert_called_once_with()
    assert timeline.mock_calls.index(call.telemetry.start()) < timeline.mock_calls.index(call.bridge.start())
    assert timeline.mock_calls.index(call.telemetry.stop()) < timeline.mock_calls.index(call.bridge.stop())
