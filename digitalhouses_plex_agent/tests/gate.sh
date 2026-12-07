#!/usr/bin/env bash
# Native agent gate: disposable dependencies and state; no host install/start.
set -euo pipefail
[[ $# = 0 ]]
cd "$(dirname "$0")/.."
product=$PWD
repo=$(dirname "$product")
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir "$scratch/home" "$scratch/tmp"
python3 -m venv "$scratch/venv"
py=$scratch/venv/bin/python
env -i PATH="/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 PIP_CACHE_DIR="$scratch/pip-cache" "$py" -m pip install --disable-pip-version-check -r tests/requirements.txt
env -i PATH="/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 "$py" -m pip check
export PYTHONPYCACHEPREFIX="$scratch/pycache"
for launcher in install.sh install-latest.sh bin/dh-plex-agent; do bash -n "$launcher"; done
"$py" -m compileall -q app tests
"$py" -m py_compile bin/digitalhouses-plex-agent-update-runner
qa() {
    env -i PATH="$scratch/venv/bin:/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$product" "$py" "$@"
}
qa -m pytest -q -p no:cacheprovider --collect-only tests > "$scratch/collection"
required=(
    'tests/test_package_contract.py::PackageContractTests::test_required_release_resources'
    'tests/test_package_contract.py::PackageContractTests::test_example_configuration_defaults'
    'tests/test_discovery.py::DiscoveryTests::test_default_topics'
    'tests/test_discovery.py::DiscoveryTests::test_default_entity_ids'
    'tests/test_discovery_groups_contract.py::test_existing_entities_are_routed_to_semantic_state_groups'
    'tests/test_agent_controls.py::test_discovery_exposes_controls_in_existing_mqtt_device'
    'tests/test_plex_api_discovery.py::PlexApiDiscoveryTests::test_transcoding_ui_sensors_and_recorder_binaries'
    'tests/test_cpu_update_venv_v0817.py::SelfCpuTests::test_discovery_uses_product_availability_not_plex_collector'
    'tests/test_gpu_helper_contract.py::test_main_service_does_not_receive_gpu_privilege'
    'tests/test_gpu_helper_contract.py::test_gpu_helper_isolated_capability_contract'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_has_no_main_default_for_production_source'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_requires_canonical_plex_release_tag_by_default'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_uses_canonical_runtime_identity'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_contains_controlled_legacy_runtime_migration'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_completes_canonical_mqtt_identity_migration'
    'tests/test_release_deployment.py::ReleaseDeploymentContractTests::test_installer_preserves_source_identity_and_configuration'
    'tests/test_installer_plex_api.py::InstallerPlexApiTests::test_local_admin_token_is_copied_to_protected_config_file'
    'tests/test_installer_plex_api.py::InstallerPlexApiTests::test_installer_removes_legacy_systemd_credential_dropin'
    'tests/test_latest_installer.py::LatestBootstrapTests::test_only_latest_stable_published_plex_release_selected'
    'tests/test_latest_installer.py::LatestBootstrapTests::test_shell_bootstrap_runs_installer_from_selected_tag'
    'tests/test_latest_installer.py::LatestBootstrapTests::test_no_stable_plex_release_fails_closed'
    'tests/test_update_runner.py::test_root_updater_requires_matching_published_stable_release'
    'tests/test_update_runner.py::test_transactional_rollback_restores_application_and_config'
    'tests/test_install_unattended.py::UnattendedInstallTests::test_commit_preserves_existing_mode_checks_sha_and_is_idempotent'
    'tests/test_main_telemetry_gate.py::TelemetryStartupGateTests::test_explicit_false_exits_without_initializing_runtime_or_telemetry'
)
for node in "${required[@]}"; do
    grep -Fxq "$node" "$scratch/collection" || { echo "Mandatory test missing: $node" >&2; exit 1; }
done
qa -m pytest -q -p no:cacheprovider --junitxml="$scratch/results.xml" tests
qa -c 'import sys, xml.etree.ElementTree as ET; root=ET.parse(sys.argv[1]); cases=list(root.iter("testcase")); assert cases and all(not list(c.iter("skipped")) for c in cases), "Missing or skipped tests"' "$scratch/results.xml"
TMPDIR="$scratch/tmp" "$py" "$repo/scripts/verify_agent_units.py" "$product"
echo DH_PRODUCT_GATE_PASS
