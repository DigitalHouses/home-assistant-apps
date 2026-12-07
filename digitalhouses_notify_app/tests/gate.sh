#!/usr/bin/env bash
# Product-scoped DEV gate. Each suite uses its own process and temporary state.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ${1:-} != --inside-build ]]; then
    [[ $# -le 1 ]] || exit 2
    base=${1:-}
    if [[ -z "$base" ]]; then
        base=sha256:$(skopeo inspect --raw docker://ghcr.io/home-assistant/base:latest | sha256sum | cut -d' ' -f1)
    fi
    [[ "$base" =~ ^sha256:[a-f0-9]{64}$ ]]
    recipe=$(mktemp -d)
    trap 'rm -rf "$recipe"' EXIT
    cat > "$recipe/Dockerfile" <<EOF
FROM ghcr.io/home-assistant/base@$base AS python-test-deps
EOF
    cat >> "$recipe/Dockerfile" <<'EOF'
RUN apk add --no-cache python3 py3-pip tzdata ca-certificates git jq py3-yaml
COPY requirements.txt /tmp/notify-requirements.txt
RUN python3 -m pip install --no-cache-dir --break-system-packages -r /tmp/notify-requirements.txt websockets==15.0.1 \
    && python3 -m pip check
FROM python-test-deps AS browser-test-deps
RUN apk add --no-cache chromium nodejs npm
RUN npm install --prefix /opt/notify-browser --no-audit --no-fund playwright-core@1.51.1
FROM browser-test-deps AS test
ENV CHROMIUM_PATH=/usr/bin/chromium NODE_PATH=/opt/notify-browser/node_modules
COPY . /test
WORKDIR /test
ARG DH_TEST_RUN
ARG DH_TEST_WORKERS
RUN --network=none bash tests/gate.sh --inside-build
EOF
    timeout 900 buildctl build --frontend dockerfile.v0 --local context="$PWD" \
        --local dockerfile="$recipe" --opt platform=linux/amd64 --progress plain \
        --opt "build-arg:DH_TEST_RUN=$(cat /proc/sys/kernel/random/uuid)" \
        --opt "build-arg:DH_TEST_WORKERS=${DH_TEST_WORKERS:-2}"
    echo DH_PRODUCT_GATE_PASS
    exit
fi
playwright=$(node -p 'require("playwright-core/package.json").version')
printf 'TOOLCHAIN %s | Node %s | npm %s | playwright-core %s | %s\n' \
    "$(chromium --version)" "$(node --version)" "$(npm --version)" "$playwright" "$(python3 --version)"
[[ "$playwright" = 1.51.1 ]]
python3 -c 'import websocket, websockets; print("TOOLCHAIN websocket-client", websocket.__version__, "websockets", websockets.__version__); assert websocket.__version__ == "1.8.0" and websockets.__version__ == "15.0.1"'
python3 -c 'from websockets.sync.server import serve'
export PYTHONPATH="$PWD/rootfs/app:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
workers=${DH_TEST_WORKERS:-2}
[[ "$workers" =~ ^[1-4]$ ]] || { echo 'DH_TEST_WORKERS must be 1..4' >&2; exit 2; }
bash -n rootfs/run.sh
node --check rootfs/app/notify-ui.js
node --check tests/notification_browser_test.cjs
python3 tests/check_pins.py

run_python() {
    python3 - "$1" <<'PY'
import sys
import unittest

suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not (result.wasSuccessful() and result.testsRun and not result.skipped
              and not result.expectedFailures))
PY
}

# Give the longest suite its own worker. The remaining workers run independent
# Python suites in separate processes, without waiting for Chromium to finish.
suites=(test_notifications test_notification_core test_notification_viewer test_telemetry test_package_contract)
run_lane() {
    local i result=0
    for ((i=$1; i<${#suites[@]}; i+=$2)); do
        time run_python "${suites[i]}" || result=1
    done
    return "$result"
}

status=0
if (( workers == 1 )); then
    time timeout 90 node tests/notification_browser_test.cjs || status=1
    run_lane 0 1 || status=1
else
    time timeout 90 node tests/notification_browser_test.cjs &
    pids=("$!")
    for ((lane=0; lane<workers-1; lane++)); do
        run_lane "$lane" "$((workers-1))" &
        pids+=("$!")
    done
    for pid in "${pids[@]}"; do wait "$pid" || status=1; done
fi
test "$status" = 0
echo "NOTIFY_GATE_PASS workers=$workers"
echo DH_PRODUCT_GATE_PASS
