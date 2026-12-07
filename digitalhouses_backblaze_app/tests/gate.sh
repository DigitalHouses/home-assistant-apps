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
    'test_package_contract.PackageContractTests.test_catalog_policy',
    'test_package_contract.PackageContractTests.test_availability_and_refresh_publication',
    'test_discovery.DiscoveryTests.test_canonical_topics_and_entities',
    'test_discovery.DiscoveryTests.test_persistent_discovery_locations',
    'test_discovery.DiscoveryTests.test_common_entities_and_runtime_diagnostics',
    'test_discovery.DiscoveryTests.test_bucket_entities_are_dynamic_and_named',
    'test_discovery.DiscoveryTests.test_data_entities_use_source_availability_gates',
    'test_discovery.DiscoveryTests.test_dynamic_manifest_survives_restart_and_removes_missing_bucket',
    'test_discovery.DiscoveryTests.test_support_url_uses_canonical_repository_directory',
    'test_release_contract_011.ReleaseContract011Tests.test_release_version_has_no_synthetic_runtime_fallback',
    'test_release_contract_011.ReleaseContract011Tests.test_discovery_manifest_is_persistent_and_transactional',
    'test_release_contract_012.ReleaseContract012Tests.test_storage_tree_is_one_entity_built_from_existing_scan',
    'test_release_contract_012.ReleaseContract012Tests.test_manual_refresh_uses_canonical_operation_state',
    'test_ha_examples.HomeAssistantExamplesTests.test_recorder_package_is_narrow',
    'test_ha_examples.HomeAssistantExamplesTests.test_dashboard_uses_daily_total_used_bar_chart',
    'test_telemetry.TelemetryTests.test_enabled_heartbeat_uses_protocol_v1_payload',
    'test_telemetry.TelemetryTests.test_authenticated_delete_uses_same_identity',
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
