import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validators.common import ValidationError, validate_telemetry_library_pin


class TelemetryLibraryPinTests(unittest.TestCase):
    def test_pin_tracks_version_without_validator_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory)
            for version in ("1.0.0", "1.1.0", "12.3.4"):
                tag = f"dh-lib-telemetry-v{version}"
                row = (f"| DH Lib Telemetry {version} | [{tag}]"
                       f"(https://github.com/DigitalHouses/dh-app-libraries/tree/{tag})"
                       f" | `{'a' * 40}` |")
                pin = app / "LIBRARIES.md"
                pin.write_text(row + "\n")
                validate_telemetry_library_pin(app, f'VERSION = "{version}"\n')
                for bad in (row.replace(tag, "dh-lib-telemetry-v0.0.1"),
                            row.replace("a" * 40, "a" * 39), row + "\n" + row):
                    pin.write_text(bad + "\n")
                    with self.assertRaises(ValidationError):
                        validate_telemetry_library_pin(app, f'VERSION = "{version}"\n')
                pin.write_text(row + "\n")
                with self.assertRaises(ValidationError):
                    validate_telemetry_library_pin(app, 'VERSION = "99.0.0"\n')
