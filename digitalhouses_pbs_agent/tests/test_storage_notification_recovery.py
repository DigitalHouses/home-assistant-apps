import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from app.events import transitions
from app.state import StateStore


class StorageNotificationRecoveryTest(unittest.TestCase):
    def test_pool_recovery_requires_confirmed_online_and_reports_new_state(self):
        with TemporaryDirectory() as tmp:
            state = StateStore(Path(tmp) / "events.json")
            problem = {"key": "zfs:test", "type": "zfs_pool_degraded",
                       "category": "storage", "facts": {"pool": "test", "zpool_state": "DEGRADED"}}
            initial = {"observed_at": "2026-01-01T00:00:00Z", "problems": [problem]}
            self.assertEqual(transitions(initial, state)[0]["payload"]["zpool_state"], "DEGRADED")
            unknown = {"observed_at": "2026-01-01T00:01:00Z", "problems": [],
                       "zfs": {"status": "UNKNOWN", "pools": []}}
            self.assertEqual(transitions(unknown, state), [])
            self.assertEqual(transitions(initial, state), [])
            online = {**unknown, "observed_at": "2026-01-01T00:02:00Z",
                      "zfs": {"status": "HEALTHY", "pools": [{"pool": "test", "health": "ONLINE"}]}}
            event = transitions(online, state)[0]["payload"]
            self.assertEqual(event["event_type"], "zfs_pool_recovered")
            self.assertEqual(event["zpool_state"], "ONLINE")
            self.assertEqual(transitions(online, state), [])
