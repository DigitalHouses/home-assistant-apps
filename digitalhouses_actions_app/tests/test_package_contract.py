"""Actions-specific catalog and package contracts; version consistency is shared."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_runtime_and_regression(self):
        for path in ("rootfs/app/app.py", "tests/test_scaffold.py"):
            self.assertTrue((APP / path).is_file(), path)

    def test_catalog_policy(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config.get("stage"), "experimental")
        self.assertEqual(config.get("image"), "ghcr.io/digitalhouses/digitalhouses_actions_app")
