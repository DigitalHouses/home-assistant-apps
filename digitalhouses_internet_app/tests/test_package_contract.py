"""Internet packaging, HA options and delivered translation contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_supervisor_package_and_recovery_safety(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        options, schema = config["options"], config["schema"]
        self.assertIsInstance(options, dict)
        self.assertIsInstance(schema, dict)
        self.assertIn("router_ip", options)
        self.assertGreaterEqual(int(config.get("timeout") or 0), 35,
                                "allow guarded switch power restoration")
        self.assertIsInstance(options["speedtest"], dict)
        self.assertIsInstance(schema["speedtest"], dict)
        self.assertEqual(options["speedtest"].get("server_ids"), [])
        self.assertEqual(schema["speedtest"].get("server_ids"), ["match(^[1-9][0-9]*$)"])
        self.assertIs(options.get("telemetry_enabled"), False)
        self.assertEqual(schema.get("telemetry_enabled"), "bool")
        self.assertEqual(config.get("slug"), "digitalhouses_internet_app")
        self.assertEqual(config.get("stage"), "stable")
        self.assertEqual(config.get("hassio_role"), "default")
        self.assertEqual(config.get("image"), "ghcr.io/digitalhouses/digitalhouses_internet_app")
        self.assertNotIn("DH_SLUG_MIGRATION_MODE", config.get("environment") or {})
        self.assertFalse(any(isinstance(item, dict) and item.get("type") == "share"
                             for item in config.get("map") or []))
        self.assertFalse((APP / "rootfs/app/slug_migration.py").exists())
        self.assertIsInstance(options["traffic"], dict)
        self.assertEqual(set(options["traffic"]), {
            "traffic_download_total", "traffic_upload_total", "router_wan_status",
            "router_download_rate", "router_upload_rate",
        })
        self.assertIsInstance(options["recovery"], dict)
        self.assertEqual(options["recovery"].get("mode"), "smart")
        for name in ("ont", "router"):
            target = options["recovery"][name]
            self.assertIsInstance(target, dict)
            self.assertIn(target.get("action"), {"button", "switch"})

    def test_nested_schema_translations(self):
        def validate(schema, translation):
            self.assertIsInstance(translation, dict)
            for key, value in schema.items():
                entry = translation.get(key)
                self.assertIsInstance(entry, dict, key)
                for part in ("name", "description"):
                    self.assertTrue(str(entry.get(part) or "").strip(), key)
                if isinstance(value, dict):
                    validate(value, entry.get("fields"))

        config = yaml.safe_load((APP / "config.yaml").read_text())
        for locale in ("en", "ru"):
            with self.subTest(locale=locale):
                fields = yaml.safe_load((APP / f"translations/{locale}.yaml").read_text())["configuration"]
                validate(config["schema"], fields)
                consent = fields["telemetry_enabled"]
                self.assertEqual(consent["name"], "Statistics collection consent")
                for marker in ("Policy 3", "Machine ID", "PRODUCT_TELEMETRY_POLICY.md"):
                    self.assertIn(marker, consent["description"])

    def test_required_dependency_and_regression_resources(self):
        for name in ("rootfs/app/contracts.py", "tests/test_contracts.py",
                     "rootfs/app/control.py", "tests/test_control.py",
                     "rootfs/app/dh_lib_telemetry/__init__.py",
                     "rootfs/app/dh_lib_sync/__init__.py", "rootfs/app/telemetry.py"):
            self.assertTrue((APP / name).is_file(), name)
