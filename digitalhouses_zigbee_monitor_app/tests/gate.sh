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
RUN apk add --no-cache py3-yaml py3-jinja2 nodejs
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
    'test_autodiscovery.DiscoveryTests.test_retained_devices_are_authoritative_discovery_fallback',
    'test_autodiscovery.DiscoveryTests.test_rogue_or_unvalidated_topics_do_not_create_network',
    'test_autodiscovery.ServiceDiscoveryTests.test_automatically_find_two_networks_and_keep_device_history',
    'test_haos_contract.PackageTests.test_consent_is_mandatory_before_runtime',
    'test_haos_contract.PackageTests.test_package_identity_and_immutable_image',
    'test_haos_contract.PackageTests.test_store_images_have_valid_geometry',
    'test_haos_contract.TelemetryTests.test_deletion_rotates_installation_id_and_token',
    'test_haos_contract.TelemetryTests.test_policy_v2_payload_only_allowed_fields',
    'test_package_contract.PackageContractTests.test_config_translation_contract',
    'test_package_contract.PackageContractTests.test_required_product_resources',
    'test_service.ServiceTests.test_discovery_history_sensors_have_no_dynamic_attributes',
    'test_service.ServiceTests.test_failed_sqlite_commit_preserves_counters_for_retry',
    'test_service.ServiceTests.test_reconnect_does_not_reuse_cached_state',
    'test_zigbee_monitor_ui_design.ZigbeeMonitorUiDesignTests.test_recorder_is_bounded_to_recorder_safe_history_metrics',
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
