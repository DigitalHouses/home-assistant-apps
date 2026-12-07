"""Zigbee Monitor's remaining packaging and translation contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_product_resources(self):
        for path in (
            "icon.png", "logo.png", "rootfs/app/app.py", "rootfs/run.sh",
            "rootfs/app/zigbee_monitor/autodiscovery.py",
            "rootfs/app/zigbee_monitor/core.py",
            "rootfs/app/zigbee_monitor/discovery.py",
            "rootfs/app/zigbee_monitor/service.py",
            "rootfs/app/zigbee_monitor/storage.py",
            "rootfs/app/zigbee_monitor/telemetry.py",
            "examples/packages/dh_zigbee_monitor_app_global_package.yaml",
            "examples/lovelace/dh_zigbee_monitor_app_dashboard.yaml",
            "tests/test_haos_contract.py",
        ):
            self.assertTrue((APP / path).is_file(), path)

    def test_config_translation_contract(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        for language in ("en", "ru"):
            with self.subTest(language=language):
                fields = yaml.safe_load((APP / f"translations/{language}.yaml").read_text())["configuration"]
                self.assertIsInstance(fields, dict)
                self.assertNotIn("zigbee2mqtt", fields)
                for key in config["schema"]:
                    self.assertIsInstance(fields.get(key), dict)
                    self.assertTrue(fields[key].get("name"), key)
                    self.assertTrue(fields[key].get("description"), key)
