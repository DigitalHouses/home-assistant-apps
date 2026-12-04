# Development and release readiness — 0.1.5

The implementation is an experimental candidate. Do not connect to a production
broker while the legacy Night Mode publisher is active. First start is manual to
allow controlled migration; enable Start on boot only after validating the new owner.

## Tests

From the product directory with Python 3.11+ and isolated dependencies:

```sh
python3 -m pip install -r requirements.txt
PYTHONPATH=rootfs/app python3 -m unittest discover -s tests -v
DH_TEST_MOSQUITTO=/path/to/mosquitto PYTHONPATH=rootfs/app python3 -m unittest discover -s tests -v
```

The integration tests launch a dedicated loopback-only Mosquitto, a simulated HA
REST server and Z2M MQTT actor. No production broker or installation is required.
The standalone development entrypoint accepts an explicit host, port and state file:

```sh
python3 rootfs/app/runtime.py --host 127.0.0.1 --port 18883 --state /tmp/system-globals-test/state.json
```

This entrypoint exercises only autonomous Modes and Profiles. The HAOS entrypoint
is rootfs/app/service.py. Both share the same authoritative core. MQTT 5 is
required to preserve the sender's retain flag and reject retained commands.
On reconnect a fresh client is used; missed transient events are not replayed.

## Decisions and limitations

- Day/night profiles store independent CCT and RGB values. HA exposes two text
  controls (kelvin and #RRGGBB), Ingress exposes temperature and RGB picker.
  The owner/admin Views pair each profile setting in two columns using Mushroom.
  The common Package exposes two native template lights as RGB configuration
  controls; the existing text entities remain authoritative. Generic on/off
  commands are intentionally no-ops; clear is an explicit text command. The
  unset color uses a white preview and is identified by the separate Clear RGB
  status. Do not assign these configuration lights to physical lighting groups
  or Electrica targets. If the Package is not loaded, the UI reports the helper
  as unavailable; verify DH Sync package installation and reload template YAML.
  Consumers choose the supported mode per device, not per global profile.
  Storage schemas 1 and 2 migrate to schema 3 automatically, dropping only
  obsolete selectors and display/indicator brightness fields. Restore a
  pre-upgrade backup before downgrading. Ingress uses a color picker with clear action.
- A live non-retained readiness lease is published every 5 s with a 20 s expiry.
  Direct consumers must use this and producer availability, not stale retained on.
  Positive HA evidence requires an actual MQTT probe value observed through the
  read-only HA API. Z2M requires inventory plus a correlated health response.
- HA Lifecycle records only directly observed transitions. API loss alone never
  establishes a clean/unclean shutdown. Exact HA startup/stop and downtime may
  remain unknown. No guessed timestamps or fabricated unexpected-shutdown event.
- No changes to other product code or DH Sync panel composition. The owner View
  must be placed in a non-admin panel by the DH Sync project.
- Full installed HAOS, actual Zigbee2MQTT, UI rendering, real restart and migration
  acceptance remain separate from DEV simulation. Build/publish of the versioned
  OCI image is subject to the normal repository release workflow.
- The repository's telemetry policy requires affirmative activation and has an
  explicit outstanding mandatory public-rollout legal gate. Do not treat this
  technical candidate as confirmation of legal clearance.


## DH Lib UI pilot (0.1.12)

The pinned 0.1.0 CSS/JS are bundled under rootfs/app/dh_lib_ui; hashes and source
commit are in dh-lib-ui.lock.json. UI assets use the existing authorized Ingress
server. HA/MQTT status comes from readiness evidence; Telemetry reports the last
completed heartbeat of this process, not mere consent. DH Sync receipt is
unknown (the existing retained announcement has no acknowledgement contract).
The HA timezone row is read-only; the existing schedule timezone remains an
independent, unchanged setting. Theme is a browser-local preference. DEBUG and
telemetry consent are read-only here (configured through HA App options).
Restart/install actions are omitted because this App does not expose them.
The main workspace and settings are mounted once; Journal/Toast remain independent.
Run the existing Chromium test on DEV; production Ingress/theme validation is
still required before accepting the shared library's pilot.

## DH Lib UI 0.1.2 / Journal 2.0.2 (App 0.1.13)

Status is a separate workspace. RU/EN language selection is shared by the shell,
settings, LOG and Toast; the initial fallback is HA Core language, then English.
Language and theme are browser-local preferences. Active toasts retain their
original messages; changing language never resets their expiry or form drafts.
The MQTT and storage contracts are unchanged. Real HAOS acceptance is pending.

## DH Lib UI 0.1.3 / Journal 2.0.3 (App 0.1.15)

One product-scoped locale and theme controller in the header; no Settings or
managed LOG selectors. Existing browser theme preference migrates to the common
key. HA has no reliable theme mode in the current App API snapshot: Auto uses
CSS prefers-color-scheme, no new HA requests. LOG inherits selected language
and effective theme via its relative link; Toast consumes semantic CSS variables.
No runtime or MQTT changes. Real HAOS pilot acceptance remains pending.

## DH Lib UI 0.5.0 / Page Layout (App 0.1.21)

The immutable library commit and SHA-256 asset hashes are recorded in
`dh-lib-ui.lock.json`. The two assets are copied verbatim. Only the Ingress
presentation changes: Page, Panel, Grid, Stack, Form, Field, Button, Input,
Select, Segmented, Color, Dialog, Alert, Indicator, Metric and shared icon.
Nullable booleans remain native selects; nullable numeric values remain number
inputs (a range input cannot represent unset). Existing common shell, settings,
Status, LOG and Toast remain in place. No Workbench, Explorer, Activity Bar,
extra fetch, timer or runtime dependency. Existing MQTT, HA entities, Sync,
telemetry and persistence are unchanged. Native modal confirmation now uses
the shared dialog and blocks duplicate confirmation while the command is pending.

DEV acceptance: all 53 Python tests passed including loopback Mosquitto; Chromium
journal_browser_test.cjs, theme_restart_browser_test.cjs and
primitives_browser_test.cjs passed. The latter verifies exact nullable patches,
independent saves, black RGB, navigation and live-update draft retention.
Run them from the product directory with the existing isolated Playwright,
Chromium and Python environments.

### Performance comparison (DEV, 2026-11-29)

Run `node tests/primitives_performance.cjs` from the product directory with
Playwright/Chromium configured. For a comparable baseline, extract product
0.1.20 from 29f821e9 and use the same test fixture and benchmark script. Both
runs use 1280x720, three warm-up navigation cycles, two forced GC passes with
50 ms between them, 3.2 s idle and two batches of ten navigation cycles.
One representative sequential run:

| Browser metric | 0.1.20 | 0.1.21 |
|---|---:|---:|
| Warm JS heap, bytes | 2140368 | 2223804 |
| Idle JS heap, bytes | 2152612 | 2236052 |
| After 10 cycles, bytes | 2191768 | 2275036 |
| After 20 cycles, bytes | 2202784 | 2305872 |
| Connected DOM elements | 224 | 256 |
| Chromium nodes | 604 | 621 |
| Event listeners | 58 | 57 |
| Idle main-thread task time, ms / 3.2 s | 7.990 | 9.502 |
| Idle script time, ms / 3.2 s | 0.206 | 0.220 |

The warm heap grows by about 83 KB; retained heap growth across each measured
batch is under the library's 512 KiB Workbench benchmark reference and
node/listener counts remain stable. The small increase in idle task time is
a single measurement, not a demonstrated CPU regression. This is an isolated
Chromium JS heap/main-thread timing comparison, not process RSS or HAOS CPU
utilization. Actual HOME Ingress visual and runtime acceptance remains pending.
No library defects identified by these tests; no library source modifications.

## DH Lib App Management pilot (App 0.1.24)

Pins: DH Lib HA 1.1.0, DH Lib Runtime 1.1.0, DH Lib UI 0.6.0,
Library Standard 1.10.0, commit 11e1a289390fe0b30059e1abae63a4a5e68befc8.
Assets copied verbatim; lock hashes verified. No main Page Layout changes.

Settings embeds mountAppManagement with HA timezone. AppManagement is the
single source of published and native version facts. Ingress dispatches
management checks and explicitly confirmed restart through the existing
owner queue and executor. No new thread, dependency, background poll or
permission. The existing MQTT check button and projections remain; its
legacy check_state reports the GitHub check, while the management panel
reports independent source errors and native availability. Dispatch precedes
MQTT projection. Source failure does not erase the other source's fresh facts.
The owner loop consumes completion even while disconnected. No App-side
deadline abandons a running worker; the shared library owns its bounded
requests. A restart is only requested or unconfirmed, never completed by
HTTP acknowledgement; duplicate requests are fenced. DH Journal records the
request before dispatch, source errors and observed request acknowledgement.
No direct self-update, store reload, Core restart or permission change.
The validated product-bound native route is opened in a new tab; dirty drafts
require confirmation before leaving for HA or dispatching restart.

DEV acceptance: 59 regression tests including real isolated broker and
Ingress check after the broker is stopped. Four Chromium scripts:
journal_browser_test.cjs, theme_restart_browser_test.cjs,
primitives_browser_test.cjs, management_browser_test.cjs.
Native Supervisor GET/POST paths and request/response semantics verified
with an isolated transport fixture; no actual HA restart on DEV/HOME/CORE.
Browser tests check the actual handoff URL using a simulated native page.
Live HA Ingress, native Supervisor role and actual restart remain HOME gates.

### Earlier HOME version check

2026-11-29: exact shared GitHub release selector returned 0.1.23 on DEV
(4.074 s) and in the authorized HOME SSH App (4.156 s). The latter is
not the System Globals container. HOME SSH Supervisor CLI read was rejected
as unauthorized (missing/invalid token); no permissions altered.
The older App's implementation definitely gated check dispatch on MQTT and
aborted operations on MQTT loss, but the historical failure's specific
trigger is not established. Existing old log shows successful checks and
does not identify the later failure. New management fixes the architectural
dependency. If failure recurs, obtain the current App LOG; generic library
source errors do not distinguish HTTP rate limit, DNS, TLS and timeout.
Library feedback: consider sanitized error subcodes (no response/credentials)
and label the published version explicitly GitHub in shared panel.

## App Lifecycle migration (0.1.25)

Library Standard 1.11.0; DH Lib Runtime 1.2.0 and UI 0.7.0 pinned to
ab7e14da895bd1ed98a38a2eefc28029e2b5a2c5. DH Lib HA 1.1.0 unchanged.
The main branch at migration start still pinned Journal 2.0.3; Journal
2.1.0 is now pinned to its release commit
126b1a22325a365fec4814f5b31a87cd4289e448, with MM:SS Toast and existing
localStorage preference migration. All library files are verbatim.

AppLifecycle owns self-restart only. The installed version and HA timezone
appear once in the settings panel. No check callback, release worker,
availability reads, version comparison, version badge or update action
in Ingress. The existing authorized command queue, worker, restart
confirmation, dirty-draft guard, ambiguous response latch and Journal
restart events remain. No new poll or thread. The refresh operation is
unchanged and does not discover releases. Legacy MQTT check commands
are harmless no-ops; the old Ingress check endpoint is rejected.
Device discovery removes latest_version, update_available, check_state
and check_updates via the existing platform-only removal publication,
then publishes the final config and clears old retained state. All other
entities, identifiers and business contracts remain. Historical Journal
locales remain for already stored events. Canonical RU/EN dashboard and
RU example use the existing native HA update entity and remove the
legacy version-check button; native update/install/backup confirmation
and restart are preserved. DH Sync may deploy the updated View normally.
The independent telemetry exact-installed-release eligibility gate is
unchanged; this is not update discovery and does not check for newer versions.

DEV: 53/53 regression tests, including isolated MQTT broker, offline
Ingress restart (mock Supervisor), old command/no lookup, discovery
retirement, restart-only native POST and exact library pins. Four
Chromium suites PASS: Journal, theme restart, primitives and management.
Management browser acceptance verifies two rows, one restart action,
no update links/check button, hidden idle indicator, RU/EN, all themes,
mobile, confirmation/cancel, draft guard and duplicate restart latch;
Toast legacy 2 min -> 02:00 and 01:37 survives browser reload.
Native restart on a real HA Supervisor and actual HOME Ingress acceptance
are pending. No HOME/CORE deployments performed.

## DH Lib HA 2.0.0 migration — Issue #855, checkpoint 1

One App-owned persistent HAClient uses the immutable 2.0.0 release. The existing
MQTT nonce probe reads the fresh HA cache and waits for status/entity callbacks,
not Core REST polling. A cache generation/readiness change closes the HA gate;
MQTT and autonomous profiles are independent. HA timezone/language come from
fresh config; the persisted timezone remains available on disconnect.
Supervisor operations remain native REST. No product version or public
MQTT contract changes in this checkpoint.

DEV loopback test uses Mosquitto plus a native RFC 6455 server when the DEV-only
websockets dependency is available, otherwise the equivalent deterministic
socket fixture. The native server is not bundled into the App. Actual HAOS
Supervisor authentication, Core restart and lifecycle observations still need
field acceptance. Cached Core config is not a guarantee that STOPPING/STOPPED
transitions are observed before a disconnect; do not fabricate shutdown facts.

## 0.1.33 — product-local gate and Notification Manager removal
Owner decision: DH Notify is independent. Remove the product-specific notification
runtime, queue, routes and UI. No migration, deletion of on-site files or data
conversion; old files are unused. Preserve the immutable shared Journal bundle,
including its optional viewer implementation, but do not mount or expose it.
Archive of experimental recipient TreeTable/system summaries: branch
feat/globals-recipient-tree-system-summary, commit 98db0f5. Existing global
voice_notifications_enabled profile field is unchanged.

Gate: `bash tests/gate.sh BASE_DIGEST` on DEV; canonical release from Ansible-DEV
checkout: `bash scripts/release/ha-app-release.sh --release digitalhouses_system_globals_app PR_NUMBER`.
Use --resume for interrupted publication. Unified Development Standard v1.4,
Testing/Release Standard v1.0. Reconcile old Validate workflow checks:
- compile/start, configuration and release metadata: Dockerfile compile,
  launcher syntax, canonical repository validator and both-architecture smoke;
- all surviving Python tests: isolated broker/native HA fixture, pytest with
  two bounded workers, no skipped tests. Notification-specific tests retired
  with the product functionality, replaced by negative Ingress route/command
  assertions. Preserve independent readiness, profiles and lifecycle tests.
- Chromium: journal_browser_test (LOG/Toast/themes/mobile/dirty state and no
  notification UI), primitives_browser_test (exact patches), management_browser_test
  (native HA lifecycle), theme_restart_browser_test (preference retention).
  Each owns its own fixture process. Performance benchmark remains diagnostic
  on rendering/performance changes; no new render path or polling here.
- immutable shared library pins, published stable version check, real anonymous
  full OCI readback, receipt and merge provenance: canonical Community runner.
Actual HAOS field acceptance remains separate.
