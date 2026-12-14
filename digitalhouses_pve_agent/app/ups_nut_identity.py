"""Read-only native NUT account inspection shared by preflight and commands."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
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
