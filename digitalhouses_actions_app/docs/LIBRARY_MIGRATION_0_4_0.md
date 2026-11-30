# DH Actions 0.4.0 — library migration (work in progress)

Baseline: Actions 0.3.18, repository commit 6d58b435. This branch is not a release candidate.

## Implemented on DEV

- Sync 1.1.0: shared retained announcement, existing MQTT client and topic.
- HA 1.1.0: shared Core API and WebSocket helpers, existing domain authorization and subscription owner.
- Runtime 1.2.0: shared Operations/AppLifecycle; native HAOS updates, explicit restart endpoint; removed own update discovery.
- Telemetry 1.1.0: Protocol 2 / Policy 3, existing state file and worker, no deletion MQTT command. Activation requires the existing consent switch; delivery errors do not stop an activated runtime.
- UI 0.7.0: exact upstream assets pinned; shared Header, Workbench, Explorer, Editor Area, Breadcrumbs, Action Bar and App Management integrated. Existing product forms and domain behavior retained.
- Journal 2.1.0: append-only diagnostic LOG in /data/journal.sqlite3; existing action ledger and /data/actions_log.sqlite3 retained. Diagnostic clear never clears the action ledger. Existing live action polling remains unchanged in cadence; diagnostic LOG is a separate page. HA-authoritative timezone uses the shared cache.

## Release blockers

- Confirm Policy 3 acceptance migration before enabling v2 reporting for an upgraded installation. Existing false consent disables startup under the new activation gate; an existing true setting alone is not proof of acceptance of new terms.
- Verify HA timezone authority/cache and obsolete update discovery cleanup in HAOS.
- Full repository validator was blocked by missing paho dependency in System Globals tests (previous DEV run).
- Run integration and live HOME acceptance before release. No HOME/CORE changes or real telemetry transmission have been made by this migration.

## Verification

Actions Python regression suite: 349 passed. Chromium 158: Tree/Workbench and Entity Picker browser scenarios passed, including draft guard, resize, persistence, live updates, mobile and theme changes. Browser installed in a temporary DEV directory with extracted runtime dependencies; no system package installation. No version bump, tag, merge or deployment.
