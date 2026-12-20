from __future__ import annotations

import socket
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from .config import UpsConfig
from .ups_nut_identity import _local_monitor_identity, _directive_values, secondary_configured


_BATTERY_TEST_COMMANDS = {
    "standard": "test.battery.start",
    "quick": "test.battery.start.quick",
    "deep": "test.battery.start.deep",
    "stop": "test.battery.stop",
}


@dataclass(frozen=True)
class NutCommandAccess:
    source: str
    config: UpsConfig = field(repr=False)
    allowed_commands: frozenset[str] | None = None

    @property
    def configured(self) -> bool:
        return self.source != "unavailable"


def resolve_nut_command_access(
    config: UpsConfig, *, nut_dir: Path = Path("/etc/nut"),
) -> NutCommandAccess:
    """Use existing explicit credentials, otherwise the matching local MONITOR
    account and its command ACL. No secret is saved or included in diagnostics.
    A partially specified explicit credential is never mixed with local NUT.
    """
    unavailable = NutCommandAccess("unavailable", config, frozenset())
    if secondary_configured(config, nut_dir / "upsmon.conf"):
        return unavailable
    if config.command_username or config.command_password:
        if config.command_username and config.command_password:
            return NutCommandAccess("explicit", config)
        return unavailable
    if config.host.strip().casefold() not in {"127.0.0.1", "localhost", "::1"}:
        return unavailable
    try:
        checks, user, password, account = _local_monitor_identity(
            config=config, upsd_users_path=nut_dir / "upsd.users",
            upsmon_path=nut_dir / "upsmon.conf")
        if not user or not password or not all(check.ok for check in checks):
            return unavailable
        acl = _directive_values(account, "instcmds")
        supported = frozenset(_BATTERY_TEST_COMMANDS.values()) | _BEEPER_COMMANDS
        allowed = supported if any(value.casefold() == "all" for value in acl) else supported.intersection(acl)
        if not allowed:
            return unavailable
        _nut_atom(user)
        _nut_atom(password)
        return NutCommandAccess("local_nut", replace(
            config, command_username=user, command_password=password), allowed)
    except (OSError, ValueError, NutControlError):
        return unavailable


class NutControlError(RuntimeError):
    """Raised when an allowed NUT instant command cannot be completed."""


def verify_nut_credentials(
    *,
    host: str,
    port: int,
    ups_name: str,
    username: str,
    password: str,
    timeout_seconds: float,
    connector: Callable[..., object] = socket.create_connection,
) -> None:
    """Verify NUT credentials and readable command inventory without INSTCMD/FSD."""
    if not ups_name:
        raise NutControlError("Не выбран UPS для проверки NUT")
    if not username or not password:
        raise NutControlError("Не настроены учётные данные NUT для команд UPS")

    def sanitize(text: str) -> str:
        return text.replace(password, "***").replace(username, "***")

    try:
        with connector((host, port), timeout_seconds) as connection:
            stream = connection.makefile("rwb")

            def read_response(stage: str) -> str:
                try:
                    raw = stream.readline()
                except StopIteration:
                    raw = b""
                if not raw:
                    raise NutControlError(
                        f"NUT credential probe {stage} отклонен: соединение закрыто"
                    )
                return raw.decode("utf-8", errors="replace").strip()

            def require_ok(request: str, stage: str) -> None:
                stream.write(request.encode("utf-8"))
                stream.flush()
                response = read_response(stage)
                if not response.upper().startswith("OK"):
                    detail = sanitize(response)
                    raise NutControlError(
                        f"NUT credential probe {stage} отклонен: {detail}"
                    )

            require_ok(f"USERNAME {username}\n", "USERNAME")
            require_ok(f"PASSWORD {password}\n", "PASSWORD")

            # PRIMARY is explicitly an access-level check in upsd: it validates
            # the configured username/password and the upsmon PRIMARY action,
            # without changing UPS hardware state.
            require_ok(f"PRIMARY {ups_name}\n", "PRIMARY")

            stream.write(f"LIST CMD {ups_name}\n".encode("utf-8"))
            stream.flush()
            begin = read_response("command inventory")
            expected_begin = f"BEGIN LIST CMD {ups_name}"
            expected_end = f"END LIST CMD {ups_name}"
            if begin != expected_begin:
                detail = sanitize(begin)
                raise NutControlError(
                    f"NUT command inventory некорректен: ожидалось {expected_begin}; "
                    f"получено {detail}"
                )

            while True:
                line = read_response("command inventory")
                if line == expected_end:
                    break
                parts = line.split()
                if (
                    len(parts) != 3
                    or parts[0] != "CMD"
                    or parts[1] != ups_name
                    or not parts[2]
                ):
                    detail = sanitize(line)
                    raise NutControlError(
                        f"NUT command inventory некорректен: {detail}"
                    )

            stream.write(b"LOGOUT\n")
            stream.flush()
            stream.readline()
    except NutControlError:
        raise
    except (OSError, TimeoutError, socket.timeout) as exc:
        detail = sanitize(str(exc))
        raise NutControlError(
            f"Не удалось проверить учётные данные NUT: {detail}"
        ) from exc


@dataclass(frozen=True)
class UpsCapabilities:
    commands: tuple[str, ...]
    battery_tests: tuple[str, ...]
    beeper_control: bool
    load_control: bool
    shutdown_control: bool
    supported_features: tuple[str, ...]
    controls_enabled: bool = True
    authorized_commands: frozenset[str] | None = None

    def supports_test(self, action: str) -> bool:
        return (self.controls_enabled and action in self.battery_tests
                and (self.authorized_commands is None or
                     _BATTERY_TEST_COMMANDS.get(action) in self.authorized_commands))

    def beeper_command(self, enabled: bool) -> str | None:
        candidates = ("beeper.enable", "beeper.on") if enabled else ("beeper.disable", "beeper.off")
        return next((command for command in candidates if command in self.commands
                     and (self.authorized_commands is None or command in self.authorized_commands)), None)

    def supports_beeper_switch(self) -> bool:
        return (
            self.controls_enabled
            and self.beeper_command(True) is not None
            and self.beeper_command(False) is not None
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "available": True,
            "count": len(self.commands),
            "commands": list(self.commands),
            "battery_tests": list(self.battery_tests),
            "beeper_control": self.beeper_control,
            "load_control": self.load_control,
            "shutdown_control": self.shutdown_control,
            "supported_features": list(self.supported_features),
            "test_controls_enabled": self.controls_enabled,
            "standard_test_supported": self.supports_test("standard"),
            "quick_test_supported": self.supports_test("quick"),
            "deep_test_supported": self.supports_test("deep"),
            "stop_test_supported": self.supports_test("stop"),
            "beeper_control_supported": self.supports_beeper_switch(),
        }


def parse_upscmd_list_output(text: str) -> UpsCapabilities:
    commands: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or " - " not in line:
            continue
        command = line.split(" - ", 1)[0].strip()
        if command and command not in commands:
            commands.append(command)

    command_set = set(commands)
    battery_tests = tuple(
        action
        for action in ("standard", "quick", "deep", "stop")
        if _BATTERY_TEST_COMMANDS[action] in command_set
    )
    beeper_control = any(command.startswith("beeper.") for command in commands)
    load_control = any(command.startswith("load.") for command in commands)
    shutdown_control = any(command.startswith("shutdown.") for command in commands)

    features: list[str] = []
    if battery_tests:
        features.append("Battery tests")
    if beeper_control:
        features.append("Beeper control")
    if load_control:
        features.append("Load control")
    if shutdown_control:
        features.append("Shutdown control")

    return UpsCapabilities(
        commands=tuple(commands),
        battery_tests=battery_tests,
        beeper_control=beeper_control,
        load_control=load_control,
        shutdown_control=shutdown_control,
        supported_features=tuple(features),
    )


def list_ups_commands(
    config: UpsConfig,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> UpsCapabilities:
    command = ["upscmd", "-l", f"{config.name}@{config.nut_server}"]
    try:
        completed = runner(
            command,
            capture_output=True,
            text=True,
            timeout=config.command_timeout_seconds,
            check=True,
        )
    except FileNotFoundError as exc:
        raise NutControlError("Команда upscmd не найдена") from exc
    except subprocess.TimeoutExpired as exc:
        raise NutControlError("Истекло время ожидания списка команд NUT") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()
        raise NutControlError(detail or "NUT не вернул список команд UPS") from exc
    except OSError as exc:
        raise NutControlError(f"Не удалось запустить upscmd: {exc}") from exc

    capabilities = parse_upscmd_list_output(completed.stdout)
    access = resolve_nut_command_access(config)
    return replace(capabilities, controls_enabled=access.configured,
                   authorized_commands=access.allowed_commands)


def _sanitize_detail(detail: str, config: UpsConfig) -> str:
    sanitized = detail
    for secret in (config.command_password, config.command_username):
        if secret:
            sanitized = sanitized.replace(secret, "***")
    return sanitized


def _nut_atom(value: str) -> str:
    """Quote one NUT protocol token, excluding line/control injection."""
    if not isinstance(value, str) or not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise NutControlError("Некорректный параметр NUT")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _run_instant_command(
    config: UpsConfig,
    command_name: str,
    *,
    connector: Callable[..., object] = socket.create_connection,
) -> None:
    """Use NUT's native socket protocol; never expose passwords in process argv."""
    access = resolve_nut_command_access(config)
    if not access.configured:
        raise NutControlError("Не настроены учётные данные NUT для команд UPS")
    if access.allowed_commands is not None and command_name not in access.allowed_commands:
        raise NutControlError("NUT account does not permit this UPS command")
    config = access.config
    # Only local code-specified, allowlisted actions reach this entry point.
    if not config.name or not config.name.replace("_", "").replace("-", "").replace(".", "").isalnum():
        raise NutControlError("Некорректное имя UPS")
    user = _nut_atom(config.command_username)
    secret = _nut_atom(config.command_password)
    try:
        with connector((config.host, config.port), config.command_timeout_seconds) as connection:
            stream = connection.makefile("rwb")

            def send(line: str, step: str) -> None:
                stream.write(line.encode("utf-8"))
                stream.flush()
                answer = stream.readline(1024)
                # Do not include server messages: they may echo credentials.
                if not answer or not (answer == b"OK\n" or answer.startswith(b"OK TRACKING ")):
                    raise NutControlError(f"NUT отклонил запрос {step}")

            send(f"USERNAME {user}\n", "USERNAME")
            send(f"PASSWORD {secret}\n", "PASSWORD")
            send(f"INSTCMD {config.name} {command_name}\n", "INSTCMD")
    except NutControlError:
        raise
    except (OSError, TimeoutError, socket.timeout, ValueError) as exc:
        raise NutControlError("Ошибка связи с NUT при выполнении команды UPS") from exc


def run_ups_battery_test(
    config: UpsConfig,
    action: str,
    *,
    connector: Callable[..., object] = socket.create_connection,
) -> None:
    command = _BATTERY_TEST_COMMANDS.get(action)
    if command is None:
        raise ValueError(f"Неподдерживаемое действие теста UPS: {action}")
    _run_instant_command(config, command, connector=connector)


_BEEPER_COMMANDS = {
    "beeper.on",
    "beeper.off",
    "beeper.enable",
    "beeper.disable",
}


def run_ups_beeper_command(
    config: UpsConfig,
    command_name: str,
    *,
    connector: Callable[..., object] = socket.create_connection,
) -> None:
    if command_name not in _BEEPER_COMMANDS:
        raise ValueError(f"Неподдерживаемая команда пищалки UPS: {command_name}")
    _run_instant_command(config, command_name, connector=connector)
