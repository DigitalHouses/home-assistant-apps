from pathlib import Path

from app import main as main_module
from app.config import AppConfig, GeneralConfig, MqttConfig
from app.identity import HostIdentity
from app.runtime_problems import ProblemAwareRuntime

ROOT = Path(__file__).parents[1]


def _config():
    return AppConfig(
        general=GeneralConfig(instance_id="node_a", node_name="PVE", log_level="info"),
        mqtt=MqttConfig(
            host="mqtt",
            port=1883,
            username="",
            password="",
            topic_prefix="DigitalHouses/Global/digitalhouses_pve_agent",
            discovery_prefix="homeassistant",
            keepalive_seconds=60,
        ),
    )


def _identity():
    return HostIdentity(
        machine_id="0123456789abcdef0123456789abcdef",
        instance_id="node_a",
        hostname="pve",
        node_name="PVE",
    )


def test_base_collector_mapping_is_callable(tmp_path):
    from app.production import ProductionCollectors
    from app.state_store import StateStore

    collector = ProductionCollectors(node_name="pve",
        disk_state_store=StateStore(tmp_path / "disk.json"),
        sys_root=tmp_path / "sys", pve_root=tmp_path / "pve")
    mapping = collector.mapping()
    expected = ("host", "cpu", "memory", "storage", "smart", "gpu", "fans")
    assert set(mapping) == set(expected)
    assert all(mapping[name] == getattr(collector, name) for name in expected)


def test_runtime_scheduler_uses_frozen_collection_cadence(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "resolve_identity", lambda general: _identity())
    _bridge, runtime = main_module.build_runtime(_config(), state_dir=tmp_path)

    assert isinstance(runtime, ProblemAwareRuntime)
    assert isinstance(runtime.collectors["host"].__self__.shutdown_history_tracker, main_module.ShutdownHistoryTracker)
    assert runtime.scheduler.interval("cpu") == 10.0
    assert runtime.scheduler.interval("memory") == 10.0
    assert runtime.scheduler.interval("fans") == 10.0
    assert runtime.scheduler.interval("guests") == 60.0
    assert runtime.scheduler.interval("storage") == 60.0
    assert runtime.scheduler.interval("gpu") == 60.0
    assert runtime.scheduler.interval("disk_temperature") == 60.0
    assert runtime.scheduler.interval("smart") == 3600.0
    assert runtime.static_collectors == ("topology", "host")
    assert runtime.slow_tasks == {"guests", "storage", "gpu", "disk_temperature"}
    assert "host" not in runtime.scheduler.names()
    assert "topology" not in runtime.scheduler.names()
    assert "fast_poll_interval_seconds" not in runtime.setting_tasks
    assert "disk_poll_interval_seconds" not in runtime.setting_tasks


def test_main_wires_full_manual_refresh(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "resolve_identity", lambda general: _identity())
    _bridge, runtime = main_module.build_runtime(_config(), state_dir=tmp_path)

    assert runtime.manual_refresh_collectors == (
        "topology",
        "guests",
        "host",
        "cpu",
        "memory",
        "storage",
        "fans",
        "smart",
        "disk_temperature",
        "gpu",
    )
    assert set(runtime.manual_refresh_collectors) == set(runtime.collectors)
    assert runtime.manual_refresh_collectors.index("topology") < runtime.manual_refresh_collectors.index("smart")


def test_main_constructs_shared_topology_history_and_persistent_state(tmp_path, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace
    from app.shutdown_integration import (
        ShutdownAwareProductionCollectors, ShutdownAwareTopologyManager,
    )

    monkeypatch.setattr(main_module, "resolve_identity", lambda general: _identity())
    monkeypatch.setattr("app.topology.platform.node", lambda: "pve")
    tracker = SimpleNamespace()
    cfg = _config()
    cfg = replace(cfg, events=replace(cfg.events, pve_problem_debounce_seconds=17.0))
    bridge, runtime = main_module.build_runtime(
        cfg, state_dir=tmp_path, shutdown_history_tracker=tracker, ups_configured=True)
    production = runtime.collectors["topology"].__self__
    assert isinstance(production, ShutdownAwareProductionCollectors)
    assert isinstance(production.topology, ShutdownAwareTopologyManager)
    assert production.topology.runner is main_module._run
    assert production.topology.node_name == "pve"
    assert production.node_name == "pve"  # Not the configured display name PVE.
    assert production.shutdown_history_tracker is tracker
    for name, method in {"topology": "topology_inventory", "host": "host",
                         "guests": "guests", "cpu": "cpu", "memory": "memory",
                         "storage": "storage", "fans": "fans", "smart": "smart",
                         "disk_temperature": "disk_temperature", "gpu": "gpu"}.items():
        assert runtime.collectors[name] == getattr(production, method)
    assert runtime.fan_presence_state_store is production._fan_presence._state_store
    assert runtime.fan_presence_state_store.path == tmp_path / "fans.json"
    assert runtime.fan_max_rpm_registry is production._fan_max_rpm_registry
    assert runtime.fan_max_rpm_registry.state_store.path == tmp_path / "fan_max_rpm.json"
    assert runtime.problem_event_debouncer.delay_seconds == cfg.events.pve_problem_debounce_seconds
    assert runtime.app_version == main_module._version()
    assert runtime.ups_configured is True
    assert runtime.disk_event_store.path == tmp_path / "disks.json"
    calls = []
    monkeypatch.setattr(main_module, "read_pve_version",
        lambda path: (calls.append(path) or SimpleNamespace(fingerprint="fixture")))
    assert runtime.version_probe() == "fixture"
    assert calls == [production.topology.pve_root / ".version"]


def test_main_has_guarded_mqtt_restart_control():
    main_text = (ROOT / "app" / "main.py").read_text()

    assert "RESTART_EXIT_CODE = 75" in main_text
    assert "def _restart_denial_reason(" in main_text
    assert "if bridge.restart_requested.is_set():" in main_text


def test_main_wires_fixed_policy_reload_barrier():
    main_text = (ROOT / "app" / "main.py").read_text()
    unit_text = (ROOT / "systemd" / "digitalhouses_pve_agent.service").read_text()

    assert "FixedServiceReloadExecutor" in main_text
    assert "policy_reload_executor=FixedServiceReloadExecutor()" in main_text
    assert "signal.signal(signal.SIGHUP, reload_policy)" in main_text
    assert "ups_runtime.complete_policy_reload()" in main_text
    assert "ExecReload=/bin/kill -HUP $MAINPID" in unit_text
