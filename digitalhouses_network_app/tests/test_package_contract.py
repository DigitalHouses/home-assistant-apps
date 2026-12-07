"""Version-independent Network package, translation and privilege contracts."""
import copy
from pathlib import Path
import struct
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


def assert_config(test, config):
    expected = {
        "name": "DigitalHouses Network App", "stage": "stable",
        "ingress": True, "ingress_port": 0, "panel_admin": True,
        "image": "ghcr.io/digitalhouses/digitalhouses_network_app",
        "homeassistant_api": True, "host_network": True,
        "privileged": ["NET_RAW"], "services": ["mqtt:want"],
    }
    for key, value in expected.items():
        if type(value) is bool:
            test.assertIs(config.get(key), value, key)
        else:
            test.assertEqual(config.get(key), value, key)
    for key in ("full_access", "docker_api", "host_pid", "host_dbus",
                "map", "ports", "ports_description"):
        test.assertFalse(config.get(key), key)
    test.assertIsNot(config.get("apparmor"), False)
    for key, value in {"poll_interval_seconds": 60, "scan_interval_seconds": 180,
                       "mdns_interval_seconds": 300, "ssdp_interval_seconds": 300,
                       "wsd_interval_seconds": 300}.items():
        test.assertEqual(config["options"].get(key), value, key)
    test.assertIs(config["options"].get("telemetry_enabled"), False)
    test.assertEqual(config["schema"].get("telemetry_enabled"), "bool")


class PackageContractTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load((APP / "config.yaml").read_text())

    def test_package_policy(self):
        assert_config(self, self.config)

    def test_future_versions_keep_current_contract(self):
        for version in ("1.0.0", "20.0.0"):
            with self.subTest(version=version):
                assert_config(self, dict(self.config, version=version))

    def test_future_versions_cannot_relax_privileges_or_consent(self):
        for key, value in (("full_access", True), ("privileged", ["NET_ADMIN", "NET_RAW"]),
                           ("ingress", False), ("image", "other/image"),
                           ("docker_api", True), ("host_pid", True), ("host_dbus", True),
                           ("apparmor", False), ("map", ["homeassistant_config"]),
                           ("ports", {"8099/tcp": 8099}), ("ports_description", {"8099/tcp": "UI"}),
                           ("host_network", False), ("panel_admin", False)):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                assert_config(self, dict(self.config, version="1.0.0", **{key: value}))
        config = copy.deepcopy(self.config)
        config["options"]["telemetry_enabled"] = True
        with self.assertRaises(AssertionError):
            assert_config(self, config)

    def test_schema_translations(self):
        for language in ("en", "ru"):
            fields = yaml.safe_load((APP / "translations" / (language + ".yaml")).read_text())["configuration"]
            self.assertIsInstance(fields, dict)
            self.assertEqual(set(fields), set(self.config["schema"]))
            for key, field in fields.items():
                self.assertIsInstance(field, dict)
                for part in ("name", "description"):
                    self.assertIsInstance(field.get(part), str, key)
                    self.assertTrue(field[part].strip(), key)

    def test_required_resources(self):
        for name in (
            'icon.png',
            'logo.png',
            'go.mod',
            'cmd/dh-network/main.go',
            'cmd/dh-network/monitoring_config.go',
            'cmd/dh-network/mdns_dns.go',
            'cmd/dh-network/mdns_network.go',
            'cmd/dh-network/store_mdns.go',
            'cmd/dh-network/mdns_test.go',
            'cmd/dh-network/events_ipv4.go',
            'cmd/dh-network/ssdp_network.go',
            'cmd/dh-network/store_ssdp.go',
            'cmd/dh-network/ssdp_test.go',
            'cmd/dh-network/store_local_interface.go',
            'cmd/dh-network/wsd_network.go',
            'cmd/dh-network/store_wsd.go',
            'cmd/dh-network/wsd_test.go',
            'cmd/dh-network/wsd_metadata.go',
            'cmd/dh-network/wsd_metadata_test.go',
            'cmd/dh-network/device_births.go',
            'cmd/dh-network/device_births_test.go',
            'cmd/dh-network/reset.go',
            'cmd/dh-network/reset_test.go',
            'cmd/dh-network/diagnostics.go',
            'cmd/dh-network/ipv4_evidence.go',
            'cmd/dh-network/retention.go',
            'cmd/dh-network/retention_test.go',
            'cmd/dh-network/ipv4_evidence_test.go',
            'cmd/dh-network/diagnostics_test.go',
            'cmd/dh-network/lan_arp_linux.go',
            'cmd/dh-network/lan_poll.go',
            'cmd/dh-network/store_lan.go',
            'cmd/dh-network/security.go',
            'cmd/dh-network/lan_arp_test.go',
            'cmd/dh-network/collector.go',
            'cmd/dh-network/store.go',
            'cmd/dh-network/collector_test.go',
            'cmd/dh-network/main_test.go',
            'cmd/dh-network/ui/index.html',
            'tests/ui_sort.test.cjs',
            'rootfs/app/mqtt_events.py',
            'rootfs/app/telemetry.py',
            'tests/test_telemetry.py',
            'rootfs/app/monitoring.py',
            'tests/test_monitoring.py',
            'rootfs/app/preflight.py',
            'tests/test_mqtt_events.py',
            'tests/test_preflight.py',
        ):
            self.assertTrue((APP / name).is_file(), name)

    def test_catalog_artwork(self):
        for name, dimensions in (("icon.png", (128, 128)), ("logo.png", (250, 100))):
            header = (APP / name).read_bytes()[:24]
            self.assertEqual(len(header), 24)
            self.assertEqual(header[:8], bytes.fromhex("89504e470d0a1a0a"))
            self.assertEqual(struct.unpack(">II", header[16:24]), dimensions)
