"""Verify immutable shared-library snapshots used by Actions."""
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LibraryPins(unittest.TestCase):
    def test_sync_release_snapshot(self):
        lock = json.loads((ROOT / "dh-lib-sync.lock.json").read_text())
        self.assertEqual(lock["tag"], "dh-lib-sync-v1.1.0")
        self.assertEqual(lock["commit"], "b6d4f32c9e71f32b07d596de93f1c128760ae370")
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256(
                (ROOT / "rootfs/app/dh_lib_sync" / name).read_bytes()).hexdigest(), digest)

    def test_ha_release_snapshot(self):
        lock = json.loads((ROOT / "dh-lib-ha.lock.json").read_text())
        self.assertEqual(lock["tag"], "dh-lib-ha-v1.1.0")
        self.assertEqual(lock["commit"], "11e1a289390fe0b30059e1abae63a4a5e68befc8")
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256(
                (ROOT / "rootfs/app/dh_lib_ha" / name).read_bytes()).hexdigest(), digest)

    def test_runtime_release_snapshot(self):
        lock = json.loads((ROOT / "dh-lib-runtime.lock.json").read_text())
        self.assertEqual(lock["tag"], "dh-lib-runtime-v1.2.0")
        self.assertEqual(lock["commit"], "ab7e14da895bd1ed98a38a2eefc28029e2b5a2c5")
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256(
                (ROOT / "rootfs/app/dh_lib_runtime" / name).read_bytes()).hexdigest(), digest)

    def test_telemetry_release_snapshot(self):
        lock = json.loads((ROOT / "dh-lib-telemetry.lock.json").read_text())
        self.assertEqual(lock["tag"], "dh-lib-telemetry-v1.1.0")
        self.assertEqual(lock["commit"], "028471ad65bcabf989640212e0ad17b09ff08b73")
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256(
                (ROOT / "rootfs/app/dh_lib_telemetry" / name).read_bytes()).hexdigest(), digest)
