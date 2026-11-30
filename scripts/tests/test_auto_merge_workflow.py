from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "auto-merge.yml"
VALIDATE = ROOT / ".github" / "workflows" / "validate.yml"


class AutoMergeWorkflowTests(unittest.TestCase):
    def _text(self):
        return WORKFLOW.read_text(encoding="utf-8")

    def test_successful_pr_is_resolved_even_when_workflow_run_prs_empty(self):
        text = self._text()
        self.assertIn('gh run download "$VALIDATION_RUN_ID"', text)
        self.assertIn("--name ci-provenance", text)
        self.assertIn('artifact_head" = "$VALIDATED_HEAD_SHA"', text)
        self.assertIn('artifact_attempt" = "$VALIDATION_RUN_ATTEMPT"', text)
        self.assertIn('commits/$VALIDATED_HEAD_SHA/pulls', text)
        self.assertIn('test "$head_repo" = "$GITHUB_REPOSITORY"', text)
        self.assertIn('test "$author" = DigitalHouses', text)
        self.assertIn('test "$head_ref" = "$VALIDATED_HEAD_BRANCH"', text)

    def test_stale_base_dispatches_new_validation_without_branch_update(self):
        text = self._text()
        self.assertIn('current_main" != "$VALIDATED_BASE_SHA"', text)
        self.assertNotIn('.base.sha', text)
        self.assertIn('test "$release_base_sha" = "$VALIDATED_BASE_SHA"', text)
        self.assertIn('actions/workflows/validate.yml/dispatches', text)
        self.assertIn('-f "inputs[expected_head_sha]=$head_sha"', text)
        self.assertIn('-f "inputs[expected_base_sha]=$current_main"', text)
        self.assertNotIn('/update-branch', text)
        self.assertLess(text.index('if [ "$current_main" != "$VALIDATED_BASE_SHA" ]'),
                        text.index('gh pr merge "$PR_NUMBER"'))
        self.assertIn('--match-head-commit "$VALIDATED_HEAD_SHA"', text)
        self.assertIn('else\n              merge_rc=$?\n            fi', text)

    def test_manual_main_push_reconciles_releases(self):
        text = self._text()
        self.assertIn('github.event.workflow_run.event == \'push\'', text)
        self.assertIn('if [ "$VALIDATION_EVENT" = push ]', text)
        self.assertIn('if [ "$VALIDATED_HEAD_SHA" != "$current_main" ]; then', text)
        self.assertIn('echo "merge_sha=$current_main" >> "$GITHUB_OUTPUT"', text)
        self.assertIn('--include-pending-existing', text)

    def test_release_source_is_actual_first_parent(self):
        text = self._text()
        self.assertIn('git/commits/$merge_sha" --jq \'.parents[0].sha\'', text)
        self.assertIn('git/commits/$current_main" --jq \'.parents[0].sha\'', text)
        self.assertIn('BASE_SHA: ${{ steps.merge.outputs.release_base_sha }}', text)
        self.assertIn('MERGE_SHA: ${{ steps.merge.outputs.merge_sha }}', text)

    def test_new_validation_dispatch_checks_exact_merge_revision(self):
        text = VALIDATE.read_text()
        self.assertIn('workflow_dispatch:', text)
        self.assertIn('name: Upload validated PR identity', text)
        self.assertIn('name: Validate dispatched PR identity and current main', text)
        self.assertIn('git rev-parse HEAD^1', text)
        self.assertIn('git rev-parse HEAD^2', text)
        self.assertIn('refs/pull/{0}/merge', text)
        self.assertIn("Restrict main recovery validation", text)

    def test_all_jobs_pin_exact_scoped_merge_revision(self):
        text = VALIDATE.read_text()
        self.assertIn('merge_sha: ${{ steps.pin.outputs.merge_sha }}', text)
        self.assertIn('merge_sha="$(git rev-parse HEAD)"', text)
        self.assertEqual(text.count("format('refs/pull/{0}/merge'"), 1)
        self.assertEqual(
            text.count('ref: ${{ needs.validation-scope.outputs.merge_sha }}'),
            text.count('uses: actions/checkout@v6') - 1,
        )
        self.assertIn(
            'repository-contract:\n    name: Repository contract\n    needs: validation-scope',
            text,
        )
        self.assertIn(
            'release-readiness:\n    name: Release readiness\n    needs: validation-scope',
            text,
        )

    def test_native_build_and_publish_gates(self):
        text = self._text()
        self.assertNotIn('setup-qemu-action', text)
        self.assertIn('runs-on: ${{ matrix.runner }}', text)
        self.assertIn('needs: [integrate, build-native]', text)
        self.assertIn("needs.build-native.result == 'success'", text)
        self.assertIn("needs.build-native.result == 'skipped'", text)
        self.assertIn("needs.integrate.outputs.merged == 'true'", text)
        self.assertIn('refs+=("$image@$digest")', text)
        self.assertIn('--cache-to', text)

    def test_scope_uses_exact_tested_tree(self):
        text = VALIDATE.read_text()
        scope = text.split("      - name: Determine affected jobs", 1)[1].split("      - name:", 1)[0]
        self.assertIn("HEAD_SHA: ${{ steps.pin.outputs.merge_sha }}", scope)

    def test_no_release_candidates_skip_publication(self):
        import yaml
        jobs = yaml.safe_load(self._text())["jobs"]
        self.assertEqual(jobs["integrate"]["outputs"]["has_candidates"],
                         "${{ steps.candidates.outputs.has_candidates }}")
        self.assertIn("needs.integrate.outputs.has_candidates == 'true'", jobs["publish"]["if"])
        self.assertIn('--github-output "$GITHUB_OUTPUT"', self._text())
        self.assertIn("--include-pending-existing", self._text())

    def test_release_build_once_and_smoke_before_publication(self):
        import yaml
        jobs = yaml.safe_load(VALIDATE.read_text())["jobs"]
        for name, product in (
            ("aqara-switch-app", "digitalhouses_actions_app"),
            ("zigbee-monitor-app", "digitalhouses_zigbee_monitor_app"),
            ("network-app", "digitalhouses_network_app"),
            ("internet-app", "digitalhouses_internet_app"),
            ("presence-app", "digitalhouses_presence_app"),
            ("recorder-app", "digitalhouses_recorder_app"),
            ("backblaze-app", "digitalhouses_backblaze_app"),
            ("sync-app", "digitalhouses_sync_app"),
            ("system-globals-app", "digitalhouses_system_globals_app"),
        ):
            with self.subTest(product=product):
                steps = [step for step in jobs[name]["steps"]
                         if "docker build" in step.get("run", "")
                         or "scripts/smoke_image.sh" in step.get("run", "")]
                self.assertTrue(steps)
                for step in steps:
                    self.assertIn("!contains(fromJSON(needs.validation-scope.outputs.release_products)", step["if"])
                    self.assertIn(product, step["if"])
        release = self._text()
        self.assertIn('docker pull --platform "$platform" "$image@$digest"', release)
        self.assertLess(release.index('bash scripts/smoke_image.sh "$product" "$image@$digest"'),
                        release.index('name: image-digest-'))
        self.assertIn("needs.build-native.result == 'success'", release)

    def test_aggregate_check_fails_closed(self):
        import json
        import os
        import subprocess
        import yaml
        jobs = yaml.safe_load(VALIDATE.read_text())["jobs"]
        final = jobs["ci-pass"]
        self.assertEqual(set(final["needs"]), set(jobs) - {"ci-pass"})
        run = final["steps"][0]["run"]
        required = {"validation-scope", "repository-contract", "release-readiness", "network-app"}
        results = {name: {"result": "success" if name in required else "skipped"}
                   for name in final["needs"]}
        def check(data, selected=("network-app",), pr=True):
            env = dict(os.environ, RESULTS=json.dumps(data), SELECTED=json.dumps(selected),
                       PR_CHECK="true" if pr else "false")
            return subprocess.run(["bash", "-c", run], env=env, capture_output=True).returncode
        self.assertEqual(check(results), 0)
        for name in required:
            for status in ("failure", "cancelled", "skipped"):
                with self.subTest(name=name, status=status):
                    self.assertNotEqual(check({**results, name: {"result": status}}), 0)
        self.assertNotEqual(check(results, ("unknown-job",)), 0)
        self.assertNotEqual(check({**results, "stats-server": {"result": "failure"}}), 0)
        self.assertEqual(check({**results, "release-readiness": {"result": "skipped"}}, pr=False), 0)

    def test_write_permissions_are_job_scoped(self):
        import yaml
        workflow = yaml.safe_load(self._text())
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        jobs = workflow["jobs"]
        self.assertEqual(jobs["integrate"]["permissions"],
                         {"actions": "write", "contents": "write", "pull-requests": "write"})
        self.assertEqual(jobs["build-native"]["permissions"],
                         {"contents": "read", "packages": "write"})
        self.assertEqual(jobs["publish"]["permissions"],
                         {"actions": "read", "contents": "read", "packages": "write"})

    def test_release_credential_is_confined_to_final_publication(self):
        text = self._text()
        self.assertEqual(text.count("secrets.DH_RELEASE_TOKEN"), 1)
        publish = text.split("      - name: Publish product releases", 1)[1]
        publish, verify = publish.split("      - name: Verify published releases", 1)
        self.assertIn("secrets.DH_RELEASE_TOKEN", publish)
        self.assertIn('GH_TOKEN:?DH_RELEASE_TOKEN', publish)
        self.assertIn('--target "$source_sha"', publish)
        self.assertIn("github.token", verify)


if __name__ == "__main__":
    unittest.main()
