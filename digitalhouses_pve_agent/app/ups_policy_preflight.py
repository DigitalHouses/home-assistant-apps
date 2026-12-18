from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import UpsConfig
from .ups_legacy_timer import legacy_timer_present
from .ups_nut import read_ups
from .ups_policy import PolicySafetyFacts
from .ups_policy_host import read_policy_safety_facts
from .ups_shutdown_policy import UpsShutdownPolicy, read_shutdown_policy
from .ups_nut_identity import (
    PreflightCheck, _SECTION_RE, _local_monitor_identity, native_monitor,
    secondary_configured, secondary_monitor_authenticated,
)


_FORBIDDEN_LB_DIRECTIVES = {
    "ignorelb",
    "override.battery.runtime.low",
    "override.battery.charge.low",
}
@dataclass(frozen=True)
class UpsPolicyPreflight:
    state: str
    ready: bool
    checks: tuple[PreflightCheck, ...]
    guest_shutdown_budget_seconds: int | None

    @property
    def native_checks(self) -> tuple[PreflightCheck, ...]:
        return tuple(check for check in self.checks if check.key not in {
            "helper_secure", "shutdown_budget_readable", "legacy_upssched_retired",
        })

    @property
    def native_ready(self) -> bool:
        return bool(self.native_checks) and all(check.ok for check in self.native_checks)

    def as_dict(self) -> dict[str, object]:
        return {
            "native_ready": self.native_ready,
            "state": self.state,
            "ready": self.ready,
            "guest_shutdown_budget_seconds": self.guest_shutdown_budget_seconds,
            "checks": [check.as_dict() for check in self.checks],
        }


def _service_active(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    service: str,
) -> tuple[bool, str]:
    try:
        result = runner(
            ["systemctl", "is-active", service],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Не удалось прочитать состояние {service}: {type(exc).__name__}."
    state = (result.stdout or "").strip().casefold() or "unknown"
    return state == "active", f"{service}: {state}."


def _selected_ups_lines(text: str, ups_name: str) -> list[str] | None:
    selected: list[str] | None = None
    for raw in text.splitlines():
        match = _SECTION_RE.match(raw)
        if match:
            if match.group(1).strip() == ups_name:
                selected = []
            elif selected is not None:
                break
            continue
        if selected is not None:
            selected.append(raw)
    return selected


def _identity_checks(
    *, config: UpsConfig, upsd_users_path: Path, upsmon_path: Path,
) -> list[PreflightCheck]:
    checks, _, _, _ = _local_monitor_identity(
        config=config, upsd_users_path=upsd_users_path, upsmon_path=upsmon_path)
    return checks


def _hardware_lb_check(path: Path, ups_name: str) -> tuple[bool, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return False, f"Не удалось прочитать {path}: {type(exc).__name__}."
    lines = _selected_ups_lines(text, ups_name)
    if lines is None:
        return False, f"В {path} не найден выбранный UPS [{ups_name}]."

    found: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "#" in stripped:
            stripped = stripped.split("#", 1)[0].strip()
        if not stripped:
            continue
        key = (
            stripped.split("=", 1)[0].strip()
            if "=" in stripped
            else stripped.split(None, 1)[0].strip()
        ).casefold()
        if key in _FORBIDDEN_LB_DIRECTIVES:
            found.append(key)

    if found:
        values = ", ".join(sorted(set(found)))
        return False, f"Найдены запрещенные переопределения Low Battery: {values}."
    return True, "Hardware Low Battery остается нативным."


def _legacy_timer_check(path: Path) -> tuple[bool, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return True, "Legacy DH ONBATT timer отсутствует."
    except OSError as exc:
        return False, f"Не удалось прочитать {path}: {type(exc).__name__}."
    if legacy_timer_present(text):
        return False, "Legacy DH ONBATT upssched timer еще активен и должен быть retired."
    return True, "Legacy DH ONBATT upssched timer retired."


def _helper_check(
    path: Path,
    *,
    expected_uid: int,
    expected_gid: int,
) -> tuple[bool, str]:
    try:
        info = path.stat()
    except OSError as exc:
        return False, f"Helper недоступен: {path}: {type(exc).__name__}."
    mode = stat.S_IMODE(info.st_mode)
    if not path.is_file():
        return False, f"Helper не является обычным файлом: {path}."
    if mode & 0o111 == 0:
        return False, f"Helper не исполняемый: {path}."
    if info.st_uid != expected_uid or info.st_gid != expected_gid:
        return (
            False,
            "Helper имеет недоверенного владельца: "
            f"uid={info.st_uid}, gid={info.st_gid}; "
            f"ожидается uid={expected_uid}, gid={expected_gid}.",
        )
    if mode & 0o022:
        return False, f"Helper доступен на запись группе/остальным: {path}."
    return True, (
        f"Helper безопасен: {path}, uid={info.st_uid}, gid={info.st_gid}, "
        f"mode {mode:04o}."
    )


def read_policy_preflight(
    config: UpsConfig,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ups_reader: Callable[[UpsConfig], object] = read_ups,
    shutdown_policy_reader: Callable[[], UpsShutdownPolicy] | None = None,
    facts_reader: Callable[[UpsConfig], PolicySafetyFacts] = read_policy_safety_facts,
    ups_conf_path: Path = Path("/etc/nut/ups.conf"),
    upsd_users_path: Path = Path("/etc/nut/upsd.users"),
    upsmon_path: Path = Path("/etc/nut/upsmon.conf"),
    upssched_path: Path = Path("/etc/nut/upssched.conf"),
    app_config_path: Path = Path("/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf"),
    helper_path: Path = Path(
        "/opt/digitalhouses/digitalhouses_pve_agent/bin/digitalhouses-pve-agent-ups-policy-cmd"
    ),
    helper_expected_uid: int = 0,
    helper_expected_gid: int = 0,
    killpower_path: Path = Path("/etc/killpower"),
    require_guest_budget: bool = True,
) -> UpsPolicyPreflight:
    checks: list[PreflightCheck] = []

    secondary = secondary_configured(config, upsmon_path)
    try:
        snapshot = ups_reader(config)
        if secondary and not {"OL", "OB"}.intersection(getattr(snapshot, "status_tokens", ())):
            raise ValueError("UPS line/battery status not confirmed")
        checks.append(PreflightCheck("ups_available", True, "Выбранный UPS доступен через NUT."))
    except Exception as exc:
        checks.append(
            PreflightCheck(
                "ups_available",
                False,
                f"UPS недоступен через NUT: {type(exc).__name__}: {exc}",
            )
        )

    if secondary:
        monitor = native_monitor(upsmon_path)
        identity_ok = bool(monitor and monitor.role == "secondary" and monitor.matches(config))
        checks.append(PreflightCheck("monitor_identity", identity_ok,
            "Native SECONDARY target matches." if identity_ok else "Native SECONDARY target missing or does not match."))
        try:
            policy = (shutdown_policy_reader or (lambda: read_shutdown_policy(
                ups_name=config.name, upsmon_path=upsmon_path, upssched_path=upssched_path,
                ups_conf_path=ups_conf_path, runner=runner)))()
        except Exception:
            policy = None
        active = bool(policy and policy.nut_monitor == "active")
        checks.append(PreflightCheck("monitor_active", active, "Local upsmon active." if active else "Local upsmon not active."))
        enabled = bool(policy and policy.shutdown_enabled and policy.role == "secondary"
                       and Path("/sbin/shutdown").is_file() and os.access("/sbin/shutdown", os.X_OK))
        checks.append(PreflightCheck("shutdown_enabled", enabled, "Local SHUTDOWNCMD verified." if enabled else "Local shutdown path not verified."))
        supplies_ok = bool(policy and monitor and policy.min_supplies is not None
                           and 0 < policy.min_supplies <= monitor.power)
        checks.append(PreflightCheck("monitor_power", supplies_ok, "Native power supply count valid." if supplies_ok else "MINSUPPLIES/MONITOR power not verified."))
        authenticated = bool(identity_ok and active and checks[0].ok
                             and secondary_monitor_authenticated(config, runner=runner))
        checks.append(PreflightCheck("monitor_authenticated", authenticated,
            "Existing upsmon login confirmed." if authenticated else "Existing authenticated upsmon connection not confirmed."))
        native_ready = all(check.ok for check in checks)
        return UpsPolicyPreflight(state="Native Ready" if native_ready else "Blocked",
            ready=False, checks=tuple(checks), guest_shutdown_budget_seconds=None)

    local_nut = config.host.strip().casefold() in {"127.0.0.1", "localhost", "::1"}
    if local_nut:
        driver_ok, driver_detail = _service_active(
            runner, f"nut-driver@{config.name}.service"
        )
        checks.append(PreflightCheck("nut_driver_active", driver_ok, driver_detail))
        server_ok, server_detail = _service_active(runner, "nut-server.service")
        checks.append(PreflightCheck("nut_server_active", server_ok, server_detail))
        checks.extend(
            _identity_checks(
                config=config,
                upsd_users_path=upsd_users_path,
                upsmon_path=upsmon_path,
            )
        )
    else:
        # A remote NUT server owns its driver, upsd and credentials. The local
        # PVE shutdown path is still verified below through its own upsmon.
        checks.append(
            PreflightCheck(
                "nut_remote_source",
                True,
                f"Используется удалённый NUT server: {config.host}:{config.port}.",
            )
        )

    policy: UpsShutdownPolicy | None
    try:
        policy = (shutdown_policy_reader or (lambda: read_shutdown_policy(
            ups_name=config.name, upsmon_path=upsmon_path, upssched_path=upssched_path,
            ups_conf_path=ups_conf_path, runner=runner)))()
    except Exception as exc:
        policy = None
        checks.append(
            PreflightCheck(
                "shutdown_policy_readable",
                False,
                f"Не удалось прочитать upsmon policy: {type(exc).__name__}: {exc}",
            )
        )
    else:
        checks.append(
            PreflightCheck(
                "shutdown_policy_readable",
                True,
                "upsmon policy прочитана.",
            )
        )
        checks.append(
            PreflightCheck(
                "primary_role",
                policy.role == "primary",
                f"Роль NUT upsmon: {policy.role}.",
            )
        )
        checks.append(
            PreflightCheck(
                "monitor_active",
                policy.nut_monitor == "active",
                f"nut-monitor: {policy.nut_monitor}; для native LB ожидается active.",
            )
        )
        checks.append(
            PreflightCheck(
                "shutdown_enabled",
                policy.shutdown_enabled,
                f"SHUTDOWNCMD: {policy.shutdown_command or 'не задан'}.",
            )
        )
        checks.append(
            PreflightCheck(
                "nut_policy_unambiguous",
                not policy.configuration_issues,
                (
                    "Критические директивы NUT однозначны."
                    if not policy.configuration_issues
                    else "Неоднозначная конфигурация NUT: "
                    + ", ".join(policy.configuration_issues)
                    + "."
                ),
            )
        )
        powerdown_ok = policy.powerdown_flag == str(killpower_path)
        checks.append(
            PreflightCheck(
                "powerdownflag_valid",
                powerdown_ok,
                (
                    f"POWERDOWNFLAG: {policy.powerdown_flag}."
                    if powerdown_ok
                    else (
                        f"Ожидается POWERDOWNFLAG {killpower_path}; "
                        f"получено {policy.powerdown_flag or 'не задан'}."
                    )
                ),
            )
        )

    legacy_ok, legacy_detail = _legacy_timer_check(upssched_path)
    checks.append(PreflightCheck("legacy_upssched_retired", legacy_ok, legacy_detail))

    killpower_exists = os.path.lexists(killpower_path)
    checks.append(
        PreflightCheck(
            "killpower_absent",
            not killpower_exists,
            (
                f"Файл аварийного флага отсутствует (норма): {killpower_path}."
                if not killpower_exists
                else f"Обнаружен файл аварийного флага: {killpower_path}."
            ),
        )
    )

    helper_ok, helper_detail = _helper_check(
        helper_path,
        expected_uid=helper_expected_uid,
        expected_gid=helper_expected_gid,
    )
    checks.append(PreflightCheck("helper_secure", helper_ok, helper_detail))

    if local_nut:
        lb_ok, lb_detail = _hardware_lb_check(ups_conf_path, config.name)
        checks.append(PreflightCheck("hardware_lb_native", lb_ok, lb_detail))

    facts: PolicySafetyFacts | None = None
    if require_guest_budget:
        try:
            facts = facts_reader(config)
        except Exception as exc:
            checks.append(
                PreflightCheck(
                    "shutdown_budget_readable",
                    False,
                    f"Не удалось рассчитать shutdown budget: {type(exc).__name__}: {exc}",
                )
            )
        else:
            checks.append(
                PreflightCheck(
                    "shutdown_budget_readable",
                    facts.guest_shutdown_budget_seconds >= 0,
                    f"Guest shutdown budget: {facts.guest_shutdown_budget_seconds} s.",
                )
            )

    ready = bool(checks) and all(check.ok for check in checks)
    return UpsPolicyPreflight(
        state="Ready" if ready else "Blocked",
        ready=ready,
        checks=tuple(checks),
        guest_shutdown_budget_seconds=(
            facts.guest_shutdown_budget_seconds if facts is not None else None
        ),
    )
