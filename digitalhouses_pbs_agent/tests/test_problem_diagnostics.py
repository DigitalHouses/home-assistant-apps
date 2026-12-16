"""Regression tests for the user-facing PBS diagnostic contract."""
import unittest
from types import SimpleNamespace

from app.collector import last_run
from app.diagnostics import CATEGORIES, project
from app.mqtt import discovery


class ProblemDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.config = SimpleNamespace(datastores=("pbs-test",))
        self.native = {
            "pbs_version": "4.2", "status": "HEALTHY", "errors": [],
            "backup_groups_status": "COMPLETE", "task_history_status": "AVAILABLE",
            "maintenance_jobs": [],
        }
        self.sample = {
            **self.native, "problems": [], "datastores": [
                {"name": "pbs-test", "health": "HEALTHY", "used_percent": 20}
            ],
            "storage_diagnostics": {"status": "ok"}, "disk_scan_status": "AVAILABLE",
            "disks": [], "zfs": {"status": "NOT_APPLICABLE", "pools": []},
        }

    def states(self):
        result = project(self.native, self.sample, self.config)
        return {key: entry["state"] for key, entry in result.items()}

    def test_normal_states_do_not_create_problems(self):
        self.sample["maintenance_jobs"] = [
            {"type": "Verify", "id": "new", "status": "NEVER_RUN"},
            {"type": "Prune", "id": "disabled", "status": "DISABLED"},
            {"type": "GC", "id": "running", "status": "RUNNING"},
        ]
        self.sample["zfs"] = {"status": "HEALTHY", "pools": [
            {"pool": "tank", "health": "ONLINE", "problem": False,
             "scan_details": {"kind": "scrub", "state": "running"}}
        ]}
        self.assertEqual(set(self.states().values()), {"OFF"})

    def test_job_states_are_unambiguous(self):
        self.assertEqual(last_run({})["status"], "NEVER_RUN")
        self.assertEqual(last_run({"disable": True, "last-run-state": "ERROR"})["status"], "DISABLED")
        self.assertEqual(last_run({"last-run-state": "running"})["status"], "RUNNING")
        self.assertEqual(last_run({"last-run-state": "ERROR: test"})["status"], "FAILED")
        self.assertEqual(last_run({"last-run-upid": "UPID:test"})["status"], "UNKNOWN")

    def test_failed_jobs_are_routed_once(self):
        self.sample["maintenance_jobs"] = [
            {"type": "Prune", "id": "prune-test", "status": "FAILED"},
            {"type": "GC", "id": "pbs-test", "status": "FAILED"},
            {"type": "Pull Sync", "id": "sync-test", "status": "FAILED"},
        ]
        result = project(self.native, self.sample, self.config)
        self.assertEqual(len(result["maintenance"]["problems"]), 2)
        self.assertEqual(len(result["sync"]["problems"]), 1)
        self.assertEqual(result["monitoring"]["state"], "OFF")

    def test_confirmed_backup_and_capacity(self):
        self.sample["problems"] = [
            {"key": "backup:1", "type": "backup_overdue",
             "severity": "CRITICAL", "facts": {"backup_group": "ct/1"}},
            {"key": "capacity:pbs-test", "type": "disk_space_low",
             "severity": "DEGRADED", "facts": {"used_percent": 90}},
        ]
        states = self.states()
        self.assertEqual(states["backup"], "ON")
        self.assertEqual(states["capacity"], "ON")
        self.assertEqual(states["aggregate"], "ON")
        self.assertEqual(states["datastore"], "OFF")

    def test_datastore_unavailable_is_not_capacity_problem(self):
        self.sample["datastores"][0].update(health="UNAVAILABLE", error="test")
        states = self.states()
        self.assertEqual(states["datastore"], "ON")
        self.assertEqual(states["capacity"], "UNKNOWN")

    def test_storage_events_keep_original_facts(self):
        self.sample["problems"] = [
            {"key": "disk:test|counter", "type": "storage_interface_fault",
             "library": True, "facts": {"object_id": "disk:test", "facts": {
                 "previous": 945, "current": 946, "delta": 1}}},
            {"key": "zpool:test|counter", "type": "zfs_counter_growth",
             "library": True, "facts": {"object_id": "zpool:test", "facts": {
                 "pool": "tank", "previous": 0, "current": 1, "delta": 1}}},
        ]
        result = project(self.native, self.sample, self.config)
        self.assertEqual(result["disk"]["state"], "ON")
        self.assertEqual(result["zfs"]["state"], "ON")
        self.assertEqual(result["disk"]["problems"][0]["facts"]["facts"]["delta"], 1)

    def test_missing_diagnostics_are_not_green(self):
        self.sample["disk_scan_status"] = "UNKNOWN"
        self.sample["storage_diagnostics"]["capability_details"] = {"smart": {"reason": "test"}}
        states = self.states()
        self.assertEqual(states["disk"], "UNKNOWN")
        self.assertEqual(states["monitoring"], "ON")
        self.assertEqual(states["aggregate"], "ON")

    def test_pbs_api_unavailable(self):
        self.native.update(pbs_version=None, errors=["test API failure"])
        states = self.states()
        self.assertEqual(states["monitoring"], "ON")
        self.assertEqual(states["backup"], "UNKNOWN")
        self.assertEqual(states["sync"], "UNKNOWN")
        self.assertEqual(states["maintenance"], "UNKNOWN")

    def test_undefined_sync_is_not_problem(self):
        self.sample["maintenance_jobs"] = [{"type": "Push Sync", "id": "none", "status": "NOT_CONFIGURED"}]
        self.assertEqual(self.states()["sync"], "OFF")


if __name__ == "__main__":
    unittest.main()
