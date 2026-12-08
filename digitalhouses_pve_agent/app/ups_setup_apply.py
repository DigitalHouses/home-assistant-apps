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
import hashlib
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
from .ups_nut_settings import (NutSettingsError, DRIVER_FIELDS, MONITOR_FIELDS,
    configured_values, read_files, revision, validated_driver_options, edit_files, validate_changes, consume_request,
    usb_identity, missing_usb_settings, append_missing_usb_settings)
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
        {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB", "OFF", "ALARM", "CAL"}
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
                    {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB", "OFF", "ALARM", "CAL"}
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
    try:
        options = usb_identity(device)
    except NutSettingsError as exc:
        raise UpsSetupError(str(exc)) from exc
    vid = options["vendorid"]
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


def _native_powerdown_hook(root: Path = Path("/"), *, which=shutil.which) -> bool:
    """Verify installed Debian hook against its package manifest, never execute it."""
    if not which("upsmon") or not which("upsdrvctl"):
        return False
    try:
        manifest = (root / "var/lib/dpkg/info/nut-server.md5sums").read_text(encoding="ascii")
    except (OSError, ValueError):
        return False
    hashes = {}
    for line in manifest.splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and re.fullmatch(r"[0-9a-f]{32}", fields[0]):
            hashes[fields[1]] = fields[0]
    paths = ("usr/lib/systemd/system-shutdown/nutshutdown",
             "lib/systemd/system-shutdown/nutshutdown",
             "usr/lib/systemd/system-shutdown/99-nutshutdown",
             "lib/systemd/system-shutdown/99-nutshutdown")
    checked = set()
    found = False
    for rel in paths:
        path = root / rel
        if not path.is_file():
            continue
        if path.is_symlink() or not os.access(path, os.X_OK):
            return False
        resolved = path.resolve()
        if resolved in checked:
            continue
        checked.add(resolved)
        try:
            data = path.read_bytes()
        except OSError:
            return False
        # md5 is dpkg's package file checksum, not authentication.
        checksum = hashlib.md5(data, usedforsecurity=False).hexdigest()
        matching = [hashes[r] for r in paths if r in hashes and (root / r).resolve() == resolved]
        if not matching or any(value != checksum for value in matching):
            return False
        if not re.search(rb"(?m)^[ \t]*if[ \t]+/usr/sbin/upsmon[ \t]+-K[ \t]+.*;[ \t]*then[ \t]*$", data):
            return False
        if not re.search(rb"(?m)^[ \t]+/usr/sbin/upsdrvctl[ \t]+shutdown\b", data):
            return False
        found = True
    return found


def _disk_driver_options(text: str, name: str, device: dict[str, str], sample) -> dict:
    """Late native shutdown reads ups.conf again, not the live NUT cache."""
    if _sections(text) != [name]:
        raise UpsSetupError("Нестандартный ups.conf; требуется ручной аудит")
    options = validated_driver_options(text, name)
    if options.get("driver") != "usbhid-ups" or sample.driver_name != "usbhid-ups" or options.get("port") != "auto":
        raise UpsSetupError("Для автоматической активации поддерживается проверенный USB HID")
    expected = _new_usb_options("usbhid-ups", device)
    for key in ("vendorid", "productid", "serial"):
        if options.get(key) != expected.get(key):
            raise UpsSetupError("Конфигурация USB identity отличается от обнаруженного UPS")
    for key in ("offdelay", "ondelay"):
        value = options.get(key, "")
        if not re.fullmatch(r"[0-9]{1,5}", value):
            raise UpsSetupError("Задержки в ups.conf не заданы однозначно")
        expected[key] = value
    _verify_observed_options(sample, expected, device)
    return expected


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



def _settings_monitor(text: str, name: str) -> bool:
    """Return whether emergency shutdown is armed; reject mixed topology."""
    directives = _directive_map(text)
    monitors = directives.get("MONITOR", [])
    if (len(monitors) != 1 or len(monitors[0]) != 5
            or monitors[0][0] not in {f"{name}@127.0.0.1", f"{name}@localhost",
                                     f"{name}@127.0.0.1:3493", f"{name}@localhost:3493"}
            or monitors[0][1] != "1" or monitors[0][-1] != "primary"):
        raise UpsSetupError("Настройка доступна только для одного локального PRIMARY")
    commands = directives.get("SHUTDOWNCMD", [])
    if commands == [["/bin/true"]]:
        if directives.get("POWERDOWNFLAG"):
            raise UpsSetupError("POWERDOWNFLAG в commissioning-режиме")
        return False
    if commands == [["/sbin/shutdown -h now"]]:
        flag = directives.get("POWERDOWNFLAG", [])
        if flag and flag != [[str(POWERDOWN_FLAG)]]:
            raise UpsSetupError("Нестандартный POWERDOWNFLAG")
        return True
    raise UpsSetupError("Неизвестная команда shutdown; требуется ручной аудит")


def _verify_tuning_identity(sample, configured: dict, device: dict, *, require_delays=False):
    if (not sample.line_power or set(sample.status_tokens) &
            {"OB", "LB", "FSD", "OVER", "DISCHRG", "RB", "OFF", "ALARM", "CAL"}
            or sample.driver_name != configured.get("driver")):
        raise UpsSetupError("Драйвер и безопасное питание UPS не подтверждены")
    expected = _new_usb_options(sample.driver_name, device)
    for key in ("vendorid", "productid", "serial"):
        value = configured.get(key)
        if value is not None and value != expected.get(key):
            raise UpsSetupError("USB identity в конфигурации не соответствует UPS")
        if key in expected:
            # For edits to an existing unpinned configuration, require physical
            # device identity from the live driver, not a guessed selector.
            physical = (sample.serial if key == "serial" else sample.raw.get("ups." + key))
            wanted = device["serial"] if key == "serial" else expected[key]
            if not isinstance(physical, str) or (physical if key == "serial" else physical.lower()) != wanted:
                raise UpsSetupError(f"Фактический USB {key} не подтверждён")
    if require_delays:
        for key, attr in (("offdelay", "ups_shutdown_delay_seconds"), ("ondelay", "ups_start_delay_seconds")):
            value = configured.get(key)
            if type(value) is not int or getattr(sample, attr) != value:
                raise UpsSetupError(f"NUT: {key} не подтверждён")


# Debian 12/13 native enumerator paths. Read its own normalized configuration
# and generated checksums; never write/forge its bookkeeping.
ENUMERATOR_SERVICE = "nut-driver-enumerator.service"
ENUMERATOR_PATH = "nut-driver-enumerator.path"
ENUMERATOR_SCRIPT = (Path("/usr/libexec/nut-driver-enumerator.sh"),
                     Path("/usr/lib/nut/nut-driver-enumerator.sh"))
SYSTEMD_CONF = Path("/etc/systemd/system")


def _enum_output(args, *, runner):
    try:
        result = runner(args, capture_output=True, text=True, check=False, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpsSetupError("NUT Enumerator не подтвердил конфигурацию") from exc
    if result.returncode:
        raise UpsSetupError("NUT Enumerator не подтвердил конфигурацию")
    return result.stdout or ""


def _enum_script():
    for path in ENUMERATOR_SCRIPT:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise UpsSetupError("Штатный NUT Enumerator не найден")


def _enum_identity(script, name, *, runner):
    unit = f"nut-driver@{name}.service"
    for args, expected in (
        (["--list-devices"], [name]),
        (["--list-services"], [unit]),
        (["--get-service-for-device", name], [unit]),
    ):
        if _enum_output([script, *args], runner=runner).split() != expected:
            raise UpsSetupError("NUT Enumerator: неоднозначный UPS или экземпляр драйвера")
    # Native enumeration may remove instance-specific drop-ins during
    # reconciliation. Do not permit it to erase a manually customized unit.
    allowed = {"nut-driver-enumerator-generated.conf",
               "nut-driver-enumerator-generated-checksum.conf"}
    directory = SYSTEMD_CONF / (unit + ".d")
    dropins = _enum_output(["systemctl", "show", unit, "-p", "DropInPaths", "--value"], runner=runner)
    # Check on-disk files too, including not-yet-reloaded manual overrides.
    if directory.is_symlink():
        raise UpsSetupError("Пользовательский NUT driver drop-in; ручное обслуживание")
    paths = set(directory.iterdir()) if directory.is_dir() else set()
    paths.update(Path(raw) for raw in dropins.split() if Path(raw).parent == directory)
    for path in paths:
        if path.name not in allowed or path.is_symlink() or not path.is_file():
            raise UpsSetupError("Пользовательский NUT driver drop-in; ручное обслуживание")


def _enum_checksums(script, name, *, runner):
    for section, prop in (("", "SECTION_CHECKSUM_GLOBAL"), (name, "SECTION_CHECKSUM")):
        # --show-config uses the same native normalization as its MD5 helper.
        # Shell command substitution strips trailing newlines, then echo adds one.
        normalized = _enum_output([script, "--show-config", section], runner=runner)
        digest = hashlib.md5((normalized.rstrip("\n") + "\n").encode("utf-8"),
                             usedforsecurity=False).hexdigest()
        path = SYSTEMD_CONF / f"nut-driver@{section}.service.d" / "nut-driver-enumerator-generated-checksum.conf"
        content = _read(path)
        if re.findall(r"(?m)^Environment='" + prop + r"=([0-9a-f]{32})'$", content) != [digest]:
            raise UpsSetupError("NUT Enumerator: контрольная сумма конфигурации не подтверждена")


def _enum_idle(*, runner, recovery=False):
    allowed = {"inactive", "failed"} if recovery else {"inactive"}
    if (service_status(ENUMERATOR_SERVICE, runner=runner) not in allowed
            or _enum_output(["systemctl", "show", ENUMERATOR_SERVICE, "-p", "Job", "--value"],
                            runner=runner).strip()):
        raise UpsSetupError("NUT Enumerator не завершил операцию")


def _enum_reconcile(script, name, *, runner, recovery=False):
    # Single native owner of ordinary driver/server reconciliation.
    _enum_idle(runner=runner, recovery=recovery)
    run_checked(["systemctl", "start", ENUMERATOR_SERVICE], timeout=65, runner=runner)
    _enum_idle(runner=runner)
    _enum_identity(script, name, runner=runner)
    _enum_checksums(script, name, runner=runner)


def _verify_nut_services(name, monitor_state, *, runner):
    if not await_live_ol(name, runner=runner):
        raise UpsSetupError("UPS не подтвердил OL после настройки")
    for unit, expected in ((f"nut-driver@{name}.service", "active"),
                           ("nut-server.service", "active"),
                           ("nut-monitor.service", monitor_state)):
        if (service_status(unit, runner=runner) != expected
                or _enum_output(["systemctl", "show", unit, "-p", "Job", "--value"],
                                runner=runner).strip()):
            raise UpsSetupError("Состояние служб NUT после настройки не подтверждено")
    if os.path.lexists(POWERDOWN_FLAG):
        raise UpsSetupError("Обнаружен аварийный флаг NUT")


def _configure_nut(name: str, device: dict[str, str], *, nut_dir: Path,
                   state_dir: Path, runner: Callable, config, maintenance: bool = False, repair: bool = False) -> str:
    """Apply explicit numeric settings using the existing root oneshot.

    The explicit driver-maintenance action restarts the driver, never stops
    the emergency monitor. Monitor timings use the package's native reload.
    No command/path/credentials are changed.
    """
    try:
        expected_rev, changes = consume_request(state_dir)
        files = read_files(nut_dir)
        if revision(files) != expected_rev:
            raise NutSettingsError("NUT configuration changed; read it again")
        if _sections(files["ups.conf"]) != [name]:
            raise NutSettingsError("Only one local USB UPS can be edited")
        configured = configured_values(files, name)
        server_conf = _read(nut_dir / "upsd.conf")
        listeners = _directive_map(server_conf).get("LISTEN", [])
        if listeners not in ([], [["127.0.0.1", "3493"]], [["127.0.0.1"]]):
            raise NutSettingsError("Network NUT clients require manual maintenance")
        if (configured.get("mode") != "standalone" or
                configured.get("driver") not in USB_IDENTITY_DRIVERS or
                configured.get("port") != "auto"):
            raise NutSettingsError("Unsupported NUT topology")
        additions = {}
        if repair:
            additions = missing_usb_settings(files["ups.conf"], name, device)
            # The submitted preview is not trusted as configuration input.
            # It must match the freshly derived physical identity and missing
            # settings exactly, including a USB device change since inspection.
            if changes != additions or not additions:
                raise NutSettingsError("Repair preview changed; inspect UPS again")
            patched = append_missing_usb_settings(files["ups.conf"], additions)
            merged = configured_values({**files, "ups.conf": patched}, name)
        else:
            merged = validate_changes(configured, changes, cyberpower=device.get("vid") == "0764")
            changes = {key: value for key, value in changes.items() if configured.get(key) != value}
            if not changes:
                return "Настройки NUT уже актуальны"
    except NutSettingsError as exc:
        raise UpsSetupError(str(exc)) from exc
    if os.path.lexists(POWERDOWN_FLAG):
        raise UpsSetupError("Файл POWERDOWNFLAG уже существует; ручной аудит")
    driver_changed = repair or bool(set(changes) & DRIVER_FIELDS.keys())
    monitor_changed = bool(set(changes) & MONITOR_FIELDS.keys())
    monitor_state = service_status("nut-monitor.service", runner=runner)
    driver_unit = f"nut-driver@{name}.service"
    if (monitor_state not in {"active", "inactive"} or
            service_status(driver_unit, runner=runner) != "active" or
            service_status("nut-server.service", runner=runner) != "active"):
        raise UpsSetupError("Состояние служб NUT не подтверждено")
    armed = _settings_monitor(files["upsmon.conf"], name)
    if repair and (not armed or monitor_state != "active" or configured.get("minsupplies") != 1):
        raise UpsSetupError("Восстановление доступно только для действующего локального PRIMARY")
    if driver_changed and not maintenance:
        raise UpsSetupError("Изменение задержек требует явного Apply с перезапуском драйвера")
    if monitor_state == "inactive" and armed:
        # Don't silently accept an unexpectedly stopped protection monitor.
        # Explicit maintenance must first establish a safe commissioning state.
        raise UpsSetupError("Активная политика Shutdown, но Monitor остановлен; ручной аудит")
    sample = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
    _verify_tuning_identity(sample, configured, device)
    if driver_changed:
        # Existing explicit selectors must agree with live hardware; do not
        # rewrite them as part of an unrelated delay change. Reject hidden
        # driver directives that can alter native cutoff semantics.
        try:
            validated_driver_options(files["ups.conf"], name)
        except NutSettingsError as exc:
            raise UpsSetupError(str(exc)) from exc
        # Snapshot actual old delays to verify rollback, even if absent in the file.
        old_actual = {"offdelay": sample.ups_shutdown_delay_seconds,
                      "ondelay": sample.ups_start_delay_seconds}
        if any(type(v) not in (float, int) or not 0 < v < float("inf") or int(v) != v
               for v in old_actual.values()):
            raise UpsSetupError("Предыдущие задержки UPS не подтверждены")
    else:
        old_actual = {}
    if not live_ol(name, runner=runner):
        raise UpsSetupError("UPS не подтвердил питание от сети (OL)")
    try:
        updated = {"ups.conf": patched} if repair else edit_files(files, name, changes)
    except NutSettingsError as exc:
        raise UpsSetupError(str(exc)) from exc
    watcher = None
    script = None
    restore = {}
    monitor_attempted = False
    # Verify native ownership before any mutation. If an existing instance has
    # unreconciled configuration, maintenance must resolve that first.
    if driver_changed:
        script = _enum_script()
        _enum_identity(script, name, runner=runner)
        _enum_checksums(script, name, runner=runner)
        watcher = service_status(ENUMERATOR_PATH, runner=runner)
        if watcher not in {"active", "inactive"}:
            raise UpsSetupError("NUT configuration watcher state unknown")
        _enum_idle(runner=runner)

    def pause_watcher(*, recovery=False):
        if watcher == "active" and service_status(ENUMERATOR_PATH, runner=runner) != "inactive":
            run_checked(["systemctl", "stop", ENUMERATOR_PATH], runner=runner)
        if service_status(ENUMERATOR_PATH, runner=runner) != "inactive":
            raise UpsSetupError("NUT configuration watcher не остановлен")
        _enum_idle(runner=runner, recovery=recovery)

    def restore_watcher():
        if watcher == "active" and service_status(ENUMERATOR_PATH, runner=runner) != "active":
            # Re-arming a path unit can itself initiate reconciliation.
            _enum_idle(runner=runner)
            _enum_checksums(script, name, runner=runner)
            guard_restart(config, state_dir=state_dir)
            if os.path.lexists(POWERDOWN_FLAG) or not live_ol(name, runner=runner):
                raise UpsSetupError("Питание не подтверждено; восстановление watcher запрещено")
            run_checked(["systemctl", "start", ENUMERATOR_PATH], runner=runner)
        if service_status(ENUMERATOR_PATH, runner=runner) != watcher:
            raise UpsSetupError("NUT configuration watcher не восстановлен")
        _enum_idle(runner=runner)

    def verify(expected, contents):
        _verify_nut_services(name, monitor_state, runner=runner)
        if driver_changed:
            _enum_identity(script, name, runner=runner)
            _enum_checksums(script, name, runner=runner)
            applied = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
            _verify_tuning_identity(applied, expected, device, require_delays=True)
        if read_files(nut_dir) != contents or _read(nut_dir / "upsd.conf") != server_conf:
            raise UpsSetupError("Конфигурация NUT не подтверждена после записи")

    try:
        if driver_changed:
            pause_watcher()
        if (revision(read_files(nut_dir)) != expected_rev
                or _read(nut_dir / "upsd.conf") != server_conf
                or not live_ol(name, runner=runner)):
            raise UpsSetupError("Конфигурация или питание изменились; повторите проверку")
        if service_status("nut-monitor.service", runner=runner) != monitor_state or os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("Состояние NUT Monitor изменилось")
        guard_restart(config, state_dir=state_dir)
        restore = _backup_and_write({nut_dir / key: value for key, value in updated.items()},
                                    state_dir=state_dir)
        if driver_changed:
            guard_restart(config, state_dir=state_dir)
            if not live_ol(name, runner=runner):
                raise UpsSetupError("UPS не подтвердил OL перед NUT Enumerator")
            _enum_reconcile(script, name, runner=runner)
            _verify_nut_services(name, monitor_state, runner=runner)
        if monitor_changed and monitor_state == "active":
            if not live_ol(name, runner=runner):
                raise UpsSetupError("UPS не подтвердил OL перед reload Monitor")
            monitor_attempted = True
            run_checked(["systemctl", "reload", "nut-monitor.service"], runner=runner)
        verify(merged, {**files, **updated})
        if driver_changed:
            restore_watcher()
            # Watcher restoration is part of the transaction, not cleanup.
            verify(merged, {**files, **updated})
    except Exception as original:
        recovery_errors = []
        if restore:
            try:
                if driver_changed:
                    pause_watcher(recovery=True)  # never write while native enumeration is busy
                # Never change a committed shutdown's configuration. If a
                # service failed, permit restoration of the previous config
                # and starting it to recover telemetry (not stopping it).
                if os.path.lexists(POWERDOWN_FLAG):
                    raise UpsSetupError("Аварийное выключение: автоматический откат запрещён")
                missing_services = (driver_changed and any(
                    service_status(unit, runner=runner) in {"inactive", "failed"}
                    for unit in (driver_unit, "nut-server.service")))
                guard_restart(config, state_dir=state_dir, allow_nut_unavailable=missing_services)
                if armed and not missing_services and not live_ol(name, runner=runner):
                    raise UpsSetupError("Питание не подтверждено; автоматический откат запрещён")
                _restore_changes(restore)
                old_expected = {**configured, **{key: int(value) for key, value in old_actual.items()}}
                if driver_changed:
                    # Recover a stopped/failed service from the old file first.
                    # An OL precondition would be impossible until it starts.
                    for unit in (driver_unit, "nut-server.service"):
                        status = service_status(unit, runner=runner)
                        if status in {"inactive", "failed"}:
                            guard_restart(config, state_dir=state_dir, allow_nut_unavailable=True)
                            if os.path.lexists(POWERDOWN_FLAG):
                                raise UpsSetupError("Аварийное выключение: восстановление запрещено")
                            run_checked(["systemctl", "start", unit], runner=runner)
                        elif status != "active":
                            raise UpsSetupError("Состояние NUT при восстановлении неизвестно")
                    _verify_nut_services(name, monitor_state, runner=runner)
                    guard_restart(config, state_dir=state_dir)
                    if os.path.lexists(POWERDOWN_FLAG):
                        raise UpsSetupError("Аварийное выключение: восстановление запрещено")
                    _enum_reconcile(script, name, runner=runner, recovery=True)
                    _verify_nut_services(name, monitor_state, runner=runner)
                    sample = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
                    _verify_tuning_identity(sample, old_expected, device)
                    if (sample.ups_shutdown_delay_seconds != old_actual["offdelay"]
                            or sample.ups_start_delay_seconds != old_actual["ondelay"]):
                        # NUT 2.8.1 may retain the old checksum on a successful
                        # live reload. Restored files then match metadata but
                        # not the running driver. Only in this recovery path,
                        # restart the already reconciled single driver while
                        # the watcher is paused; no checksum drift is created.
                        _enum_checksums(script, name, runner=runner)
                        guard_restart(config, state_dir=state_dir)
                        if not live_ol(name, runner=runner) or os.path.lexists(POWERDOWN_FLAG):
                            raise UpsSetupError("Питание не подтверждено: восстановление задержек запрещено")
                        run_checked(["systemctl", "restart", driver_unit], runner=runner)
                if monitor_attempted:
                    guard_restart(config, state_dir=state_dir)
                    run_checked(["systemctl", "reload", "nut-monitor.service"], runner=runner)
                # Verify old runtime and metadata BEFORE allowing another
                # path event. Confirm the result again after watcher restoration.
                verify(old_expected, files)
                if driver_changed:
                    restore_watcher()
                    verify(old_expected, files)
            except Exception as exc:
                recovery_errors.append(str(exc))
        elif driver_changed:
            try:
                # No backup was returned. The operator or native services
                # may have changed the configuration while we paused the
                # watcher, or power may have become unsafe. Never trigger
                # native reconciliation by blindly restoring the path unit.
                if service_status(ENUMERATOR_PATH, runner=runner) != watcher:
                    old_expected = {**configured, **{key: int(value) for key, value in old_actual.items()}}
                    verify(old_expected, files)
                    restore_watcher()
                    verify(old_expected, files)
            except Exception as exc:
                recovery_errors.append(str(exc))
        if recovery_errors:
            # Do not silently re-arm a watcher on unreconciled config: it could
            # perform the very uncontrolled restart we are preventing.
            # Preserve backup, report exact incomplete recovery for operator.
            raise UpsSetupError(
                "NUT: восстановление не подтверждено; ручной аудит конфигурации, "
                "служб и watcher: " + "; ".join(recovery_errors)) from original
        raise

    return "Настройки NUT записаны; драйвер проверен, reload Monitor запрошен при необходимости"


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

    if stage in {"configure", "configure_maintenance", "repair_driver"}:
        return _configure_nut(name, devices[0], nut_dir=nut_dir, state_dir=state_dir, runner=runner,
                              config=config, maintenance=stage != "configure", repair=stage == "repair_driver")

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
        if _directive_map(commissioning).get("SHUTDOWNCMD") != [["/bin/true"]]:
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
    active_repair = commands == [["/sbin/shutdown -h now"]]
    if active_repair:
        flags = directives.get("POWERDOWNFLAG", [])
        if flags == [[str(POWERDOWN_FLAG)]] and not os.path.lexists(POWERDOWN_FLAG):
            return "Shutdown PVE уже активирован"
        if flags or os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("Нестандартный или активный POWERDOWNFLAG; ручной аудит")
        try:
            expected_revision, changes = consume_request(state_dir)
            if changes or revision(read_files(nut_dir)) != expected_revision:
                raise NutSettingsError("NUT configuration changed; read it again")
        except NutSettingsError as exc:
            raise UpsSetupError(str(exc)) from exc
    elif commands != [["/bin/true"]] or original.count('SHUTDOWNCMD "/bin/true"') != 1:
        raise UpsSetupError("Неизвестная команда shutdown; требуется ручной аудит")
    _settings_monitor(original, name)
    if directives.get("MINSUPPLIES") != [["1"]]:
        raise UpsSetupError("Для локального UPS требуется MINSUPPLIES 1")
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
    driver_text = _read(nut_dir / "ups.conf")
    try:
        disk_options = _disk_driver_options(driver_text, name, devices[0], sample)
    except NutSettingsError as exc:
        raise UpsSetupError(str(exc)) from exc
    _verify_tuning_identity(sample, {"driver": sample.driver_name, **disk_options}, devices[0])
    off, on = sample.ups_shutdown_delay_seconds, sample.ups_start_delay_seconds
    if off is None or on is None or not (0 < off < on < float("inf")):
        raise UpsSetupError("Задержки отключения/включения UPS требуют ручной настройки")
    if sample.driver_name == "usbhid-ups" and devices[0].get("vid") == "0764":
        if off < 60 or on < 120:
            raise UpsSetupError("CyberPower: требуется offdelay >= 60, ondelay >= 120")
    if active_repair:
        files = read_files(nut_dir)
        if revision(files) != expected_revision:
            raise UpsSetupError("Конфигурация изменилась; повторите проверку")
        if (configured_values(files, name).get("mode") != "standalone"
                or _directive_map(_read(nut_dir / "upsd.conf")).get("LISTEN", [])
                not in ([], [["127.0.0.1", "3493"]], [["127.0.0.1"]])):
            raise UpsSetupError("Нестандартная топология NUT; ручной аудит")
        script = _enum_script()
        _enum_identity(script, name, runner=runner)
        _enum_checksums(script, name, runner=runner)
        _enum_idle(runner=runner)
        _verify_nut_services(name, "active", runner=runner)
    updated = _activation_config(original)
    guard_restart(config, state_dir=state_dir)
    if (not live_ol(name, runner=runner) or os.path.lexists(POWERDOWN_FLAG)
            or _read(nut_dir / "upsmon.conf") != original
            or _read(nut_dir / "ups.conf") != driver_text
            or (active_repair and revision(read_files(nut_dir)) != expected_revision)):
        raise UpsSetupError("Конфигурация или питание изменились")
    restore = _backup_and_write({nut_dir / "upsmon.conf": updated}, state_dir=state_dir)
    try:
        applied = _directive_map(_read(nut_dir / "upsmon.conf"))
        if (applied.get("POWERDOWNFLAG") != [[str(POWERDOWN_FLAG)]] or
                applied.get("SHUTDOWNCMD") != [["/sbin/shutdown -h now"]]):
            raise UpsSetupError("POWERDOWNFLAG не подтверждён в upsmon.conf")
        guard_restart(config, state_dir=state_dir)
        if not live_ol(name, runner=runner) or os.path.lexists(POWERDOWN_FLAG):
            raise UpsSetupError("UPS уже не в безопасном состоянии")
        run_checked(["systemctl", "restart", "nut-monitor.service"], runner=runner)
        if service_status("nut-monitor.service", runner=runner) != "active":
            raise UpsSetupError("NUT Monitor не подтвердил активацию")
        if active_repair:
            _verify_nut_services(name, "active", runner=runner)
            _enum_checksums(script, name, runner=runner)
            sample = read_ups(UpsConfig(enabled=True, name=name), runner=runner)
            _disk_driver_options(_read(nut_dir / "ups.conf"), name, devices[0], sample)
            if read_files(nut_dir) != {**files, "upsmon.conf": updated}:
                raise UpsSetupError("POWERDOWNFLAG не подтверждён после restart")
    except Exception:
        if active_repair:
            # Never overwrite an active shutdown commitment during recovery.
            guard_restart(config, state_dir=state_dir)
            if os.path.lexists(POWERDOWN_FLAG) or not live_ol(name, runner=runner):
                raise UpsSetupError("Ручной аудит: аварийное питание, откат не выполнен")
        _restore_changes(restore)
        try:
            if active_repair:
                guard_restart(config, state_dir=state_dir)
                if os.path.lexists(POWERDOWN_FLAG) or not live_ol(name, runner=runner):
                    raise UpsSetupError("Восстановление Monitor не подтверждено")
            action = "start" if active_repair and service_status("nut-monitor.service", runner=runner) in {"inactive", "failed"} else "restart"
            run_checked(["systemctl", action, "nut-monitor.service"], runner=runner)
            if service_status("nut-monitor.service", runner=runner) != "active":
                raise UpsSetupError("Monitor не подтверждён после восстановления")
        except Exception as exc:
            raise UpsSetupError("Конфигурация восстановлена, состояние NUT Monitor не подтверждено; ручной аудит") from exc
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
