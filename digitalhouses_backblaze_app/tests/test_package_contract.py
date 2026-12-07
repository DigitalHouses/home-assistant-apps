"""Backblaze package policy and availability publication regressions."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_catalog_policy(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config.get("stage"), "stable")
        self.assertEqual(config.get("image"), "ghcr.io/digitalhouses/digitalhouses_backblaze_app")
        self.assertIs(config["options"].get("telemetry_enabled"), False)

    def test_availability_and_refresh_publication(self):
        source = (APP / "rootfs/app/app.py").read_text()
        for required in (
            'publish_text(DATA_AVAILABILITY_TOPIC, "offline", retain=True)',
            'publish_text(DATA_AVAILABILITY_TOPIC, "online", retain=True)',
            'publish_text(API_OBSERVED_TOPIC, "online", retain=True)',
            "self.publish_refresh_operation(self.refresh_operation)",
        ):
            self.assertIn(required, source)
