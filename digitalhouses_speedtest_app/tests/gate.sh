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
    printf 'FROM ghcr.io/home-assistant/base@%s\n' "$base" > "$recipe/Dockerfile"
    cat >> "$recipe/Dockerfile" <<'DOCKER'
RUN apk add --no-cache python3 py3-yaml tzdata
COPY . /test
WORKDIR /test
ENV PYTHONPATH=/test/rootfs/app:/test/tests PYTHONDONTWRITEBYTECODE=1
ARG DH_TEST_RUN
RUN --network=none test -n "$DH_TEST_RUN" && bash tests/gate.sh --inside-build
DOCKER
    timeout 900 buildctl build --frontend dockerfile.v0 --local context="$PWD" \
        --local dockerfile="$recipe" --opt platform=linux/amd64 \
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
    'test_package_contract.PackageContractTests.test_required_resources_and_configuration',
    'test_package_contract.PackageContractTests.test_legacy_manual_resources_retired',
    'test_discovery.DiscoveryTests.test_device_identifier_is_unchanged',
    'test_discovery.DiscoveryTests.test_all_legacy_unique_ids_and_entity_ids_are_unchanged',
    'test_discovery.DiscoveryTests.test_new_components_keep_canonical_entity_ids',
    'test_discovery.DiscoveryTests.test_periodic_interval_number_has_expected_contract',
    'test_discovery.DiscoveryTests.test_recent_results_is_diagnostic_sensor',
    'test_discovery.DiscoveryTests.test_monthly_outages_sensor_contract',
    'test_runtime.RuntimePackageContractTests.test_actual_persistence_paths_and_identity',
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
