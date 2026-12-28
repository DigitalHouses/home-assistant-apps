# DigitalHouses Actions App

## Target architecture (planned)

See [DigitalHouses Actions App — target architecture v0.3.0](docs/ACTIONS_TARGET_ARCHITECTURE.md). The previously published Aqara 0.2.3 release remains unchanged. Actions v0.3.0 is the first release under the new identity, for field acceptance.

## 0.3.0 — Ingress configuration

Actions App consumes events from supported logical keys across MQTT
Zigbee2MQTT instances and dispatches explicitly configured light/switch/cover/climate/media_player actions.
It is independent of any Home Assistant dashboard.

- **Ingress:** list of discovered devices with compact action-to-target summaries;
  the entire device row opens the editor. Display Z2M friendly name followed
  by the distinct HA device name (user-assigned name first), refreshed on Scan.
  Names are display metadata, never binding keys.
  Every bound target in the device list displays the full domain-qualified
  entity_id followed by its distinct HA friendly name, for all domains.
  Missing targets retain the full ID and a warning; no invented names.
  Since 0.3.16, the Entity Picker uses pinned DH Lib UI 0.2.0
  (see `dh-lib-ui.lock.json`). Its RU/EN and Light/Dark/Auto controls use
  shared product-scoped browser preferences. The legacy application editor and
  media browser remain unchanged.
  The reusable Entity Picker provides room, domain, integration and availability
  filters, search by entity/device name or ID, usage hints and multi-selection.
  Existing selections remain visible outside filters or when missing. Their
  operation and parameters are preserved. The engineer's explicit **Тест**
  button in the picker and assigned light row queues a single light toggle
  through the existing verified output engine, with observed state and a
  TEST log entry. No configuration write or input-key emulation; global
  Maintenance, unknown/offline targets and pending commands block the test.
  Selection changes the editor draft,
  not HA; Save applies
  without restarting. Disabled and missing assignments remain stored.
- **Scan:** startup after a verified Z2M inventory, periodic via
  `auto_scan_interval` (minutes, default 60, zero disables periodic scans),
  or manual in the Ingress header. Scan does not issue physical writes.
  Newly discovered devices stay disabled until explicitly configured/enabled.
- **Engine:** retain verified direct Z2M MQTT routes for physical lights;
  one DH Lib HA 2.0.0 WebSocket for verified native lights, explicitly selected switch targets and other HA services. State, Registry and configuration are event-driven; Supervisor API remains REST. Verified direct MQTT actions do not depend on HA Core availability. HA-dependent decisions fail closed on stale data; unknown service outcomes are not retried. During short reconnects Lighting may display a marked cached snapshot (30 seconds maximum), never used for control.
  Protected Aqara input relays are excluded from switch assignments.
  Grouped light toggles retain the shared ON/OFF decision; switch toggles
  are grouped separately. Offline/unverified targets are skipped.
- **Home profiles:** smart lights use ON/OFF, Fixed (Day / Night / Custom),
  or Day/Night. Media volume can reference the same global profiles.
  Only Custom displays local parameters. Day, Night and current are
  references, resolved from System Globals retained night_mode/state (on/off)
  and night_mode/profiles (day/night) under DigitalHouses/Global/.
  The System Globals module owns all
  profile values. Missing/invalid snapshots block profile ON/volume, not
  OFF or independent assignments. No global settings are persisted here.
  Nulls are unset; zero brightness means OFF, zero volume means mute.
  Global CCT and RGB coexist. Dual-capability lights require explicit CCT/RGB selection in each global-profile assignment and independently in Lights. No implicit color fallback.
- **Area-first Explorer:** Keys and Sensors are grouped by the source device HA area; Schedules by the HA areas of their assignments (General for mixed areas, No area for unknown/unassigned areas). Stable device/assignment IDs survive area changes. Lighting retains parameter → policy → area → light.
- **Explorer TreeTable:** Keys, Sensors, Schedules and Lighting share the same tree-table with independent saved widths, sorting and scrolling. Keys show observed relay/mode, whole-device power, active timers and last retained action event. Sensors show live state, System Globals schedule boundaries, per-target day/night checkmarks and active owned countdown. Selecting a target opens its assignment and direct Actions bindings. Successful Save keeps the selected object and editor open. Schedules show trigger, next known occurrence and last retained event (only for unique schedule names). Missing observations remain blank; a last event is not proof of successful execution. No added device polling.
- **Lighting:** Explorer groups independent Brightness, Color temperature and Color policies by mode, HA area and configured light. Day/Night reads the corresponding System Globals values; Fixed uses per-light values; Adaptive (color temperature only) follows solar position. Dual-capability lights cannot have both color and color temperature policies. Add eligible lights using the shared Entity Picker; save explicitly. Unconfigured lights are absent from the tree.
  The existing auto_day_night option and MQTT switch gate Day/Night transitions and the existing media/presence mode lifecycle. A transition changes only parameters with Day/Night policies; Adaptive CCT interpolates between System Globals night/day color temperatures at HA sunrise/solar noon/sunset, regardless of home mode. The interval remains configurable (1–1440 minutes, default 30), with a target temperature grid of 10–500 K (default 50 K). Turn-on, correction and read-only Sun inspector share the quantized target, clamped to device capabilities. Identical wire values and actual temperatures within half a step need no correction. HA exposes future events only; the existing solar cache/cold-start estimation remains unchanged. On Actions ON/toggle-to-ON, policy values replace the corresponding generic current-profile fields and are defaults for plain actions; explicit per-action fixed values and named day/night references take priority. Fixed is not a periodic correction and Save itself does not switch lights.
  Automatic correction affects only already-ON verified available targets; matching parameters are skipped. Existing group overlap, route validation, timer ownership and no-replay safeguards remain. Lights settings live in /data/lights.json; schema 1 is read without rewrite and schema 2 supports independent policies (only changed rows migrate on Save). Full HA App backup includes this file; bindings JSON export is unchanged.
- **Actions history:** local SQLite /data/actions_log.sqlite3, latest 500 rows within 24 hours; retained across restarts and upgrades, no pending action replay. Ingress Actions → Выгрузить exports all retained rows as JSON. Profile confirmation requires matching reported brightness and selected color, not only ON; Z2M values are checked in wire units (including XY/HS), HA values in native attributes. Reports may be optimistic; not physical ACK. Uses existing events/observation without extra polling; SQLite failure leaves control working with a visible RAM fallback.
- **Sensors (DEV):** discover HA binary_sensor
  motion/occupancy/presence and same-device illuminance in lx. Sensor rows
  use the existing versioned JSON bindings store alongside legacy switch rows.
  Ingress configures explicit light/switch ON, symmetric per-target Day/Night blocks with independent activation, light parameters and optional
  OFF delay after absence. Illuminance control is optional and off by default;
  when enabled, a verified same-device source and threshold are required.
  Disabling it retains the last valid pair. Raw/foreign Lux is not accepted.
  Delete removes the sensor configuration and its timers from Actions, not from HA/Z2M.
  Each sensor assignment optionally uses any_on (switch off after confirmed
  absence even if manually switched on). Existing owned_only stays the default.
  No OFF timer without a configured delay; a fresh presence-to-absence event
  and confirmed absence across all related sources are required. Read-only HA state_changed events feed the existing execution
  queue. Only observed OFF→ON presence may activate an observed-off target;
  already-on lights remain untouched on entry. With auto_day_night enabled a real transition can turn off an exclusively presence-owned target no longer allowed and apply separate parameters to an already-on owned light while presence is active unless explicit Lights Day/Night is selected (global profile takes precedence). No waking off targets, no takeover of manually lit lights. Unknown mode skips mode-dependent ON; legacy bindings remain readable and are projected into symmetric blocks on editing. Confirmed ownership and absence
  deadlines are persisted and checked on reconnect/restart. Manual commands
  cancel ownership; observable external changes cancel it as well. Verified Z2M
  groups use one multicast command with all-member OFF/ON checks and persistent
  member-level ownership; mixed, unverified or overlapping target sets are
  skipped. Manual changes to one member cancel the group timer. Native HA
  groups remain excluded pending route verification. Hardware acceptance
  and readiness integration remain.
- **Schedules (DEV):** named daily point actions using HA local clock
  or sun.sun sunrise/sunset with signed minute offsets. Ingress reuses
  the assignment editor and JSON store; dispatch uses the existing queue
  and global cover window guards. No toggle, missed-event replay or
  inferred past solar events. Unknown timezone/solar data blocks the
  corresponding trigger. Optional catch_up for explicit light/switch
  ON/OFF recovers only the latest eligible missed event after live System
  Globals readiness, up to 24 hours; later non-opted-in schedules supersede
  earlier ones. Persistent checkpoints fence configuration and solar data.
  No interval enforcement or replay of cover/climate/media commands.
  Checkpoint before enqueue gives one-shot recovery rather than guaranteed
  delivery across a crash between checkpoint and dispatch.
- **Auto-OFF timers (DEV):** optional per-target off_delay_seconds for
  logical light/switch ON/Toggle, or per-channel relay_timers for a
  verified physical key. Logical deadlines start after observed OFF→ON
  and persist with the sensor ownership records; manual override cancels
  them. Physical relay OFF requires fresh online control_relay and the
  exact channel. After reconnect/restart a physical timer starts a new
  full interval on fresh ON, since continuity of relay power cannot be
  proven from retained state. The timer is not hardware protection.
- **Cover:** select Toggle, Open, Close, Stop or Position according to the HA
  capability flags. Toggle resolves from a known settled state; moving or
  unknown state does not imply a direction. Optional window/door/opening
  binary sensors protect every assignment of the same cover (union of saved
  guards, including disabled or missing input keys). Read HA state before
  dispatch; missing, open or unavailable guard blocks movement, never Stop.
  Guard metadata is not sent to HA services. No automatic replay on closure.
  Position is confirmed in LOG only by a newer settled matching position;
  Stop is service acceptance only. This is supplemental to hardware safety.
- **Climate:** Toggle/ON/OFF require the advertised HA feature flags, HVAC mode
  comes from the device's hvac_modes list, and single target temperature uses
  HA's configured unit, supported bounds and step. Revalidate the live state,
  registry and temperature unit before dispatch. Unknown or unavailable
  targets are skipped. No automatic mode selection by Actions and no HVAC
  algorithm or DH Climate changes. Target ranges and presets are not exposed
  in this stage; the temperature request never includes a mode change.
  LOG confirms only a newer matching mode/setpoint, not physical heating.
- **Media player:** Play/Pause, Play, Pause, Stop, Next/Previous, volume
  0–100% and media selection from the HA Media Browser, subject to advertised
  capabilities. Play/Pause resolves from the observed playback state. Volume
  does not issue a play or power-on command and skips off/standby. Selection
  uses the read-only HA browser; only the configured Action starts playback.
  Media references and titles remain in the existing JSON assignments.
  LOG verifies newer playing/paused states or volume reports; Stop, track
  changes and play_media are service acceptance only (no false confirmation).
- **Mode Keeper:** preserve existing explicit decoupled/ON policies and
  maintenance semantics. Per-key policies in Ingress:
  physical (`control_relay`; no Actions or forced relay state) or logical
  (`decoupled`; separately choose **Удерживать ON/OFF**).
  Persist `decoupled/ON` or `decoupled/OFF` for the explicit hold policy.
  Legacy `decoupled` without hold and unconfigured channels remain unchanged
  until explicitly configured. No automatic relay-state migration. A key
  cannot be made physical while retaining assignments, including disabled
  assignments. Only verified
  Aqara mode capabilities are currently managed; other vendors may be
  adopted as relay-free event-only inputs with declared Z2M actions.
  An aggregate exposed power measurement in W is displayed at device level;
  unknown/unavailable values are shown as a dash, never as per-key power.
- **Storage:** `/data/bindings.json` is the single user-binding source;
  `/data/adopted_switches.json` holds hardware metadata and verified routes.
  First startup creates an empty binding store; old Supervisor YAML is ignored.
  Enter assignments manually in Ingress. Existing JSON bindings are preserved.
  Atomic writes; no destructive repair of an invalid existing file.
- **JSON compatibility:** the public export/import and local binding document
  use the same `{"schema": 1, "rows": [...]}` contract as Aqara v0.2.3.
  All supported action formats and optional per-device settings are retained.
  Missing devices/targets stay configured for recovery; unknown fields,
  unsupported schema versions and duplicate JSON keys are rejected rather
  than silently discarded. No installation or Supervisor-option migration.
- **Dashboard:** standard DigitalHouses product card, problems, last action,
  compact device tree. No Scan button or binding controls. State and assignments
  are published by the App. Reported state is not physical confirmation.
- **DH Sync:** target product ID `digitalhouses_actions_app`;
  retained QoS 1 /sync on MQTT connect/reconnect;
  `dashboards/ru/actions.yaml`, stable `path: actions`. DH Sync panel references the new product and view.
  LAB examples are not automatic Packages.

## Installation and upgrade

Install via the DigitalHouses Home Assistant Apps repository. Use the App's
**Open Web UI** / DH Actions Ingress sidebar to configure bindings.
When upgrading from 0.1.19, old YAML assignments are not imported. Configure
new assignments manually in Ingress; until then, the App sends no button-based
commands and does not enable new Mode Keeper policies. Only system parameters
remain in Supervisor options. Keep a backup if you need the old configuration.

For migration from Aqara v0.2.3 to Actions v0.3.0:
export JSON from Aqara, stop Aqara and disable its autostart, install Actions,
import the JSON, verify the bindings and only then remove Aqara. Do not run
both controllers against the same devices. No automatic migration is provided.
This first Actions release remains experimental, with manual startup and field acceptance required. Keep the old installation/backup until acceptance.

**Important before upgrading to 0.4.0:** back up the App and perform the upgrade at a suitable time; do not automatically update a working controller. The first start of an existing installation clears the previous native telemetry consent once and stops activation. Read [Policy 3](../docs/standards/PRODUCT_TELEMETRY_POLICY.md), enable the existing consent option in App Configuration, save and start again. No second switch, no identity reset, no binding reset. Fresh installations require acceptance before activation. Telemetry failures never stop an activated runtime. The v2 heartbeat uses the existing identity file and the shared library; only canonical releases report. HA Core is required to read
entity metadata and execute HA-native targets; verified direct Z2M routes can
operate while HA Core is unavailable as long as MQTT/Z2M/App are working.
No additional service, broker or HA Automation is introduced. The common LOG uses its own local SQLite journal and includes button presses, action sources, command dispatch, observed confirmations and skipped/timeout results. The existing action history and command tracking remain independent; old execution rows are not replayed into LOG, and clearing LOG does not clear pending commands. Workbench keeps the Explorer and editor visible together; native Home Assistant handles updates.

## Verification

```sh
PYTHONPATH=digitalhouses_actions_app/rootfs/app \
python -m unittest discover -s digitalhouses_actions_app/tests -v
python -m compileall -q digitalhouses_actions_app/rootfs/app
node --check digitalhouses_actions_app/rootfs/app/actions/web/app.js
python scripts/validate_repository.py
```

Historical releases and previous configuration examples are retained in Git
history and the [changelog](CHANGELOG.md). The LAB package remains opt-in under
`examples/packages/`. See [DOCS.md](DOCS.md) for historical engineering notes.

### Sensor commissioning: detection sensitivity

For verified MQTT presence/motion sensors with writable and reportable Zigbee2MQTT sensitivity Exposes, Actions displays actual / saved target and provides a numeric slider/field or enum selection. The explicit Apply command persists the desired value in the existing bindings store (included in JSON export and HA backups). Actual is based on a fresh device report, never on the submitted command; it can be unknown until a report arrives. If a verified sensor is unavailable, the target is saved without sending a command. No startup/reconnect restoration, periodic MQTT reads, or automatic retries. See [TD-001](docs/technical-debt.md).

The motion sensor icon uses the Material Design Icons `mdi:motion-sensor` path (Pictogrammers, Apache-2.0).
