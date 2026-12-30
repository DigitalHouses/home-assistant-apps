"""Fail-closed local restart preflight; independent of MQTT and cached samples."""
from dataclasses import replace
import json
from pathlib import Path
import re
import sys

from .config import AppConfig
from .ups_nut import NutReadError, read_ups
from .ups_nut_identity import native_secondary_configs, resolve_ups_config

STATE_DIR = Path('/var/lib/digitalhouses_pve_agent')


def _object(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (OSError, ValueError) as exc:
        raise RuntimeError('UPS safety evidence unavailable or invalid; restart denied') from exc


def guard_restart(
    config: AppConfig, *, state_dir: Path = STATE_DIR, allow_nut_unavailable: bool = False,
) -> None:
    """Require safe power for CLI restart; installer may tolerate missing NUT.

    Committed shutdown and an observed unsafe UPS status ALWAYS deny the restart.
    Only a nonresponsive NUT endpoint / absent selection may be tolerated by
    installation so that the agent can diagnose/configure UPS monitoring.
    """
    # History persists an accepted FSD even if the process exits before any
    # subsequent runtime status write. Previous boots are not active commitments.
    history = _object(state_dir / 'shutdown_history.json')
    current = history.get('current_boot')
    if current is not None and not isinstance(current, dict):
        raise RuntimeError('UPS shutdown evidence invalid; restart denied')
    if isinstance(current, dict) and current.get('fsd_at'):
        try:
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError as exc:
            raise RuntimeError('Unable to verify UPS shutdown boot; restart denied') from exc
        if not current.get('boot_id') or current['boot_id'] == boot:
            raise RuntimeError('UPS shutdown already committed; restart denied')
    commitment = _object(state_dir / 'ups_shutdown_commit.json')
    if commitment.get('committed'):
        try:
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError as exc:
            raise RuntimeError('Unable to verify UPS shutdown boot; restart denied') from exc
        if not commitment.get('boot_id') or commitment['boot_id'] == boot:
            raise RuntimeError('UPS shutdown already committed; restart denied')
    selection = _object(state_dir / 'ups_selection.json')
    effective = resolve_ups_config(config.ups)
    if effective.nut_role == 'secondary':
        # Guard the real native shutdown source even when selection is absent
        # or the explicitly configured telemetry endpoint is mismatched.
        targets = native_secondary_configs(effective)
    else:
        name = selection.get('selected_name')
        if name is not None and name != '':
            if not isinstance(name, str) or re.fullmatch(r'[a-zA-Z0-9_.-]+', name) is None:
                raise RuntimeError('Invalid selected UPS name; restart denied')
            targets = (replace(effective, enabled=True, name=name),)
        else:
            targets = ()
    if not targets:
        if effective.enabled:
            if allow_nut_unavailable:
                print('WARNING: UPS is enabled but native target/selection unknown; installation continues for UPS diagnosis', file=sys.stderr)
                return
            raise RuntimeError('UPS enabled but native target/selection unknown; restart denied')
        return
    for target in targets:
        try:
            snapshot = read_ups(target)
        except NutReadError as exc:
            if allow_nut_unavailable:
                print('WARNING: NUT/UPS unavailable; installation continues, UPS monitoring needs attention', file=sys.stderr)
                continue
            raise RuntimeError('Unable to read fresh UPS state; restart denied') from exc
        if (snapshot is None or not snapshot.line_power or snapshot.on_battery
                or snapshot.low_battery or snapshot.discharging or 'FSD' in snapshot.status_tokens):
            raise RuntimeError('UPS power not confirmed safe; restart denied')
