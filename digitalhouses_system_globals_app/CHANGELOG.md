# Changelog

## 0.1.33
- Recipient group Default uses DH Lib UI TreeTable and Note as branch name, with separate selected-recipient editor. Notification settings have Recipients, System notifications and general sections.
- Optional actual application startup/stopping notifications and selected-component status summaries; 5-second aggregation window using the existing notification worker. Preserve recipient delivery gates, backlog consolidation and existing settings; new options default off.

## 0.1.32
- Adopt all current stable DH library releases per Unified Development Standard v1.2: UI 0.8.6, Sync 1.1.0, Telemetry 1.1.0; retain Journal 2.2.0, HA 2.1.1 and Runtime 1.2.0. Shared Toast uses #BFDBFE background and #0F172A text in all themes. No changes to existing HAOS Sync and telemetry identities/contracts.

## 0.1.31
- Integrate DH Lib Journal 2.2.0 read-only MESSAGES viewer. Browse notification history, exact per-recipient delivery states, search, filters, copy and export from the existing SQLite queue; no duplicate history or worker. Existing history can be read when the manager is disabled.

## 0.1.30
- Multiline notifications put the local date/time and message on the same line, below the title. Previously accepted payloads and frozen batches stay unchanged. No library upgrades.

## 0.1.29
- Show registry integration for each recipient and add optional local recipient notes. Notes are settings only, never sent.
- Show and apply consolidation only for internet-dependent recipients. Existing frozen batches remain immutable; existing settings migrate with empty notes and ineffective local consolidation disabled.

## 0.1.28
- Per-recipient single-line or multiline formatting, optional home prefix and local HA date/time (dd/mm/yy hh:mm:ss). New messages only; accepted/frozen payloads remain immutable. Migrate old recipient settings and timestamp flag, reset old global home prefix to empty.
- Community group default (omitted group_id defaults to default); reject other groups. Add copyable HA automation/event YAML.
- Optional, individually enabled system transition notifications (HA lifecycle/connectivity, MQTT connectivity, each observed Zigbee2MQTT bridge, system readiness) use existing evidence and local SQLite queue even when HA is unavailable. No new library versions or polling. Initial observations are baselines; loss of connection is not proof of component shutdown.

## 0.1.27
- Make Notification Manager prominent at the top of Ingress Settings with explicit Enable/Disable actions and a visible unavailable-state message. Version changed UI assets to avoid stale browser resources. No change to delivery, persisted settings or queue.

## 0.1.26
- Experimental, owner-authorized HAOS field-acceptance release. Notification Manager is disabled by default; existing day/night, profiles, MQTT and admin notification flow remain independent.
- Migrate to DH Lib HA 2.1.1: one persistent HA WebSocket and native event subscription. Add optional single client group, modern notify entities and HA Persistent Notification, durable SQLite queue, independent retry, bounded batches and explicit confirmed cancellation. Completed history retained 30 days; pending deliveries never expire automatically.
- Real HAOS/Telegram delivery, native backup/restore and legacy backlog cutover remain field-acceptance items. Do not switch existing notification automations or import their queue automatically. Take a native backup before enabling or changing notification settings.

## 0.1.25
- Native Home Assistant owns update discovery and installation. Use AppLifecycle (Runtime 1.2.0), restart-only UI 0.7.0, retire legacy version-check MQTT discovery and retained state; preserve native Dashboard update action. Pin Journal 2.1.0 with Toast MM:SS and legacy preference migration.

## 0.1.24
- Pilot shared App Management: DH Lib HA 1.1.0, Runtime 1.1.0 and UI 0.6.0. Separate GitHub and Supervisor facts, existing owner/worker without MQTT dependency, confirmed self restart and native HA update handoff. Keep main Page Layout and existing MQTT/HA contracts.

## 0.1.23
- Align Settings and Status panels by row, unify compact spacing and button placement, align notification controls, and suppress redundant successful-command banners while preserving errors. Keep shared UI and Journal libraries unchanged.

## 0.1.22
- Compact four-panel Page Layout, single-line desktop header, native brightness/volume sliders with numeric inputs, units and RGB swatch/HEX/reset. Preserve independent schedule/day/night drafts and nullable patches; no runtime or library changes.

## 0.1.21
- Pilot DH Lib UI 0.5.0 Page Layout primitives: shared layout, fields, native controls, modal confirmation, status indicators and RGB clear icon. Preserve independent nullable drafts, MQTT and backend contracts.

## 0.1.20
- Pilot DH Lib Runtime 1.0.0: shared stable release selection and foreground operation state, existing owner loop and worker. Preserve MQTT, Ingress, Dashboard and native Supervisor actions.

## 0.1.19
- Remove the raw HA lifecycle JSON panel from Ingress Status. Keep lifecycle tracking, API, MQTT entities and readiness behavior unchanged.

## 0.1.18
- Pilot DH Lib HA 1.0.0. Use native Core API and shared HA timezone cache with existing language, lifecycle and nonce readiness checks. Preserve Journal fallback representation, MQTT contracts, scheduling and persisted data.

## 0.1.17
- Pilot DH Lib Sync 1.0.0. Use the existing MQTT session and canonical retained schema-1 announcement on successful connect/reconnect. Isolate announcement failures; preserve all six fields, product identity and offline retention.

## 0.1.16
- Pilot DH Lib Telemetry 1.0.0 (Protocol 2 / Policy 3). Reuse the existing identity file, consent option, worker and status UI; remove the v1 client and deletion/reset code. Only canonical releases report. No changes to MQTT, schedules, packages or runtime readiness.

## 0.1.15
- Pin DH Lib UI 0.1.3 and DH Lib Journal 2.0.3. Central header theme and language controls per Library Standard 1.3.0; managed LOG inherits preferences; active Toast follows semantic palette. Migrate previous browser theme preference, default Auto follows OS when HA theme is unavailable. No changes to scheduling, MQTT or stored product configuration.

## 0.1.14
- Compact two-column mode/schedule layout with responsive stacking, active Day/Night indication and localized confirmation before manual mode commands. Move readiness and HA lifecycle to Status, suppress idle feedback. Existing profile, scheduling and MQTT contracts are unchanged.

## 0.1.13
- Pin DH Lib UI 0.1.2 and DH Lib Journal 2.0.2. Compact header, separate Status section, shared RU/EN preference with HA language fallback, and live relabeling without remounting drafts or Toast.

## 0.1.12
- Pilot DH Lib UI 0.1.0: stable Ingress shell, real readiness and telemetry status, common settings, local theme preference, and existing LOG/Toast. Preserve schedule/profile drafts, MQTT contracts and HA-owned journal timezone. DH Sync receipt remains unknown until an authoritative acknowledgement exists.

## 0.1.11
- Update pinned DH Lib Journal to 2.0.1: add a top-right close link in LOG returning to the App root. Existing back link, SQLite history, timezone and Toast behavior are unchanged.

## 0.1.10
- Migrate to pinned DH Lib Journal 2.0.0. Preserve SQLite history and event IDs; migrate the notification flag in place. Add shared Toast notifications and refresh Ingress data without reloading the page or losing unsaved edits. Use native HA Core timezone for journal and notifications, with persistent last-known-good cache and explicit UTC fallback. Day/night logic and MQTT contracts unchanged.

## 0.1.9
- DH Journal 1.0.3: SQLite is the only event store. Remove RAM fallback. On database failure stop journal writes until App restart, show storage unavailable, and disable export/clear; do not delete existing history.

## 0.1.8
- DH Journal 1.0.2: isolate malformed diagnostic events, bound event size and nesting, reject non-durable clear in RAM, atomically persist clear marker, optimize full-journal rendering and verify standard version in CI.

## 0.1.7
- DH Journal 1.0.1: show product name and App version in startup markers and LOG header; library version remains in technical details. Localize historical readiness reasons and operation/state labels in RU/EN, remove duplicate emoji, and classify initial readiness probes as pending with a bounded 20-second grace period. Preserve existing history.

## 0.1.6
- Pilot DH Journal 1.0.0: full-screen RU/EN Ingress LOG, local SQLite history of the latest 3000 immutable events, restart markers, incremental updates, search, level filters, and localized .log export. Readiness, lifecycle and configuration transitions only; no added MQTT entities or polling.

## 0.1.5
- Remove display and indicator brightness from profiles, storage, MQTT and HA Dashboard. Migrate existing settings without changing remaining values. Simplify Ingress RGB editing to a color picker and clear action, without a visible HEX text input.

## 0.1.4
- Store independent CCT and RGB values simultaneously in both day/night profiles. Remove the global color-mode selector, migrate existing state and imports, and expose independent Ingress and MQTT Discovery controls. Update MQTT contract and dashboard; consumers choose a supported color mode per device.

## 0.1.3
- Send one immediate best-effort heartbeat at every activated process startup, including restart after HTTP failure and version upgrade. Preserve installation identity, daily jitter and hourly in-process failure backoff. Log each startup attempt.

## 0.1.2
- Make MQTT and Home Assistant mandatory for System Ready without configuration switches. Keep only require_z2m as an optional readiness dependency; discover and monitor every Zigbee2MQTT namespace independently even when optional.
- Invalidate a timed-out bridge health transaction immediately and preserve independent readiness diagnostics.

## 0.1.1
- Remove manual Zigbee2MQTT base-topic configuration. Discover arbitrary-depth bridge namespaces on the connected broker, track independent health transactions, and require fresh evidence from all discovered bridges.

## 0.1.0
- Initial experimental System Globals App: autonomous day/night schedule, manual commands, durable validated profiles, mutually exclusive CCT/RGB and retained MQTT contracts.
- Add dynamic MQTT/HA/Z2M readiness checks, session-scoped live lease, transient machine events, observed HA lifecycle diagnostics, Ingress and MQTT Discovery.
- Add canonical Russian View, Recorder package, DH Sync source announcement and canonical version/operation entities.
- Preserve legacy publishers until an explicit migration; no changes to Presence or Electrica. Full HAOS/Z2M hardware acceptance and public telemetry legal clearance are not implied by this source release candidate.
- Verify telemetry policy v2, persisted installation identity, cadence, failure backoff and authenticated deletion; secure atomic credential persistence and handle HTTP 404 idempotently. No real telemetry is sent by tests.
