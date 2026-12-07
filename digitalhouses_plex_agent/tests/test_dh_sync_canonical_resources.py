"""DH Sync canonical Plex YAML remains the operator-approved snapshot."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
VIEW = ROOT / "dashboards" / "ru" / "12_plex.yaml"
PACKAGE = ROOT / "packages/common/dh_plex_app_package.yaml"


class DhSyncCanonicalPlexResourcesTests(unittest.TestCase):
    def test_view_has_stable_identity(self):
        import yaml
        source = VIEW.read_text(encoding="utf-8")
        view = yaml.safe_load(source)
        self.assertEqual(view["type"], "sections")
        self.assertEqual(view["path"], "dh-plex-agent")
        self.assertEqual(view["title"], "Plex")
        self.assertTrue(view["sections"])
        self.assertNotIn("lovelace", view)

    def test_package_keeps_compact_history_and_diagnostic_exclusions(self):
        source = PACKAGE.read_text(encoding="utf-8")
        self.assertIn("dh_app_plex_monitoring_package:", source)
        included, excluded = source.split("    exclude:\n", 1)
        find_ids = lambda text: re.findall(
            r"^\s*- ((?:sensor|binary_sensor|event)\.dh_plex_agent_[a-z0-9_]+)$",
            text, re.M,
        )
        included_ids = find_ids(included)
        excluded_ids = find_ids(excluded)
        self.assertEqual(len(included_ids), 24)
        self.assertEqual(len(excluded_ids), 6)
        self.assertEqual(len(set(included_ids)), len(included_ids))
        self.assertEqual(len(set(excluded_ids)), len(excluded_ids))
        self.assertFalse(set(included_ids).intersection(excluded_ids))
        self.assertIn("binary_sensor.dh_plex_agent_video_transcoding_active", included_ids)
        self.assertIn("binary_sensor.dh_plex_agent_audio_transcoding_active", included_ids)
        self.assertIn("event.dh_plex_agent_gpu_diagnostic", excluded_ids)

    def test_source_headers_do_not_gate_agent_versions(self):
        for path in (VIEW, PACKAGE):
            metadata = path.read_text().splitlines()[:5]
            self.assertFalse(any(x.startswith("# DH-Compatible-") for x in metadata))

    def test_no_sidebar_registration_or_home_specific_ip(self):
        view = VIEW.read_text()
        package = PACKAGE.read_text()
        for text in (view, package):
            self.assertNotIn("\nlovelace:", text)
            self.assertNotIn("192.168.11.", text)
        self.assertNotIn("\nviews:", view)

    def test_non_destructive_single_locale_pilot(self):
        self.assertFalse((ROOT / "dashboards" / "en" / "10_plex.yaml").exists())
        self.assertFalse((ROOT / "packages" / "common" / "dh_plex_agent_recorder_package.yaml").exists())


if __name__ == "__main__":
    unittest.main()
