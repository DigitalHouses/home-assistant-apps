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
bash -n scripts/create_storage_ssh_user.sh
python3 -m compileall -q rootfs/app tests
python3 - <<'TEST'
import sys
import unittest

required = {
    'test_package_contract.PackageContractTests.test_canonical_package_and_migration_only_options',
    'test_package_contract.PackageContractTests.test_required_runtime_and_regression_resources',
    'test_package_contract.PackageContractTests.test_delivered_help_has_no_private_site_dependencies',
    'test_package_contract.PackageContractTests.test_retired_bridge_runtime_is_not_reintroduced',
    'test_discovery.CanonicalDiscoveryTests.test_canonical_identity_and_common_diagnostics',
    'test_discovery.CanonicalDiscoveryTests.test_all_active_entity_ids_and_event_contract',
    'test_discovery.CanonicalDiscoveryTests.test_graph_sensors_remain_scalar',
    'test_discovery.CanonicalDiscoveryTests.test_canonical_unique_ids_do_not_collide',
    'test_discovery.CanonicalDiscoveryTests.test_event_and_control_topics_are_canonical',
    'test_discovery.StorageAndRankingTests.test_record_ui_sensors_are_scalar_k_values',
    'test_discovery.StorageAndRankingTests.test_ranking_topics_are_not_main_state_topic',
    'test_discovery.LegacyBridgeDiscoveryTests.test_legacy_device_topics_entities_and_unique_ids_are_stable',
    'test_launcher.LauncherTests.test_required_release_version_and_supervisor_timezone',
    'test_launcher.LauncherTests.test_mysql_supervisor_lookup_is_only_used_when_needed',
    'test_manual_refresh.ManualRefreshTests.test_cleanup_release_does_not_subscribe_legacy_topics',
    'test_manual_refresh.ManualRefreshTests.test_cleanup_clears_retained_legacy_topics_before_marker',
    'test_manual_refresh.ManualRefreshTests.test_cleanup_ack_failure_does_not_commit_and_retries',
    'test_manual_refresh.ManualRefreshTests.test_start_checks_cleanup_state_and_rejects_missing_version',
    'test_identity_migration.IdentityMigrationStateTests.test_completed_cleanup_never_reenables_legacy_on_rollback',
    'test_consent.ConsentTests.test_disabled_stops_before_connectors_and_telemetry',
    'test_consent.ConsentTests.test_configuration_contract_default_and_translations',
    'test_contracts.RuntimeContractTests.test_release_version_is_required_and_semver',
    'test_telemetry.TelemetryTests.test_canonical_adapter_and_protocol',
    'test_telemetry.TelemetryTests.test_old_identity_preserved_until_ack_and_retry',
    'test_dh_sync_resources_standard.RecorderDHSynchronizationStandardTests.test_canonical_standalone_ru_view_is_automatically_discoverable',
    'test_sqlite.SQLiteTests.test_wal_live_metrics_and_no_write',
    'test_sqlite.SQLiteTests.test_migration_preserves_user_values_and_threshold',
    'test_storage.StoragePathResolutionTests.test_permission_denied_from_database_falls_back_to_ssh_detection',
    'test_storage.ParamikoShutdownTests.test_ssh_command_closes_all_paramiko_streams',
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
