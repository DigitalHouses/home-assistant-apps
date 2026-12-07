#!/usr/bin/env bash
# System Globals product-local gate, with isolated Python/Chromium dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."
base=${1:-}
[[ "$base" =~ ^sha256:[a-f0-9]{64}$ ]]
recipe=$(mktemp -d)
trap 'rm -rf "$recipe"' EXIT
sed "s|^FROM ghcr.io/home-assistant/base:latest$|FROM ghcr.io/home-assistant/base@$base|" Dockerfile > "$recipe/Dockerfile"
cat >> "$recipe/Dockerfile" <<'DOCKER'
RUN apk add --no-cache mosquitto py3-yaml py3-websockets py3-pytest py3-pytest-xdist chromium nodejs npm
RUN npm install --prefix /tmp/browser --no-audit --no-fund playwright-core@1.51.1 && ln -s playwright-core /tmp/browser/node_modules/playwright
COPY . /tmp/dh-test
WORKDIR /tmp/dh-test
ARG DH_TEST_RUN
ARG DH_TEST_WORKERS
ENV PYTHONPATH=/app DH_TEST_MOSQUITTO=/usr/sbin/mosquitto CHROMIUM_PATH=/usr/bin/chromium NODE_PATH=/tmp/browser/node_modules
RUN --network=none test -n "$DH_TEST_RUN" && bash -n rootfs/run.sh && python3 -c "import websockets.sync.server" && node -p 'require("playwright-core/package.json").version' && ({ python3 -m pytest -q -p no:cacheprovider tests/test_package_contract.py::PackageContractTests::test_canonical_identity_and_access_policy tests/test_package_contract.py::PackageContractTests::test_required_product_files tests/test_package_contract.py::PackageContractTests::test_telemetry_lock tests/test_package_contract.py::PackageContractTests::test_config_translations_and_canonical_view && python3 -m pytest -q -p no:cacheprovider -n "$DH_TEST_WORKERS" --durations=5 --ignore=tests/test_package_contract.py tests; } > /tmp/pytest.log || { cat /tmp/pytest.log; exit 1; }) && cat /tmp/pytest.log && ! grep -Eq '[0-9]+ (skipped|xfailed|xpassed)' /tmp/pytest.log
RUN --network=none test -n "$DH_TEST_RUN" && for suite in journal_browser_test primitives_browser_test management_browser_test theme_restart_browser_test; do echo "BROWSER $suite"; timeout 120 node "tests/$suite.cjs" || exit 1; done
DOCKER
timeout 900 buildctl build --frontend dockerfile.v0 --local context="$PWD" --local dockerfile="$recipe" --opt platform=linux/amd64 --opt build-arg:BUILD_ARCH=amd64 --opt "build-arg:DH_TEST_RUN=$(cat /proc/sys/kernel/random/uuid)" --opt "build-arg:DH_TEST_WORKERS=${DH_TEST_WORKERS:-2}" --progress plain
echo DH_PRODUCT_GATE_PASS
