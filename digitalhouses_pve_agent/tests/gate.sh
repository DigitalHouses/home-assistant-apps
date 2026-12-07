#!/usr/bin/env bash
# Product-local gate. Shared tooling dependency: scripts/verify_agent_units.py
# and its validators/common.py, from the same exact repository revision.
set -euo pipefail
[[ $# = 0 ]]
cd "$(dirname "$0")/.."
product=$PWD
verify="$(dirname "$product")/scripts/verify_agent_units.py"
[[ -f "$verify" ]]
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
mkdir "$scratch/home" "$scratch/tmp"
cache=${PIP_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/pip}
run=(env -i PATH="/usr/local/bin:/usr/bin:/bin" HOME="$scratch/home" TMPDIR="$scratch/tmp" LANG=C.UTF-8 TZ=UTC PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$product" PYTHONPYCACHEPREFIX="$scratch/pycache")
"${run[@]}" python3 -m venv "$scratch/venv"
py=$scratch/venv/bin/python
"${run[@]}" PIP_CACHE_DIR="$cache" "$py" -m pip install --disable-pip-version-check -r tests/requirements.txt
"${run[@]}" "$py" -m pip check
for launcher in install.sh uninstall.sh hardware/beelink/install.sh hardware/beelink/uninstall.sh; do
    bash -n "$launcher"
done
"${run[@]}" "$py" -m compileall -q app tests
"${run[@]}" "$py" -m pytest -q -o cache_dir="$scratch/pytest-cache" --junitxml="$scratch/results.xml" tests
# Native pytest returns success for skipped tests; the gate must not.
"${run[@]}" "$py" - "$scratch/results.xml" <<'PY'
import sys
import xml.etree.ElementTree as ET
root = ET.parse(sys.argv[1]).getroot()
suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
assert sum(int(s.get("tests", "0")) for s in suites) > 0, "No tests executed"
assert not any(int(s.get("skipped", "0")) for s in suites), "Tests skipped"
PY
"${run[@]}" "$py" "$verify" "$product"
echo DH_PRODUCT_GATE_PASS
