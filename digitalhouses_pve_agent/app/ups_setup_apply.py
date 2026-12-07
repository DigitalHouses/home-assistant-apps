"""Fixed, one-step-at-a-time NUT commissioning operations.

Invoked only by the installed root-owned systemd oneshot. The monitoring daemon
cannot write /etc/nut under ProtectSystem=full. All actions are fail-closed:
an existing external or multi-UPS installation is deliberately not rewritten.
No action issues FSD, ups output commands, guest shutdown or reboot.
"""
from __future__ import annotations

import argparse
import fcntl
import grp
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .cli import set_config
from .config import UpsConfig, load_config
from .restart_safety import guard_restart
from .state_store import StateStore
from .ups_nut import NutReadError, read_ups
from .ups_shutdown_policy import _directive_map
from .ups_setup import (
    DRIVER_PATTERN, VALID_STAGES, POWERDOWN_FLAG, USB_IDENTITY_DRIVERS, driver_options, service_status,
    setup_snapshot, usb_ups_devices,
)

DEFAULT_CONFIG = Path("/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf")
DEFAULT_STATE = Path("/var/lib/digitalhouses_pve_agent")
DEFAULT_NUT = Path("/etc/nut")
DEFAULT_HELPER = Path("/opt/digitalhouses/digitalhouses_pve_agent/bin/digitalhouses-pve-agent-ups-policy-cmd")


class UpsSetupError(RuntimeError):
    pass


def run_checked(args: list[str], *, timeout: float = 30, runner: Callable = subprocess.run) -> None:
    try:
        completed = runner(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpsSetupError(f"Не удалось выполнить {args[0]}") from exc
    if completed.returncode != 0:
        raise UpsSetupError(f"Не удалось выполнить {args[0]} (код {completed.returncode})")


def live_ol(name: str, *, runner: Callable = subprocess.run) -> bool:
    try:
        result = runner(["upsc", f"{name}@127.0.0.1:3493", "ups.status"],
                        capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    flags = set((result.stdout or "").strip().split())
    return result.returncode == 0 and "OL" in flags and not flags.intersection(
        {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB"}
    )


def await_live_ol(
    name: str,
    *,
    runner: Callable = subprocess.run,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    timeout_seconds: float = 12.0,
) -> bool:
    """Wait for upsd to reattach to an already-online UPS after restart.

    No missing/stale response is considered healthy. A *real* non-OL status
    immediately aborts so we never activate anything on battery power.
    The retry is limited to a freshly started/restarted service, not the
    initial safety guard.
    """
    deadline = monotonic() + max(0.0, timeout_seconds)
    while True:
        try:
            result = runner(
                ["upsc", f"{name}@127.0.0.1:3493", "ups.status"],
                capture_output=True, text=True, timeout=3.0, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and result.returncode == 0:
            tokens = set((result.stdout or "").strip().split())
            if tokens:
                return "OL" in tokens and not tokens.intersection(
                    {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB"}
                )
        remaining = deadline - monotonic()
        if remaining <= 0:
            return False
        sleep(min(0.5, remaining))


def _read(path: Path) -> str:
    try:
        if path.is_symlink():
            raise UpsSetupError(f"Символическая ссылка вместо конфигурации: {path.name}")
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _sections(text: str) -> list[str]:
    return [name.strip() for name in re.findall(r"^[ \t]*\[([^\]\r\n]+)\][ \t]*(?:#.*)?$", text, re.M)]


def _new_usb_options(driver: str, device: dict[str, str]) -> dict[str, str]:
    """Use only documented USB selector options; never copy HID delay units to Qx."""
    if driver not in USB_IDENTITY_DRIVERS:
        return {}
    vid, pid = device.get("vid", ""), device.get("pid", "")
    if not all(re.fullmatch(r"[0-9a-f]{4}", value) for value in (vid, pid)):
        raise UpsSetupError("USB VID/PID не подтверждены")
    options = {"vendorid": vid, "productid": pid}
    serial = device.get("serial", "")
    if serial:
        # The discovery collector caps serial at 100 characters. Refuse an
        # ambiguous/truncated value or unsupported INI/regex characters rather
        # than widen the match or insert untrusted configuration directives.
        if not re.fullmatch(r"[A-Za-z0-9_. -]{1,99}", serial):
            raise UpsSetupError("Серийный номер USB требует ручной настройки")
        options["serial"] = serial.replace(".", "[.]")
    if driver == "usbhid-ups" and vid == "0764":
        # Debian NUT usbhid-ups(8): CyberPower firmware may round seconds
        # down to whole minutes; 60/120 avoid the old 20/30-second defaults.
        options.update(offdelay="60", ondelay="120")
    return options


def _verify_usb_options(name: str, driver: str, options: dict[str, str],
                        device: dict[str, str], *, runner: Callable) -> None:
    """Read actual NUT evidence once after the bounded OL startup check."""
    try:
        sample = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
    except NutReadError as exc:
        raise UpsSetupError("NUT: параметры нового драйвера не подтверждены") from exc
    if (sample.driver_name != driver or not sample.line_power or
            set(sample.status_tokens) & {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB", "OFF", "ALARM"}):
        raise UpsSetupError("NUT: драйвер или безопасное питание не подтверждены")
    _verify_observed_options(sample, options, device)


def _verify_observed_options(sample, options: dict[str, str], device: dict[str, str]) -> None:
    for key, expected in options.items():
        if key in ("offdelay", "ondelay"):
            live = sample.ups_shutdown_delay_seconds if key == "offdelay" else sample.ups_start_delay_seconds
            if live != int(expected):
                raise UpsSetupError(f"NUT: {key} не подтверждён")
        elif key in ("vendorid", "productid"):
            observed = sample.raw.get("ups." + key)
            configured = sample.raw.get("driver.parameter." + key)
            if (observed is not None and observed.lower() != expected or
                    configured is not None and configured.lower() != expected or
                    observed is None and configured is None):
                raise UpsSetupError(f"NUT: {key} не подтверждён")
        elif key == "serial":
            configured = sample.raw.get("driver.parameter.serial")
            if (sample.serial is not None and sample.serial != device["serial"] or
                    configured is not None and configured != expected or
                    sample.serial is None and configured is None):
                raise UpsSetupError("NUT: serial не подтверждён")


def _native_powerdown_hook() -> bool:
    # Read the installed Debian/Proxmox integration only; never execute it.
    if not shutil.which("upsmon") or not shutil.which("upsdrvctl"):
        return False
    for root in (Path("/usr/lib/systemd/system-shutdown"), Path("/lib/systemd/system-shutdown")):
        for name in ("nutshutdown", "99-nutshutdown"):
            path = root / name
            if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK):
                continue
            content = _read(path)
            if "upsmon -K" in content and "upsdrvctl shutdown" in content:
                return True
    return False


def _activation_config(original: str) -> str:
    # Preserve other directives, but reject an ambiguous/manual flag path.
    directives = _directive_map(original)
    flag = directives.get("POWERDOWNFLAG", [])
    if flag and flag != [[str(POWERDOWN_FLAG)]]:
        raise UpsSetupError("Нестандартный POWERDOWNFLAG; требуется ручной аудит")
    if os.path.lexists(POWERDOWN_FLAG):
        raise UpsSetupError("Файл POWERDOWNFLAG уже существует; требуется ручной аудит")
    if not _native_powerdown_hook():
        raise UpsSetupError("Нативный NUT shutdown hook не подтверждён")
    # Configure the flag only together with real host shutdown authority.
    updated = original.replace('SHUTDOWNCMD "/bin/true"', 'SHUTDOWNCMD "/sbin/shutdown -h now"')
    if not flag:
        updated = updated.rstrip() + f'\nPOWERDOWNFLAG "{POWERDOWN_FLAG}"\n'
    return updated


def _backup_and_write(updates: dict[Path, str], *, state_dir: Path) -> dict[Path, tuple[bytes | None, int, int, int]]:
    """Backup every target before the first write; restore all on write failure."""
    changed = {path: data for path, data in updates.items() if _read(path) != data}
    if not changed:
        return {}
    if any(path.is_symlink() for path in changed):
        raise UpsSetupError("Обнаружена ссылка на конфигурационный файл")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = state_dir / "nut_setup_backups" / stamp
    backup.mkdir(parents=True, exist_ok=False, mode=0o700)
    restore: dict[Path, tuple[bytes | None, int, int, int]] = {}
    for path in changed:
        if path.exists():
            info = path.stat()
            restore[path] = (path.read_bytes(), info.st_mode & 0o777, info.st_uid, info.st_gid)
            shutil.copy2(path, backup / (path.parent.name + "-" + path.name))
        else:
            restore[path] = (None, 0o640, os.getuid(), _nut_gid())
    try:
        for path, new_data in changed.items():
            prev, mode, uid, gid = restore[path]
            if path.name in {"upsmon.conf", "upsd.users"}:
                mode = 0o640
                gid = _nut_gid()
            _atomic_replace(path, new_data.encode("utf-8"), mode, uid, gid)
    except Exception:
        _restore_changes(restore)
        raise
    return restore


def _restore_changes(restore: dict[Path, tuple[bytes | None, int, int, int]]) -> None:
    for path, (previous, mode, uid, gid) in restore.items():
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            _atomic_replace(path, previous, mode, uid, gid)


def _nut_gid() -> int:
    try:
        return grp.getgrnam("nut").gr_gid
    except KeyError:
        return 0


def _atomic_replace(path: Path, content: bytes, mode: int, uid: int, gid: int) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".dh-ups-", dir=path.parent)
    tmp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
            os.fchmod(handle.fileno(), mode)
            os.fchown(handle.fileno(), uid, gid)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _single_ups(config, state_dir: Path, nut_dir: Path) -> str:
    # Fully managed local USB-only site. Protect all remote or multi-UPS setups.
    from .ups_setup import _configured_name, _managed_source
    if not _managed_source(config, nut_dir):
        raise UpsSetupError("Существующий сетевой/SNMP NUT не изменяется автоматически")
    name = _configured_name(config, state_dir, nut_dir)
    if not DRIVER_PATTERN.fullmatch(name):
        raise UpsSetupError("Недопустимое имя UPS")
    names = _sections(_read(nut_dir / "ups.conf"))
    if len(names) > 1 or names and names != [name]:
        raise UpsSetupError("Обнаружена нестандартная конфигурация нескольких UPS")
    return name


def execute(
    stage: str,
    *,
    state_dir: Path = DEFAULT_STATE,
    nut_dir: Path = DEFAULT_NUT,
    app_conf: Path = DEFAULT_CONFIG,
    sysfs_root: Path = Path("/sys/bus/usb/devices"),
    runner: Callable = subprocess.run,
) -> str:
    if stage not in VALID_STAGES:
        raise UpsSetupError("Неизвестное действие настройки")
    if os.geteuid() != 0:
        raise UpsSetupError("Настройка NUT выполняется только системной службой root")
    devices = usb_ups_devices(sysfs_root)
    if len(devices) != 1:
        raise UpsSetupError("Нужен ровно один однозначно обнаруженный USB UPS")
    config = load_config(app_conf)
    name = _single_ups(config, state_dir, nut_dir)
    guard_restart(config, state_dir=state_dir, allow_nut_unavailable=(stage in {"install", "driver", "server"}))
    if stage == "install":
        from .ups_setup import _has_nut
        if _has_nut():
            return "NUT уже установлен"
        run_checked(["apt-get", "install", "-y", "--no-install-recommends",
                     "nut-server", "nut-client"], timeout=240, runner=runner)
        if not _has_nut():
            raise UpsSetupError("APT завершился, но утилиты NUT не найдены")
        return "NUT установлен"

    if not shutil.which("upsc") or not shutil.which("upsd"):
        raise UpsSetupError("Сначала установите NUT")

    if stage == "server":
        if service_status(f"nut-driver@{name}.service", runner=runner) != "active":
            raise UpsSetupError("Сначала запустите NUT driver")
        run_checked(["systemctl", "start", "nut-server.service"], runner=runner)
        if not await_live_ol(name, runner=runner):
            raise UpsSetupError("NUT Server не подтвердил питание от сети")
        return "NUT Server работает"

    if stage == "driver":
        state = StateStore(state_dir / "ups_setup_driver.json").load()
        driver = state.get("driver")
        if not isinstance(driver, str) or driver not in driver_options():
            raise UpsSetupError("Сначала выберите установленный драйвер NUT")
        if driver in {"snmp-ups", "netxml-ups", "powerman-pdu"}:
            raise UpsSetupError("Сетевой драйвер не настраивается как локальный USB UPS")
        if service_status("nut-monitor.service", runner=runner) not in {"inactive", "failed"}:
            raise UpsSetupError("NUT Monitor не подтверждён как остановленный; ручной аудит")
        paths = {nut_dir / name for name in ("ups.conf","nut.conf","upsd.conf")}
        values = {path.name: _read(path) for path in paths}
        options: dict[str, str] = {}
        fresh = not _sections(values["ups.conf"])
        if not fresh:
            existing = re.search(r'^\s*driver\s*=\s*"?([a-zA-Z0-9_-]+)"?\s*(?:#.*)?$', values["ups.conf"], re.M)
            if not existing or existing.group(1) != driver:
                raise UpsSetupError("Рабочая конфигурация драйвера отличается; ручной аудит")
        else:
            # Debian's unconfigured package has a global maxretry setting.
            # Preserve it and comments; reject all other unrecognized content.
            active = [line.split("#", 1)[0].strip() for line in values["ups.conf"].splitlines()]
            if any(line and not re.fullmatch(r"maxretry\s*=\s*[0-9]+", line) for line in active):
                raise UpsSetupError("Нестандартный ups.conf; требуется ручной аудит")
            options = _new_usb_options(driver, devices[0])
            if values["ups.conf"].strip():
                values["ups.conf"] = values["ups.conf"].rstrip() + "\n\n"
            values["ups.conf"] += f"[{name}]\n    driver = {driver}\n    port = auto\n"
            values["ups.conf"] += "".join(f'    {key} = "{value}"\n' if key == "serial"
                                          else f"    {key} = {value}\n"
                                          for key, value in options.items())
        mode_pattern = r"^[ \t]*MODE[ \t]*=[ \t]*([a-z]+)[ \t]*(?:#.*)?$"
        modes = re.findall(mode_pattern, values["nut.conf"], re.M)
        mode_lines = re.findall(r"^[ \t]*MODE[ \t]*=.*$", values["nut.conf"], re.M)
        if len(mode_lines) != len(modes):
            raise UpsSetupError("Нестандартный NUT MODE; требуется ручной аудит")
        if modes == ["none"] and fresh:
            values["nut.conf"] = re.sub(r"^([ \t]*MODE[ \t]*=[ \t]*)none\b", r"\g<1>standalone", values["nut.conf"], flags=re.M)
        elif modes == ["standalone"]:
            pass
        elif not modes and not any(line.strip() and not line.lstrip().startswith("#") for line in values["nut.conf"].splitlines()):
            values["nut.conf"] = values["nut.conf"].rstrip() + "\nMODE=standalone\n"
        else:
            raise UpsSetupError("NUT MODE уже настроен для другой топологии")
        listeners = _directive_map(values["upsd.conf"]).get("LISTEN", [])
        if not listeners:
            if any(line.strip() and not line.lstrip().startswith("#")
                   for line in values["upsd.conf"].splitlines()):
                raise UpsSetupError("Нестандартный upsd.conf; требуется ручной аудит")
            values["upsd.conf"] = values["upsd.conf"].rstrip() + "\nLISTEN 127.0.0.1 3493\n"
        elif listeners != [["127.0.0.1", "3493"]]:
            raise UpsSetupError("NUT Server использует другую сеть; конфигурация не меняется")
        previous_driver = service_status(f"nut-driver@{name}.service", runner=runner)
        previous_server = service_status("nut-server.service", runner=runner)
        if fresh and previous_driver not in {"inactive", "failed"}:
            raise UpsSetupError("Драйвер не подтверждён как остановленный; ручной аудит")
        if fresh and previous_server not in {"active", "inactive", "failed"}:
            raise UpsSetupError("Состояние NUT Server не подтверждено")
        if fresh and os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("Файл POWERDOWNFLAG уже существует; требуется ручной аудит")
        restore = _backup_and_write({nut_dir / key: value for key,value in values.items()}, state_dir=state_dir)
        try:
            run_checked(["systemctl", "daemon-reload"], runner=runner)
            run_checked(["systemctl", "start", f"nut-driver@{name}.service"], runner=runner)
            run_checked(["systemctl", "start", "nut-server.service"], runner=runner)
            if not await_live_ol(name, runner=runner):
                raise UpsSetupError("Драйвер не подтвердил безопасное питание OL; проверьте USB и драйвер")
            if options:
                _verify_usb_options(name, driver, options, devices[0], runner=runner)
        except Exception:
            if previous_driver in {"inactive", "failed"}:
                try:
                    run_checked(["systemctl", "stop", f"nut-driver@{name}.service"], runner=runner)
                except Exception:
                    pass
            _restore_changes(restore)
            if previous_server in {"active", "inactive", "failed"}:
                try:
                    run_checked(["systemctl", "restart" if previous_server == "active" else "stop",
                                 "nut-server.service"], runner=runner)
                except Exception:
                    pass
            raise
        # Save the confirmed UPS before later steps invoke the normal UPS
        # restart/power safety guard. Otherwise an unselected new UPS blocks
        # the following Server and PRIMARY operations.
        selection = StateStore(state_dir / "ups_selection.json")
        previous = selection.load()
        if previous.get("selected_name") != name:
            selection.save({**previous, "selected_name": name})
        return f"NUT driver {driver} подключён"

    if not live_ol(name, runner=runner):
        raise UpsSetupError("UPS не подтвердил питание от сети (OL); изменения запрещены")

    if stage == "primary":
        if service_status("nut-monitor.service", runner=runner) not in {"inactive", "failed"}:
            raise UpsSetupError("NUT Monitor не подтверждён как остановленный; ручной аудит")
        if os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("Файл POWERDOWNFLAG уже существует; требуется ручной аудит")
        users_path = nut_dir / "upsd.users"
        monitor_path = nut_dir / "upsmon.conf"
        existing_users, existing_mon = _read(users_path), _read(monitor_path)
        if re.search(r"^\s*\[dh_primary_user\]", existing_users, re.M):
            raise UpsSetupError("Учётная запись PRIMARY уже существует; проверьте конфигурацию вручную")
        if re.search(r"^\s*MONITOR\s+", existing_mon, re.M):
            raise UpsSetupError("NUT MONITOR уже задан; существующую топологию не перезаписываем")
        password = secrets.token_hex(24)
        users = existing_users.rstrip() + (
            f"\n\n[dh_primary_user]\n    password = {password}\n"
            "    upsmon primary\n    instcmds = ALL\n"
        )
        monitors = (
            f"MONITOR {name}@127.0.0.1 1 dh_primary_user {password} primary\n"
            "MINSUPPLIES 1\nPOLLFREQ 5\nPOLLFREQALERT 5\nDEADTIME 15\n"
            "HOSTSYNC 120\nFINALDELAY 5\nSHUTDOWNCMD \"/bin/true\"\n"
        )
        backups = {users_path: users, monitor_path: monitors}
        restore = _backup_and_write(backups, state_dir=state_dir)
        try:
            run_checked(["systemctl", "restart", "nut-server.service"], runner=runner)
            if not await_live_ol(name, runner=runner):
                raise UpsSetupError("После перезапуска NUT Server UPS не подтвердил OL")
            # Existing CLI atomic edit preserves all unrelated App settings.
            set_config(app_conf, [
                "ups_enabled=true", "ups_host=127.0.0.1", "ups_port=3493",
                f"ups_name={name}", "ups_command_username=dh_primary_user",
                "ups_command_password",
            ], prepare=True, hidden_values={("ups", "command_password"): password})
        except Exception:
            _restore_changes(restore)
            try:
                run_checked(["systemctl", "restart", "nut-server.service"], runner=runner)
            except Exception:
                pass
            raise
        selection = StateStore(state_dir / "ups_selection.json")
        existing = selection.load()
        if existing.get("selected_name") != name:
            selection.save({**existing, "selected_name": name})
        return "NUT PRIMARY подготовлен; требуется перезапуск агента"

    if stage == "monitor":
        if service_status("nut-monitor.service", runner=runner) == "active":
            return "NUT Monitor уже работает"
        if "primary" not in _read(nut_dir / "upsmon.conf").lower():
            raise UpsSetupError("Сначала настройте NUT PRIMARY")
        commissioning = _read(nut_dir / "upsmon.conf")
        if 'SHUTDOWNCMD "/bin/true"' not in commissioning:
            raise UpsSetupError("Монитор запускается только в безопасном commissioning-режиме")
        if _directive_map(commissioning).get("POWERDOWNFLAG") or os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("POWERDOWNFLAG в commissioning-режиме; требуется ручной аудит")
        try:
            run_checked(["systemctl", "enable", "--now", "nut-monitor.service"], runner=runner)
            if service_status("nut-monitor.service", runner=runner) != "active":
                raise UpsSetupError("NUT Monitor не запустился")
        except Exception:
            try:
                run_checked(["systemctl", "disable", "--now", "nut-monitor.service"], runner=runner)
            except Exception:
                pass
            raise
        return "NUT Monitor работает"

    # Stage activate changes the shutdown authority, never initiates shutdown.
    if service_status("nut-monitor.service", runner=runner) != "active":
        raise UpsSetupError("Для активации shutdown нужен работающий NUT Monitor")
    original = _read(nut_dir / "upsmon.conf")
    directives = _directive_map(original)
    commands = directives.get("SHUTDOWNCMD", [])
    if commands == [["/sbin/shutdown -h now"]]:
        if directives.get("POWERDOWNFLAG") != [[str(POWERDOWN_FLAG)]]:
            raise UpsSetupError("Shutdown уже активен, POWERDOWNFLAG требует ручного аудита")
        return "Shutdown PVE уже активирован"
    if commands != [["/bin/true"]] or original.count('SHUTDOWNCMD "/bin/true"') != 1:
        raise UpsSetupError("Неизвестная команда shutdown; требуется ручной аудит")
    monitors = directives.get("MONITOR", [])
    if (len(monitors) != 1 or len(monitors[0]) != 5 or
            monitors[0][0] != f"{name}@127.0.0.1" or monitors[0][-1] != "primary"):
        raise UpsSetupError("Нестандартный MONITOR; требуется ручной аудит")
    if not live_ol(name, runner=runner):
        raise UpsSetupError("UPS уже не в безопасном состоянии")
    from .ups_policy_preflight import read_policy_preflight
    report = read_policy_preflight(UpsConfig(enabled=True,name=name))
    ignored = {"shutdown_enabled"}
    blocking = [check.key for check in report.checks if not check.ok and check.key not in ignored]
    if blocking:
        raise UpsSetupError("Preflight блокирует включение shutdown: " + ", ".join(blocking))
    # Native cutoff changes the power-cycle behavior. Do not arm it for an
    # unverified driver/device or invalid power-off/restore delays.
    try:
        sample = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
    except NutReadError as exc:
        raise UpsSetupError("Задержки отключения/включения UPS не подтверждены") from exc
    if (sample.driver_name not in USB_IDENTITY_DRIVERS or not sample.line_power or
            set(sample.status_tokens) & {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB", "OFF", "ALARM"}):
        raise UpsSetupError("USB UPS не подтверждён для активации POWERDOWNFLAG")
    # The native driver must confirm the selected USB identity. Existing
    # manually configured delays may differ, provided they are safe.
    identity = _new_usb_options(sample.driver_name, devices[0])
    identity.pop("offdelay", None)
    identity.pop("ondelay", None)
    _verify_observed_options(sample, identity, devices[0])
    off, on = sample.ups_shutdown_delay_seconds, sample.ups_start_delay_seconds
    if off is None or on is None or not (0 < off < on < float("inf")):
        raise UpsSetupError("Задержки отключения/включения UPS требуют ручной настройки")
    if sample.driver_name == "usbhid-ups" and devices[0].get("vid") == "0764":
        if off < 60 or on < 120:
            raise UpsSetupError("CyberPower: требуется offdelay >= 60, ondelay >= 120")
    updated = _activation_config(original)
    restore = _backup_and_write({nut_dir / "upsmon.conf": updated}, state_dir=state_dir)
    try:
        applied = _directive_map(_read(nut_dir / "upsmon.conf"))
        if (applied.get("POWERDOWNFLAG") != [[str(POWERDOWN_FLAG)]] or
                applied.get("SHUTDOWNCMD") != [["/sbin/shutdown -h now"]]):
            raise UpsSetupError("POWERDOWNFLAG не подтверждён в upsmon.conf")
        run_checked(["systemctl", "restart", "nut-monitor.service"], runner=runner)
        if service_status("nut-monitor.service", runner=runner) != "active":
            raise UpsSetupError("NUT Monitor не подтвердил активацию")
    except Exception:
        _restore_changes(restore)
        try:
            run_checked(["systemctl", "restart", "nut-monitor.service"], runner=runner)
        except Exception:
            pass
        raise
    return "Shutdown PVE активирован"


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=VALID_STAGES)
    args = parser.parse_args(argv)
    state = StateStore(DEFAULT_STATE / "ups_setup_operation.json")
    lock = DEFAULT_STATE / "ups_setup.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            outcome = execute(args.stage)
            state.save({"stage": args.stage, "state": "success", "message": outcome})
            return 0
        except Exception as exc:
            # Never persist traceback, credentials or file contents in MQTT status.
            state.save({"stage": args.stage, "state": "error",
                        "message": f"{type(exc).__name__}: {str(exc)[:160]}"})
            return 1


if __name__ == "__main__":
    raise SystemExit(cli())
