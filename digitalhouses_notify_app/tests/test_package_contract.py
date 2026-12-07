"""Product-owned HA packaging and access policy."""
from pathlib import Path
from struct import unpack
import unittest

import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_release_inputs_and_catalog_artwork(self):
        for name in ("icon.png", "logo.png", "release.sh", "tests/gate.sh"):
            self.assertTrue((APP / name).is_file(), name)
        for name in ("icon.png", "logo.png"):
            with self.subTest(name=name):
                header = (APP / name).read_bytes()[:24]
                self.assertEqual(len(header), 24)
                self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(header[12:16], b"IHDR")
                if name == "icon.png":
                    self.assertEqual(unpack(">II", header[16:]), (128, 128))

    def test_start_consent_and_access_policy(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config.get("boot"), "manual")
        self.assertIs(config.get("options", {}).get("telemetry_enabled"), False)
        for key in ("homeassistant_api", "ingress", "panel_admin"):
            self.assertIs(config.get(key), True, key)
        self.assertNotIn("mqtt:need", config.get("services", []))
