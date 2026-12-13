from __future__ import annotations

import subprocess
import json
import platform
import time
from collections.abc import Callable
from pathlib import Path

from .config import UpsConfig
from .guest_runtime_files import read_runtime_running_ids
from .pve_cache import parse_pve_vmlist, read_pve_rrd
from .ups_policy import (
    GuestShutdownTask,
    PolicySafetyFacts,
    PolicyValidationError,
    calculate_guest_shutdown_budget,
)
from .ups_shutdown_policy import UpsShutdownPolicy, read_shutdown_policy


DEFAULT_QEMU_DIR = Path("/etc/pve/qemu-server")
DEFAULT_LXC_DIR = Path("/etc/pve/lxc")
DEFAULT_DATACENTER_PATH = Path("/etc/pve/datacenter.cfg")


def _read_key_values(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    result: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip()] = value.strip()
    return result


def _startup_values(text: str | None) -> tuple[int | None, int]:
    order: int | None = None
    timeout = 180
    if not text:
        return order, timeout
    for item in text.split(","):
        key, separator, value = item.strip().partition("=")
        if not separator:
            continue
        try:
            number = int(value.strip())
        except ValueError:
            continue
        if key.strip() == "order":
            order = number
        elif key.strip() == "down" and number >= 0:
            timeout = number
    return order, timeout


def _running_ids(output: str) -> set[int]:
    running: set[int] = set()
    for raw in output.splitlines():
        parts = raw.split()
        if not parts or not parts[0].isdigit():
            continue
        if any(part.casefold() == "running" for part in parts[1:4]):
            running.add(int(parts[0]))
    return running


def _run_text(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    command: list[str],
    *,
    timeout: float = 5.0,
) -> str:
    try:
        completed = runner(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PolicyValidationError(
            f"Не удалось получить данные Proxmox/NUT: {command[0]}."
        ) from exc
    if completed.returncode != 0:
        raise PolicyValidationError(
            f"Не удалось получить данные Proxmox/NUT: {command[0]}."
        )
    return completed.stdout or ""


def _guest_tasks(directory: Path, running_ids: set[int]) -> list[GuestShutdownTask]:
    tasks: list[GuestShutdownTask] = []
    try:
        paths = sorted(directory.glob("*.conf"))
    except OSError as exc:
        raise PolicyValidationError(
            f"Не удалось прочитать конфигурацию Proxmox: {directory}."
        ) from exc

    for path in paths:
        try:
            vmid = int(path.stem)
        except ValueError:
            continue
        config = _read_key_values(path)
        if config.get("template", "0") == "1":
            continue
        onboot = config.get("onboot", "0") == "1"
        if not onboot and vmid not in running_ids:
            continue
        order, timeout = _startup_values(config.get("startup"))
        tasks.append(
            GuestShutdownTask(
                vmid=vmid,
                order=order,
                timeout_seconds=timeout,
            )
        )
    return tasks


def _max_workers(
    datacenter_path: Path,
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> int:
    config = _read_key_values(datacenter_path)
    raw = config.get("max_workers")
    if raw is not None:
        try:
            workers = int(raw)
        except ValueError as exc:
            raise PolicyValidationError(
                "Некорректный max_workers в datacenter.cfg."
            ) from exc
        if workers < 1:
            raise PolicyValidationError(
                "Некорректный max_workers в datacenter.cfg."
            )
        return workers

    output = _run_text(runner, ["nproc"], timeout=3.0).strip()
    try:
        workers = int(output)
    except ValueError as exc:
        raise PolicyValidationError("Не удалось определить число CPU Proxmox.") from exc
    if workers < 1:
        raise PolicyValidationError("Не удалось определить число CPU Proxmox.")
    return workers


def _ups_poweroff_delay(
    config: UpsConfig,
    runner: Callable[..., subprocess.CompletedProcess[str]],
) -> int:
    target = f"{config.name}@{config.host}:{config.port}"
    output = _run_text(
        runner,
        ["upsc", target, "ups.delay.shutdown"],
        timeout=config.command_timeout_seconds,
    ).strip()
    try:
        delay = int(float(output))
    except ValueError as exc:
        raise PolicyValidationError(
            "NUT не сообщил задержку выключения выхода UPS."
        ) from exc
    if delay < 0:
        raise PolicyValidationError(
            "NUT сообщил некорректную задержку выключения выхода UPS."
        )
    return delay


def read_policy_safety_facts(
    config: UpsConfig,
    *,
    qemu_dir: Path = DEFAULT_QEMU_DIR,
    lxc_dir: Path = DEFAULT_LXC_DIR,
    datacenter_path: Path = DEFAULT_DATACENTER_PATH,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    shutdown_policy_reader: Callable[[], UpsShutdownPolicy] = read_shutdown_policy,
) -> PolicySafetyFacts:
    qemu_running = _running_ids(_run_text(runner, ["qm", "list"]))
    lxc_running = _running_ids(_run_text(runner, ["pct", "list"]))

    return _policy_facts(config, qemu_dir, lxc_dir, datacenter_path, runner,
                         shutdown_policy_reader, qemu_running, lxc_running)


def _policy_facts(config, qemu_dir, lxc_dir, datacenter_path, runner,
                  shutdown_policy_reader, qemu_running, lxc_running):
    tasks = _guest_tasks(qemu_dir, qemu_running)
    tasks.extend(_guest_tasks(lxc_dir, lxc_running))
    workers = _max_workers(datacenter_path, runner)
    guest_budget = calculate_guest_shutdown_budget(tasks, max_workers=workers)

    shutdown_policy = shutdown_policy_reader()
    hostsync = shutdown_policy.hostsync_seconds
    finaldelay = shutdown_policy.finaldelay_seconds
    if hostsync is None or hostsync < 0:
        raise PolicyValidationError("В NUT не определен корректный HOSTSYNC.")
    if finaldelay is None or finaldelay < 0:
        raise PolicyValidationError("В NUT не определен корректный FINALDELAY.")

    return PolicySafetyFacts(
        guest_shutdown_budget_seconds=guest_budget,
        hostsync_seconds=hostsync,
        finaldelay_seconds=finaldelay,
        ups_poweroff_delay_seconds=_ups_poweroff_delay(config, runner),
    )

def _local_inventory(*, pve_root: Path, node_name: str,
                     qemu_dir: Path, lxc_dir: Path):
    raw = json.loads((pve_root / ".vmlist").read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("ids"), dict):
        raise ValueError("invalid VM inventory")
    inventory = parse_pve_vmlist(raw)
    if len(inventory.guests) != len(raw["ids"]):
        raise ValueError("unsupported VM inventory")
    local = {i.vmid: i for i in inventory.guests.values() if i.node == node_name}
    expected = {kind: {i.vmid for i in local.values() if i.kind == kind}
                for kind in ("vm", "lxc")}
    for kind, directory in (("vm", qemu_dir), ("lxc", lxc_dir)):
        entries = {f.stem for f in directory.iterdir()
                   if f.suffix == ".conf" and f.stem.isdigit()}
        if entries != expected[kind]:
            raise ValueError("guest configuration inventory changed")
        for vmid in entries:
            (directory / f"{vmid}.conf").read_text(encoding="utf-8")
    return raw, local, expected


def _runtime_running_ids(*, pve_root: Path, node_name: str,
                         qemu_dir: Path, lxc_dir: Path,
                         qemu_runtime: Path, proc_root: Path) -> tuple[set[int], set[int]]:
    before, _, expected = _local_inventory(pve_root=pve_root, node_name=node_name,
        qemu_dir=qemu_dir, lxc_dir=lxc_dir)
    running = read_runtime_running_ids(qemu_runtime=qemu_runtime, proc_root=proc_root,
                                       vm_ids=expected["vm"], ct_ids=expected["lxc"])
    after, _, _ = _local_inventory(pve_root=pve_root, node_name=node_name,
        qemu_dir=qemu_dir, lxc_dir=lxc_dir)
    if after != before:
        raise ValueError("guest inventory changed during runtime read")
    for ids, directory in (
        (running[0], qemu_dir),
        (running[1], lxc_dir),
    ):
        for vmid in tuple(ids):
            config = _read_key_values(directory / f"{vmid}.conf")
            template = config.get("template", "0").strip().casefold()
            if template not in {"0", "1", "false", "true", "no", "yes", "off", "on"}:
                raise ValueError("guest template state is unknown")
            if template in {"1", "true", "yes", "on"}:
                ids.discard(vmid)
    return running


def _cached_running_ids(*, pve_root: Path, node_name: str, now_epoch: float,
                        qemu_dir: Path, lxc_dir: Path,
                        rrd_path: Path | None = None) -> tuple[set[int], set[int]]:
    """Only a complete, fresh local inventory can support shutdown budgeting."""
    raw, local, _ = _local_inventory(pve_root=pve_root, node_name=node_name,
        qemu_dir=qemu_dir, lxc_dir=lxc_dir)
    runtime = read_pve_rrd(rrd_path or pve_root / ".rrd", node_name=node_name,
                           now_epoch=now_epoch, stale_after_seconds=30)
    if runtime.node is None or not 0 <= now_epoch - runtime.node.ctime <= 30:
        raise ValueError("node RRD is unavailable")
    if set(runtime.guests) != set(local):
        raise ValueError("guest RRD inventory does not match local inventory")
    running = {"vm": set(), "lxc": set()}
    for vmid, item in local.items():
        guest = runtime.guests.get(vmid)
        if (guest is None or guest.status not in {"running", "stopped"}
                or guest.template is None
                or not 0 <= now_epoch - guest.ctime <= 30):
            raise ValueError("guest RRD incomplete or stale")
        directory = qemu_dir if item.kind == "vm" else lxc_dir
        config = _read_key_values(directory / f"{vmid}.conf")
        config_template = config.get("template", "0").strip().casefold() in {
            "1", "true", "yes", "on"
        }
        if guest.template != config_template:
            raise ValueError("guest template state does not match configuration")
        if guest.status == "running" and not config_template:
            running[item.kind].add(int(vmid))
    # Detect concurrent changes during the read.
    if json.loads((pve_root / ".vmlist").read_text(encoding="utf-8")) != raw:
        raise ValueError("guest inventory changed during read")
    return running["vm"], running["lxc"]


def read_complete_running_ids(
    *,
    pve_root: Path,
    node_name: str,
    now_epoch: float,
    qemu_dir: Path = DEFAULT_QEMU_DIR,
    lxc_dir: Path = DEFAULT_LXC_DIR,
    qemu_runtime: Path = Path("/run/qemu-server"),
    proc_root: Path = Path("/proc"),
    rrd_path: Path | None = None,
) -> tuple[set[int], set[int]]:
    """Return running guests only when one complete local inventory source is valid."""
    try:
        return _cached_running_ids(
            pve_root=pve_root,
            node_name=node_name,
            now_epoch=now_epoch,
            qemu_dir=qemu_dir,
            lxc_dir=lxc_dir,
            rrd_path=rrd_path,
        )
    except (OSError, ValueError, UnicodeError):
        return _runtime_running_ids(
            pve_root=pve_root,
            node_name=node_name,
            qemu_dir=qemu_dir,
            lxc_dir=lxc_dir,
            qemu_runtime=qemu_runtime,
            proc_root=proc_root,
        )


def read_passive_policy_facts(
    config: UpsConfig, *, pve_root: Path = Path("/etc/pve"),
    node_name: str | None = None, now_epoch: Callable[[], float] = time.time,
    qemu_runtime: Path = Path("/run/qemu-server"), proc_root: Path = Path("/proc"),
    qemu_dir: Path = DEFAULT_QEMU_DIR, lxc_dir: Path = DEFAULT_LXC_DIR,
    datacenter_path: Path = DEFAULT_DATACENTER_PATH,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    shutdown_policy_reader: Callable[[], UpsShutdownPolicy] = read_shutdown_policy,
) -> PolicySafetyFacts:
    """Dashboard-only estimate. The root apply/CLI path remains live."""
    try:
        qemu, lxc = read_complete_running_ids(
            pve_root=pve_root,
            node_name=node_name or platform.node(),
            now_epoch=now_epoch(),
            qemu_dir=qemu_dir,
            lxc_dir=lxc_dir,
            qemu_runtime=qemu_runtime,
            proc_root=proc_root,
        )
    except (OSError, ValueError, UnicodeError):
        return read_policy_safety_facts(
            config,
            qemu_dir=qemu_dir,
            lxc_dir=lxc_dir,
            datacenter_path=datacenter_path,
            runner=runner,
            shutdown_policy_reader=shutdown_policy_reader,
        )
    return _policy_facts(config, qemu_dir, lxc_dir, datacenter_path, runner,
                         shutdown_policy_reader, qemu, lxc)
