#!/usr/bin/env bash
# Product-native acceptance; dependencies prepared in disposable BuildKit stages.
set -euo pipefail
caller=$PWD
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
    product=digitalhouses_sync_app
    registry=digitalhouses-stats/digitalhouses_stats/product_registry.json
    # A direct checkout uses only its own registry. The common release
    # runner invokes this extracted product from the exact candidate root.
    # Bind that archived product to the caller's immutable Git tree before
    # consuming any sibling metadata; never fall back from a checkout.
    if source_root=$(git -C "$PWD" rev-parse --show-toplevel 2>/dev/null); then
        test "$(realpath "$source_root/$product")" = "$PWD"
    else
        source_root=$(git -C "$caller" rev-parse --show-toplevel)
        test "$(realpath "$caller")" = "$source_root"
        mkdir "$recipe/expected"
        git -C "$source_root" archive HEAD "$product" | tar -x -C "$recipe/expected"
        diff -qr "$recipe/expected/$product" "$PWD"
    fi
    test -f "$source_root/$registry"
    git -C "$source_root" show "HEAD:$registry" > "$recipe/registry.json"
    cmp "$recipe/registry.json" "$source_root/$registry"
    echo "SYNC_REGISTRY_REVISION=$(git -C "$source_root" rev-parse HEAD)"
    mkdir "$recipe/context"
    cp -a . "$recipe/context/"
    cp "$recipe/registry.json" "$recipe/context/.dh-test-registry.json"
    sed "s|^FROM ghcr.io/home-assistant/base:latest$|FROM ghcr.io/home-assistant/base@$base|" Dockerfile > "$recipe/Dockerfile"
    cat >> "$recipe/Dockerfile" <<'DOCKER'
RUN apk add --no-cache chromium nodejs npm icu-data-full
RUN npm install --prefix /opt/sync-browser --no-audit --no-fund playwright-core@1.51.1
ENV NODE_PATH=/opt/sync-browser/node_modules DH_PLAYWRIGHT_MODULE=playwright-core DH_CHROMIUM_PATH=/usr/bin/chromium
COPY . /test
WORKDIR /test
ENV PYTHONPATH=/test/rootfs/app:/test/tests PYTHONDONTWRITEBYTECODE=1
ARG DH_TEST_RUN
RUN test -n "$DH_TEST_RUN" && python3 -c 'from sync_engine import RESOURCES, _source, _validate_source; [(r.target, _validate_source(r, _source(r))) for r in RESOURCES]; print("PINNED_RESOURCES_PASS")'
RUN --network=none test -n "$DH_TEST_RUN" && bash tests/gate.sh --inside-build
DOCKER
    timeout 900 buildctl build --frontend dockerfile.v0 --local context="$recipe/context" \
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
    'test_package_contract.PackageContractTests.test_required_resources',
    'test_package_contract.PackageContractTests.test_supervisor_policy',
    'test_package_contract.PackageContractTests.test_telemetry_pin_integrity',
    'test_package_contract.PackageContractTests.test_configuration_translations',
    'test_package_contract.PackageContractTests.test_registry_release_contract',
    'test_telemetry.TelemetryTests.test_pinned_protocol_and_existing_state',
    'test_git_source.GitTransportTests.test_one_clone_for_multiple_products_and_snapshot_sha',
    'test_sync_engine.SyncEngineTests.test_confirmed_apply_and_rollback_no_other_files',
    'test_discovery_contract.SourceOwnershipTests.test_other_owners_and_ambiguous_urls_are_not_admitted',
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
browser_log=$(mktemp)
trap 'rm -f "$browser_log"' EXIT
timeout 120 node --test --test-reporter=tap tests/test_ingress_tree.cjs | tee "$browser_log"
awk '
    /^# tests / { tests=$3; seen_tests++ }
    /^# pass / { passed=$3; seen_pass++ }
    /^# fail / { failed=$3; seen_fail++ }
    /^# skipped / { skipped=$3; seen_skip++ }
    /^# todo / { todo=$3; seen_todo++ }
    END { exit !(seen_tests==1 && seen_pass==1 && seen_fail==1 &&
                 seen_skip==1 && seen_todo==1 && tests>0 &&
                 passed==tests && failed==0 && skipped==0 && todo==0) }
' "$browser_log"
echo DH_PRODUCT_GATE_PASS
