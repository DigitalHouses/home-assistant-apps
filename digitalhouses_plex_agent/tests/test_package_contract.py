"""Required release resources and actual example configuration."""
from configparser import ConfigParser
from pathlib import Path
import unittest

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_release_resources(self):
        for name in (
            'requirements.txt',
            'app/config.py',
            'app/cli.py',
            'app/agent_process_cpu.py',
            'app/runtime_status.py',
            'bin/dh-plex-agent',
            'app/models.py',
            'app/gpu_collector.py',
            'app/gpu_events.py',
            'app/discovery.py',
            'app/plex_api.py',
            'app/api_runtime.py',
            'app/library_storage.py',
            'app/build_info.py',
            'app/state_store.py',
            'app/agent_card.py',
            'app/update_manager.py',
            'bin/digitalhouses-plex-agent-update-runner',
            'systemd/digitalhouses_plex_agent-update.service',
            'systemd/digitalhouses_plex_agent-update.path',
            'systemd/digitalhouses_plex_agent-update-recover.service',
            'examples/lovelace/plex_agent_card_ru.yaml',
            'app/telemetry.py',
            'app/migration_cleanup.py',
            'app/presentation.py',
            'app/runtime_windows.py',
            'app/presentation_policy.py',
            'app/presentation_plex.py',
            'app/presentation_runtime.py',
            'examples/digitalhouses_plex_agent.conf.example',
            'systemd/digitalhouses_plex_agent.service',
            'systemd/digitalhouses_plex_agent_gpu_helper.service',
        ):
            self.assertTrue((APP / name).is_file(), name)

    def test_example_configuration_defaults(self):
        example = ConfigParser(interpolation=None)
        example.read_string((APP / "examples/digitalhouses_plex_agent.conf.example").read_text())
        expected = {
            "general": {"instance_id": "plex", "poll_interval_seconds": "10", "cpu_window_seconds": "60"},
            "telemetry": {"cpu_change_threshold": "5", "high_load_threshold": "80",
                          "high_load_publish_interval_seconds": "60"},
            "plex_api": {"base_url": "http://127.0.0.1:32400",
                         "token_file": "/etc/digitalhouses_plex_agent/plex_local_admin_token",
                         "library_refresh_seconds": "3600"},
            "mqtt": {"topic_prefix": "DigitalHouses/Global/digitalhouses_plex_agent"},
        }
        for section, values in expected.items():
            for key, value in values.items():
                self.assertEqual(example[section][key], value, f"{section}.{key}")
        self.assertTrue(example.getboolean("telemetry", "enabled"))
        self.assertTrue(example.getboolean("plex_api", "enabled"))
