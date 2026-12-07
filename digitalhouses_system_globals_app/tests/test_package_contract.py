"""Product-owned HA packaging, permissions, and presentation contracts."""
from hashlib import sha256
import json
from pathlib import Path
import unittest

import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_canonical_identity_and_access_policy(self):
        c = yaml.safe_load((APP / "config.yaml").read_text())
        product = "digitalhouses_system_globals_app"
        self.assertEqual(c.get("slug"), product)
        self.assertEqual(c.get("image"), "ghcr.io/digitalhouses/" + product)
        for key in ("ingress", "panel_admin", "homeassistant_api"):
            self.assertIs(c.get(key), True, key)
        self.assertIs(c.get("options", {}).get("telemetry_enabled"), False)
        self.assertEqual(c.get("boot"), "manual")
        # Current owner-approved catalog status; update on explicit promotion.
        self.assertEqual(c.get("stage"), "experimental")

    def test_required_product_files(self):
        for name in (
            "rootfs/app/core.py", "rootfs/app/runtime.py", "rootfs/app/service.py",
            "rootfs/app/gates.py", "rootfs/app/discovery.py", "rootfs/app/index.html",
            "rootfs/app/ingress.py", "rootfs/app/lifecycle.py", "rootfs/app/telemetry.py",
            "rootfs/app/dh_lib_telemetry/__init__.py", "dh-lib-telemetry.lock.json",
            "tests/test_core.py", "tests/test_gates.py", "tests/test_mqtt_integration.py",
            "tests/test_service.py", "tests/test_telemetry.py",
            "dashboards/ru/10_system_globals.yaml",
            "packages/common/dh_system_globals_app.yaml",
            "examples/lovelace/system_globals_card_ru.yaml", "icon.png", "logo.png",
        ):
            self.assertTrue((APP / name).is_file(), name)

    def test_telemetry_lock(self):
        lock = json.loads((APP / "dh-lib-telemetry.lock.json").read_text())
        self.assertEqual(lock.get("tag"), "dh-lib-telemetry-v" + lock.get("version", ""))
        for name, digest in lock["files"].items():
            self.assertEqual(sha256((APP / "rootfs/app/dh_lib_telemetry" / name).read_bytes()).hexdigest(),
                             digest, name)

    def test_config_translations_and_canonical_view(self):
        c = yaml.safe_load((APP / "config.yaml").read_text())
        for language in ("en", "ru"):
            t = yaml.safe_load((APP / f"translations/{language}.yaml").read_text())["configuration"]
            self.assertEqual(set(t), set(c["schema"]))
        view = yaml.safe_load((APP / "dashboards/ru/10_system_globals.yaml").read_text())
        self.assertEqual(view.get("path"), "system-globals")
        self.assertEqual(view.get("type"), "sections")
        ref = yaml.safe_load((APP / "examples/lovelace/system_globals_card_ru.yaml").read_text())
        self.assertEqual(view["sections"][0]["cards"][1], ref)
