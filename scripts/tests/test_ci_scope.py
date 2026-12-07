import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci_scope import ALL_JOBS, IMAGE_JOBS, PRODUCT_JOBS, changed_paths, select_image_jobs, select_jobs, version_only_paths, product_local_paths


class ScopeTests(unittest.TestCase):
    def test_pbs_parity_only_selects_real_sibling_inputs(self):
        for path in ("digitalhouses_pve_agent/app/cli.py",
                     "digitalhouses_pve_agent/dashboards/ru/10_pve_proxmox.yaml",
                     "digitalhouses_backblaze_app/dashboards/ru/backblaze.yaml"):
            self.assertIn("pbs-agent", select_jobs([path]))
        self.assertNotIn("pbs-agent", select_jobs(["digitalhouses_pve_agent/app/collector.py"]))
        self.assertNotIn("pbs-agent", select_jobs(["digitalhouses_backblaze_app/rootfs/app/app.py"]))

    def test_pve(self):
        self.assertEqual(select_jobs(["digitalhouses_pve_agent/app/main.py"]),
                         {"pve-agent", "sync-app", "stats-server"})

    def test_verified_installer_and_test_paths_are_local(self):
        prefix = "digitalhouses_pve_agent/"
        installer = prefix + "install.sh"
        config = prefix + "app/install_config.py"
        updater = prefix + "bin/digitalhouses-pve-agent-update-runner"
        test = prefix + "tests/test_installer_pty.py"
        readme = prefix + "README.ru.md"
        paths = [installer, config, updater, readme, test]
        data = b"".join(
            f":100644 100644 aaaaaaa bbbbbbb M\0{p}\0".encode()
            for p in paths[:-1]
        ) + f":000000 100644 0000000 bbbbbbb A\0{test}\0".encode()
        with patch("ci_scope.subprocess.check_output", return_value=data):
            local = product_local_paths("base", "head", paths)
        self.assertEqual(local, set(paths))
        self.assertEqual(select_jobs(paths + [prefix + "VERSION", prefix + "CHANGELOG.md"], local_changes=local), {"pve-agent"})
        self.assertEqual(select_jobs(paths), {"pve-agent", "sync-app", "stats-server"})
        for external in ("app/main.py", "app/telemetry.py", "app/topics.py", "app/cli.py",
                         "dashboards/ru/10_pve_proxmox.yaml", "examples/packages/contract.yaml",
                         "app/unknown.py"):
            selected = select_jobs(paths + [prefix + external], local_changes=local)
            self.assertTrue({"pve-agent", "sync-app", "stats-server"} <= selected)
        self.assertIn("pbs-agent", select_jobs(paths + [prefix + "app/cli.py"], local_changes=local))
        self.assertEqual(select_jobs(paths + ["scripts/ci_scope.py"], local_changes=local), ALL_JOBS)

    def test_installer_deletion_mode_change_and_test_removal_remain_conservative(self):
        for path, header in (
            ("digitalhouses_pve_agent/install.sh", ":100755 000000 aaaaaaa 0000000 D"),
            ("digitalhouses_pve_agent/install.sh", ":100755 100644 aaaaaaa bbbbbbb M"),
            ("digitalhouses_pve_agent/app/install_config.py", ":100644 120000 aaaaaaa bbbbbbb T"),
            ("digitalhouses_pve_agent/tests/test_installer_flow.py", ":100644 000000 aaaaaaa 0000000 D"),
            ("digitalhouses_pve_agent/README.ru.md", ":100644 000000 aaaaaaa 0000000 D"),
            ("digitalhouses_pve_agent/README.ru.md", ":100644 120000 aaaaaaa bbbbbbb T"),
            ("digitalhouses_pve_agent/README.ru.md", ":000000 100644 0000000 bbbbbbb A"),
        ):
            with self.subTest(path=path, header=header), patch(
                    "ci_scope.subprocess.check_output", return_value=f"{header}\0{path}\0".encode()):
                local = product_local_paths("base", "head", [path])
                self.assertFalse(local)
                self.assertEqual(select_jobs([path], local_changes=local),
                                 {"pve-agent", "sync-app", "stats-server"})

    def test_local_scope_uses_real_committed_git_diff(self):
        # Exercise the actual Git raw format (not only mocked responses).
        import os
        prefix = "digitalhouses_pve_agent/"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            previous = Path.cwd()
            try:
                os.chdir(repo)
                def git(*args):
                    return subprocess.check_output(["git", *args], text=True).strip()
                git("init", "-q")
                git("config", "user.name", "Scope fixture")
                git("config", "user.email", "scope@invalid.example")
                for name in ("install.sh", "README.ru.md", "tests/test_existing.py"):
                    path = repo / (prefix + name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("fixture\n")
                git("add", ".")
                git("commit", "-qm", "base")
                base = git("rev-parse", "HEAD")
                (repo / (prefix + "install.sh")).write_text("updated fixture\n")
                (repo / (prefix + "README.ru.md")).write_text("updated help\n")
                (repo / (prefix + "tests/test_added.py")).write_text("test fixture\n")
                git("add", ".")
                git("commit", "-qm", "regular edits")
                head = git("rev-parse", "HEAD")
                paths = changed_paths(base, head)
                self.assertEqual(product_local_paths(base, head, paths), set(paths))
                self.assertEqual(select_jobs(paths, local_changes=product_local_paths(base, head, paths)),
                                 {"pve-agent"})
                git("mv", prefix + "tests/test_existing.py", prefix + "tests/test_renamed.py")
                git("commit", "-qm", "renamed test")
                renamed = git("rev-parse", "HEAD")
                paths = changed_paths(base, renamed)
                local = product_local_paths(base, renamed, paths)
                self.assertNotIn(prefix + "tests/test_existing.py", local)
                self.assertEqual(select_jobs(paths, local_changes=local),
                                 {"pve-agent", "sync-app", "stats-server"})
            finally:
                os.chdir(previous)

    def test_local_readme_rule_does_not_extend_to_other_products(self):
        self.assertEqual(select_jobs(["digitalhouses_network_app/README.ru.md"]),
                         {"network-app", "sync-app", "stats-server"})

    def test_pve_ups_sync_scope_does_not_select_http_stats(self):
        from ci_scope import PVE_SYNC_INPUTS
        paths = sorted(PVE_SYNC_INPUTS)
        added = "digitalhouses_pve_agent/app/ups_nut_settings.py"
        raw = b"".join(
            ((f":000000 100644 0000000 bbbbbbb A" if p == added else
              ":100644 100644 aaaaaaa bbbbbbb M") + "\0" + p + "\0").encode()
            for p in paths)
        with patch("ci_scope.subprocess.check_output", return_value=raw):
            local = product_local_paths("base", "head", paths)
        self.assertEqual(local, set(paths))
        self.assertEqual(select_jobs(paths, local_changes=local), {"pve-agent", "sync-app"})
        self.assertEqual(select_jobs(paths), {"pve-agent", "sync-app", "stats-server"})
        for extra in ("app/main.py", "app/telemetry.py", "app/config.py", "app/topics.py",
                      "app/sync_discovery.py", "dh-lib-telemetry.lock.json",
                      "requirements.txt", "app/unknown.py"):
            self.assertEqual(select_jobs(paths + ["digitalhouses_pve_agent/" + extra],
                                         local_changes=local),
                             {"pve-agent", "sync-app", "stats-server"})
        self.assertEqual(select_jobs(paths + ["digitalhouses-stats/digitalhouses_stats/product_registry.json"],
                                     local_changes=local), ALL_JOBS)
        self.assertEqual(select_jobs(paths + ["scripts/dev_check.py"], local_changes=local), ALL_JOBS)

    def test_ups_scope_rejects_deletions_and_type_mode_changes(self):
        path = "digitalhouses_pve_agent/app/mqtt_bridge.py"
        for header in (":100644 000000 aaaaaaa 0000000 D",
                       ":100644 100755 aaaaaaa bbbbbbb M",
                       ":100644 120000 aaaaaaa bbbbbbb T",
                       ":000000 100644 0000000 bbbbbbb A"):
            with self.subTest(header=header), patch(
                    "ci_scope.subprocess.check_output", return_value=f"{header}\0{path}\0".encode()):
                local = product_local_paths("base", "head", [path])
                self.assertFalse(local)
                self.assertEqual(select_jobs([path], local_changes=local),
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
                     "scripts/ci_scope.py",
                     "digitalhouses_new_app/config.yaml",
                     "digitalhouses_electrica_app/config.yaml",
                     "digitalhouses-stats/digitalhouses_stats/product_registry.json"):
            self.assertEqual(select_jobs([path]), ALL_JOBS)
        self.assertEqual(select_jobs([]), ALL_JOBS)

    def test_documentation_only(self):
        self.assertEqual(select_jobs(["README.md", "docs/README.md", "AGENTS.md",
                                      "docs/standards/PRODUCT_NAMING_STANDARD.md",
                                      "digitalhouses_sync_app/docs/ARCHITECTURE.md",
                                      "digitalhouses_pve_agent/hardware/beelink/README.md",
                                      "digitalhouses_network_app/README.md",
                                      "digitalhouses_network_app/images/devices-en.png",
                                      "digitalhouses_network_app/images/devices-en.webp"]), set())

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

    def test_image_scope_covers_registered_ha_products(self):
        # The disabled cloud workflow is not the source of current coverage.
        registry = Path(__file__).resolve().parents[2] / "digitalhouses-stats/digitalhouses_stats/product_registry.json"
        products = json.loads(registry.read_text())["products"]
        for product in products:
            directory = product.get("repository_directory")
            if product["type"] != "app" or not directory:
                continue
            with self.subTest(product=directory):
                expected = set() if directory == "digitalhouses_speedtest_app" else {PRODUCT_JOBS[directory]}
                self.assertEqual(select_image_jobs([directory + "/Dockerfile"]), expected)

    def test_every_job_mapped(self):
        for directory, job in PRODUCT_JOBS.items():
            self.assertIn(job, select_jobs([directory + "/example"]))

    def test_registered_products_are_in_local_scope(self):
        registry = Path(__file__).resolve().parents[2] / "digitalhouses-stats/digitalhouses_stats/product_registry.json"
        products = json.loads(registry.read_text())["products"]
        for product in products:
            directory = product.get("repository_directory")
            if directory:
                with self.subTest(product=directory):
                    self.assertIn(PRODUCT_JOBS[directory], select_jobs([directory + "/digitalhouses.app"]))
        self.assertEqual(select_jobs(["digitalhouses_notify_app/rootfs/app/app.py"]),
                         {"notify-app", "sync-app", "stats-server"})
        self.assertEqual(select_image_jobs(["digitalhouses_notify_app/rootfs/app/app.py"]), {"notify-app"})

    def test_documentation_does_not_hide_release_metadata_or_runtime(self):
        paths = ["AGENTS.md", "docs/standards/PRODUCT_NAMING_STANDARD.md",
                 "digitalhouses_notify_app/docs/ARCHITECTURE.md"]
        paths += ["digitalhouses_notify_app/docs/screenshots/history.webp"]
        self.assertEqual(select_jobs(paths), set())
        self.assertEqual(select_image_jobs(paths), set())
        for name in ("DOCS.md", "CHANGELOG.md", "LIBRARIES.md", "dh-lib-journal.lock.json",
                     "config.yaml", "rootfs/app/app.py"):
            with self.subTest(name=name):
                changed = paths + ["digitalhouses_notify_app/" + name]
                self.assertIn("notify-app", select_jobs(changed))
                self.assertEqual(select_image_jobs(changed), {"notify-app"})
        self.assertEqual(select_jobs(["docs/executable.py"]), ALL_JOBS)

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
