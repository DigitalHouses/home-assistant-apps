#!/usr/bin/env bash
# Product-local gate. Shared tooling dependency: scripts/verify_agent_units.py
# and its validators/common.py, from the same exact repository revision.
set -euo pipefail
[[ $# = 0 ]]
cd "$(dirname "$0")/.."
product=$PWD
verify="$(dirname "$product")/scripts/verify_agent_units.py"
# Core safety and public contract entrypoints cannot silently disappear while
# unrelated tests still pass. The ordinary suite remains native pytest discovery.
required_tests=(
    tests/test_package_contract.py
    tests/test_telemetry_client.py tests/test_telemetry_installer_consent.py
    tests/test_cli_offline_runtime.py tests/test_main_contract.py
    tests/test_dh_sync_discovery_v1.py tests/test_dh_sync_canonical_resources.py
    tests/test_pve_agent_event_contract.py tests/test_notification_locales.py
    tests/test_ups_control_policy.py tests/test_ups_standard_battery_test.py
    tests/test_ups_safety_contract.py tests/test_ups_policy_discovery.py
    tests/test_ups_policy_mqtt.py tests/test_ups_nut.py tests/test_canonical_ups_discovery.py
    tests/test_ups_policy_service_sandbox.py tests/test_ups_shutdown_executor_v2.py
    tests/test_ups_trigger_runtime_v2.py tests/test_update_worker.py
    tests/test_installer_bootstrap.py tests/test_installer_contract.py
    tests/test_installer_flow.py tests/test_installer_pty.py
    tests/test_cli_installer.py tests/test_beelink_hardware_installer.py
    tests/test_uninstall_cleanup.py tests/test_uninstall_contract.py
    tests/test_uninstall_cleanup_cli.py tests/test_ups_setup_guided.py
    tests/test_ups_canonical_guide.py
    tests/test_pve_ups_dashboard_render.py tests/test_cpu_breakdown.py
    # Critical failure/rollback, data preservation and host safety boundaries.
    tests/test_ups_policy_transaction_v2.py tests/test_ups_policy_reload_executor_v2.py
    tests/test_ups_legacy_timer_v2.py tests/test_ups_policy_preflight.py
    tests/test_ups_command_acl_preflight.py tests/test_ups_policy_helper_ownership.py
    tests/test_ups_shutdown_budget_reader_v2.py tests/test_ups_shutdown_budget_v2.py
    tests/test_ups_trigger_v2.py tests/test_ups_setup_toolkit.py
    tests/test_ups_setup_runtime.py tests/test_nut_auth_probe.py
    tests/test_restart_agent.py tests/test_nut_local_setup.py
    tests/test_migration_mqtt_cleanup.py tests/test_state_store.py
    tests/test_production_v1.py tests/test_guest_smart_visibility_078.py
    tests/test_fan_calibration.py tests/test_auto_update.py tests/test_mqtt_transport.py
)
for required in "$verify" "$(dirname "$verify")/validators/common.py" \
    tests/requirements.txt "${required_tests[@]}"; do
    if [[ ! -s "$required" ]]; then
        echo "DH_PRODUCT_GATE_BLOCKED: missing or empty input $required" >&2
        exit 1
    fi
done
# DEV2 measured 2 workers; never auto-expand to every host core.
workers=${DH_TEST_WORKERS:-2}
case "$workers" in
    1|2) ;;
    *) echo "DH_PRODUCT_GATE_BLOCKED: DH_TEST_WORKERS must be 1 or 2" >&2; exit 1 ;;
esac
if (( $(nproc) < workers )); then workers=1; fi
parallel=()
if [[ "$workers" == 2 ]]; then parallel=(-n 2 --dist=loadfile); fi
echo "PVE_GATE_WORKERS=$workers"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/home" "$scratch/tmp"
cache=${PIP_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/pip}
bootstrap=(env -i PATH="/usr/local/bin:/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 TZ=UTC PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1)
# Bootstrap uses the installed interpreter's stdlib bytecode and pip's native
# download cache only. Product execution gets a fresh, isolated bytecode tree.
run=("${bootstrap[@]}" PYTHONPATH="$product" PYTHONPYCACHEPREFIX="$scratch/pycache")
"${bootstrap[@]}" python3 -m venv "$scratch/venv"
py=$scratch/venv/bin/python
"${bootstrap[@]}" PIP_CONFIG_FILE=/dev/null PIP_CACHE_DIR="$cache" "$py" -m pip install --disable-pip-version-check -r tests/requirements.txt
"${bootstrap[@]}" PIP_CONFIG_FILE=/dev/null "$py" -m pip check
for launcher in install.sh uninstall.sh hardware/beelink/install.sh hardware/beelink/uninstall.sh; do
    bash -n "$launcher"
done
"${run[@]}" "$py" -m compileall -q app tests
"${run[@]}" "$py" -m pytest -q "${parallel[@]}" --durations=12 -o cache_dir="$scratch/pytest-cache" --junitxml="$scratch/results.xml" tests
# Native pytest returns success for skipped tests; the gate must not.
"${run[@]}" "$py" - "$scratch/results.xml" "${required_tests[@]}" <<'PY'
import sys
from pathlib import Path
import xml.etree.ElementTree as ET
root = ET.parse(sys.argv[1]).getroot()
suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
assert sum(int(s.get("tests", "0")) for s in suites) > 0, "No tests executed"
assert not any(int(s.get("skipped", "0")) for s in suites), "Tests skipped"
executed = {part for case in root.iter("testcase")
            for part in case.get("classname", "").split(".")}
missing = {Path(path).stem for path in sys.argv[2:]} - executed
assert not missing, f"Mandatory suites did not execute: {sorted(missing)}"
PY
"${run[@]}" "$py" "$verify" "$product"
echo DH_PRODUCT_GATE_PASS
