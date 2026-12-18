"""Read-only native NUT account inspection shared by preflight and commands."""
from __future__ import annotations

import re
import ipaddress
import socket
import subprocess
import shlex
from dataclasses import dataclass, replace
from pathlib import Path

from .config import UpsConfig
from .ups_shutdown_policy import _directive_map


_SECTION_RE = re.compile(r"^\s*\[([^]]+)\]\s*(?:#.*)?$")


@dataclass(frozen=True)
class PreflightCheck:
    key: str
    ok: bool
    detail: str

    def as_dict(self) -> dict[str, object]:
        return {"key": self.key, "ok": self.ok, "detail": self.detail}


def _named_sections(text: str, section_name: str) -> list[list[str]]:
    sections: list[list[str]] = []
    current: list[str] | None = None
    for raw in text.splitlines():
        match = _SECTION_RE.match(raw)
        if match:
            if current is not None:
                sections.append(current)
                current = None
            if match.group(1).strip() == section_name:
                current = []
            continue
        if current is not None:
            current.append(raw)
    if current is not None:
        sections.append(current)
    return sections


def _directive_values(lines: list[str], key: str) -> tuple[str, ...]:
    values = []
    for raw in lines:
        match = re.fullmatch(r"\s*([A-Za-z_]+)(?:\s*=\s*|\s+)(.+)", raw)
        if not match or match.group(1).casefold() != key.casefold():
            continue
        try:
            parts = shlex.split(match.group(2), comments=True, posix=True)
        except ValueError:
            return ()
        if len(parts) != 1:
            return ()
        values.append(parts[0])
    return tuple(values)


def _directive_value(lines: list[str], key: str) -> str | None:
    values = _directive_values(lines, key)
    return values[0] if len(values) == 1 else None


def _local_monitor_identity(
    *,
    config: UpsConfig,
    upsd_users_path: Path,
    upsmon_path: Path,
) -> tuple[list[PreflightCheck], str | None, str | None, list[str]]:
    try:
        monitors = _directive_map(upsmon_path.read_text(encoding="utf-8")).get("MONITOR", [])
    except (OSError, ValueError):
        monitors = []
    # Match the selected UPS and the actual local endpoint, not an identically
    # named UPS served elsewhere. Local loopback aliases are equivalent.
    selected = [entry for entry in monitors if entry and entry[0].split("@", 1)[0] == config.name]
    monitor = selected[0] if len(selected) == 1 and len(selected[0]) == 5 else []
    endpoints = {"localhost", "127.0.0.1", "::1", "[::1]"}
    local_targets = {f"{config.name.casefold()}@{host}:{config.port}" for host in endpoints}
    if config.port == 3493:
        local_targets.update(f"{config.name.casefold()}@{host}" for host in endpoints)
    monitor_ok = bool(monitor and monitor[0].casefold() in local_targets
                      and monitor[4].casefold() in {"primary", "master"})
    monitor_user = monitor[2] if monitor_ok else None
    monitor_password = monitor[3] if monitor_ok else None
    try:
        users = upsd_users_path.read_text(encoding="utf-8")
        sections = _named_sections(users, monitor_user) if monitor_user else []
    except (OSError, ValueError):
        sections = []
    user_ok = len(sections) == 1
    user_lines = sections[0] if user_ok else []
    role = (_directive_value(user_lines, "upsmon") or "").casefold()
    password = _directive_value(user_lines, "password")
    credentials_ok = bool(password and monitor_password and password == monitor_password)
    # Do not expose account names or secret values in diagnostics.
    checks = [
        PreflightCheck("monitor_identity", monitor_ok,
                       "MONITOR selected local UPS: PRIMARY." if monitor_ok else
                       "Selected local UPS MONITOR is missing, ambiguous or not PRIMARY."),
        PreflightCheck("nut_primary_user", user_ok,
                       "NUT MONITOR account exists." if user_ok else "NUT MONITOR account missing or ambiguous."),
        PreflightCheck("nut_primary_role", user_ok and role in {"primary", "master"},
                       "NUT MONITOR account role: PRIMARY." if role in {"primary", "master"} else
                       "NUT MONITOR account is not PRIMARY."),
        PreflightCheck("credentials_consistent", credentials_ok,
                       "Native NUT MONITOR credentials match." if credentials_ok else
                       "Native upsd.users and upsmon credentials missing or inconsistent."),
    ]
    return checks, monitor_user, monitor_password, user_lines

@dataclass(frozen=True)
class NativeMonitor:
    name: str
    host: str
    port: int
    role: str
    power: int

    def matches(self, config: UpsConfig) -> bool:
        def host_key(host):
            value = host.strip("[]").casefold()
            return "localhost" if value in {"127.0.0.1", "::1", "localhost"} else value
        return (self.name == config.name and self.port == config.port
                and host_key(self.host) == host_key(config.host))


def native_monitor_entries(path: Path = Path("/etc/nut/upsmon.conf")):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return []
    entries = []
    for line in lines:
        if not re.match(r"^\s*MONITOR(?:\s|$)", line, re.I):
            continue
        try:
            entries.append(shlex.split(line, comments=True)[1:])
        except ValueError:
            entries.append([])  # Ambiguous/incomplete identity cannot be Ready.
    return entries


def _parse_native_monitor(entry: list[str]) -> NativeMonitor | None:
    if len(entry) != 5:
        return None
    target, power, user, password, role = entry
    match = re.fullmatch(r"([A-Za-z0-9_.-]+)@(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9_.-]+))(?::([0-9]+))?", target)
    if not match or not user or not password or not power.isdecimal():
        return None
    name, ipv6, host, port_text = match.groups()
    port = int(port_text or "3493")
    role = {"master": "primary", "slave": "secondary"}.get(role.lower(), role.lower())
    if not 1 <= port <= 65535 or role not in {"primary", "secondary"}:
        return None
    return NativeMonitor(name, ipv6 or host, port, role, int(power))


def native_monitor(path: Path = Path("/etc/nut/upsmon.conf")) -> NativeMonitor | None:
    entries = native_monitor_entries(path)
    return _parse_native_monitor(entries[0]) if len(entries) == 1 else None


def native_secondary_configs(config: UpsConfig, path: Path = Path("/etc/nut/upsmon.conf")) -> tuple[UpsConfig, ...]:
    """Actual native shutdown sources, independent of the telemetry selection."""
    targets = []
    for entry in native_monitor_entries(path):
        monitor = _parse_native_monitor(entry)
        if monitor is not None and monitor.role == "secondary":
            target = replace(config, enabled=True, name=monitor.name,
                             host=monitor.host, port=monitor.port, nut_role="secondary")
            if target not in targets:
                targets.append(target)
    return tuple(targets)


def secondary_configured(config: UpsConfig, path: Path = Path("/etc/nut/upsmon.conf")) -> bool:
    if config.nut_role == "secondary" or any(
        entry and entry[-1].lower() in {"secondary", "slave"}
        for entry in native_monitor_entries(path)
    ):
        return True
    try:
        return bool(re.search(r"""^\s*MODE\s*=\s*["']?netclient["']?\s*(?:#.*)?$""",
                              path.with_name("nut.conf").read_text(encoding="utf-8"), re.M | re.I))
    except (OSError, ValueError):
        return False


def resolve_ups_config(config: UpsConfig, path: Path = Path("/etc/nut/upsmon.conf")) -> UpsConfig:
    monitor = native_monitor(path)
    if secondary_configured(config, path):
        result = replace(config, nut_role="secondary", enabled=True)
        if (monitor is not None and monitor.role == "secondary"
                and config.host.strip("[]").casefold() in {"127.0.0.1", "localhost", "::1"}
                and config.port == 3493):
            return replace(result, enabled=True, name=monitor.name,
                           host=monitor.host, port=monitor.port)
        return result
    if monitor is not None and monitor.role == "primary" and monitor.matches(config):
        return replace(config, nut_role="primary")
    return config


def secondary_monitor_authenticated(config: UpsConfig, *, runner=subprocess.run) -> bool:
    """Read-only evidence of existing upsmon LOGIN; never log in ourselves."""
    def ip(value):
        addr = ipaddress.ip_address(value.strip("[]").split("%", 1)[0])
        return str(getattr(addr, "ipv4_mapped", None) or addr)

    def endpoint(value):
        host, port = value.rsplit(":", 1)
        return ip(host), int(port)

    try:
        remote = {ip(item[4][0]) for item in socket.getaddrinfo(
            config.host.strip("[]"), config.port, type=socket.SOCK_STREAM)}
        clients = runner(["upsc", "-c", f"{config.name}@{config.nut_server}"],
                         capture_output=True, text=True, check=True,
                         timeout=config.command_timeout_seconds)
        addresses = [ip(line.strip()) for line in clients.stdout.splitlines() if line.strip()]
        sockets = runner(["ss", "-Htnp", "state", "established"],
                         capture_output=True, text=True, check=True, timeout=3)
        matches = []
        for line in sockets.stdout.splitlines():
            parts = line.split(maxsplit=4)
            if len(parts) < 4:
                continue
            try:
                local, _ = endpoint(parts[2])
                peer, port = endpoint(parts[3])
            except ValueError:
                continue
            if peer in remote and port == config.port:
                matches.append((local, parts[4] if len(parts) == 5 else ""))
        return any(addresses.count(local) == 1
                   and sum(other == local for other, _ in matches) == 1
                   and '("upsmon",' in owner for local, owner in matches)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
