#!/usr/bin/env bash
# Native agent gate. Exact read-only sibling references remain in this checkout.
set -euo pipefail
[[ $# = 0 ]]
cd "$(dirname "$0")/.."
product=$PWD
repo=$(dirname "$product")
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir "$scratch/home" "$scratch/tmp"
python3 -m venv "$scratch/venv"
py=$scratch/venv/bin/python
"$py" -m pip install --disable-pip-version-check -r tests/requirements.txt
"$py" -m pip check
export PYTHONPYCACHEPREFIX="$scratch/pycache"
bash -n install.sh
"$py" -m compileall -q app tests
env -i PATH="$scratch/venv/bin:/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$product:$product/tests" "$py" - <<'TEST'
import sys
import unittest

required = {
    "test_package_contract.PackageContractTests.test_required_product_files",
    "test_package_contract.PackageContractTests.test_standalone_view_and_package",
    "test_pbs_agent.PBSAgentTests.test_mqtt_connect_disconnect_updates_status_immediately",
    "test_telemetry.PBSTelemetryTests.test_canonical_minimal_payload_and_persistent_identity",
    "test_telemetry.PBSTelemetryTests.test_native_single_switch_and_invalid_config",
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
TMPDIR="$scratch/tmp" python3 "$repo/scripts/verify_agent_units.py" "$product"
echo DH_PRODUCT_GATE_PASS
