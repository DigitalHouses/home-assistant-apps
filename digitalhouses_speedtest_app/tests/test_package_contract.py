"""Deprecated Speedtest compatibility and shipped package contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_resources_and_configuration(self):
        for path in ("rootfs/app/app.py", "rootfs/app/core.py", "rootfs/app/discovery.py",
                     "examples/packages/dh_app_speedtest_internet_global_package.yaml",
                     "examples/packages/dh_app_internet_settings_passport_local_package.yaml",
                     "examples/lovelace/dh_app_speedtest_dashboard.yaml"):
            self.assertTrue((APP / path).is_file(), path)
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config["stage"], "deprecated")
        self.assertEqual(config["arch"], ["amd64"])
        self.assertEqual(config["options"]["periodic_test_interval_minutes"], 30)
        self.assertEqual(config["options"]["recent_results_limit"], 20)
        self.assertIn("recent_results_limit", config["schema"])

    def test_shipped_yaml_shapes(self):
        for name in ("dh_app_speedtest_internet_global_package",
                     "dh_app_internet_settings_passport_local_package"):
            package = yaml.safe_load((APP / "examples/packages" / (name + ".yaml")).read_text())
            self.assertIsInstance(package, dict)
            self.assertIn(name, package)
        view = yaml.safe_load((APP / "examples/lovelace/dh_app_speedtest_dashboard.yaml").read_text())
        self.assertIsInstance(view, dict)
        if view.get("type") != "sections":
            views = view.get("views")
            self.assertIsInstance(views, list)
            view = next((item for item in views
                         if isinstance(item, dict) and item.get("type") == "sections"), None)
            self.assertIsNotNone(view)
        self.assertIsInstance(view.get("sections"), list)
        self.assertTrue(view["sections"])
