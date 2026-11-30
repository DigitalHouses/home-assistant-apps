import io
from pathlib import Path
from unittest.mock import patch

import pytest
from app import cli
from app.config import load_config


@pytest.fixture
def config(tmp_path):
    path = tmp_path / 'agent.conf'
    path.write_text('[mqtt]\nhost=broker\n')
    return path


@pytest.mark.parametrize('state,publication,error,ack,compact', [
    ('CONNECTED', 'acknowledged', None, '2026-11-30T00:55:44+00:00', True),
    ('CONNECTED', 'awaiting PUBACK', 'PUBACK timeout', None, False),
    ('CONNECTED', 'failed', 'publish failed', None, False),
    ('CONNECTED', 'idle', None, None, False),
    ('DISCONNECTED', 'offline', 'connection refused', None, False),
    ('UNKNOWN', None, None, None, False),
])
def test_mqtt_details_only_healthy_compact(config, capsys, state, publication, error, ack, compact):
    cli.print_mqtt_status(load_config(config), dict(state=state, publication_state=publication,
        last_error=error, last_ack=ack, last_connected='2026-11-30T00:54:13+00:00'))
    text = capsys.readouterr().out
    assert ('Last PUBACK:' not in text) == compact
    assert ('Publish:' not in text) == compact
    if error:
        assert error in text
    if state == 'CONNECTED':
        assert 'Connected:' in text
    else:
        assert 'Retry:' in text


@pytest.mark.parametrize('enabled', [True, False])
def test_status_actual_auto_update_preference(config, tmp_path, capsys, enabled):
    cli.AutoUpdatePreference(tmp_path).set(enabled)
    with patch.object(cli, 'STATE_DIR', tmp_path), patch.object(cli, 'service_info', return_value={}), \
         patch('app.runtime_status.host_identity', return_value={}), \
         patch('app.runtime_status.read_status', return_value=({},False)):
        cli.print_status(config)
    assert '\nAUTO UPDATE\n  Enabled:   ' + ('YES' if enabled else 'NO') in capsys.readouterr().out


def test_guide_regeneration_local_atomic(tmp_path):
    app = tmp_path/'app'
    app.mkdir()
    (app/'VERSION').write_text('0.6.0\n')
    sha = 'a'*40
    (app/'BUILD_INFO').write_text(f'version = 0.6.0\nsource = digitalhouses_pve_agent-v0.6.0\ncommit = {sha}\n')
    (app/'dh-pve-agent.txt').write_text((cli.APP_ROOT/'dh-pve-agent.txt').read_text())
    out = tmp_path/'dh-pve-agent.txt'
    cli.refresh_quick_reference(app, out)
    assert 'Version : 0.6.0\nSource  : digitalhouses_pve_agent-v0.6.0\nCommit  : '+sha in out.read_text()
    assert out.stat().st_mode & 0o777 == 0o600
    expected = out.read_bytes()
    out.unlink()
    cli.refresh_quick_reference(app, out)
    assert out.read_bytes() == expected


@pytest.mark.parametrize('interactive',[True,False])
def test_status_guide_only_interactive(config, capsys, interactive):
    config.write_text(cli.telemetry_acceptance_text(config.read_text()))
    with patch.object(cli,'print_status'), patch.object(cli,'refresh_quick_reference') as refresh, \
         patch('sys.stdin.isatty', return_value=interactive), patch('sys.stdout.isatty',return_value=interactive):
        cli.status_with_consent(config)
    assert refresh.called == interactive
    assert ('cat /root/dh-pve-agent.txt' in capsys.readouterr().out) == interactive


def test_direct_disk_tree_uses_confirmed_owner(capsys):
    cli.print_disk_tree('Physical disk', '40°C | SMART HEALTHY',
        'Disk Passthrough | /dev/disk/by-id/test | VM 2223', {'source_guest_name':'media'})
    assert '  ├─ 40°C | SMART HEALTHY\n  └─ Disk Passthrough · /dev/disk/by-id/test\n     └─ VM 2223 · media' in capsys.readouterr().out


def test_help_is_standard_flag(capsys):
    with patch('os.geteuid', return_value=0):
        assert cli.main(['--help']) == 0
    text = capsys.readouterr().out
    assert 'Usage:' in text and 'Keys (native INI mapping):' in text
    assert ' | help | ' not in text
