"""Sync package, permission, dependency, registry and immutable-source contracts."""
from hashlib import sha256
import json
from pathlib import Path
import unittest
import yaml

APP = Path(__file__).resolve().parents[1]


class PackageContractTests(unittest.TestCase):
    def test_required_resources(self):
        for name in (
            'rootfs/app/ha_bridge.py',
            'rootfs/app/migration_cli.py',
            'tests/test_ha_bridge.py',
            'rootfs/app/storage_migration.py',
            'tests/test_storage_migration.py',
            'rootfs/app/sync_engine.py',
            'rootfs/app/catalog_web.py',
            'rootfs/app/resource_preview.py',
            'rootfs/app/git_source.py',
            'rootfs/app/auto_sync.py',
            'rootfs/app/dashboard_runtime.py',
            'rootfs/app/panel_config.py',
            'dashboards/dh-system.yaml',
            'tests/test_auto_sync.py',
            'tests/test_dashboard_runtime.py',
            'tests/test_git_source.py',
            'rootfs/app/local_audit.py',
            'rootfs/app/apply_service.py',
            'tests/test_apply_service.py',
            'tests/test_local_audit.py',
            'tests/test_resource_preview.py',
            'tests/test_catalog_web.py',
            'rootfs/app/discovery_contract.py',
            'tests/test_discovery_contract.py',
            'rootfs/app/ha_core.py',
            'rootfs/app/sync_web.py',
            'tests/test_sync_engine.py',
            'tests/test_sync_web.py',
            'rootfs/app/adoption.py',
            'tests/test_adoption.py',
            'rootfs/app/inventory.py',
            'rootfs/app/app.py',
            'rootfs/app/telemetry.py',
            'rootfs/app/dh_lib_telemetry/__init__.py',
            'dh-lib-telemetry.lock.json',
            'tests/test_telemetry.py',
            'tests/test_inventory.py',
            'icon.png',
            'logo.png',
        ):
            self.assertTrue((APP / name).is_file(), name)

    def test_supervisor_policy(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        self.assertEqual(config.get("slug"), "digitalhouses_sync_app")
        self.assertEqual(config.get("map", []), [{"type": "homeassistant_config", "read_only": False}])
        self.assertIs(config.get("homeassistant_api"), True)
        self.assertTrue(config.get("ingress"))
        self.assertEqual(config.get("ingress_port"), 8099)
        self.assertIs(config.get("panel_admin"), True)
        self.assertIs(config["options"].get("telemetry_enabled"), False)
        self.assertEqual(config["schema"].get("telemetry_enabled"), "bool")
        self.assertNotIn("allow_changes", config["options"])
        self.assertNotIn("allow_changes", config["schema"])
        self.assertIs(config.get("hassio_api"), True)
        self.assertEqual(config.get("hassio_role"), "default")

    def test_telemetry_pin_integrity(self):
        lock = json.loads((APP / "dh-lib-telemetry.lock.json").read_text())
        self.assertEqual(lock.get("tag"), "dh-lib-telemetry-v" + lock.get("version", ""))
        for name, digest in lock["files"].items():
            self.assertEqual(sha256((APP / "rootfs/app/dh_lib_telemetry" / name).read_bytes()).hexdigest(),
                             digest, name)

    def test_configuration_translations(self):
        config = yaml.safe_load((APP / "config.yaml").read_text())
        for language in ("en", "ru"):
            fields = yaml.safe_load((APP / f"translations/{language}.yaml").read_text())["configuration"]
            self.assertEqual(set(fields), set(config["schema"]))

    def test_registry_release_contract(self):
        registry = APP / ".dh-test-registry.json"
        if not registry.is_file():
            registry = APP.parent / "digitalhouses-stats/digitalhouses_stats/product_registry.json"
        entries = json.loads(registry.read_text())["products"]
        products = [e for e in entries if e.get("id") == "digitalhouses_sync_app"]
        self.assertEqual(len(products), 1)
        self.assertIs(products[0].get("telemetry_allowed"), True)
        self.assertEqual(products[0].get("release"), {
            "title": "DigitalHouses Sync App",
            "version_source": "haos_config",
            "policy_baseline": "0.0.0",
        })
