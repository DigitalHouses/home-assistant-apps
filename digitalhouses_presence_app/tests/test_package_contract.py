"""Version-independent Presence package and least-privilege network policy."""
from pathlib import Path
import struct
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


def assert_network_policy(test, config):
    for key in ("full_access", "docker_api", "host_pid", "host_ipc",
                "host_dbus", "host_uts", "map"):
        test.assertFalse(config.get(key), key)
    test.assertIsNot(config.get("apparmor"), False)
    test.assertEqual(config.get("hassio_role", "default"), "default")
    test.assertIs(config.get("host_network"), True)
    test.assertEqual(config.get("privileged"), ["NET_RAW"])
    test.assertIs(config.get("ingress"), True)
    test.assertEqual(config.get("ingress_port"), 8099)
    test.assertIs(config.get("panel_admin"), False)
    test.assertFalse(config.get("ports"))
    test.assertFalse(config.get("ports_description"))


class PackageContractTests(unittest.TestCase):
    def test_package_policy(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config.get("slug"), "digitalhouses_presence_app")
        self.assertEqual(config.get("stage"), "experimental")
        self.assertEqual(config.get("image"), "ghcr.io/digitalhouses/digitalhouses_presence_app")
        self.assertIs(config.get("homeassistant_api"), True)
        self.assertIn("mqtt:need", config.get("services", []))
        assert_network_policy(self, config)
        self.assertIs(config["options"].get("telemetry_enabled"), False)
        self.assertEqual(config["schema"].get("telemetry_enabled"), "bool")
        self.assertEqual(config["options"].get("residents"), [])
        self.assertEqual(config["schema"].get("residents"), ["str"])

    def test_required_resources(self):
        for name in (
            'icon.png',
            'logo.png',
            'rootfs/app/app.py',
            'rootfs/app/telemetry.py',
            'tests/test_telemetry.py',
            'rootfs/app/dh_presence/core.py',
            'rootfs/app/dh_presence/discovery.py',
            'rootfs/app/dh_presence/storage.py',
            'rootfs/app/dh_presence/modes.py',
            'rootfs/app/dh_presence/notifications.py',
            'rootfs/app/dh_presence/history.py',
            'tests/test_phone_management.py',
            'tests/test_event_history.py',
            'rootfs/app/dh_presence/probes.py',
            'tests/test_probe_switches.py',
            'rootfs/app/dh_presence/registration.py',
            'rootfs/app/dh_presence/phone_tree.py',
            'rootfs/app/dh_presence/phone_removal.py',
            'tests/test_phone_removal.py',
            'tests/test_phone_tree.py',
            'rootfs/app/dh_presence/wifi.py',
            'tests/test_wifi.py',
            'tests/test_wifi_notifications.py',
            'tests/test_mqtt_source_availability.py',
            'rootfs/app/dh_presence/ui.py',
            'tests/test_registration.py',
            'tests/test_ingress.py',
            'tests/test_core.py',
            'tests/test_discovery.py',
            'tests/test_modes.py',
        ):
            self.assertTrue((APP / name).is_file(), name)

    def test_catalog_artwork(self):
        for name, dimensions in (("icon.png", (128, 128)), ("logo.png", (250, 100))):
            header = (APP / name).read_bytes()[:24]
            self.assertEqual(len(header), 24)
            self.assertEqual(header[:8], bytes.fromhex("89504e470d0a1a0a"))
            self.assertEqual(struct.unpack(">II", header[16:24]), dimensions)
