"""Local administrator CLI. The native INI remains the only configuration store."""
from __future__ import annotations

import configparser
from dataclasses import fields
from datetime import datetime, timezone
import fcntl
import getpass
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import warnings
from typing import Mapping, Sequence

from .runtime_status import load_build_info
from .restart_safety import guard_restart
from .config import ConfigError, POLICY3_ACCEPTANCE, LEGACY_RUNTIME, load_config
from .auto_update import AutoUpdatePreference

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = Path('/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf')
RUNTIME_STATUS = Path('/run/digitalhouses_pve_agent/runtime_status.json')
SERVICE = 'digitalhouses_pve_agent.service'
REFERENCE = 'https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_pve_agent'
UPDATE_SERVICE = 'digitalhouses_pve_agent-update.service'
STATE_DIR = Path('/var/lib/digitalhouses_pve_agent')
QUICK_REFERENCE = Path('/root/dh-pve-agent.txt')

class CliError(ValueError):
    """An administrator-facing error containing no untrusted input."""


# Canonical dotted names plus convenient administrator aliases. Ignored legacy
# ups.poll_interval_seconds is intentionally not configurable.
KEYS = {}
for _section, _fields in {
    'general': ('instance_id', 'node_name', 'log_level'),
    'mqtt': ('host', 'port', 'username', 'password', 'topic_prefix', 'discovery_prefix', 'keepalive_seconds'),
    'ups': ('enabled', 'name', 'host', 'port', 'command_timeout_seconds', 'command_username', 'command_password'),
    'events': ('pve_problem_debounce_seconds',),
    'telemetry': ('enabled',),
}.items():
    for _field in _fields:
        _target = (_section, _field)
        KEYS[f'{_section}.{_field}'] = _target
        KEYS[_field if _section == 'general' else f'{_section}_{_field}'] = _target
KEYS['mqtt_ip'] = KEYS['mqtt_host']
KEYS['mqtt_keepalive'] = KEYS['mqtt_keepalive_seconds']
SECRETS = {('mqtt', 'password'), ('ups', 'command_password')}



def service_info() -> dict[str, str]:
    result = subprocess.run(
        ['systemctl', 'show', SERVICE, '--property=ActiveState,SubState,MainPID,ActiveEnterTimestampMonotonic,ExecMainStartTimestampMonotonic'],
        text=True, capture_output=True, timeout=2, check=True,
    )
    return dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)


def restart_service() -> None:
    result = subprocess.run(['systemctl', 'restart', SERVICE], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError('systemctl restart failed; inspect systemctl status ' + SERVICE)


def _edit_ini(text: str, changes: dict[tuple[str, str], str]) -> str:
    """Replace intended assignments, retaining unrelated lines verbatim.

    ConfigParser's native dialect has full-line comments, not inline comments.
    Remove only continuations belonging to the changed value.
    """
    lines = text.splitlines(keepends=True)
    remaining = dict(changes)
    result: list[str] = []
    section = None
    replacing_indent: int | None = None

    def append_missing(current: str | None) -> None:
        for (sec, key), value in list(remaining.items()):
            if sec == current:
                if result and not result[-1].endswith('\n'):
                    result[-1] += '\n'
                result.append(f'{key} = {value}\n')
                del remaining[(sec, key)]

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(('#', ';')):
            result.append(line)
            continue
        header = re.match(r'^\s*\[([^\]]+)\]', line)
        if header:
            append_missing(section)
            section = header.group(1)
            replacing_indent = None
            result.append(line)
            continue
        indent = len(line) - len(line.lstrip())
        if replacing_indent is not None and indent > replacing_indent:
            continue
        replacing_indent = None
        assignment = re.match(r'^([ \t]*)([^\s=:][^=:\r\n]*?)([ \t]*[=:][ \t]*)(.*?)(\r?\n)?$', line)
        if assignment:
            key = assignment.group(2).strip().lower()
            target = (section, key)
            if target in remaining:
                result.append(assignment.group(1) + assignment.group(2) + assignment.group(3) + remaining.pop(target) + (assignment.group(5) or '\n'))
                replacing_indent = indent
                continue
        result.append(line)
    append_missing(section)
    for sec in dict.fromkeys(sec for sec, _ in remaining):
        if result and not result[-1].endswith('\n'):
            result[-1] += '\n'
        result.append(f'\n[{sec}]\n')
        append_missing(sec)
    return ''.join(result)


def _atomic_write(path: Path, content: bytes, metadata: os.stat_result) -> None:
    fd, filename = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, 'wb') as handle:
            if (os.geteuid() == 0 or (metadata.st_uid, metadata.st_gid) != (os.geteuid(), os.getegid())):
                os.fchown(handle.fileno(), metadata.st_uid, metadata.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(metadata.st_mode))
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def _validate(path: Path):
    config = load_config(path)
    for section in fields(config):
        for field in fields(getattr(config, section.name)):
            value = getattr(getattr(config, section.name), field.name)
            if isinstance(value, float) and not math.isfinite(value):
                raise CliError(f'{section.name}.{field.name} must be finite')
    return config


def telemetry_acceptance_text(text: str) -> str:
    """Shared installer/interactive CLI transformation; caller has obtained consent."""
    text = ''.join(line for line in text.splitlines(keepends=True)
                   if line.strip() != LEGACY_RUNTIME)
    text = _edit_ini(text, {('telemetry', 'enabled'): 'true'})
    if POLICY3_ACCEPTANCE not in {line.strip() for line in text.splitlines()}:
        text = text.rstrip() + '\n' + POLICY3_ACCEPTANCE + '\n'
    return text


def set_config(path: Path, pairs: Sequence[str], *, prepare: bool = False,
               hidden_values: Mapping[tuple[str, str], str] | None = None,
               accept_policy3: bool = False) -> bool:
    if not pairs:
        raise CliError('set requires key=value arguments')
    changes: dict[tuple[str, str], str] = {}
    for pair in pairs:
        key, separator, value = pair.partition('=')
        if key not in KEYS:
            raise CliError('unknown configuration key (see --help)')
        if KEYS[key] in SECRETS:
            if hidden_values is not None and KEYS[key] in hidden_values:
                if separator:
                    raise CliError('internal hidden password entry must not use key=value')
                value = hidden_values[KEYS[key]]
            elif separator:
                if value != '-':
                    raise CliError('password requires hidden entry or key=- with redirected stdin')
                if sys.stdin.isatty():
                    raise CliError('stdin password mode requires redirected input; use bare password key for a hidden terminal prompt')
                value = sys.stdin.readline()
                if value == '':
                    raise CliError('password stdin is empty; supply a newline for an empty password')
                value = value.removesuffix('\n').removesuffix('\r')
            else:
                if not sys.stdin.isatty():
                    # getpass must never fall back to echoing input for automation.
                    raise CliError('hidden password entry requires a terminal; use key=- with stdin')
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter('error', getpass.GetPassWarning)
                        value = getpass.getpass('Password: ')
                except (getpass.GetPassWarning, EOFError) as exc:
                    raise CliError('hidden password entry unavailable; use key=- with stdin') from exc
        elif not separator:
            raise CliError('set requires key=value arguments')
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise CliError('configuration values must be single-line text without control characters')
        target = KEYS[key]
        if target in changes:
            raise CliError('duplicate configuration key or alias in batch')
        changes[target] = value

    # A stable sidecar lock survives atomic replacement of the config inode.
    lock_flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
    fd = os.open(path.with_name(path.name + '.lock'), lock_flags, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.is_symlink():
            raise CliError('refusing to replace a symlink configuration')
        metadata = path.stat()
        original = path.read_bytes()
        proposed_text = _edit_ini(original.decode('utf-8'), changes)
        if changes.get(('telemetry', 'enabled'), '').strip().lower() == 'false':
            proposed_text = ''.join(line for line in proposed_text.splitlines(keepends=True)
                                    if line.strip() != POLICY3_ACCEPTANCE)
        if accept_policy3:
            if prepare or changes != {('telemetry', 'enabled'): 'true'}:
                raise CliError('invalid internal consent transaction')
            proposed_text = telemetry_acceptance_text(proposed_text)
        proposed = proposed_text.encode('utf-8')
        # Validate a private candidate using the exact native loader, before writing.
        candidate_fd, candidate_name = tempfile.mkstemp(prefix='.validate-', dir=path.parent)
        candidate = Path(candidate_name)
        try:
            with os.fdopen(candidate_fd, 'wb') as handle:
                handle.write(proposed)
            config = _validate(candidate)
            try:
                old = _validate(path)
            except ConfigError:
                # Allow one fully validated batch to repair a native config.
                old = None
        finally:
            candidate.unlink(missing_ok=True)
        if (not prepare and changes.get(('telemetry', 'enabled'), '').strip().lower() == 'true'
                and not config.telemetry.activation_allowed):
            raise CliError('Policy 3 acceptance required; run the installer')
        if config == old:
            return False
        active = False if prepare else service_info().get('ActiveState') == 'active'
        start_after_consent = False
        if accept_policy3 and not active:
            unit = subprocess.run(['systemctl', 'is-enabled', SERVICE], text=True, capture_output=True, timeout=15)
            start_after_consent = unit.returncode == 0 and unit.stdout.strip() in ('enabled', 'enabled-runtime')
        if active or start_after_consent:
            guard_restart(old if old is not None else config)
        try:
            _atomic_write(path, proposed, metadata)
            if active:
                if changes.get(('telemetry', 'enabled'), '').strip().lower() == 'false':
                    result = subprocess.run(['systemctl', 'stop', SERVICE], capture_output=True, timeout=120)
                    if result.returncode:
                        raise RuntimeError('service stop failed after withdrawal')
                else:
                    restart_service()
            elif start_after_consent:
                result = subprocess.run(['systemctl', 'start', SERVICE], capture_output=True, timeout=120)
                if result.returncode:
                    raise RuntimeError('service start failed after acceptance')
        except Exception as exc:
            try:
                if path.read_bytes() != original:
                    _atomic_write(path, original, metadata)
            except Exception as rollback:
                raise RuntimeError('configuration transaction and rollback failed; administrator intervention required') from rollback
            raise RuntimeError('configuration transaction failed; rolled back; service recovery may be required') from exc
        return True


def ups_connection_details(
    config, *, nut_path: Path = Path('/etc/nut/ups.conf'),
    selection_path: Path = STATE_DIR / 'ups_selection.json',
) -> tuple[str, str | None]:
    """Read local config only. Never connect to NUT or output credentials."""
    from .ups_nut_identity import resolve_ups_config
    effective = resolve_ups_config(config.ups)
    if effective.nut_role == 'secondary':
        return f'{effective.name}@{effective.nut_server}', 'SECONDARY · remote NUT'
    name = config.ups.name
    try:
        selected = json.loads(selection_path.read_text(encoding='utf-8')).get('selected_name')
        if isinstance(selected, str) and re.fullmatch(r'[a-zA-Z0-9_.-]+', selected):
            name = selected
    except (OSError, ValueError, AttributeError):
        pass
    target = f'{name}@{config.ups.host}:{config.ups.port}'
    if config.ups.host not in {'127.0.0.1', '::1', 'localhost'}:
        return target, None
    try:
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(nut_path, encoding='utf-8')
        if not parser.has_section(name):
            return target, None
        driver = parser.get(name, 'driver', fallback='').strip()
        address = parser.get(name, 'port', fallback='').strip()
        if driver == 'snmp-ups':
            # Only a literal IP is shown, never credentials, URLs or commands.
            import ipaddress
            ip = ipaddress.ip_address(address)
            version = parser.get(name, 'snmp_version', fallback='').strip()
            version = version if version in {'v1', 'v2c', 'v3'} else ''
            return target, f'SNMP {version} -> {ip} (configured)'.replace('  ', ' ')
        if driver:
            return target, f'Driver: {driver}' if re.fullmatch(r'[a-zA-Z0-9_.-]+', driver) else None
    except (OSError, ValueError, configparser.Error):
        pass
    return target, None


def physical_disk_vm_assignments(
    config_dir: Path = Path('/etc/pve/qemu-server'),
) -> dict[str, tuple[str, str]]:
    """Resolve only explicit physical block disk mappings in VM configs.

    Returns canonical physical host device path -> (VMID, by-id/config path).
    A single host device assigned to multiple VMs is ambiguous and omitted.
    This is only a read of local Proxmox configuration; no hardware probing.
    """
    candidates: dict[str, list[tuple[str, str]]] = {}
    try:
        configs = sorted(config_dir.glob('*.conf'))
    except OSError:
        return {}
    for conf in configs:
        if not re.fullmatch(r'[0-9]+\.conf', conf.name):
            continue
        try:
            lines = conf.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeError):
            continue
        for line in lines:
            if line.startswith('['):
                break
            match = re.match(r'^(?:scsi|sata|virtio|ide)[0-9]+:\s*(/dev/[^,\s]+)', line)
            if not match:
                continue
            disk_path = match.group(1)
            if not (
                disk_path.startswith(('/dev/disk/by-id/', '/dev/disk/by-path/'))
                or re.fullmatch(r'/dev/(?:sd[a-z]+|vd[a-z]+|nvme[0-9]+n[0-9]+)', disk_path)
            ):
                continue
            try:
                actual = str(Path(disk_path).resolve(strict=True))
            except (OSError, RuntimeError):
                continue
            candidates.setdefault(actual, []).append((conf.stem, disk_path))
    return {path: matches[0] for path, matches in candidates.items() if len(matches) == 1}


def disk_vm_passthrough(info: Mapping[str, object], direct: Mapping[str, tuple[str, str]]) -> str | None:
    """Describe a proven physical disk assignment, not an inferred owner."""
    device = info.get('device_path')
    if not isinstance(device, str) or not device.startswith('/dev/'):
        return None
    try:
        canonical = str(Path(device).resolve(strict=True))
    except (OSError, RuntimeError):
        return None
    assigned = direct.get(canonical)
    if assigned is None:
        return None
    return f'Disk Passthrough | {assigned[1]} | VM {assigned[0]}'


def local_time(value: object) -> str:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if parsed.tzinfo is not None:
                return parsed.astimezone().strftime('%Y-%m-%d %H:%M:%S')
        except (ValueError, OverflowError, OSError):
            pass
    return 'unknown'


def print_mqtt_status(config, mqtt: Mapping[str, object]) -> None:
    state = mqtt.get('state') or 'UNKNOWN'
    publication = mqtt.get('publication_state') or 'unknown'
    error = mqtt.get('last_error')
    print(f'  Broker:    {config.mqtt.host}:{config.mqtt.port}')
    print(f'  State:     {state}')
    if state == 'CONNECTED':
        print(f'  Connected: {local_time(mqtt.get("last_connected"))}')
    # TCP/MQTT connection alone is not proof of broker acknowledgement.
    if state == 'CONNECTED' and publication == 'acknowledged' and not error and mqtt.get('last_ack'):
        return
    if state != 'CONNECTED':
        print('  Retry:     60s | timeout 5s')
    print(f'  Last PUBACK: {local_time(mqtt.get("last_ack"))}')
    print(f'  Publish:   {publication}')
    if error:
        print(f'  Error:     {error}')


def guest_label(kind: str, guest_id: object, name: object = None) -> str:
    ident = str(guest_id)
    if not ident.isdigit():
        return f'{kind} unknown'
    if not isinstance(name, str) or not name.strip():
        # Read only the current VM/LXC config, not snapshots or pending sections.
        folder = 'qemu-server' if kind == 'VM' else 'lxc'
        try:
            for line in (Path('/etc/pve') / folder / (ident + '.conf')).read_text().splitlines():
                if line.startswith('['):
                    break
                if line.startswith(('name:', 'hostname:')):
                    name = line.split(':', 1)[1].strip()
                    break
        except (OSError, UnicodeError):
            pass
    clean = ''.join(c for c in name if c.isprintable()).strip()[:120] if isinstance(name, str) else ''
    return f'{kind} {ident}' + (f' · {clean}' if clean else '')


def print_disk_tree(name: str, metrics: str, attachment: str | None, info: Mapping[str, object]) -> None:
    print(f'  {name}')
    if not attachment:
        print(f'  └─ {metrics}')
        return
    print(f'  ├─ {metrics}')
    # disk_vm_passthrough returns only proven owners; do not infer a mapping.
    parts = attachment.split(' | ')
    owner = next((part[3:] for part in parts if re.fullmatch(r'VM [0-9]+', part)), None)
    label = ' · '.join(part for part in parts if not re.fullmatch(r'VM [0-9]+', part))
    print(f'  └─ {label}')
    if owner:
        print(f'     └─ {guest_label("VM", owner, info.get("source_guest_name"))}')


def print_status(path: Path, runtime_path: Path = RUNTIME_STATUS) -> None:
    """Compact human-readable local summary, never a live hardware probe."""
    from .runtime_status import host_identity, read_status, sample_live, timestamp
    config = load_config(path)
    build = load_build_info(APP_ROOT)
    try:
        service = service_info()
    except (OSError, subprocess.SubprocessError):
        service = {}
    identity = host_identity(config.mqtt.host, config.mqtt.port)
    runtime, live = read_status(runtime_path, service)
    active = service.get('ActiveState', 'unknown')
    uptime = 'unknown'
    try:
        entered = int(service.get('ActiveEnterTimestampMonotonic', '0')) / 1_000_000
        if entered and active == 'active':
            uptime = f'{max(0, int(time.monotonic() - entered))}s'
    except ValueError:
        pass
    mqtt = runtime.get('mqtt', {}) if live else {}
    if not isinstance(mqtt, dict):
        mqtt = {}
    raw_samples = runtime.get('samples', {}) if live else {}
    samples = raw_samples if isinstance(raw_samples, dict) else {}

    def sample(name: str) -> tuple[dict, bool]:
        item = samples.get(name, {})
        if not isinstance(item, dict):
            return {}, False
        return item, sample_live(name, item)

    def temperature(value: object) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return f'{value:.1f}°C'
        return 'unavailable'

    def percent(value: object) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return f'{value:.0f}%'
        return 'unavailable'

    def metric(value: object, unit: str) -> str:
        return f'{value:g} {unit}' if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else 'unavailable'

    print(f'DigitalHouses PVE Agent {build.version} | commit {build.commit}')
    print('\nSYSTEM')
    print(f'  Service:   {active}/{service.get("SubState", "unknown")} | uptime {uptime}')
    print(f'  Hostname:  {identity.get("hostname") or "unknown"}')
    print(f'  IP:        {identity.get("ip") or "unknown"}')
    print('\nTELEMETRY')
    print('  Protocol:  2 | Policy 3')
    print('  Consent:   ' + ('ACCEPTED' if config.telemetry.policy3_accepted else 'NOT ACCEPTED'))
    print('  Enabled:   ' + ('YES' if config.telemetry.enabled else 'NO'))
    print('  Activation: ' + ('ALLOWED' if config.telemetry.activation_allowed else 'BLOCKED'))
    if not config.telemetry.activation_allowed:
        print('  Action:    run status interactively or use the installer')
    print('\nMQTT')
    print_mqtt_status(config, mqtt)
    print('\nHARDWARE')
    cpu, cpu_ok = sample('cpu')
    cpu_data = cpu.get('data') if cpu_ok else None
    cpu_data = cpu_data if isinstance(cpu_data, dict) else {}
    print(f'  CPU:       {temperature(cpu_data.get("temperature_c"))} | usage {percent(cpu_data.get("usage_percent"))}' + ('' if cpu_ok else ' (STALE/UNAVAILABLE)'))
    print(f'  CPU Power: {metric(cpu_data.get("package_power_w"), "W")}')
    agent_process_cpu = runtime.get('agent_process_cpu') if live else None
    agent_process_cpu = agent_process_cpu if isinstance(agent_process_cpu, dict) else {}
    agent_usage = agent_process_cpu.get('usage_percent')
    agent_overload = agent_process_cpu.get('overloaded')
    overload_label = ('ON' if agent_overload else 'OFF') if isinstance(agent_overload, bool) else 'unknown'
    print(f'  Agent CPU: {percent(agent_usage)} | overload {overload_label}')
    memory, memory_ok = sample('memory')
    mem_data = memory.get('data') if memory_ok else None
    mem_data = mem_data if isinstance(mem_data, dict) else {}
    if memory_ok:
        print(f'  RAM:       {metric(mem_data.get("used_gib"), "GiB")} / {metric(mem_data.get("total_gib"), "GiB")} ({percent(mem_data.get("usage_percent"))})')
    else:
        print('  RAM:       STALE/UNAVAILABLE')

    print('\nGPU')
    gpu, gpu_ok = sample('gpu')
    gpu_data = gpu.get('data') if gpu_ok else None
    if not isinstance(gpu_data, dict) or not gpu_data:
        print('  No detected GPUs' if gpu_ok else '  STALE/UNAVAILABLE')
    else:
        for gpu_id, gpu_info in sorted(gpu_data.items()):
            if not isinstance(gpu_info, dict):
                continue
            name = str(gpu_info.get('name') or gpu_info.get('model') or gpu_id)
            connection = gpu_info.get('connection')
            source_id = gpu_info.get('source_id')
            pci = gpu_info.get('pci_address')
            valid_pci = pci if isinstance(pci, str) and re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]', pci) else 'PCI unknown'
            temp = gpu_info.get('temperature_c')
            print(f'  {name}')
            if connection == 'passthrough_pci' and gpu_info.get('source_type') == 'vm' and str(source_id).isdigit():
                if temp is not None:
                    print(f'  ├─ {temperature(temp)}')
                print(f'  └─ PCI Passthrough · {valid_pci}')
                print(f'     └─ {guest_label("VM", source_id, gpu_info.get("source_name"))}')
            elif connection == 'passthrough_or_reserved':
                if temp is not None:
                    print(f'  ├─ {temperature(temp)}')
                print(f'  └─ VFIO (VM unknown) · {valid_pci}')
            elif connection == 'shared_dri' and gpu_info.get('source_type') == 'lxc':
                print(f'  ├─ {temperature(temp)}')
                print(f'  └─ Shared DRI · {valid_pci}')
                ids = [item.strip() for item in str(source_id).split(',')]
                verified = [item for item in ids if item.isdigit()]
                for index, ident in enumerate(verified):
                    branch = '└─' if index == len(verified)-1 else '├─'
                    print(f'     {branch} {guest_label("LXC", ident, gpu_info.get("source_name") if len(ids)==1 else None)}')
            else:
                print(f'  └─ {temperature(temp)} · {valid_pci}')

    disk, disk_ok = sample('disk_temperature')
    smart, smart_ok = sample('smart')
    disk_data = disk.get('data') if disk_ok else {}
    disk_data = disk_data if isinstance(disk_data, dict) else {}
    smart_data = smart.get('data') if smart_ok else {}
    smart_data = smart_data if isinstance(smart_data, dict) else {}
    print('\nDISKS')
    direct_disk_map = physical_disk_vm_assignments() if disk_ok else {}
    if not disk_data:
        print('  STALE/UNAVAILABLE' if not disk_ok else '  No detected disks')
    else:
        for disk_id, info in sorted(disk_data.items()):
            if not isinstance(info, dict):
                continue
            name = str(info.get('model') or info.get('device_path') or disk_id)
            item_fresh = info.get('fresh') is not False and info.get('available') is True
            label = temperature(info.get('temperature_c')) if item_fresh else 'STALE/UNAVAILABLE'
            health = smart_data.get(disk_id) if smart_ok else None
            health = health if isinstance(health, dict) else {}
            health_str = str(health.get('health_state')) if health.get('fresh') is not False and health.get('health_state') else 'unknown'
            print_disk_tree(name, f'{label} | SMART {health_str}', disk_vm_passthrough(info, direct_disk_map), info)

    fans, fan_ok = sample('fans')
    fan_data = fans.get('data') if fan_ok else {}
    fan_data = fan_data if isinstance(fan_data, dict) else {}
    print('\nFANS')
    fan_lines = 0
    for fan_id, info in sorted(fan_data.items()):
        if not isinstance(info, dict) or 'rpm' not in info:
            continue
        m = re.search(r'fan([0-9]+)$', str(fan_id), re.I)
        name = f'FAN {m.group(1)}' if m else str(info.get('name') or info.get('label') or fan_id)
        print(f'  {name}: {metric(info.get("rpm"), "RPM")}' if fan_ok else f'  {name}: STALE/UNAVAILABLE')
        fan_lines += 1
    if not fan_lines:
        print('  STALE/UNAVAILABLE' if not fan_ok else '  No detected fans')

    print('\nUPS')
    ups, ups_ok = sample('ups')
    ups_data = ups.get('data') if ups_ok else None
    if config.ups.enabled or ups_ok:
        nut_target, ups_link = ups_connection_details(config)
        print(f'  NUT:       {nut_target}')
        if ups_link:
            print(f'  Link:      {ups_link}')
    if ups_ok and isinstance(ups_data, dict):
        # Cached and fresh NUT snapshot only; no network reads by status CLI.
        identity = []
        for field in ('manufacturer', 'model'):
            value = ups_data.get(field)
            if isinstance(value, str) and value.strip():
                identity.append(' '.join(value.split())[:80])
        if identity:
            print('  Device:    ' + ' '.join(identity))
        source_status = ups_data.get('status_raw')
        display_status = str(ups_data.get('primary_status') or 'unknown')
        if isinstance(source_status, str) and re.fullmatch(r'[A-Z0-9 ]{1,40}', source_status):
            display_status += ' (' + source_status + ')'
        print(f'  Status:    {display_status}')
        remaining = ups_data.get('runtime_seconds')
        minutes = f'{round(remaining / 60):g} min' if isinstance(remaining, (int, float)) and not isinstance(remaining, bool) and math.isfinite(remaining) and remaining >= 0 else 'unavailable'
        print(f'  Battery:   {percent(ups_data.get("battery_charge_percent"))} | runtime {minutes}')
        if ups_data.get('load_percent') is not None:
            print(f'  Load:      {percent(ups_data.get("load_percent"))}')
    elif live and runtime.get('ups_configured') is False:
        print('  Not configured')
    else:
        print('  STALE/UNAVAILABLE')

    print('\nMONITORING')
    pve, pve_ok = sample('pve_problems')
    pve_data = pve.get('data') if pve_ok else None
    if isinstance(pve_data, list):
        pve_count = sum(1 for item in pve_data if isinstance(item, dict) and item.get('active') is True)
        print(f'  PVE problems: {pve_count}')
    else:
        print('  PVE problems: unknown')
    ups_probs, ups_probs_ok = sample('ups_problems')
    ups_prob_data = ups_probs.get('data') if ups_probs_ok else None
    if isinstance(ups_prob_data, dict):
        print(f'  UPS problems: {ups_prob_data.get("problems_count", "unknown")}')
    else:
        print('  UPS problems: unknown')
    latest = timestamp(runtime.get('updated_at')) if runtime else 0
    age = time.time() - latest if latest else None
    print('  Data:      ' + (f'LIVE, {age:.0f}s old' if live and age is not None else 'STALE/UNAVAILABLE'))
    print('\nAUTO UPDATE')
    try:
        enabled = 'YES' if AutoUpdatePreference(STATE_DIR).enabled() else 'NO'
    except (RuntimeError, OSError):
        enabled = 'UNKNOWN'
    print(f'  Enabled:   {enabled}')



def update_agent(*, state_dir: Path = STATE_DIR, app_dir: Path = APP_ROOT, config_path: Path = DEFAULT_CONFIG) -> None:
    """Install the newest published stable release via the existing updater.

    Works without MQTT. The independent updater owns safety, backup, rollback,
    and service replacement; the CLI only checks and submits the request.
    """
    from .state_store import StateStore
    from .update_manager import latest_release, stable_version, queue_update

    try:
        current = (app_dir / 'VERSION').read_text(encoding='utf-8').strip()
        tag, version = latest_release(state_dir=state_dir)
        if stable_version(version) <= stable_version(current):
            print(f'UP_TO_DATE {current}')
            return
    except (OSError, ValueError) as exc:
        raise CliError('unable to verify latest stable GitHub Release') from exc

    consent = False
    if not load_config(config_path).telemetry.activation_allowed:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise CliError('CONSENT_REQUIRED: run update or status interactively')
        print(TELEMETRY_NOTICE)
        try:
            consent = input('Accept telemetry Policy 3? [y/N]: ') in ('Y', 'y')
        except (EOFError, KeyboardInterrupt):
            consent = False
        if not consent:
            raise CliError('CONSENT_REQUIRED: update cancelled before changes')

    # An active worker must not have its request overwritten.
    active = subprocess.run(
        ['systemctl', 'is-active', '--quiet', UPDATE_SERVICE],
        capture_output=True, timeout=5,
    )
    if active.returncode == 0:
        raise CliError('update already running')
    worker = StateStore(state_dir / 'update_worker.json')
    try:
        queue_update(state_dir, tag, version, manual=True, policy3_acceptance=consent)
    except (RuntimeError, OSError) as exc:
        raise CliError(str(exc)) from exc
    print(f'UPDATING {current} -> {version}', flush=True)
    # oneshot service blocks until verification/rollback is complete.
    try:
        result = subprocess.run(['systemctl', 'start', UPDATE_SERVICE],
                                capture_output=True, timeout=950)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('update is still running; check systemctl status ' + UPDATE_SERVICE) from exc
    outcome = worker.load()
    if outcome.get('state') == 'consent_required':
        raise CliError('CONSENT_REQUIRED: ' + str(outcome.get('error') or 'run status or update interactively'))
    if result.returncode or outcome.get('state') != 'completed':
        raise RuntimeError('update failed or rolled back: ' + str(outcome.get('error') or 'inspect systemctl status ' + UPDATE_SERVICE))
    actual = (app_dir / 'VERSION').read_text(encoding='utf-8').strip()
    if actual != version:
        raise RuntimeError('updater finished but installed version differs')
    print(f'UPDATED {actual}')


def initialize_agent(path: Path = DEFAULT_CONFIG, *, state_dir: Path = STATE_DIR) -> None:
    """Explicit operator-only rebuild of the owned retained MQTT namespace."""
    from .identity import resolve_identity
    from .state_store import StateStore
    from .topics import build_topics
    from .uninstall_cleanup import cleanup_mqtt, scan_instances
    from .update_manager import BUSY_PHASES

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise CliError('initialize requires interactive confirmation in a terminal')
    # Reuse the existing update/config locks; do not reset any persistent state.
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
    with os.fdopen(os.open(state_dir / 'update.lock', flags, 0o600), 'r+') as update_lock, \
         os.fdopen(os.open(path.with_name(path.name + '.lock'), flags, 0o600), 'r+') as config_lock:
        try:
            fcntl.flock(update_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(config_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CliError('update or configuration operation already running') from exc
        worker = StateStore(state_dir / 'update_worker.json').load()
        if (worker.get('state') in BUSY_PHASES | {'rollback_failed'}
                or (state_dir / 'update-backup' / 'pending').exists()):
            raise CliError('pending update or recovery; initialize denied')
        config = load_config(path)
        if not config.telemetry.activation_allowed:
            raise CliError('Policy 3 acceptance required; run the installer')
        if service_info().get('ActiveState') != 'active':
            raise CliError('service is not running; initialize requires an active agent')
        identity = resolve_identity(config.general)
        topics = build_topics(config.mqtt, identity)
        print(f'Host: {identity.hostname} | MQTT: {config.mqtt.host}:{config.mqtt.port}')
        print(f'Instance: {identity.instance_id} | Namespace: {topics.base}')
        try:
            instances = scan_instances(config, identity)
        except KeyboardInterrupt:
            print('\nCANCELLED')
            return
        except Exception as exc:
            raise CliError('MQTT inventory unavailable; no changes made') from exc
        approved_offline = {
            ident for ident, state in instances.items()
            if ident != identity.instance_id and state == 'offline'
        }
        print('Remove retained MQTT state and PVE/UPS Discovery, then start this agent again.')
        if approved_offline:
            print('Offline instances to remove: ' + ', '.join(sorted(approved_offline)))
            print('Confirm only if ALL listed offline instances are obsolete.')
        for ident, state in instances.items():
            if ident != identity.instance_id and ident not in approved_offline:
                print(f'Preserve instance: {ident} ({state})')
        print('HA should be running. Entity IDs and HA customizations may change.')
        print('Agent settings, local histories and HA Recorder are not deleted.')
        try:
            answer = input('Initialize this agent? [y/N]: ')
        except (EOFError, KeyboardInterrupt):
            print()
            answer = ''
        if answer.strip().lower() != 'y':
            print('CANCELLED')
            return

        # The same live UPS safety guard as CLI restart, immediately before stop.
        if service_info().get('ActiveState') != 'active':
            raise CliError('service is no longer running; initialize cancelled')
        guard_restart(config, state_dir=state_dir)
        print('Stopping agent and cleaning MQTT...', flush=True)
        try:
            subprocess.run(['systemctl', 'stop', SERVICE], check=True,
                           capture_output=True, timeout=120)
            if service_info().get('ActiveState') != 'inactive':
                raise CliError('service did not stop; MQTT cleanup cancelled')
            cleaned = cleanup_mqtt(config, identity, include_legacy_namespaces=True,
                                   approved_offline=approved_offline)
        except KeyboardInterrupt as exc:
            raise CliError('initialize interrupted; restoring agent') from exc
        finally:
            # Even an incomplete broker cleanup must not leave monitoring stopped.
            print('Starting agent...', flush=True)
            result = subprocess.run(['systemctl', 'start', SERVICE],
                                    capture_output=True, timeout=120)
            if result.returncode or service_info().get('ActiveState') != 'active':
                raise CliError('agent start failed; check systemctl status ' + SERVICE)
        if not cleaned:
            raise CliError('MQTT cleanup incomplete; agent started again; retry when MQTT is available')
        print('MQTT cleanup acknowledged; agent restarted. Discovery and telemetry republish at startup.')
        print('Check dh-pve-agent status and the HA entities.')


def auto_update_cli(action: str, *, state_dir: Path = STATE_DIR) -> None:
    preference = AutoUpdatePreference(state_dir)
    if action == 'status':
        print('ON' if preference.enabled() else 'OFF')
    elif action in {'on', 'off'}:
        desired = action == 'on'
        changed = preference.set(desired)
        print(('CHANGED' if changed else 'UNCHANGED') + (' ON' if desired else ' OFF'))
    else:
        raise CliError('auto-update requires on, off or status')


TELEMETRY_NOTICE = """DigitalHouses Product Telemetry Policy 3 / Protocol 2
Purpose: installation/version/country statistics. A product-specific pseudonymous
ID and token are derived locally from /etc/machine-id; the raw ID, hostnames,
configuration and monitored data are never sent. HTTPS heartbeat at startup and
every 24 hours; retry after one hour on failure. Country is derived server-side;
history is retained under the policy. Privacy requests: see the operator policy.
https://github.com/DigitalHouses/home-assistant-apps/blob/main/docs/standards/PRODUCT_TELEMETRY_POLICY.md
Policy 3 acceptance is required for agent activation."""


def status_with_consent(path: Path) -> None:
    print_status(path)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    if not load_config(path).telemetry.activation_allowed:
        print(TELEMETRY_NOTICE)
        try:
            answer = input('Accept telemetry Policy 3? [y/N]: ')
        except (EOFError, KeyboardInterrupt):
            print()
            answer = ''
        if answer in ('Y', 'y'):
            set_config(path, ['telemetry_enabled=true'], accept_policy3=True)
            print_status(path)
    if QUICK_REFERENCE.is_file():
        print(f'\nQUICK REFERENCE\n  cat {QUICK_REFERENCE}')
    else:
        print('\nQUICK REFERENCE\n  Use --help')


def print_help() -> None:
    print('Usage: /usr/local/bin/dh-pve-agent status | update | auto-update on|off|status | restart | initialize | set key=value [key=value ...]')
    print('Run status/update/restart/initialize/set as root or through sudo. Config: ' + str(DEFAULT_CONFIG))
    print('set validates the entire batch, updates atomically, and restarts once only when running.')
    print('initialize clears this instance and confirmed obsolete offline instances; preserves other agents, config and histories.')
    print('auto-update changes the local persistent preference without restarting the agent; default ON.')
    print('Telemetry: activation requires Policy 3 acceptance through interactive status or the installer; set telemetry_enabled=false withdraws consent and stops the agent when safe.')
    print('Keys (native INI mapping):')
    for key, (section, field) in KEYS.items():
        print(f'  {key}: [{section}] {field}')
    print('Constraints: instance_id empty or ^[a-z0-9][a-z0-9_]*$; node_name defaults to PVE;')
    print('log_level debug/info/warning/error; mqtt host required; ports 1..65535;')
    print('topic/discovery prefixes nonempty; mqtt keepalive 10..3600s; enabled true/false;')
    print('ups name/host nonempty; command timeout 1..30s; event debounce 0..3600s, finite.')
    print('Legacy ups.poll_interval_seconds is ignored: collection cadence is fixed at 10s.')
    print('Passwords: bare secret key uses hidden terminal entry; key=- reads one stdin line.')
    print('Literal secret arguments are rejected. With both secrets stdin follows argument order.')
    print('Values must be single-line; use Ansible no_log: true for secret operations.')
    print('Full reference: ' + REFERENCE)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if os.geteuid() != 0:
            raise CliError('run as root or through sudo')
        if args in ([], ['--help'], ['-h']):
            print_help()
            return 0
        if args == ['status']:
            status_with_consent(DEFAULT_CONFIG)
        elif args == ['update']:
            update_agent()
        elif len(args) == 2 and args[0] == 'auto-update':
            auto_update_cli(args[1])
        elif args == ['initialize']:
            initialize_agent()
        elif args == ['restart']:
            if service_info().get('ActiveState') != 'active':
                raise CliError('service is not running; restart never starts an inactive service')
            if not load_config(DEFAULT_CONFIG).telemetry.activation_allowed:
                raise CliError('Policy 3 acceptance required; run the installer')
            guard_restart(load_config(DEFAULT_CONFIG))
            restart_service()
            print('Restarted ' + SERVICE)
        elif len(args) >= 2 and args[0] == '--prepare':
            target = Path(args[1])
            if args[2:]:
                set_config(target, args[2:], prepare=True)
            else:
                _validate(target)
        elif args[0] == 'set':
            print('CHANGED' if set_config(DEFAULT_CONFIG, args[1:]) else 'UNCHANGED')
        else:
            raise CliError('unknown command or arguments; use --help')
        return 0
    except (CliError, RuntimeError) as exc:
        print('ERROR: ' + str(exc))
        return 1
    except (OSError, ValueError, subprocess.SubprocessError, configparser.Error):
        # Parser/system errors may include source lines or credentials. Never echo them.
        print('ERROR: operation failed; check command values, native configuration, permissions and systemctl status ' + SERVICE)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
