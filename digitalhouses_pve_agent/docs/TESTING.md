# PVE Agent — test and release gate migration

Status: audit and native runner benchmark, not release acceptance.
Standards: [Development v1.3](https://github.com/DigitalHouses/Ansible-DEV/blob/84655121b0441bbf17528c1120c892fa03b7290f/docs/standards/DEVELOPMENT_STANDARD.md) and [Testing v1.0](https://github.com/DigitalHouses/Ansible-DEV/blob/84655121b0441bbf17528c1120c892fa03b7290f/docs/standards/TESTING_STANDARD.md).
Evidence: DEV1, 2026-12-04, PVE 0.7.1 candidate abb07559850aa303e28c6080ff3de62e8b754baf (PR #859), current main inspected fec133a2727bacbe34c02cc50e1652a807c44959. No product code changed on main since the original PR base in PVE/PBS trees at inspection. Do not reuse this evidence as release authorization.

## Audit mapping

| Existing check / group | Contract / risk | Current or historical invocation | Decision / trigger |
|---|---|---|---|
| tests/test_*.py (208 modules, 1426 collected cases at candidate) | Runtime, hardware inventory, collectors, CLI, MQTT, cache, UPS, shutdown, backup, state, updates, HA contracts and regression | pytest full product suite, old Validate and dev_check.py; measured below | Keep complete suite; no test retirement yet. Parallel trial by file preserves all tests and dependent scenarios inside cases. |
| tests/test_installer*, test_update*, test_uninstall*, test_cli*, test_telemetry_installer_consent | Install/update/rollback/config/consent/CLI safety | Included in full pytest | Keep; review fixture isolation and live install/update acceptance separately. |
| tests/test_ups*, test_shutdown*, test_nut* | NUT communication, shutdown policy, failure/recovery, safe setup and no destructive actions | Included in full pytest | Keep; synthetic cases and mocked transport only on DEV; no live UPS shutdown or disk disconnection. |
| tests/test_dh_sync*, test_dashboard*, test_ha*, test_notification*, test_*discovery* | HA resource and event compatibility, MQTT identity and topics | Included in full pytest | Keep; candidate-specific resource/contract checks, not automatic full Sync runtime tests for unrelated changes. |
| tests/test_telemetry*, tests/test_release_contract*, tests/test_repository_contract | Telemetry protocol, immutable delivery, version and repository assertions | Included in full pytest | Keep; real external telemetry changes additionally require relevant protocol contract validation. |
| Python compilation | Syntax | compileall app/tests (legacy workflow and dev_check.py) | Keep; executed PASS. |
| Installer/uninstaller/Beelink shell syntax | Delivery syntax | bash -n for four scripts (legacy workflow and dev_check.py) | Keep; executed PASS. |
| Linux-agent/common/PVE validators | Product files, VERSION/CHANGELOG, config, service and detailed product contract | scripts/validate_repository.py calls each validator | Reuse existing validators for owning product; direct common/type/PVE calls PASS. Preserve registry and release provenance checks; product scope entrypoint not yet implemented. |
| systemd verification | Actual unit dependency and executable paths | dev_check.py verify_systemd uses bubblewrap and temporary staged paths; historical CI writes temporary expected install paths | Keep safe verification, not live installation. Current DEV1 lacks bwrap; not executed on this run. Do not install into /opt or /usr/local merely for verification. |
| Repository-contract and release-readiness | Shared inputs, provenance and exact version/tag | legacy workflow / dev_check.py; superseded orchestration, inspect applicable assertions | Preserve necessary checks. #862 private Journal source and #861 overly broad consumer scope are separate shared migration tasks. No bypass. |
| DH Stats / DH Sync full suites | Actual external contracts when changed | old ci_scope.py selects both for nearly every product change | Conditional only with verified dependency selection; #861. Retain candidate package compatibility and telemetry/schema tests where relevant. |
| Local release | Exact source, protected update/bootstrap, GitHub stable release | old cloud workflow disabled; PVE installer resolves published canonical stable release tags | Migrate product-owned release entrypoint before publishing; not HA image delivery. Verify status on exact tested head, current merge candidate and tag/commit identity; no publication from draft or failed check. |

## Native behavior suite benchmark

Python 3.13.5, pytest 8.4.2, PyYAML 6.0.2, Jinja2 3.1.6, paho-mqtt 2.2.0. Temporary product-only venv; no system package changes. Experimental pytest-xdist 3.8.0 (execnet 2.1.2) is not yet a required dependency. DEV1 reports two available CPUs. Separate sanitized HOME and pytest basetemp for each invocation, no inherited credentials, no production access.

From repository root, existing sequential command:

    PYTHONPATH=digitalhouses_pve_agent python -m pytest -q -p no:cacheprovider digitalhouses_pve_agent/tests --basetemp=<unique-test-dir>

Trial alternative:

    PYTHONPATH=digitalhouses_pve_agent python -m pytest -q -p no:cacheprovider -n 2 --dist loadfile digitalhouses_pve_agent/tests --basetemp=<unique-test-dir>

| Trial | Tests | Wall s | user s | system s |
|---|---:|---:|---:|---:|
| Sequential 1 | 1426 PASS | 12.425 | 5.403 | 0.568 |
| Parallel 2 workers 1 | 1426 PASS | 6.400 | 8.326 | 0.664 |
| Sequential 2 | 1426 PASS | 12.445 | 5.438 | 0.564 |
| Parallel 2 workers 2 | 1426 PASS | 6.392 | 8.274 | 0.719 |

Wall time nearly halves; total DEV test CPU rises, so bounded two-worker trial is promising but not accepted as permanent default until RAM/I/O and concurrent developer contention are measured. These are test execution timings, not cold setup, release time or installed agent load. Slowest observed sequential case: offline MQTT local/UPS startup (3.02s); preserve genuine recovery behavior. No arbitrary timeouts shortened. Parallel runs demonstrate repeat full-suite success, not a proof of every scenario's independence. No reduction in coverage yet.

## Library inventory

LIBRARIES.md is the current dependency identity record; both bundled package files match the Git blob of their exact published release commits: Telemetry 1.1.0 (028471ad65bcabf989640212e0ad17b09ff08b73), Sync 1.1.0 (b6d4f32c9e71f32b07d596de93f1c128760ae370). No higher published stable release found for either on 2026-12-04. Recheck all used libraries and immutable content before final candidate, include actual versions in release record. Storage is not yet a used library and has no stable release; draft PR #11 in dh-app-libraries and issue #10 remain blocked on dedicated test-server acceptance. Do not fetch private source at customer runtime.

## Remaining acceptance

- Complete product test/dependency audit, safe native systemd verification and product-local gate/negative-case rehearsal. Review the existing test grouping and fixture ownership; measure RAM/I/O/CPU and competing workspace load before adopting parallel default. No new dependency in product runtime.
- Verify exact current merge candidate, required shared contracts and stable library releases again before release. Preserve full safety/operational/rollback assertions. Establish and test product-specific Linux release invocation and immutable stable GitHub tag/read-back; no HA OCI workflow for PVE.
- Storage integration and CPU/disk I/O runtime non-regression are independent dedicated hardware gates. No disk disconnection, fault injection or production mutation. This benchmark is not Storage performance acceptance.
