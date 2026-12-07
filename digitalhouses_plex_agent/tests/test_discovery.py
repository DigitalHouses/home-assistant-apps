import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tempfile import TemporaryDirectory
import unittest

from app.config import load_config
from app.discovery import build_discovery_payload, build_topics, state_group_topic
from app.models import BuildInfo


class DiscoveryTests(unittest.TestCase):
    def config(self, instance="plex"):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "app.conf"
        path.write_text(
            f"[general]\ninstance_id = {instance}\n"
            f"instance_name = DH Plex\n"
            "[mqtt]\nhost = mqtt\n",
            encoding="utf-8",
        )
        return load_config(path)

    def test_default_topics(self):
        topics = build_topics(self.config())
        base = "DigitalHouses/Global/digitalhouses_plex_agent"
        expected = {
            "base": base,
            "state": base + "/state",
            "app_availability": base + "/availability",
            "collector_availability": base + "/collector_availability",
            "plex_api_availability": base + "/plex_api_availability",
            "refresh": base + "/refresh",
            "update_check": base + "/update/check",
            "update_install": base + "/update/install",
            "update_state": base + "/update/state",
            "restart_agent": base + "/restart",
            "agent_card_state": base + "/agent/card",
            "cpu_diagnostic_event": base + "/events/agent_cpu",
            "discovery": "homeassistant/device/digitalhouses_plex_agent_plex/config",
            "ha_status": "homeassistant/status",
            "device_id": "digitalhouses_plex_agent_plex",
        }
        for key, value in expected.items():
            with self.subTest(topic=key):
                self.assertEqual(getattr(topics, key), value)

    def test_default_entity_ids(self):
        payload = build_discovery_payload(
            self.config(),
            BuildInfo("0.1.0", "main", "abcdef1234567890"),
        )
        components = payload["components"]
        expected = {
            'hostname': 'sensor.dh_plex_agent_hostname',
            'ip': 'sensor.dh_plex_agent_ip',
            'activity': 'sensor.dh_plex_agent_activity',
            'current_item': 'sensor.dh_plex_agent_current_item',
            'server_running': 'binary_sensor.dh_plex_agent_server_running',
            'scanner_running': 'binary_sensor.dh_plex_agent_scanner_running',
            'credits_detection': 'binary_sensor.dh_plex_agent_credits_detection',
            'intro_detection': 'binary_sensor.dh_plex_agent_intro_detection',
            'thumbnail_generation': 'binary_sensor.dh_plex_agent_thumbnail_generation',
            'transcoder_running': 'binary_sensor.dh_plex_agent_transcoder_running',
            'transcoder_count': 'sensor.dh_plex_agent_transcoder_count',
            'audio_analysis_running': 'binary_sensor.dh_plex_agent_audio_analysis_running',
            'background_processes': 'sensor.dh_plex_agent_background_processes',
            'cpu': 'sensor.dh_plex_agent_cpu',
            'agent_process_cpu_usage': 'sensor.dh_plex_agent_process_cpu_usage',
            'agent_cpu_overload': 'binary_sensor.dh_plex_agent_cpu_overload',
            'agent_cpu_diagnostic_event': 'event.dh_plex_agent_cpu_diagnostic',
            'scanner_cpu': 'sensor.dh_plex_agent_scanner_cpu',
            'transcoder_cpu': 'sensor.dh_plex_agent_transcoder_cpu',
            'scanner_actions': 'sensor.dh_plex_agent_scanner_actions',
            'process_count': 'sensor.dh_plex_agent_process_count',
            'collector_status': 'sensor.dh_plex_agent_collector_status',
            'last_refresh': 'sensor.dh_plex_agent_last_refresh',
            'playback_count': 'sensor.dh_plex_agent_playback_count',
            'playback_started_at': 'sensor.dh_plex_agent_playback_started_at',
            'playback_sessions': 'sensor.dh_plex_agent_playback_sessions',
            'playback_active': 'binary_sensor.dh_plex_agent_playback_active',
            'video_playback_active': 'binary_sensor.dh_plex_agent_video_playback_active',
            'audio_playback_active': 'binary_sensor.dh_plex_agent_audio_playback_active',
            'video_transcoding': 'sensor.dh_plex_agent_video_transcoding',
            'audio_transcoding': 'sensor.dh_plex_agent_audio_transcoding',
            'video_transcoding_active': 'binary_sensor.dh_plex_agent_video_transcoding_active',
            'audio_transcoding_active': 'binary_sensor.dh_plex_agent_audio_transcoding_active',
            'hardware_transcode_active': 'binary_sensor.dh_plex_agent_hardware_transcode_active',
            'libraries': 'sensor.dh_plex_agent_libraries',
            'gpu_video': 'sensor.dh_plex_agent_gpu_video',
            'gpu_render': 'sensor.dh_plex_agent_gpu_render',
            'gpu_video_enhance': 'sensor.dh_plex_agent_gpu_video_enhance',
            'gpu_frequency': 'sensor.dh_plex_agent_gpu_frequency',
            'gpu_temperature': 'sensor.dh_plex_agent_gpu_temperature',
            'gpu_rc6': 'sensor.dh_plex_agent_gpu_rc6',
            'gpu_status': 'sensor.dh_plex_agent_gpu_status',
            'gpu_driver_status': 'sensor.dh_plex_agent_gpu_driver_status',
            'diagnostic_event': 'event.dh_plex_agent_gpu_diagnostic',
            'api_status': 'sensor.dh_plex_agent_api_status',
            'agent_version': 'sensor.dh_plex_agent_version',
            'agent_uptime': 'sensor.dh_plex_agent_uptime',
            'agent_started_at': 'sensor.dh_plex_agent_started_at',
            'last_boot': 'sensor.dh_plex_agent_last_boot',
            'publication_profile': 'sensor.dh_plex_agent_publication_profile',
            'last_publication': 'sensor.dh_plex_agent_last_publication',
            'refresh': 'button.dh_plex_agent_refresh',
            'agent_card': 'sensor.dh_plex_agent_card',
            'check_updates': 'button.dh_plex_agent_check_updates',
            'update': 'button.dh_plex_agent_update',
            'restart_agent': 'button.dh_plex_agent_restart_agent',
            'update_available': 'binary_sensor.dh_plex_agent_update_available',
            'latest_version': 'sensor.dh_plex_agent_latest_version',
            'update_status': 'sensor.dh_plex_agent_update_status',
        }
        self.assertEqual(payload["device"]["identifiers"], ["digitalhouses_plex_agent_plex"])
        self.assertEqual(set(components), set(expected))
        for key, entity_id in expected.items():
            with self.subTest(entity=key):
                self.assertIsInstance(components[key], dict)
                self.assertEqual(components[key]["default_entity_id"], entity_id)

    def test_current_item_attributes_and_transcoder_count(self):
        config = self.config()
        payload = build_discovery_payload(
            config,
            BuildInfo("0.1.3", "main", "abcdef123456"),
        )
        components = payload["components"]

        self.assertIn("transcoder_count", components)
        self.assertEqual(
            components["transcoder_count"]["default_entity_id"],
            "sensor.dh_plex_agent_transcoder_count",
        )

        current = components["current_item"]
        self.assertEqual(
            current.get("json_attributes_topic"),
            state_group_topic(build_topics(config), "activity"),
        )
        template = current.get("json_attributes_template", "")
        self.assertIn("current_items", template)
        self.assertIn("transcoder_count", template)
        self.assertIn("scanner_count", template)

    def test_second_instance_entity_ids(self):
        payload = build_discovery_payload(
            self.config("plex_guest"),
            BuildInfo("0.1.0", "main", "abcdef"),
        )
        components = payload["components"]
        topics = build_topics(self.config("plex_guest"))
        self.assertEqual(
            topics.state,
            "DigitalHouses/Global/digitalhouses_plex_agent/plex_guest/state",
        )
        self.assertEqual(
            components["activity"]["default_entity_id"],
            "sensor.dh_plex_agent_plex_guest_activity",
        )
        self.assertEqual(
            components["refresh"]["default_entity_id"],
            "button.dh_plex_agent_plex_guest_refresh",
        )

    def test_process_entities_have_dual_availability(self):
        payload = build_discovery_payload(
            self.config(),
            BuildInfo("0.1.0", "main", "abcdef"),
        )
        components = payload["components"]
        self.assertEqual(len(components["cpu"]["availability"]), 2)
        self.assertEqual(
            len(components["collector_status"]["availability"]),
            1,
        )
        self.assertEqual(len(components["refresh"]["availability"]), 1)


if __name__ == "__main__":
    unittest.main()
