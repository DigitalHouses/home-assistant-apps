from __future__ import annotations

import argparse
import sys
import json
import logging
import signal
import threading
import time
import shutil
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from .collectors.cooling import collect_fans
from .config import AppConfig, UpsConfig, load_config
from .fan_calibration import FanCalibrationManager, FanCalibrationRegistry
from .fan_max_rpm import FanMaxRpmRegistry
from .fan_hardware_ipmi_passive import AsrockAst2500PassiveFanAdapter
from .fan_hardware_beelink import BeelinkIt8613FanAdapter
from .fan_hardware_hwmon import HwmonPwmFanAdapter
from .fan_runtime import FanAwareRuntime as ProblemAwareRuntime
from .guest_events import PveGuestEventMonitor
from .identity import resolve_identity
from .migration_cleanup import cleanup_legacy_mqtt_namespace
from .machine_event_outbox import MachineEventOutbox
from .memory_diagnostics import MemoryDiagnostics
from .nfs_monitor import NfsFailureMonitor, POLL_SECONDS as NFS_POLL_SECONDS
from .mqtt_bridge import MqttBridge
from .operation_status import operation_payload
from .backup_history import BackupHistory, BackupReader, POLL_SECONDS as BACKUP_POLL_SECONDS
from .agent_card import AgentCard
from .agent_process_cpu import AgentProcessCpu
from .agent_cpu_presentation import AgentCpuPresentation
from .production import _run
from .pve_cache import read_pve_version
from .runtime_settings import RuntimeSettings
from .runtime_status import HostIdentity, RuntimeStatus, STATUS_PATH, load_build_info
from .scheduler import Scheduler
from .shutdown_discovery import build_shutdown_aware_pve_discovery_payload
from .shutdown_history import ShutdownHistoryTracker
from .shutdown_integration import (
    ShutdownAwareProductionCollectors,
    ShutdownAwareTopologyManager,
    ShutdownAwareUpsRuntime,
)
from .state_store import StateStore
from .telemetry import (
    DEFAULT_TELEMETRY_STATE_FILE,
    TelemetryClient,
    TelemetryRunner,
    PRODUCT,
    is_released_build,
    linux_machine_id,
)
from .topics import build_topics, build_ups_topics
from .update_manager import UpdateManager
from .ups_battery_events import UpsBatteryEventTracker
from .ups_debug import UpsDebugRecorder
from .ups_policy_preflight import (
    PreflightCheck,
    UpsPolicyPreflight,
    read_policy_preflight,
)
from .ups_policy_reload import FixedServiceReloadExecutor
from .ups_runtime import UpsRuntime
from .ups_scan import UpsScanner
from .ups_setup_runtime import UpsDiagnostics
from .ups_shutdown_budget_reader import read_shutdown_budget
from .ups_shutdown_executor import execute_fixed_ups_shutdown
from .ups_shutdown_policy import read_shutdown_policy
from .ups_nut_identity import native_secondary_configs, resolve_ups_config, secondary_configured
from .uninstall_cleanup import cleanup_mqtt

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = Path("/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf")
DEFAULT_STATE_DIR = Path("/var/lib/digitalhouses_pve_agent")

FAST_SECONDS = 10.0
SLOW_SECONDS = 60.0
STORAGE_CAPACITY_SECONDS = 900.0
# Passive event stream handles normal transitions; occasionally reconcile missed events.
EVENT_RECONCILE_SECONDS = 300.0
RESTART_EXIT_CODE = 75
PROCESS_STARTED_AT = datetime.now(timezone.utc).isoformat()


def _version() -> str:
    try:
        version = (APP_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError("required VERSION file is unavailable") from exc
    if not version:
        raise RuntimeError("required VERSION file is empty")
    return version


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_local() -> datetime:
    return datetime.now().astimezone()


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _initial_settings(store: StateStore) -> RuntimeSettings:
    persisted = store.load()
    values = persisted.get("runtime_settings")
    if isinstance(values, dict):
        return RuntimeSettings(
            {
                str(key): float(value)
                for key, value in values.items()
                if isinstance(value, (int, float)) and not isinstance(value, bool)
            }
        )
    return RuntimeSettings()


def _shutdown_tracker(state_dir: Path) -> ShutdownHistoryTracker:
    return ShutdownHistoryTracker(
        state_store=StateStore(state_dir / "shutdown_history.json"),
        now_iso=lambda: datetime.now().astimezone().isoformat(),
    )


def build_runtime(
    config: AppConfig,
    *,
    state_dir: Path = DEFAULT_STATE_DIR,
    shutdown_history_tracker: ShutdownHistoryTracker | None = None,
    ups_configured: bool = False,
):
    identity = resolve_identity(config.general)
    topics = build_topics(config.mqtt, identity)
    version = _version()
    runtime_store = StateStore(state_dir / "runtime.json")
    settings = _initial_settings(runtime_store)
    tracker = shutdown_history_tracker or _shutdown_tracker(state_dir)

    discovery_builder = lambda inventory: build_shutdown_aware_pve_discovery_payload(
        config,
        identity,
        version=version,
        inventory=inventory,
    )
    bridge = MqttBridge(
        config.mqtt,
        topics,
        settings,
        discovery_builder({}),
        sync_version=version,
    )

    topology = ShutdownAwareTopologyManager(runner=_run)
    fan_presence_store = StateStore(state_dir / "fans.json")
    fan_max_rpm_registry = FanMaxRpmRegistry(
        StateStore(state_dir / "fan_max_rpm.json")
    )
    disk_state_store = StateStore(state_dir / "disks.json")
    production = ShutdownAwareProductionCollectors(
        node_name=identity.hostname,
        disk_state_store=disk_state_store,
        fan_state_store=fan_presence_store,
        fan_max_rpm_registry=fan_max_rpm_registry,
        fan_refresh_requested=bridge.refresh_in_progress.is_set,
        topology=topology,
        shutdown_history_tracker=tracker,
    )
    collectors = production.mapping()

    scheduler = Scheduler()
    now = time.monotonic()
    for name in ("cpu", "memory", "fans"):
        scheduler.add(name, interval_seconds=FAST_SECONDS, now=now)
    for name in ("guests", "gpu"):
        scheduler.add(name, interval_seconds=SLOW_SECONDS, now=now)
    scheduler.add("storage", interval_seconds=STORAGE_CAPACITY_SECONDS, now=now)

    def pve_version_fingerprint() -> str:
        return read_pve_version(topology.pve_root / ".version").fingerprint

    runtime = ProblemAwareRuntime(
        collectors=collectors,
        bridge=bridge,
        settings=settings,
        state_store=runtime_store,
        scheduler=scheduler,
        now_iso=_now_iso,
        discovery_builder=discovery_builder,
        manual_refresh_collectors=(
            "topology",
            "guests",
            "host",
            "cpu",
            "memory",
            "storage",
            "fans",
            "disk_temperature",
            "gpu",
        ),
        static_collectors=("topology", "host"),
        slow_tasks=("guests", "storage", "gpu"),
        version_probe=pve_version_fingerprint,
        app_version=version,
        agent_started_at=PROCESS_STARTED_AT,
        ups_configured=ups_configured,
        problem_event_debounce_seconds=config.events.pve_problem_debounce_seconds,
        disk_event_store=disk_state_store,
        storage_diagnostics_reader=production.storage_diagnostics,
        storage_update=production.update_storage,
        fan_max_rpm_registry=fan_max_rpm_registry,
        fan_source=lambda: collect_fans(production.sys_root / "class" / "hwmon"),
        fan_presence_state_store=fan_presence_store,
    )
    return bridge, runtime, topology


def build_ups_runtime(
    config: AppConfig,
    bridge,
    *,
    selected_name: str | None,
    state_dir: Path = DEFAULT_STATE_DIR,
    shutdown_history_tracker: ShutdownHistoryTracker | None = None,
    guest_inventory_reader: Callable[[], frozenset[tuple[str, str]] | None] | None = None,
    ups_debug: UpsDebugRecorder | None = None,
) -> UpsRuntime | None:
    if not selected_name:
        return None
    identity = resolve_identity(config.general)
    bridge.configure_ups(build_ups_topics(config.mqtt, identity))
    runtime_config = replace(resolve_ups_config(config.ups), enabled=True, name=selected_name)
    tracker = shutdown_history_tracker or _shutdown_tracker(state_dir)

    def observed_shutdown_policy():
        return read_shutdown_policy(ups_name=runtime_config.name)

    def current_shutdown_budget():
        history_payload = tracker.payload()
        raw_history = history_payload.get("history")
        history = (
            [item for item in raw_history if isinstance(item, dict)]
            if isinstance(raw_history, list)
            else []
        )
        return read_shutdown_budget(
            runtime_config,
            node_name=identity.hostname,
            history=history,
        )

    return ShutdownAwareUpsRuntime(
        config=runtime_config,
        mqtt_config=config.mqtt,
        bridge=bridge,
        identity=identity,
        version=_version(),
        state_store=StateStore(state_dir / "ups_runtime.json"),
        machine_event_outbox=MachineEventOutbox(
            StateStore(state_dir / "ups_machine_event_outbox.json")
        ),
        battery_event_tracker=UpsBatteryEventTracker(
            StateStore(state_dir / "ups_battery_events.json")
        ),
        now_iso=_now_iso,
        now_local=_now_local,
        now_monotonic=time.monotonic,
        shutdown_policy_reader=observed_shutdown_policy,
        shutdown_history_tracker=tracker,
        shutdown_budget_reader=current_shutdown_budget,
        guest_inventory_reader=guest_inventory_reader,
        ups_debug=ups_debug,
        software_shutdown_executor=(None if runtime_config.nut_role == "secondary"
                                    else execute_fixed_ups_shutdown),
        policy_reload_executor=FixedServiceReloadExecutor(),
    )


def build_ups_scanner(
    config: AppConfig,
    *,
    state_dir: Path = DEFAULT_STATE_DIR,
) -> UpsScanner:
    return UpsScanner(
        resolve_ups_config(config.ups),
        StateStore(state_dir / "ups_selection.json"),
        now_iso=_now_iso,
    )


def build_ups_policy_preflight(
    config: AppConfig,
    *,
    state_dir: Path = DEFAULT_STATE_DIR,
    preflight_reader: Callable[[UpsConfig], UpsPolicyPreflight] = read_policy_preflight,
) -> UpsPolicyPreflight:
    scanner = build_ups_scanner(config, state_dir=state_dir)
    selected_name = scanner.config.name if scanner.config.nut_role == "secondary" else scanner.selected_name()
    if not selected_name:
        return UpsPolicyPreflight(
            state="Blocked",
            ready=False,
            checks=(
                PreflightCheck(
                    "ups_selected",
                    False,
                    "UPS еще не выбран; сначала выполните безопасное сканирование UPS.",
                ),
            ),
            guest_shutdown_budget_seconds=None,
        )
    runtime_config = replace(resolve_ups_config(config.ups), enabled=True, name=selected_name)
    return preflight_reader(runtime_config)


def _telemetry_state_file(state_dir: Path) -> Path:
    if state_dir == DEFAULT_STATE_DIR:
        return DEFAULT_TELEMETRY_STATE_FILE
    return state_dir / "telemetry.json"


def _telemetry_client(config: AppConfig, state_dir: Path) -> TelemetryClient:
    version = _version()
    return TelemetryClient(
        product=PRODUCT,
        enabled=config.telemetry.activation_allowed,
        version=version,
        released=is_released_build(version, APP_ROOT / "BUILD_INFO"),
        state_file=_telemetry_state_file(state_dir),
        machine_id=linux_machine_id,
    )


def _restart_denial_reason(
    ups_runtime: ShutdownAwareUpsRuntime | None,
    *,
    ups_startup_attempted: bool,
) -> str | None:
    """Запретить рестарт, если прерывание мониторинга UPS сейчас опасно."""
    if ups_runtime is None:
        return None
    if ups_runtime.software_shutdown_committed:
        return "Уже запущено аварийное завершение по UPS"
    if not ups_startup_attempted or not ups_runtime.nut_available:
        return "Состояние настроенного UPS неизвестно"
    # Повторно проверить питание прямо перед рестартом: очередной
    # 10-секундный UPS sample может ещё не отражать пропадание сети.
    targets = (native_secondary_configs(ups_runtime.config)
               if secondary_configured(ups_runtime.config) else (ups_runtime.config,))
    if not targets:
        return "Нативный UPS не определен"
    for target in targets:
        try:
            snapshot = ups_runtime.reader(target)
        except Exception as exc:
            return f"Не удалось проверить текущее состояние UPS: {exc}"
        if snapshot is None:
            return "Нет актуального состояния настроенного UPS"
        if (
            not snapshot.line_power
            or snapshot.on_battery
            or snapshot.low_battery
            or snapshot.discharging
            or "FSD" in snapshot.status_tokens
        ):
            return "UPS работает в аварийном режиме или от батареи"
    return None


def run(config: AppConfig, *, state_dir: Path = DEFAULT_STATE_DIR,
        config_path: Path = DEFAULT_CONFIG) -> int:
    log = logging.getLogger("digitalhouses_pve_agent")
    shutdown_history_tracker = _shutdown_tracker(state_dir)
    try:
        shutdown_history_tracker.startup()
    except Exception as exc:
        log.warning(
            "Не удалось обновить историю запусков/остановок PVE: %s",
            exc,
        )

    scanner = build_ups_scanner(config, state_dir=state_dir)
    selected_ups_name = (scanner.config.name if scanner.config.nut_role == "secondary"
                         else scanner.selected_name())
    ups_debug = UpsDebugRecorder(
        state_dir,
        replace(scanner.config, enabled=True, name=selected_ups_name)
        if selected_ups_name else None,
    )
    bridge, runtime, topology = build_runtime(
        config,
        state_dir=state_dir,
        shutdown_history_tracker=shutdown_history_tracker,
        ups_configured=selected_ups_name is not None,
    )
    ups_runtime = build_ups_runtime(
        config,
        bridge,
        selected_name=selected_ups_name,
        state_dir=state_dir,
        shutdown_history_tracker=shutdown_history_tracker,
        guest_inventory_reader=lambda: topology.current_guest_ids,
        ups_debug=ups_debug,
    )
    ups_diagnostics = UpsDiagnostics(bridge, config_path=config_path, state_dir=state_dir)
    telemetry_runner = TelemetryRunner(_telemetry_client(config, state_dir))
    update_manager = UpdateManager(state_dir, _version(), consent_allowed=config.telemetry.activation_allowed)
    card = AgentCard(bridge.publish_agent_card)
    runtime.collection_observer = card.collected
    # Separate read-only backup observer; never blocks UPS/NUT or the PVE scheduler.
    try:
        backup_history = BackupHistory(
            StateStore(state_dir / "backup_history.json"),
            MachineEventOutbox(StateStore(state_dir / "backup_events.json")),
        )
        backup_reader = BackupReader(resolve_identity(config.general).hostname)
    except Exception:
        log.exception("PVE backup history initialization failed; other monitoring continues")
        backup_history = None
        backup_reader = None
    backup_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dh-pve-backup")
    backup_pending = None
    backup_last_check: float | None = None
    backup_publish_due = True
    backup_last_published: dict | None = None
    backup_event_flush_at = 0.0
    guest_event_pending = threading.Event()
    backup_event_pending = threading.Event()
    guest_event_followup_at: float | None = None
    guest_reconcile_interval = SLOW_SECONDS


    def observe_card_operation(operation: str, phase: str, error: str | None) -> None:
        if phase == "start":
            card.begin(operation)
        elif phase == "end":
            card.finish(operation, error=error)

    runtime.card_operation_observer = observe_card_operation
    memory_monitor = MemoryDiagnostics(
        StateStore(state_dir / "memory_diagnostics.json")
    )
    memory_last_check: float | None = None
    memory_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dh-pve-memory")
    memory_pending = None
    memory_event_retry_at = 0.0
    try:
        nfs_monitor = NfsFailureMonitor(
            StateStore(state_dir / "nfs_incidents.json"),
            node_name=resolve_identity(config.general).hostname,
            bridge=bridge,
        )
    except Exception:
        # Corrupt advisory monitor state must never prevent PVE/UPS startup.
        log.exception("NFS monitor init failed; PVE/UPS monitoring continues")
        nfs_monitor = None
    nfs_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dh-pve-nfs")
    nfs_pending = None
    nfs_last_check: float | None = None
    # One-time safety recovery for an interrupted calibration from older releases.
    # Never starts calibration or probes for maximum RPM.
    recovery = FanCalibrationManager(
        registry=FanCalibrationRegistry(StateStore(state_dir / "fan_calibration.json")),
        adapters=(
            BeelinkIt8613FanAdapter(),
            HwmonPwmFanAdapter(),
            AsrockAst2500PassiveFanAdapter(),
        ),
        now_iso=_now_iso,
    ).recover_pending(collect_fans())
    if recovery:
        log.warning("Fan control recovery: %s", recovery)

    stop_event = threading.Event()
    reload_event = threading.Event()
    initialized = False
    host_identity = HostIdentity(config.mqtt.host, config.mqtt.port)
    local_status = RuntimeStatus(STATUS_PATH, load_build_info(APP_ROOT))
    agent_cpu = AgentProcessCpu()
    agent_cpu_presentation = AgentCpuPresentation(source_interval_seconds=FAST_SECONDS)
    agent_cpu.observe()  # Seed the process CPU clock before the first interval.
    next_agent_cpu_sample = time.monotonic() + FAST_SECONDS
    ups_startup_attempted = False
    next_auto_ups_scan = 0.0
    restart_requested = False
    debug_last_published: bool | None = None

    def stop(signum: int, frame: object) -> None:
        log.info("Получен сигнал остановки %s", signum)
        stop_event.set()
        bridge.wake_requested.set()

    def reload_policy(signum: int, frame: object) -> None:
        reload_event.set()
        bridge.wake_requested.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGHUP, reload_policy)

    def wake_guest_event() -> None:
        guest_event_pending.set()
        bridge.wake_requested.set()

    def wake_backup_event() -> None:
        backup_event_pending.set()
        bridge.wake_requested.set()

    guest_event_monitor = PveGuestEventMonitor(wake_guest_event, wake_backup_event)

    log.info("Запуск DigitalHouses PVE Agent %s", _version())
    telemetry_runner.start()
    if ups_runtime is not None:
        log.info("Найден сохраненный UPS %s", ups_runtime.config.name)
    bridge.start()
    update_manager.sync_install_card(card, startup=True)
    # Subscribe before the startup inventory; events during the scan remain pending.
    guest_event_monitor.start()

    try:
        while not stop_event.is_set():
            ups_diagnostics.tick(ups_runtime)
            if bridge.reconnect_requested.is_set():
                agent_cpu_presentation.request_refresh()
            process_now = time.monotonic()
            if process_now >= next_agent_cpu_sample:
                next_agent_cpu_sample = process_now + FAST_SECONDS
                process_usage = agent_cpu.observe(now=process_now)
                if process_usage is not None:
                    runtime.observe_agent_cpu(
                        process_usage, agent_cpu.overloaded,
                        online=initialized and bridge.connected.is_set(),
                    )
                agent_cpu_presentation.observe(
                    agent_cpu.snapshot(), now=process_now,
                    connected=bridge.connected.is_set(),
                    publish=bridge.publish_agent_process_cpu,
                )
            debug_reconnected = bridge.reconnect_requested.is_set()
            while not bridge.ups_debug_updates.empty():
                ups_debug.set_enabled(bridge.ups_debug_updates.get_nowait())
            actual_debug = ups_debug.enabled()  # Also expires without HA/MQTT.
            if bridge.connected.is_set() and ups_runtime is not None and (
                actual_debug != debug_last_published or debug_reconnected
            ):
                if bridge.publish_ups_debug_state(actual_debug):
                    debug_last_published = actual_debug
            update_manager.sync_install_card(card)
            if bridge.restart_requested.is_set():
                bridge.restart_requested.clear()
                denied = (
                    "Другая операция уже выполняется" if card.state == "running"
                    else "Выполняется обновление агента" if update_manager._is_worker_busy()
                    else _restart_denial_reason(
                        ups_runtime, ups_startup_attempted=ups_startup_attempted
                    )
                )
                if denied:
                    if card.state != "running":
                        card.begin("restart")
                        card.finish("restart", error=denied)
                    log.warning("MQTT Restart Agent отклонён: %s", denied)
                else:
                    card.begin("restart")
                    restart_requested = True
                    log.warning("Ручной перезапуск агента через MQTT")
                    break
            # MQTT and CLI share one persistent switch. Changing the preference
            # never restarts the PVE monitor or modifies /etc under its sandbox.
            while not bridge.auto_update_updates.empty():
                enabled = bridge.auto_update_updates.get_nowait()
                try:
                    update_manager.auto_update_preference.set(enabled)
                except Exception as exc:
                    log.error("Cannot persist MQTT auto-update setting: %s", exc)
            # Handle incoming user actions before background PVE/UPS diagnostics,
            # which can take seconds and otherwise delay the first card ACK.
            # The MQTT callback sets events and wakes this loop immediately.
            check_updates = bridge.check_updates_requested.is_set()
            install_update = bridge.install_update_requested.is_set()
            bridge.check_updates_requested.clear()
            bridge.install_update_requested.clear()
            if card.state == "running":
                check_updates = False
                install_update = False
            elif check_updates and not update_manager._is_worker_busy():
                card.begin("check")
            elif install_update:
                card.begin("install")
            update_manager.tick(
                bridge,
                check=check_updates,
                install=install_update,
                allow_auto_install=card.state != "running",
                denial_reason=lambda: _restart_denial_reason(
                    ups_runtime, ups_startup_attempted=ups_startup_attempted
                ),
            )
            if card.state == "running" and card.operation in {"check", "install"}:
                status = update_manager._status
                if card.operation == "check" and status in {"idle", "error"}:
                    card.finish(
                        "check",
                        error=str(update_manager._status_error or "GitHub check failed") if status == "error" else None,
                    )
            update_manager.sync_install_card(card, requested=install_update)
            card.tick()

            if ups_runtime is not None and not ups_startup_attempted:
                bridge.ups_reconnect_requested.clear()
                bridge.clear_legacy_ups_discovery()
                ups_ok = ups_runtime.startup()
                ups_startup_attempted = True
                if ups_ok:
                    log.info("Первичная публикация DH PVE UPS завершена")
                elif getattr(ups_runtime, "nut_available", False):
                    log.warning(
                        "Первичная MQTT-публикация UPS не завершена; "
                        "локальный контроль NUT продолжает работать"
                    )
                else:
                    log.warning(
                        "UPS через NUT пока недоступен; мониторинг PVE продолжает работать"
                    )

            if ups_runtime is not None and ups_startup_attempted:
                ups_runtime.process_events()
                if reload_event.is_set():
                    reload_event.clear()
                    if ups_runtime.complete_policy_reload():
                        log.info("Reload UPS Trigger Policy успешно подтвержден")
                    else:
                        log.debug("SIGHUP обработан без ожидающей UPS policy transaction")
                ups_runtime.tick(time.monotonic())
            elif reload_event.is_set():
                reload_event.clear()
                log.debug("SIGHUP обработан до инициализации UPS runtime")

            if not initialized:
                if bridge.connected.is_set():
                    bridge.reconnect_requested.clear()
                published = runtime.startup()
                # startup collects locally regardless of publication success.
                # Never repeat expensive full scans in a disconnected loop.
                initialized = True
                if backup_history is not None and bridge.connected.is_set():
                    bridge.publish_backup_history_limit(backup_history.limit)
                if published:
                    bridge.publish_ups_scan_operation(operation_payload("idle"))
                    update_manager.publish(bridge)
                    card.publish()
                    log.info("Первичная публикация MQTT завершена")
                else:
                    log.warning(
                        "Первичная публикация MQTT выполнена не полностью; "
                        "будет повторена после следующего MQTT reconnect"
                    )

            if initialized:
                if bridge.reconnect_requested.is_set():
                    update_manager.publish(bridge)
                    card.publish()
                memory_reconnected = bridge.reconnect_requested.is_set()
                if card.state == "running" and card.operation in {"check", "install"}:
                    # Avoid starting an unrelated operation behind the active card.
                    bridge.refresh_requested.clear()
                runtime.process_events()
                # Cheap reconciliation when the journal stream is unavailable;
                # sparse safety reconciliation when it is healthy.
                target_interval = (
                    EVENT_RECONCILE_SECONDS if guest_event_monitor.healthy
                    else SLOW_SECONDS
                )
                if guest_reconcile_interval != target_interval:
                    runtime.scheduler.set_interval(
                        "guests", target_interval, now=time.monotonic(), preserve_due=True
                    )
                    guest_reconcile_interval = target_interval
                if guest_event_pending.is_set():
                    guest_event_pending.clear()
                    # A late task completion must be reflected even after a
                    # bounded retry gave up waiting for its shutdown record.
                    try:
                        shutdown_history_tracker.refresh_current_guest_shutdowns()
                    except Exception:
                        log.exception("Не удалось прочитать новое событие shutdown")
                    runtime.run_collection(("guests",))
                    # The PVE RRD state cache can lag the completed task event.
                    guest_event_followup_at = time.monotonic() + 5.0
                elif (
                    guest_event_followup_at is not None
                    and time.monotonic() >= guest_event_followup_at
                ):
                    guest_event_followup_at = None
                    runtime.run_collection(("guests",))
                runtime.tick(time.monotonic())

                if memory_pending is not None and memory_pending.done():
                    try:
                        memory_pending.result()
                    except Exception:
                        log.exception("Не удалось проверить OOM / Memory Pressure")
                    finally:
                        memory_pending = None
                    bridge.publish_memory_diagnostics(memory_monitor.payload())

                memory_now = time.monotonic()
                if (
                    memory_pending is None and memory_monitor.pending_machine_events
                    and bridge.connected.is_set() and memory_now >= memory_event_retry_at
                ):
                    memory_event_retry_at = memory_now + 5.0
                    try:
                        memory_monitor.flush_pending(bridge)
                    except Exception:
                        log.exception("Memory event outbox delivery failed")
                memory_interval = runtime.settings.get("memory_check_interval") * 60
                if (
                    memory_pending is None
                    and (
                        memory_last_check is None
                        or memory_now - memory_last_check >= memory_interval
                    )
                ):
                    memory_last_check = memory_now
                    memory_pending = memory_worker.submit(
                        memory_monitor.scan,
                        datetime.now(timezone.utc),
                        runtime._inventory().get("guests"),
                    )
                elif memory_reconnected:
                    bridge.publish_memory_diagnostics(memory_monitor.payload())

                if backup_history is not None and backup_reader is not None:
                    if backup_event_pending.is_set():
                        backup_event_pending.clear()
                        backup_last_check = None
                    while not bridge.backup_limit_updates.empty():
                        requested_limit = bridge.backup_limit_updates.get_nowait()
                        if backup_history.set_limit(requested_limit):
                            bridge.publish_backup_history_limit(backup_history.limit)
                            backup_last_check = None
                    if backup_pending is not None and backup_pending.done():
                        try:
                            backup_history.process(backup_pending.result())
                            backup_event_flush_at = 0.0
                        except Exception:
                            log.exception("Read-only Proxmox backup history scan failed")
                            backup_history.snapshot = {
                                **backup_history.snapshot, "coverage": "unavailable",
                            }
                        current_view = backup_history.view()
                        current_content = {
                            key: value for key, value in current_view.items()
                            if key != "observed_at"
                        }
                        if current_content != backup_last_published:
                            backup_publish_due = True
                        backup_pending = None
                    if memory_reconnected:
                        backup_publish_due = True
                        bridge.publish_backup_history_limit(backup_history.limit)
                    if backup_publish_due and bridge.connected.is_set():
                        current_view = backup_history.view()
                        if bridge.publish_backup_history(current_view):
                            backup_last_published = {
                                key: value for key, value in current_view.items()
                                if key != "observed_at"
                            }
                            backup_publish_due = False
                    backup_now = time.monotonic()
                    if (backup_pending is None and
                            (backup_last_check is None or
                             backup_now - backup_last_check >= BACKUP_POLL_SECONDS)):
                        backup_last_check = backup_now
                        backup_pending = backup_worker.submit(
                            backup_reader.read, backup_history.limit
                        )
                    if bridge.connected.is_set() and backup_now >= backup_event_flush_at:
                        backup_event_flush_at = backup_now + BACKUP_POLL_SECONDS
                        backup_history.flush_events(bridge.publish_backup_event)

                # Reuse the existing scan and runtime activation path. No new service.
                manual_ups_scan = bridge.ups_scan_requested.is_set()
                auto_ups_scan = (ups_runtime is None and time.monotonic() >= next_auto_ups_scan)
                if auto_ups_scan:
                    next_auto_ups_scan = time.monotonic() + 120.0
                    auto_ups_scan = shutil.which("upsc") is not None
                if manual_ups_scan or auto_ups_scan:
                    bridge.ups_scan_requested.clear()
                    scan_started_at = _now_iso()
                    scan_started_monotonic = time.monotonic()
                    bridge.ups_scan_in_progress.set()
                    if manual_ups_scan:
                        bridge.publish_ups_scan_operation(
                            operation_payload("updating", started_at=scan_started_at)
                        )
                    try:
                        scanner.config = resolve_ups_config(config.ups)
                        outcome = scanner.scan()
                        if manual_ups_scan or outcome.count:
                            bridge.publish_ups_scan_state(outcome.payload())
                        if manual_ups_scan:
                            bridge.publish_ups_scan_operation(
                                operation_payload(
                                    "error" if outcome.error else "idle",
                                    started_at=scan_started_at,
                                    finished_at=_now_iso(),
                                    duration_seconds=time.monotonic() - scan_started_monotonic,
                                    error=outcome.error,
                                )
                            )
                        if manual_ups_scan or outcome.count:
                            log.info("Сканирование UPS: %s", outcome.result)

                        if outcome.selected_name is not None:
                            ups_debug.set_config(replace(
                                scanner.config, enabled=True, name=outcome.selected_name
                            ))
                            if not runtime.set_ups_configured(True):
                                log.warning("Не удалось опубликовать факт настройки UPS")
                            if (ups_runtime is None or outcome.selection_changed
                                    or ups_runtime.config != replace(scanner.config, enabled=True, name=outcome.selected_name)):
                                ups_runtime = build_ups_runtime(
                                    config,
                                    bridge,
                                    selected_name=outcome.selected_name,
                                    state_dir=state_dir,
                                    shutdown_history_tracker=shutdown_history_tracker,
                                    guest_inventory_reader=lambda: topology.current_guest_ids,
                                    ups_debug=ups_debug,
                                )
                                ups_startup_attempted = False
                            elif outcome.selected_name in outcome.names:
                                ups_runtime.manual_refresh()
                    except Exception as exc:
                        bridge.publish_ups_scan_operation(
                            operation_payload(
                                "error",
                                started_at=scan_started_at,
                                finished_at=_now_iso(),
                                duration_seconds=(
                                    time.monotonic() - scan_started_monotonic
                                ),
                                error=f"{type(exc).__name__}: {exc}",
                            )
                        )
                        raise
                    finally:
                        bridge.ups_scan_in_progress.clear()

            # Independent of HA/MQTT initialization: an outage must still be
            # recorded locally when the broker is unavailable.
            if nfs_pending is not None and nfs_pending.done():
                try:
                    nfs_pending.result()
                except Exception:
                    log.exception("Ошибка пассивного NFS мониторинга")
                finally:
                    nfs_pending = None
            nfs_now = time.monotonic()
            if (
                nfs_monitor is not None
                and nfs_pending is None
                and (nfs_last_check is None or nfs_now - nfs_last_check >= NFS_POLL_SECONDS)
            ):
                nfs_last_check = nfs_now
                nfs_pending = nfs_worker.submit(nfs_monitor.scan)

            identity_reconnect = debug_reconnected and bridge.connected.is_set()
            if host_identity.refresh(now=time.monotonic(), force=identity_reconnect) or identity_reconnect:
                bridge.publish_host_identity(host_identity.value)
            local_status.update(
                bridge.diagnostics(), host_identity.value, runtime, ups_runtime,
                agent_process_cpu=agent_cpu.snapshot(),
            )
            bridge.wake_requested.wait(1.0)
            bridge.wake_requested.clear()
    finally:
        guest_event_monitor.stop()
        if backup_reader is not None:
            backup_reader.cancel()
        backup_worker.shutdown(wait=False, cancel_futures=True)
        memory_worker.shutdown(wait=False, cancel_futures=True)
        nfs_worker.shutdown(wait=False, cancel_futures=True)
        ups_diagnostics.close()
        telemetry_runner.stop()
        ups_debug.close()
        bridge.stop()
        log.info("DigitalHouses PVE Agent остановлен")

    return RESTART_EXIT_CODE if restart_requested else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="digitalhouses_pve_agent")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Validate configuration and exit.",
    )
    parser.add_argument("--check-telemetry-consent", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--ups-policy-preflight",
        action="store_true",
        help="Read UPS/NUT/PVE safety state, print JSON, and exit without MQTT.",
    )
    parser.add_argument(
        "--uninstall-mqtt-cleanup",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--migration-mqtt-cleanup",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()

    config = load_config(args.config)
    if args.migration_mqtt_cleanup:
        identity = resolve_identity(config.general)
        _configure_logging(config.general.log_level)
        return 0 if cleanup_legacy_mqtt_namespace(config, identity) else 3
    if args.uninstall_mqtt_cleanup:
        identity = resolve_identity(config.general)
        _configure_logging(config.general.log_level)
        return 0 if cleanup_mqtt(config, identity) else 3
    if args.check_telemetry_consent:
        if not config.telemetry.activation_allowed:
            print("Policy 3 acceptance required; run the installer to activate.", file=sys.stderr)
            return 1
        return 0
    if args.check_config:
        resolve_identity(config.general)
        return 0
    if args.ups_policy_preflight:
        report = build_ups_policy_preflight(config, state_dir=args.state_dir)
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        return 0 if report.ready else 2

    _configure_logging(config.general.log_level)
    if not config.telemetry.activation_allowed:
        logging.getLogger("digitalhouses_pve_agent").error(
            "Policy 3 acceptance required; run the installer to activate this installation."
        )
        return 0  # No systemd restart loop for refused activation.
    return run(config, state_dir=args.state_dir, config_path=args.config)


if __name__ == "__main__":
    raise SystemExit(main())
