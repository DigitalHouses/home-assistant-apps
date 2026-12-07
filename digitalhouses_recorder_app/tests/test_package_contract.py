"""Recorder-owned configuration, dependency and delivered help contracts."""
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_canonical_package_and_migration_only_options(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config["slug"], "digitalhouses_recorder_app")
        self.assertEqual(config["image"], "ghcr.io/digitalhouses/digitalhouses_recorder_app")
        options, schema = config["options"], config["schema"]
        self.assertIsInstance(options, dict)
        self.assertIsInstance(schema, dict)
        self.assertIs(options.get("telemetry_enabled"), False)
        self.assertEqual(schema.get("telemetry_enabled"), "bool")
        self.assertNotIn("timezone", options)
        self.assertNotIn("timezone", schema)
        for key, kind in {
            "publish_interval_minutes": "int(1,60)?",
            "recorder_stale_seconds": "int(30,86400)?",
            "top_entities_limit": "int(1,100)?",
        }.items():
            self.assertNotIn(key, options)
            self.assertEqual(schema.get(key), kind)
        self.assertNotIn("DH_SLUG_MIGRATION_MODE", config.get("environment") or {})
        self.assertFalse(any(isinstance(item, dict) and item.get("type") == "share"
                             for item in config.get("map") or []))
        self.assertFalse((APP / "rootfs/app/slug_migration.py").exists())

    def test_required_runtime_and_regression_resources(self):
        for path in (
            "rootfs/app/contracts.py", "rootfs/app/control.py",
            "rootfs/app/identity_migration.py", "rootfs/app/telemetry.py",
            "rootfs/app/dh_lib_telemetry/__init__.py", "rootfs/app/dh_lib_sync/__init__.py",
            "tests/test_contracts.py", "tests/test_control.py",
            "tests/test_identity_migration.py", "tests/test_telemetry.py",
            "dashboards/ru/10_recorder.yaml",
        ):
            self.assertTrue((APP / path).is_file(), path)

    def test_delivered_help_has_no_private_site_dependencies(self):
        # DOCS.md is delivered in the HA store, not engineering documentation.
        text = (APP / "DOCS.md").read_text(encoding="utf-8")
        for forbidden in ("script.write2log", "192.168."):
            self.assertNotIn(forbidden, text)

    def test_retired_bridge_runtime_is_not_reintroduced(self):
        text = (APP / "rootfs/app/app.py").read_text(encoding="utf-8")
        for forbidden in ("build_legacy_discovery_payload(", "legacy_bridge_enabled",
                          "LEGACY_EVENT_TOPIC", "LEGACY_REFRESH_COMMAND_TOPIC",
                          "LEGACY_DISK_USAGE_THRESHOLD_COMMAND_TOPIC",
                          "0.1.14-local", "APP_VERSION', '", 'APP_VERSION", "'):
            self.assertNotIn(forbidden, text)
