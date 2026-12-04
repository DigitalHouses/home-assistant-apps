#!/usr/bin/env bash
# Product-scoped DEV gate. Each suite uses its own process and temporary state.
set -euo pipefail
cd "$(dirname "$0")/.."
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
sys.exit(not (result.wasSuccessful() and result.testsRun and not result.skipped))
PY
}

status=0
pids=()
wait_batch() {
    for pid in "${pids[@]}"; do
        wait "$pid" || status=1
    done
    pids=()
}

for suite in test_notification_core test_notifications test_notification_viewer test_telemetry browser; do
    if [[ "$suite" == browser ]]; then
        node tests/notification_browser_test.cjs &
    else
        run_python "$suite" &
    fi
    pids+=("$!")
    if (( ${#pids[@]} >= workers )); then
        wait_batch
    fi
done
wait_batch
exit "$status"
