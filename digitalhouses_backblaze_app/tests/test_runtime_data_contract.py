"""B2 input and runtime persistence regression guards."""
import unittest
from pathlib import Path


class RuntimeDataContractTests(unittest.TestCase):
    def test_runtime_data_contract(self):
        app = Path(__file__).resolve().parents[1]
        b2_source = (app / "rootfs/app/backblaze.py").read_text(encoding="utf-8")
        for expected in (
            "def _required_string(",
            "def _required_non_negative_int(",
            "has unsupported action",
            "contentLength",
            "bucketName",
            "uploadTimestamp",
            "class FolderUsage:",
            "folder_totals",
        ):
            if expected not in b2_source:
                self.fail(f"Backblaze B2 contract-data validation missing: {expected}")
        for forbidden in (
            'item.get("contentLength") or 0',
            'bucket.get("bucketName") or bucket_id',
            'str(item.get("fileName") or "")',
        ):
            if forbidden in b2_source:
                self.fail(f"Backblaze B2 contract data must not use silent fallback: {forbidden}")

        operation = (app / "rootfs/app/operation_status.py").read_text(
            encoding="utf-8"
        )
        for expected in (
            'VALID_OPERATION_STATES = frozenset({"idle", "updating", "error"})',
            "def operation_payload(",
            '"started_at"',
            '"finished_at"',
            '"duration_seconds"',
            '"error"',
        ):
            if expected not in operation:
                self.fail(f"Backblaze refresh operation contract missing: {expected}")

        runtime_state = (app / "rootfs/app/runtime_state.py").read_text(
            encoding="utf-8"
        )
        for expected in (
            'RUNTIME_STATE_PATH = Path("/data/runtime_state.json")',
            "def load_last_refresh(",
            "def save_last_refresh(",
            "Runtime state is not valid JSON",
        ):
            if expected not in runtime_state:
                self.fail(f"Backblaze runtime-state contract missing: {expected}")
