"""Installer preparation using the same native editor/validator as the CLI."""
from __future__ import annotations

import configparser
import fcntl
import hashlib
import ipaddress
import re
import os
from pathlib import Path
import sys
import termios

from .cli import KEYS, SECRETS, CliError, _atomic_write, _validate, set_config, telemetry_acceptance_text
from .config import LEGACY_RUNTIME


def prepare_telemetry(path: Path, mode: str, *, pairs: list[str]) -> None:
    """Authorize explicitly, or preserve an existing Policy 3 authorization."""
    config = _validate(path)
    explicit = [value.strip().lower() for pair in pairs
                for key, sep, value in [pair.partition('=')]
                if sep and KEYS.get(key) == ('telemetry', 'enabled')]
    if 'false' in explicit:
        raise CliError('Telemetry refusal: installation not authorized')
    if mode not in ('accept', 'preserve'):
        raise CliError('Unknown telemetry consent mode')
    if mode == 'preserve' and not config.telemetry.activation_allowed:
        raise CliError('Policy 3 acceptance required; rerun installer interactively or explicitly with --non-interactive')
    text = path.read_text(encoding='utf-8')
    text = ''.join(line for line in text.splitlines(keepends=True)
                   if line.strip() != LEGACY_RUNTIME)
    if mode == 'accept':
        text = telemetry_acceptance_text(text)
    if text != path.read_text(encoding='utf-8'):
        _atomic_write(path, text.encode('utf-8'), path.stat())
    if not _validate(path).telemetry.activation_allowed:
        raise CliError('Policy 3 acceptance required before activation')


def _mqtt_text(value: str) -> str:
    # Native INI cannot round-trip surrounding whitespace or control chars.
    # MQTT strings also have a 16-bit UTF-8 length field.
    if (value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or len(value.encode('utf-8')) > 65535):
        raise ValueError('Enter single-line text without control characters or surrounding whitespace.')
    return value


def _mqtt_host(value: str) -> str:
    value = value.strip()
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Enter an IP address or hostname without whitespace or control characters.')
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        pass
    # Allow normal DNS names and local service labels (including underscores).
    # A malformed dotted decimal address, URL or host:port is not a hostname.
    try:
        ascii_name = value.removesuffix('.').encode('idna').decode('ascii')
    except UnicodeError:
        ascii_name = ''
    labels = ascii_name.split('.')
    if (not ascii_name or len(ascii_name) > 253 or
            (len(labels) > 1 and all(label.isdigit() for label in labels)) or
            not all(re.fullmatch(r'[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?', label) for label in labels)):
        raise ValueError('Enter an IP address or hostname, without a scheme or port.')
    return value


def _mqtt_port(value: str) -> str:
    value = value.strip() or '1883'
    if not re.fullmatch(r'[0-9]{1,5}', value) or not 1 <= int(value) <= 65535:
        raise ValueError('Port must be an integer from 1 to 65535.')
    return str(int(value))


def _yes_no(value: str) -> bool:
    value = value.strip().lower()
    if value in ('y', 'yes'):
        return True
    if value in ('', 'n', 'no'):
        return False
    raise ValueError('Please enter y or n.')


def prepare(path: Path, pairs: list[str], *, non_interactive: bool,
            telemetry_mode: str | None = None, confirm_mqtt: bool = True,
            edit_mqtt: bool = False) -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding='utf-8')
    host = parser.get('mqtt', 'host', fallback='').strip()
    supplied = set()
    for pair in pairs:
        key, sep, value = pair.partition('=')
        target = KEYS.get(key)
        supplied.add(target)
        if non_interactive and target in SECRETS and not sep:
            raise CliError('non-interactive secrets require stdin sentinel key=-')
        if target == ('mqtt', 'host') and sep:
            host = value.strip()
    hidden_values: dict[tuple[str, str], str] = {}
    if not host or edit_mqtt:
        if non_interactive:
            raise CliError('mqtt.host is required for non-interactive installation')
        # Use a line-at-a-time binary reader: one malformed UTF-8 line must not
        # poison the text decoder or consume later input, including secrets.
        # The separate stdin stream remains reserved for automation flags.
        try:
            with open('/dev/tty', 'rb', buffering=0) as tty_in, open('/dev/tty', 'w', encoding='utf-8', buffering=1) as tty_out:
                if not termios.tcgetattr(tty_in)[3] & termios.ICANON:
                    raise CliError('Interactive installation requires a canonical terminal.')
                def read_line(label, *, hidden=False):
                    previous = termios.tcgetattr(tty_in) if hidden else None
                    try:
                        if previous is not None:
                            silent = previous[:]
                            silent[3] &= ~(termios.ECHO | termios.ECHONL)
                            # Fail closed: never fall back to an echoed password.
                            termios.tcsetattr(tty_in, termios.TCSAFLUSH, silent)
                        tty_out.write(label)
                        tty_out.flush()
                        # Linux canonical terminal reads return a single
                        # record, including a partial record ended by Ctrl+D.
                        raw = tty_in.read(4096)
                    finally:
                        if previous is not None:
                            termios.tcsetattr(tty_in, termios.TCSAFLUSH, previous)
                            tty_out.write('\n')
                    if not raw or not raw.endswith(b'\n'):
                        raise CliError('terminal input ended')
                    return raw.decode('utf-8').rstrip('\r\n')

                def prompt(label, validate, *, hidden=False):
                    while True:
                        try:
                            return validate(read_line(label, hidden=hidden))
                        except CliError:
                            raise
                        except (UnicodeError, ValueError) as exc:
                            message = 'Enter valid UTF-8 text.' if isinstance(exc, UnicodeError) else str(exc)
                            tty_out.write('ERROR: ' + message + '\n')

                if ('mqtt', 'host') in supplied:
                    raise CliError('mqtt.host must not be empty')
                pairs = list(pairs) + ['mqtt_host=' + prompt('MQTT host: ', _mqtt_host)]
                if ('mqtt', 'port') not in supplied:
                    pairs.append('mqtt_port=' + prompt('MQTT port [1883]: ', _mqtt_port))
                if ('mqtt', 'username') not in supplied:
                    pairs.append('mqtt_username=' + prompt('MQTT username [optional]: ', _mqtt_text))
                if ('mqtt', 'password') not in supplied:
                    hidden_values[('mqtt', 'password')] = prompt(
                        'MQTT password [optional]: ', _mqtt_text, hidden=True)
                    pairs.append('mqtt_password')
                if confirm_mqtt and not prompt('Confirm MQTT settings (password hidden)? [y/N]: ', _yes_no):
                    raise CliError('MQTT configuration was not confirmed')
        except (OSError, termios.error) as exc:
            raise CliError('Cannot read/write the controlling terminal; use a PVE Shell or SSH with PTY, '
                           'or --non-interactive with --set mqtt_host=HOST') from exc
    if pairs:
        set_config(path, pairs, prepare=True, hidden_values=hidden_values)
    else:
        _validate(path)
    if telemetry_mode is not None:
        prepare_telemetry(path, telemetry_mode, pairs=pairs)


def mqtt_probe(path: Path) -> bool:
    """One bounded, read-only MQTT login, no subscriptions/will/publications."""
    import time
    import paho.mqtt.client as mqtt
    config = _validate(path).mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.connect_timeout = 5
    if config.username:
        client.username_pw_set(config.username, config.password)
    result = []
    client.on_connect = lambda _client, _userdata, _flags, reason, _props: result.append(not reason.is_failure)
    try:
        client.connect(config.host, config.port, config.keepalive_seconds)
        deadline = time.monotonic() + 5
        while not result and time.monotonic() < deadline:
            if client.loop(timeout=min(0.25, max(0, deadline - time.monotonic()))) != mqtt.MQTT_ERR_SUCCESS:
                break
        return bool(result and result[0])
    except (OSError, ValueError, RuntimeError):
        return False
    finally:
        try:
            client.disconnect()
        except (OSError, ValueError, RuntimeError):
            pass


def current_installation(path: Path, version: str, expected_commit: str) -> bool:
    from .cli import APP_ROOT, RUNTIME_STATUS, service_info
    from .runtime_status import load_build_info, read_status
    import re
    import subprocess
    try:
        config = _validate(path)
        build = load_build_info(APP_ROOT)
        if not config.telemetry.activation_allowed or build.version != version or not re.fullmatch(r"[0-9a-f]{40}", expected_commit) or build.commit != expected_commit:
            return False
        runtime, live = read_status(RUNTIME_STATUS, service_info())
        return live and runtime.get('version') == version and runtime.get('commit') == build.commit
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False


def report_runtime(state_dir: Path, version: str, commit_sha: str) -> None:
    """Read only the existing runtime evidence; never infer an MQTT ACK."""
    from .auto_update import AutoUpdatePreference
    from .cli import RUNTIME_STATUS, service_info
    from .runtime_status import read_status
    import subprocess
    import time
    try:
        service = service_info()
    except (OSError, subprocess.SubprocessError):
        service = {}
    active = service.get('ActiveState')
    print('Service: ' + ('RUNNING' if active == 'active' else (active or 'UNKNOWN').upper()))
    runtime = {}
    deadline = time.monotonic() + 8
    while active == 'active':
        candidate, live = read_status(RUNTIME_STATUS, service)
        if live and candidate.get('version') == version and candidate.get('commit') == commit_sha:
            runtime = candidate
            mqtt = candidate.get('mqtt') or {}
            if not isinstance(mqtt, dict):
                mqtt = {}
            if mqtt.get('state') == 'CONNECTED' and mqtt.get('last_ack') and mqtt.get('publication_state') == 'acknowledged':
                break
        if time.monotonic() >= deadline:
            break
        time.sleep(0.25)
    mqtt = runtime.get('mqtt') or {}
    if not isinstance(mqtt, dict):
        mqtt = {}
    state = mqtt.get('state')
    print('MQTT: ' + (state if state in {'CONNECTED', 'DISCONNECTED', 'CONNECTING'} else 'NOT VERIFIED'))
    print('MQTT publication: ' + ('ACKNOWLEDGED' if state == 'CONNECTED' and mqtt.get('last_ack') and mqtt.get('publication_state') == 'acknowledged' else 'NOT VERIFIED'))
    try:
        enabled = AutoUpdatePreference(state_dir).enabled()
        print('Auto-update: ' + ('ENABLED' if enabled else 'DISABLED'))
    except (OSError, ValueError, RuntimeError):
        print('Auto-update: UNKNOWN (invalid preference)')

def commit(prepared: Path, target: Path, expected_sha256: str | None = None) -> None:
    _validate(prepared)
    fd = os.open(target.with_name(target.name + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.is_symlink():
            raise CliError('refusing symlink configuration')
        if expected_sha256 is not None:
            if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != expected_sha256:
                raise CliError('native configuration changed during installation; refusing to overwrite')
        content = prepared.read_bytes()
        if target.exists() and target.read_bytes() == content:
            return
        metadata = target.stat() if target.exists() else prepared.stat()
        _atomic_write(target, content, metadata)


def main() -> int:
    try:
        if os.geteuid() != 0:
            raise CliError('installer configuration requires root')
        args = sys.argv[1:]
        if len(args) == 2 and args[0] == '--edit-mqtt':
            prepare(Path(args[1]), [], non_interactive=False, confirm_mqtt=False, edit_mqtt=True)
            return 0
        if len(args) == 2 and args[0] == '--mqtt-probe':
            return 0 if mqtt_probe(Path(args[1])) else 1
        if len(args) == 4 and args[0] == '--check-current':
            return 0 if current_installation(Path(args[1]), args[2], args[3]) else 1
        if len(args) == 4 and args[0] == '--report':
            report_runtime(Path(args[1]), args[2], args[3])
        elif len(args) in (3, 4) and args[0] == '--commit':
            commit(Path(args[1]), Path(args[2]), args[3] if len(args) == 4 and args[3] != '-' else None)
        else:
            path = Path(args.pop(0))
            non_interactive = bool(args and args[0] == '--non-interactive')
            if non_interactive:
                args.pop(0)
            prepare(path, args, non_interactive=non_interactive,
                    telemetry_mode=os.environ.get('DH_INSTALL_TELEMETRY_MODE'),
                    confirm_mqtt=os.environ.get('DH_INSTALL_FINAL_CONFIRM') != '1')
        return 0
    except CliError as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        return 1
    except (ValueError, OSError, IndexError, configparser.Error):
        # ConfigParser errors may contain entire source lines including secrets.
        print('ERROR: native configuration preflight failed; check required mqtt.host and key constraints', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
