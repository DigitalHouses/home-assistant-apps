"""The shadow gate must never report success for missing or stale evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dev_check as gate


class DevCheckTests(unittest.TestCase):
    def test_scope_covers_all_existing_product_jobs(self):
        self.assertEqual(set(gate.PRODUCT_DIRS), gate.ALL_JOBS)

    def test_repository_contract_is_selected_for_product_local_jobs(self):
        with patch.object(gate, "require_modules"), patch.object(gate, "run") as run:
            gate.repository_checks(Path("."), {}, {"notify-app", "stats-server"})
        run.assert_called_once_with(Path("."), {}, gate.PYTHON,
                                    "scripts/validate_repository.py", "--product",
                                    "digitalhouses_notify_app")

    def test_pve_uses_only_its_native_product_gate(self):
        with patch.object(gate, "run") as run:
            gate.product_checks(Path("."), {}, "pve-agent", Path("."))
        run.assert_called_once_with(Path("."), {}, "bash",
                                    "digitalhouses_pve_agent/tests/gate.sh", require_product_pass=True)

    def test_native_gate_requires_real_completion_marker_and_exit_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "gate.sh"
            for source in ("", "# comment only\n", "exit 0\n",
                           "echo DH_PRODUCT_GATE_PASS\necho DH_PRODUCT_GATE_PASS\n"):
                with self.subTest(source=source):
                    script.write_text(source)
                    with self.assertRaisesRegex(gate.Blocked, "exactly one PASS marker"):
                        gate.run(root, {"PATH": "/usr/bin:/bin"}, "bash", str(script),
                                 require_product_pass=True)
            script.write_text("echo DH_PRODUCT_GATE_PASS\nexit 1\n")
            with self.assertRaises(subprocess.CalledProcessError):
                gate.run(root, {"PATH": "/usr/bin:/bin"}, "bash", str(script),
                         require_product_pass=True)
            script.write_text("echo DH_PRODUCT_GATE_PASS\n")
            gate.run(root, {"PATH": "/usr/bin:/bin"}, "bash", str(script),
                     require_product_pass=True)

    def test_unknown_product_job_is_blocked(self):
        with self.assertRaisesRegex(gate.Blocked, "Unknown product job"):
            gate.product_checks(Path("."), {}, "unknown-agent", Path("."))

    def test_shared_scope_retains_full_repository_checks(self):
        with patch.object(gate, "require_modules"), patch.object(gate, "run") as run, \
                patch.object(gate, "prepare_journal_source") as prepare:
            gate.repository_checks(Path("."), {"HOME": "/isolated"}, gate.ALL_JOBS)
        prepare.assert_called_once()
        prepared = prepare.call_args.args[1]
        self.assertEqual(run.call_args_list[0].args[1],
                         {"HOME": "/isolated", "DH_LIB_JOURNAL_SOURCE": str(prepared)})
        self.assertFalse(prepared.parent.exists())
        self.assertEqual(len(run.call_args_list), 2)
        self.assertEqual(run.call_args_list[-1].args[-1], "scripts/validate_repository.py")

    def test_prepare_journal_uses_only_trusted_remote_and_exact_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lock = root / "digitalhouses_system_globals_app/dh-lib-journal.lock.json"
            lock.parent.mkdir()
            commit = "a" * 40
            valid = {"repository": "https://github.com/DigitalHouses/dh-app-libraries",
                     "version": "2.2.0", "tag": "dh-lib-journal-v2.2.0", "commit": commit}
            destination = root / "journal"
            lock.write_text(json.dumps(valid))
            with patch.dict(os.environ, {"GH_TOKEN": "test-secret"}), \
                    patch.object(gate.subprocess, "run") as command, \
                    patch.object(gate.subprocess, "check_output", side_effect=[
                        valid["repository"] + ".git\n", "false\n", commit + "\n", commit + "\n"]) as output:
                gate.prepare_journal_source(root, destination)
                init, fetch, checkout = command.call_args_list
                self.assertIn("--template=", init.args[0])
                ref = "refs/tags/" + valid["tag"]
                self.assertEqual(fetch.args[0][-2:], [valid["repository"] + ".git", ref + ":" + ref])
                self.assertIn("http.followRedirects=false", fetch.args[0])
                self.assertEqual(output.call_args_list[0].args[0][-3:],
                                 ["ls-remote", "--get-url", valid["repository"] + ".git"])
                self.assertIn(f'http.{valid["repository"]}.git.followRedirects=false', fetch.args[0])
                self.assertEqual(output.call_args_list[1].args[0][-3:],
                                 ["--get-urlmatch", "http.followRedirects", valid["repository"] + ".git"])
                self.assertEqual(output.call_args_list[2].args[0][-3:],
                                 ["rev-parse", "--verify", ref + "^{commit}"])
                self.assertEqual(fetch.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")
                self.assertNotIn("GH_TOKEN", checkout.kwargs["env"])
                self.assertNotIn("GH_TOKEN", init.kwargs["env"])
                self.assertEqual(checkout.args[0][-3:], ["checkout", "--detach", commit])
            for changes in ({"repository": "https://example.invalid/library"},
                            {"tag": "--upload-pack=bad"}, {"commit": "main"},
                            {"version": []}):
                lock.write_text(json.dumps(valid | changes))
                with patch.object(gate.subprocess, "run") as command:
                    with self.assertRaisesRegex(gate.Blocked, "Journal lock"):
                        gate.prepare_journal_source(root, destination)
                    command.assert_not_called()
            lock.write_text(json.dumps(valid))
            with patch.object(gate.subprocess, "run") as command, \
                    patch.object(gate.subprocess, "check_output",
                                 return_value="https://example.invalid/library"):
                with self.assertRaisesRegex(gate.Blocked, "URL rewrite"):
                    gate.prepare_journal_source(root, destination)
                self.assertEqual(command.call_count, 1)  # init only, no fetch
            with patch.object(gate.subprocess, "run") as command, \
                    patch.object(gate.subprocess, "check_output",
                                 side_effect=[valid["repository"] + ".git", "true"]):
                with self.assertRaisesRegex(gate.Blocked, "redirects"):
                    gate.prepare_journal_source(root, destination)
                self.assertEqual(command.call_count, 1)
            with patch.object(gate.subprocess, "run") as command, \
                    patch.object(gate.subprocess, "check_output",
                                 side_effect=[valid["repository"] + ".git", "false", "b" * 40]):
                with self.assertRaisesRegex(gate.Blocked, "commit differs"):
                    gate.prepare_journal_source(root, destination)
                self.assertEqual(command.call_count, 2)  # no checkout
            with patch.object(gate.subprocess, "run", side_effect=[
                    None, subprocess.CalledProcessError(128, "git fetch")]), \
                    patch.object(gate.subprocess, "check_output", side_effect=[valid["repository"] + ".git", "false"]):
                with self.assertRaisesRegex(gate.Blocked, "Cannot prepare"):
                    gate.prepare_journal_source(root, destination)

    def test_journal_redirect_setting_overrides_specific_operator_config(self):
        # Real local Git config lookup, no network or credential use.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = "https://github.com/DigitalHouses/dh-app-libraries.git"
            config = root / "gitconfig"
            config.write_text('[http "' + remote + '"]\n    followRedirects = true\n')
            env = {"PATH": os.defpath, "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": str(config)}
            command = ["git", "-c", "http.followRedirects=false"]
            query = ["config", "--type=bool", "--get-urlmatch", "http.followRedirects", remote]
            self.assertEqual(subprocess.check_output(command + query, env=env, text=True).strip(), "true")
            self.assertEqual(subprocess.check_output(
                command + ["-c", f"http.{remote}.followRedirects=false"] + query,
                env=env, text=True).strip(), "false")

    def test_shared_checks_fail_closed_when_journal_cannot_be_prepared(self):
        with patch.object(gate, "require_modules"), patch.object(gate, "run") as run, \
                patch.object(gate, "prepare_journal_source",
                             side_effect=gate.Blocked("Journal pin unavailable")):
            with self.assertRaisesRegex(gate.Blocked, "pin unavailable"):
                gate.repository_checks(Path("."), {}, gate.ALL_JOBS)
            run.assert_not_called()

    def test_isolated_environment_does_not_inherit_runtime_credentials(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "DATABASE_URL": "production", "SUPERVISOR_TOKEN": "secret",
            "MQTT_PASSWORD": "secret", "GH_TOKEN": "secret", "PGHOST": "production",
            "JOURNAL_PATH": "/production/journal", "PYTHONPATH": "/other/checkout",
            "PIP_INDEX_URL": "https://secret.invalid", "PIP_CONFIG_FILE": "/other/config",
            "PIP_CACHE_DIR": "/other/checkout/cache",
        }):
            env = gate.isolated_environment(Path(tmp))
            for key in ("DATABASE_URL", "SUPERVISOR_TOKEN", "MQTT_PASSWORD",
                        "GH_TOKEN", "PGHOST", "JOURNAL_PATH", "PYTHONPATH",
                        "PIP_INDEX_URL", "PIP_CONFIG_FILE"):
                self.assertNotIn(key, env)
            self.assertEqual(Path(env["HOME"]), Path(tmp) / "home")
            self.assertEqual(Path(env["PIP_CACHE_DIR"]), Path.home() / ".cache" / "pip")

    def test_clean_revision_rejects_untracked_or_modified_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            source = root / "source.txt"
            source.write_text("one")
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=Test",
                            "-c", "user.email=test@example.invalid",
                            "commit", "-qm", "initial"], check=True)
            head = gate.git(root, "rev-parse", "HEAD")
            tree = gate.git(root, "rev-parse", "HEAD^{tree}")
            gate.verify_revision(root, head, tree)
            with self.assertRaisesRegex(gate.Blocked, "revision changed"):
                gate.verify_revision(root, "0" * 40, tree)
            with self.assertRaisesRegex(gate.Blocked, "revision changed"):
                gate.verify_revision(root, head, "0" * 40)
            source.write_text("two")
            with self.assertRaisesRegex(gate.Blocked, "not clean"):
                gate.verify_revision(root, head, tree)
            source.write_text("one")
            (root / "untracked").touch()
            with self.assertRaisesRegex(gate.Blocked, "not clean"):
                gate.verify_revision(root, head, tree)

    def test_missing_dependency_and_failed_check_are_not_pass(self):
        with patch.object(gate, "verify_revision"), \
                patch.object(gate, "repository_checks",
                             side_effect=gate.Blocked("dependency missing")), \
                patch.object(gate, "run"), \
                patch.object(gate, "product_checks",
                             side_effect=subprocess.CalledProcessError(1, "test")):
            checks = gate.evaluate(Path("."), {}, "base", "head", "tree",
                                   {"recorder-app"}, Path("."))
        self.assertEqual(checks["repository-contract"]["status"], "BLOCKED")
        self.assertEqual(checks["recorder-app"]["status"], "FAIL")
        self.assertEqual(checks["release-readiness"]["status"], "PASS")

    def test_revision_change_during_check_blocks_result(self):
        with patch.object(gate, "verify_revision",
                          side_effect=[None, gate.Blocked("changed"), None, None]), \
                patch.object(gate, "repository_checks"), patch.object(gate, "run"):
            checks = gate.evaluate(Path("."), {}, "base", "head", "tree", set(), Path("."))
        self.assertEqual(checks["repository-contract"]["status"], "BLOCKED")
        self.assertEqual(checks["release-readiness"]["status"], "PASS")

    def test_missing_tool_is_explicit_blocker(self):
        with patch.object(gate.shutil, "which", return_value=None):
            with self.assertRaisesRegex(gate.Blocked, "Missing DEV tool"):
                gate.require_command("go")

    def test_stats_never_accepts_external_db_environment(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(gate, "require_modules"), \
                patch.object(gate, "require_command"), \
                patch.object(Path, "is_file", return_value=True), \
                patch.object(gate.os, "geteuid", return_value=1000), \
                patch.object(gate, "run") as command, \
                patch.object(gate.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            scratch = Path(tmp)
            gate.stats_checks(Path("."), {"DATABASE_URL": "production",
                                        "JOURNAL_PATH": "/production/journal"}, scratch)
            calls = [c.args for c in command.call_args_list]
            init = next(c for c in calls if c[2].endswith("/initdb"))
            self.assertIn(str(scratch / "stats/db"), init)
            start = next(c for c in calls if c[2].endswith("/pg_ctl") and c[-1] == "start")
            self.assertIn(f"-h '' -k {scratch / 'stats/socket'} -p 5432", start)
            pytest_call = next(c for c in calls if "pytest" in c)
            self.assertIn(str(scratch / "stats/socket"), pytest_call[1]["DATABASE_URL"])
            self.assertNotIn("production", pytest_call[1]["DATABASE_URL"])
            self.assertEqual(pytest_call[1]["JOURNAL_PATH"], str(scratch / "stats/journal.sqlite3"))
            self.assertTrue(any(c[2].endswith("/pg_ctl") and c[-1] == "stop" for c in calls))

    def test_aggregate_requires_exact_successful_check_set(self):
        self.assertEqual(gate.aggregate(["a"], {"a": {"status": "PASS"}}), "PASS")
        self.assertEqual(gate.aggregate(["a", "b"], {"a": {"status": "PASS"}}), "BLOCKED")
        self.assertEqual(gate.aggregate(["a"], {"a": {"status": "SKIPPED"}}), "BLOCKED")
        self.assertEqual(gate.aggregate(["a"], {"a": {"status": "FAIL"}}), "FAIL")
        self.assertEqual(gate.aggregate(["a"], {"a": {"status": "BLOCKED"}}), "BLOCKED")
        self.assertEqual(gate.aggregate(["a"], {"a": {"status": "PASS"}, "b": {"status": "PASS"}}), "BLOCKED")

    def test_report_does_not_authorize_integration_on_dirty_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            with patch.object(gate.os, "chdir"), \
                    patch.object(gate, "clean", side_effect=gate.Blocked("dirty")), \
                    patch.object(sys, "argv", ["dev_check", "--report", str(report)]):
                self.assertEqual(gate.main(), 1)
            evidence = json.loads(report.read_text())
            self.assertEqual(evidence["status"], "BLOCKED")
            self.assertIs(evidence["authorization"], False)
            self.assertEqual(evidence["mode"], "shadow")


if __name__ == "__main__":
    unittest.main()
