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
    grep -q '^RUN CGO_ENABLED=1 go build ' "$recipe/Dockerfile"
    sed -i '/^RUN CGO_ENABLED=1 go build /a\
RUN apk add --no-cache python3 py3-yaml\
COPY rootfs/app/monitoring.py ./rootfs/app/monitoring.py\
ARG DH_TEST_RUN\
RUN --network=none test -n "$DH_TEST_RUN" \&\& CGO_ENABLED=1 go test -count=1 -v ./...' "$recipe/Dockerfile"
    cat >> "$recipe/Dockerfile" <<'DOCKER'
RUN apk add --no-cache nodejs icu-data-full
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
    'test_package_contract.PackageContractTests.test_package_policy',
    'test_package_contract.PackageContractTests.test_future_versions_keep_current_contract',
    'test_package_contract.PackageContractTests.test_future_versions_cannot_relax_privileges_or_consent',
    'test_package_contract.PackageContractTests.test_schema_translations',
    'test_package_contract.PackageContractTests.test_required_resources',
    'test_package_contract.PackageContractTests.test_catalog_artwork',
    'test_telemetry.TestTelemetry.test_launcher_refusal_starts_nothing_and_acceptance_reuses_workers',
    'test_telemetry.TestTelemetry.test_launcher_and_consent_contract_preserved',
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
for suite in ui_export ui_presence ui_presence_refresh ui_sort ui_table; do
    test -f "tests/$suite.test.cjs"
done
node --test tests/ui_*.test.cjs
echo DH_PRODUCT_GATE_PASS
