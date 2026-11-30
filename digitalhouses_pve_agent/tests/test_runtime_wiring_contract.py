"""Product-owned runtime wiring checks, formerly in repository validation."""
from pathlib import Path

APP = Path(__file__).resolve().parents[1]


def fail(message: str) -> None:
    raise AssertionError(message)


def _require_text(path: Path, expected: tuple[str, ...], label: str) -> None:
    text = path.read_text(encoding="utf-8")
    for value in expected:
        assert value in text, f"DH PVE {label} contract changed: {value}"


def test_collector_and_refresh_runtime_contract():
    app = APP
    _require_text(
        app / "app/fan_presence.py",
        (
            "class FanPresenceTracker",
            "streak >= 2",
            '"schema_version": 1',
            '"confirmed": sorted(self._confirmed)',
        ),
        "fan presence tracker",
    )
    _require_text(
        app / "app/production_v1.py",
        (
            "MISSING_CONFIRMATIONS = 3",
            '"candidate_ids": [fan.fan_id for fan in raw]',
            'item["available"] = False',
            '"disk missing from authoritative SMART inventory"',
            '"source_type": "guest"',
            'data["primary_ip"] = primary_ip',
            'data["boot_time"] = boot_time_iso',
        ),
        "resilient collector",
    )
    _require_text(
        app / "app/production_guest.py",
        (
            "class GuestAwareProductionCollectors",
            '"topology": self.topology_inventory',
            '"guests": self.guests',
            '"disk_temperature": self.disk_temperature',
            '"smart": self.smart',
            '"gpu": self.gpu',
        ),
        "guest-aware collectors",
    )
    _require_text(
        app / "app/topology.py",
        (
            'read_pve_vmlist(',
            'read_pve_rrd(',
            'path = self.pve_root / directory / f"{guest_id}.conf"',
            'current_vms, current_lxcs = self._guest_lists()',
            'qga[guest_id] = self._qga_state(guest, config, force=True)',
            'self._probe_guest_storage(guest, devices, qga[guest_id])',
        ),
        "cache-first topology",
    )
    topology_text = (app / "app/topology.py").read_text(encoding="utf-8")
    main_text = (app / "app/main.py").read_text(encoding="utf-8")
    scheduler_text = (app / "app/scheduler.py").read_text(encoding="utf-8")
    for forbidden, text_value, label in (
        ("_storage_recovery_pending", topology_text, "automatic storage recovery"),
        ("on_storage_recovered", topology_text + main_text, "automatic storage recovery callback"),
        ("request_run(", scheduler_text + main_text, "automatic SMART scheduler wake"),
    ):
        if forbidden in text_value:
            fail(f"DH PVE {label} must stay removed: {forbidden}")

    _require_text(
        app / "app/operation_status.py",
        (
            'VALID_OPERATION_STATES = frozenset({"idle", "updating", "error"})',
            "def operation_payload(",
            '"duration_seconds"',
            '"error"',
        ),
        "operation status payload",
    )
    _require_text(
        app / "app/mqtt_bridge.py",
        (
            "self.refresh_in_progress = threading.Event()",
            "self.ups_refresh_in_progress = threading.Event()",
            "self.ups_scan_in_progress = threading.Event()",
            "publish_refresh_operation",
            "publish_ups_refresh_operation",
            "publish_ups_scan_operation",
        ),
        "operation status transport",
    )
    _require_text(
        app / "app/app.py",
        (
            'operation_payload("updating"',
            '"idle" if success else "error"',
            "commit_ok = self._commit_manual_refresh(finished_at)",
            "refresh_in_progress",
        ),
        "PVE refresh lifecycle",
    )
    _require_text(
        app / "app/ups_runtime.py",
        (
            'operation_payload("updating"',
            '"idle" if ok else "error"',
            "ups_refresh_in_progress",
        ),
        "UPS refresh lifecycle",
    )
    _require_text(
        app / "app/main.py",
        (
            "publish_ups_scan_operation",
            "ups_scan_in_progress.set()",
            "ups_scan_in_progress.clear()",
            '"error" if outcome.error else "idle"',
        ),
        "UPS scan lifecycle",
    )

    _require_text(
        app / "app/shutdown_integration.py",
        (
            "class ShutdownAwareTopologyManager",
            "class ShutdownAwareProductionCollectors",
            "class ShutdownAwareUpsRuntime",
            '"shutdown_timeout_seconds": timeout',
            'fields["shutdown_readiness"]',
            "shutdown_policy_issues(",
        ),
        "shutdown runtime",
    )
    _require_text(
        app / "app/main.py",
        (
            "ProblemAwareRuntime(",
            "problem_event_debounce_seconds=config.events.pve_problem_debounce_seconds",
            "ShutdownAwareProductionCollectors(",
            "ShutdownAwareTopologyManager(",
            "build_shutdown_aware_pve_discovery_payload(",
            "ShutdownHistoryTracker(",
            "FAST_SECONDS = 10.0",
            "SLOW_SECONDS = 60.0",
            "HEALTH_SECONDS = 3600.0",
            'for name in ("cpu", "memory", "fans"):',
            'for name in ("guests", "storage", "gpu", "disk_temperature"):',
            'scheduler.add("smart", interval_seconds=HEALTH_SECONDS',
            'static_collectors=("topology", "host")',
            'slow_tasks=("guests", "storage", "gpu", "disk_temperature")',
            "read_pve_version(",
            'fan_presence_store = StateStore(state_dir / "fans.json")',
            'StateStore(state_dir / "fan_max_rpm.json")',
            "BeelinkIt8613FanAdapter()",
            "FanCalibrationManager(",
            ".recover_pending(collect_fans())",
            "fan_max_rpm_registry=fan_max_rpm_registry",
            "app_version=version",
            "ups_configured=selected_ups_name is not None",
            "runtime.set_ups_configured(True)",
        ),
        "runtime",
    )
    _require_text(
        app / "app/mqtt_bridge.py",
        (
            "self.refresh_requested.set()",
            "self.refresh_in_progress.is_set()",
        ),
        "global manual refresh command",
    )
    mqtt_source = (app / "app/mqtt_bridge.py").read_text(encoding="utf-8")
    refresh_branch = mqtt_source[mqtt_source.index("if topic == self.topics.refresh:"):]
    refresh_branch = refresh_branch[:refresh_branch.index("if topic == self.topics.ups_scan:")]
    if "self.ups_refresh_requested.set()" in refresh_branch:
        fail("DH PVE global Refresh must not queue a second UPS refresh event")
    _require_text(
        app / "app/app.py",
        (
            "self.manual_refresh_followup",
            "followup_ok = bool(self.manual_refresh_followup())",
            '"follow-up refresh failed"',
        ),
        "global Refresh lifecycle",
    )


def test_fan_and_dynamic_runtime_contract():
    app = APP
    _require_text(
        app / "app/fan_calibration.py",
        (
            "class FanCalibrationRegistry",
            "class FanCalibrationManager",
            '"calibration_status": "calibrating"',
            '"calibration_status": "restore_failed"',
            '"max_rpm_source": "observed"',
            "OBSERVED_MAX_CONFIRMATIONS = 3",
            "self._lock.acquire(blocking=False)",
            "recover_pending",
        ),
        "fan calibration",
    )
    _require_text(
        app / "app/fan_hardware_beelink.py",
        (
            'profile_name = "beelink_it8613_v1"',
            'fan.chip == "it8613"',
            'fan.source_device == "it87.2608"',
            "fan.fan_index == 2",
            'self._write(pwm_path, "255")',
        ),
        "Beelink fan calibration profile",
    )

    _require_text(
        app / "app/pve_cache.py",
        (
            "def _static_version_payload(",
            'if str(key) not in {"tasklist", "kv/sdn"}',
        ),
        "PVE static version fingerprint",
    )

    _require_text(
        app / "app/presentation.py",
        (
            '"value_appeared"',
        ),
        "first valid metric publication",
    )

    _require_text(
        app / "app/runtime_dynamic.py",
        (
            '"setting_fast_poll_interval_seconds": "number"',
            '"setting_disk_poll_interval_seconds": "number"',
            "def _split_component_tombstones(",
            "def _component_cleanup_payload(",
            "_DISCOVERY_MANIFEST_KEY",
            "def _removed_component_cleanup(",
            "clear_retained_topics",
            "pending_tombstones",
        ),
        "retired poll control and dynamic component cleanup",
    )
