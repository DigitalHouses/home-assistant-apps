"""Current Network App contract does not depend on release numbers."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validators.common import ValidationError, load_yaml
from validators.products.network_app import validate_network

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "digitalhouses_network_app"


class NetworkValidatorTests(unittest.TestCase):
    def test_future_version_keeps_current_contract(self):
        config = load_yaml(APP / "config.yaml", ROOT)
        for version in ("1.0.0", "20.0.0"):
            with self.subTest(version=version):
                cfg = copy.deepcopy(config)
                cfg["version"] = version
                validate_network(ROOT, APP, {"config": cfg, "version": version})

    def test_future_version_cannot_relax_privileges_or_consent(self):
        config = load_yaml(APP / "config.yaml", ROOT)
        for key, value in (("full_access", True), ("privileged", ["NET_ADMIN", "NET_RAW"]),
                           ("ingress", False), ("image", "other/image")):
            with self.subTest(key=key):
                cfg = copy.deepcopy(config)
                cfg[key] = value
                with self.assertRaises(ValidationError):
                    validate_network(ROOT, APP, {"config": cfg, "version": "1.0.0"})
        cfg = copy.deepcopy(config)
        cfg["options"]["telemetry_enabled"] = True
        with self.assertRaises(ValidationError):
            validate_network(ROOT, APP, {"config": cfg, "version": "1.0.0"})
