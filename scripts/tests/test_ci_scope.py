import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci_scope import ALL_JOBS, IMAGE_JOBS, PRODUCT_JOBS, changed_paths, select_image_jobs, select_jobs, version_only_paths


class ScopeTests(unittest.TestCase):
    def test_pve(self):
        self.assertEqual(select_jobs(["digitalhouses_pve_agent/app/main.py"]),
                         {"pve-agent", "sync-app", "stats-server"})

    def test_stats(self):
        self.assertEqual(select_jobs(["digitalhouses-stats/tests/test_api.py"]),
                         {"stats-server"})

    def test_shared_day_night(self):
        for directory in ("digitalhouses_actions_app",
                          "digitalhouses_aqara_switch_app",
                          "digitalhouses_system_globals_app"):
            self.assertEqual(select_jobs([directory + "/config.yaml"]),
                             {"aqara-switch-app", "system-globals-app",
                              "sync-app", "stats-server"})

    def test_shared_and_unknown(self):
        for path in (".github/workflows/validate.yml",
                     "scripts/ci_scope.py", "docs/standards/PRODUCT_NAMING_STANDARD.md",
                     "digitalhouses_new_app/config.yaml",
                     "digitalhouses_electrica_app/config.yaml",
                     "digitalhouses-stats/digitalhouses_stats/product_registry.json"):
            self.assertEqual(select_jobs([path]), ALL_JOBS)
        self.assertEqual(select_jobs([]), ALL_JOBS)

    def test_documentation_only(self):
        self.assertEqual(select_jobs(["README.md", "docs/README.md",
                                      "digitalhouses_network_app/README.md",
                                      "digitalhouses_network_app/images/devices-en.png"]), set())

    def test_documentation_plus_runtime(self):
        self.assertEqual(select_jobs(["README.md", "digitalhouses_network_app/cmd/dh-network/main.go"]),
                         {"network-app", "sync-app", "stats-server"})

    def test_unclassified_assets_still_checked(self):
        self.assertEqual(select_jobs(["digitalhouses_network_app/cmd/dh-network/ui/icon.png"]),
                         {"network-app", "sync-app", "stats-server"})
        self.assertEqual(select_jobs(["unknown/README.md"]), ALL_JOBS)

    def test_network_ui_only(self):
        self.assertEqual(select_jobs([
            "digitalhouses_network_app/cmd/dh-network/ui/index.html",
            "digitalhouses_network_app/tests/ui_table.test.cjs",
        ]), {"network-app"})

    def test_network_ui_and_contract(self):
        for path in ("rootfs/app/telemetry.py", "rootfs/app/mqtt_events.py",
                     "config.yaml", "cmd/dh-network/main.go", "Dockerfile"):
            with self.subTest(path=path):
                self.assertEqual(select_jobs([
                    "digitalhouses_network_app/cmd/dh-network/ui/index.html",
                    "digitalhouses_network_app/" + path,
                ]), {"network-app", "sync-app", "stats-server"})

    def test_network_ui_plus_other_product(self):
        self.assertEqual(select_jobs([
            "digitalhouses_network_app/cmd/dh-network/ui/index.html",
            "digitalhouses_pve_agent/app/main.py",
        ]), {"network-app", "pve-agent", "sync-app", "stats-server"})

    def test_multiple_products(self):
        self.assertEqual(select_jobs(["digitalhouses_plex_agent/VERSION",
                                      "digitalhouses_pbs_agent/VERSION"]),
                         {"plex-agent", "pbs-agent"})

    def test_product_validator_scope(self):
        self.assertEqual(select_jobs(["scripts/validators/products/pve_agent.py"]), {"pve-agent"})
        self.assertEqual(select_jobs(["scripts/validators/products/pve_agent.py",
                                      "digitalhouses_pve_agent/app/main.py"]),
                         {"pve-agent", "sync-app", "stats-server"})
        self.assertEqual(select_jobs(["scripts/validators/common.py"]), ALL_JOBS)

    def test_network_ui_release_metadata(self):
        paths = ["digitalhouses_network_app/config.yaml", "digitalhouses_network_app/Dockerfile",
                 "digitalhouses_network_app/CHANGELOG.md",
                 "digitalhouses_network_app/cmd/dh-network/ui/index.html"]
        diffs = [
            "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -2 +2 @@\n-version: 0.1.37\n+version: 0.1.38\n",
            "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -4 +4 @@\n-ARG BUILD_VERSION=0.1.37\n+ARG BUILD_VERSION=0.1.38\n",
        ]
        with patch("ci_scope.subprocess.check_output", side_effect=diffs):
            metadata = version_only_paths("base", "head", paths)
        self.assertEqual(metadata, set(paths[:2]))
        self.assertEqual(select_jobs(paths, metadata), {"network-app"})
        with patch("ci_scope.subprocess.check_output", side_effect=[
            diffs[0] + "-host_network: false\n+host_network: true\n", diffs[1],
        ]):
            metadata = version_only_paths("base", "head", paths)
        self.assertEqual(metadata, {paths[1]})
        self.assertEqual(select_jobs(paths, metadata), {"network-app", "sync-app", "stats-server"})

    def test_unchanged_consumers_do_not_build_preview_images(self):
        paths = ["digitalhouses_actions_app/rootfs/app/runtime.py"]
        self.assertEqual(select_jobs(paths),
                         {"aqara-switch-app", "system-globals-app", "sync-app", "stats-server"})
        self.assertEqual(select_image_jobs(paths), {"aqara-switch-app"})
        paths = ["digitalhouses_pve_agent/app/main.py"]
        self.assertEqual(select_jobs(paths), {"pve-agent", "sync-app", "stats-server"})
        self.assertEqual(select_image_jobs(paths), set())

    def test_preview_scope_conservative_for_local_and_shared_changes(self):
        for path in ("rootfs/run.sh", "Dockerfile", "requirements.txt", ".dockerignore", "tests/test_example.py"):
            self.assertEqual(select_image_jobs(["digitalhouses_sync_app/" + path]), {"sync-app"})
        self.assertEqual(select_image_jobs(["README.md", "scripts/validators/products/network_app.py"]), set())
        for paths in ([], [".github/workflows/validate.yml"], ["unknown/file"],
                      ["digitalhouses-stats/digitalhouses_stats/product_registry.json"]):
            self.assertEqual(select_image_jobs(paths), IMAGE_JOBS)

    def test_image_jobs_match_preview_steps(self):
        import yaml
        workflow = Path(__file__).resolve().parents[2] / ".github/workflows/validate.yml"
        jobs = yaml.safe_load(workflow.read_text())["jobs"]
        actual = set()
        for name, job in jobs.items():
            for step in job.get("steps", []):
                if "docker build" in step.get("run", "") or "scripts/smoke_image.sh" in step.get("run", ""):
                    actual.add(name)
                    self.assertIn("success() && contains(fromJSON(needs.validation-scope.outputs.image_jobs), " + repr(name) + ")", step["if"])
                    self.assertIn("!contains(fromJSON(needs.validation-scope.outputs.release_products)", step["if"])
        self.assertEqual(actual, IMAGE_JOBS)

    def test_every_job_mapped(self):
        for directory, job in PRODUCT_JOBS.items():
            self.assertIn(job, select_jobs([directory + "/example"]))

    def test_workflow_scope_matches_mapping(self):
        import yaml
        workflow = Path(__file__).resolve().parents[2] / ".github/workflows/validate.yml"
        jobs = yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]
        scoped = {name for name, job in jobs.items()
                  if job.get("needs") == "validation-scope" and
                  name not in ("repository-contract", "release-readiness")}
        self.assertEqual(scoped, ALL_JOBS)
        for name in scoped:
            self.assertIn(f"\'{name}\'", jobs[name]["if"])

    def test_rename_counts_both_paths(self):
        with patch("ci_scope.subprocess.run") as ancestry, patch(
                "ci_scope.subprocess.check_output",
                return_value=b"digitalhouses_pve_agent/old\x00digitalhouses_pbs_agent/new\x00") as diff:
            paths = changed_paths("base", "head")
            ancestry.assert_called_once()
            self.assertIn("--no-renames", diff.call_args.args[0])
            self.assertTrue({"pve-agent", "pbs-agent"}.issubset(select_jobs(paths)))

    def test_missing_diff_fails(self):
        with patch("ci_scope.subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")):
            with self.assertRaises(subprocess.CalledProcessError):
                changed_paths("base", "head")


if __name__ == "__main__":
    unittest.main()
