#!/usr/bin/env bash
# Product-native acceptance; dependencies prepared in disposable BuildKit stages.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} != --inside-build ]]; then
    [[ $# -le 1 ]]
    base=${1:-}
    if [[ -z "$base" ]]; then
        base=sha256:$(skopeo inspect --raw docker://ghcr.io/home-assistant/base:latest | sha256sum | cut -d' ' -f1)
    fi
    [[ "$base" =~ ^sha256:[a-f0-9]{64}$ ]]
    recipe=$(mktemp -d)
    trap 'rm -rf "$recipe"' EXIT
    sed "s|^FROM ghcr.io/home-assistant/base:latest$|FROM ghcr.io/home-assistant/base@$base|" Dockerfile > "$recipe/Dockerfile"
    cat >> "$recipe/Dockerfile" <<'DOCKER'
RUN apk add --no-cache py3-yaml
COPY . /test
WORKDIR /test
ENV PYTHONPATH=/test/rootfs/app:/test/tests PYTHONDONTWRITEBYTECODE=1
ARG DH_TEST_RUN
RUN --network=none test -n "$DH_TEST_RUN" && bash tests/gate.sh --inside-build
DOCKER
    timeout 900 buildctl build --frontend dockerfile.v0 --local context="$PWD" \
        --local dockerfile="$recipe" --opt platform=linux/amd64 --opt build-arg:BUILD_ARCH=amd64 \
        --opt "build-arg:DH_TEST_RUN=$(cat /proc/sys/kernel/random/uuid)" --progress plain
    echo DH_PRODUCT_GATE_PASS
    exit
fi
bash -n rootfs/run.sh
python3 -m compileall -q rootfs/app tests
python3 - <<'TEST'
import sys
import unittest

required = {
    'test_package_contract.PackageContractTests.test_supervisor_package_and_recovery_safety',
    'test_package_contract.PackageContractTests.test_nested_schema_translations',
    'test_package_contract.PackageContractTests.test_required_dependency_and_regression_resources',
    'test_consent.ConsentTests.test_false_stops_before_loading_state_or_creating_clients',
    'test_consent.ConsentTests.test_true_enters_normal_runtime',
    'test_discovery.DiscoveryTests.test_canonical_identity_and_runtime_diagnostics',
    'test_discovery.DiscoveryTests.test_connectivity_is_unavailable_until_observed',
    'test_discovery.DiscoveryTests.test_legacy_internet_status_alias_matches_canonical_state',
    'test_discovery.DiscoveryTests.test_compact_control_entities',
    'test_discovery.DiscoveryTests.test_legacy_telemetry_delete_button_is_removed',
    'test_recovery.RecoveryPolicyTests.test_script_recovery_is_rejected_without_service_calls',
    'test_recovery.RecoveryPolicyTests.test_switch_restore_is_attempted_when_turn_off_errors',
    'test_recovery.RecoveryPolicyTests.test_switch_is_restored_when_stop_arrives',
    'test_connectivity.ConnectivityTests.test_ping_execution_error_is_not_reported_as_down',
    'test_connectivity.ConnectivityTests.test_ping_process_timeout_is_not_reported_as_down',
    'test_control.ControlTests.test_stable_version',
    'test_control.ControlTests.test_latest_release_ignores_other_products_and_unpublished_releases',
    'test_control.ControlTests.test_release_checker_reports_available_and_error',
    'test_control.ControlTests.test_app_card_runs_and_finishes_operation',
    'test_state.OutageTests.test_corrupted_existing_outage_state_fails_loudly',
    'test_contracts.MachineEventContractTests.test_all_supported_event_shapes_are_valid',
    'test_telemetry.TelemetryTests.test_canonical_adapter_and_protocol_endpoint',
    'test_telemetry.TelemetryTests.test_fresh_reinstall_and_restart',
    'test_dh_sync.DhSyncTests.test_publish_on_every_successful_mqtt_connection',
    'test_presentation.PresentationTests.test_delivered_yaml_shapes',
    'test_presentation.PresentationTests.test_canonical_resources_reference_only_discovered_entities',
    'test_presentation.PresentationTests.test_compact_ru_control_card_uses_runtime_and_supervisor_controls',
    'test_runtime_contract.RuntimeContractTests.test_version_is_required_at_python_and_shell_entrypoints',
    'test_runtime_contract.RuntimeContractTests.test_probe_failure_is_unknown_without_incident_or_recovery',
    'test_runtime_contract.RuntimeContractTests.test_state_payload_reports_observation_and_event_producer_validates',
    'test_runtime_contract.RuntimeContractTests.test_contract_data_error_is_visible_and_legacy_delete_command_absent',
}
suite = unittest.defaultTestLoader.discover("tests")

def cases(group):
    for child in group:
        if isinstance(child, unittest.TestSuite):
            yield from cases(child)
        else:
            yield child.id()

missing = required - set(cases(suite))
if missing:
    raise SystemExit(f"Mandatory tests not collected: {sorted(missing)}")
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not (result.wasSuccessful() and result.testsRun and not result.skipped
              and not result.expectedFailures))
TEST
echo DH_PRODUCT_GATE_PASS
