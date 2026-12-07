"""Deprecated Speedtest compatibility and shipped package contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_resources_and_configuration(self):
        for path in ("rootfs/app/app.py", "rootfs/app/core.py", "rootfs/app/discovery.py"):
            self.assertTrue((APP / path).is_file(), path)
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config["stage"], "deprecated")
        self.assertEqual(config["arch"], ["amd64"])
        self.assertEqual(config["options"]["periodic_test_interval_minutes"], 30)
        self.assertEqual(config["options"]["recent_results_limit"], 20)
        self.assertIn("recent_results_limit", config["schema"])

    def test_legacy_manual_resources_retired(self):
        self.assertFalse((APP / "examples").exists())
