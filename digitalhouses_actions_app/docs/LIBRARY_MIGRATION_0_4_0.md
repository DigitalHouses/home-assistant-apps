# DH Actions 0.4.0 — library migration (work in progress)

Baseline: Actions 0.3.18, repository commit 6d58b435. This branch is not a release candidate.

## Implemented on DEV

- Sync 1.1.0: shared retained announcement, existing MQTT client and topic.
- HA 1.1.0: shared Core API and WebSocket helpers, existing domain authorization and subscription owner.
- Runtime 1.2.0: shared Operations/AppLifecycle; native HAOS updates, explicit restart endpoint; removed own update discovery.
- Telemetry 1.1.0: Protocol 2 / Policy 3, existing state file and worker, no deletion MQTT command. Activation requires the existing consent switch; delivery errors do not stop an activated runtime.
- UI 0.7.0: exact upstream assets pinned; existing screens not yet converted to Workbench.

## Release blockers

- Journal 2.1.0: current action log is also the mutable delivery/confirmation and pending-command interlock, not merely a diagnostic journal. Preserve action state and command safety; design a compatible event projection and migrate history without overwriting the existing SQLite database or introducing a duplicate diagnostic polling loop.
- Workbench: common shell, persistent explorer, editor, action bar, settings and native restart/refresh integration; verify draft preservation, localization, themes and responsive UI.
- Confirm Policy 3 acceptance migration before enabling v2 reporting for an upgraded installation. Existing false consent disables startup under the new activation gate; an existing true setting alone is not proof of acceptance of new terms.
- Verify HA timezone authority/cache and obsolete update discovery cleanup in HAOS.
- Browser suites require a working Chrome executable. Python and JS checks passed; full repository validator blocked by missing paho dependency in System Globals tests.
- Run integration and live HOME acceptance before release. No HOME/CORE changes or real telemetry transmission have been made by this migration.

## Verification

Final Actions Python regression suite: 345 passed. Python compile and JS syntax checks passed. No version bump, tag, merge or deployment.
