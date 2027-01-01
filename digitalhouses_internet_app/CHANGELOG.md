# Changelog

## 0.1.30

- Refresh the cached Ookla server list automatically on startup when empty or stale, and every 24 hours thereafter, independently of periodic Speedtest. Preserve the last successful list, keep manual refresh and honor the persisted rate-limit pause.
- Display the rate-limit deadline and refresh errors in the server list.
- Update DH Lib Sync and DH Lib Telemetry to 1.1.0.

## 0.1.29

- Internal library maintenance: telemetry identity migration (Protocol 2 / Policy 3) and DH Sync.

## 0.1.28

- Remove technical Speedtest failures from user notifications; preserve connectivity and quality alerts.
- Stop fallback on Ookla rate limits and persist a 24-hour protective pause. Keep last valid measurements and show a concise diagnostic status.

## 0.1.27

- Keep traffic acquisition and persistent accounting at 60 seconds; publish cumulative totals, monthly totals and traffic history on a 15-minute cadence, with fresh startup/month-boundary snapshots.
- Keep live router rates and WAN state responsive; deduplicate unchanged traffic messages and republish the cached cumulative snapshot on MQTT reconnect or manual Refresh.
- Remove live router rates from the canonical Recorder whitelist; preserve entity IDs, MQTT topics, persisted traffic and recovery behavior.

## 0.1.26

- Align retained `/sync` with DH Sync 0.6.0: remove the obsolete `dashboard` field; leave only the running product identity and GitHub source.
- Keep QoS 1, retain=true and publication on every MQTT connect/reconnect; preserve MQTT Discovery, entity IDs and all monitoring behavior.
- Update canonical View header, product tests and documentation to clarify that panel placement and permissions belong exclusively to DH Sync YAML.

## 0.1.25

- Publish the DH Sync Discovery Contract v1 source at `DigitalHouses/Global/digitalhouses_internet_app/sync` (QoS 1, retained) on every successful MQTT connect and reconnect; include `dashboard=dh-system` and the running App version.
- Promote the existing standalone Internet dashboard to `dashboards/ru/13_internet.yaml`, Recorder whitelist to `packages/common/` and portable Russian notifications to `packages/locales/ru/`. DH Sync now owns YAML installation and updates; `examples/` remains reference-only.
- Preserve the historical `DigitalHouses/Global/dh_internet_app/` namespace, discovery identities, entity IDs, configuration, runtime state, and notification behavior unchanged.

## 0.1.24

- Fix the Home Assistant configuration form for `speedtest.server_ids`: replace the numeric-list field that the frontend incorrectly renders as a single number with a validated multi-entry numeric-text field.
- Continue accepting the same ordered YAML list of positive integer Ookla IDs (for example, `[68000, 38516]`); normalize Supervisor string entries to runtime integers while preserving previously saved integer lists, order, and deduplication.
- Keep the existing preferred-server retry sequence, optional automatic fallback, option key, MQTT entities and persisted state unchanged.

## 0.1.23

- Add App-owned compact-card controls matching the established DigitalHouses Agent interaction model: `button.dh_internet_app_refresh`, `button.dh_internet_app_check_updates` and `sensor.dh_internet_app_card`.
- Make Refresh republish the current authoritative MQTT UI snapshot without running Speedtest or introducing a second connectivity calculation.
- Add stable GitHub Release checks with `sensor.dh_internet_app_latest_version` and `binary_sensor.dh_internet_app_update_available`; ignore drafts, prereleases and other product tags, and run the same isolated check every 24 hours.
- Keep container installation and restart Supervisor-owned: the compact card uses the standard Supervisor update entity for installation and `hassio.app_restart` for restart, without increasing the App's Supervisor role.
- Replace the non-observable `homeassistant.update_entity` Version action in the maintained Russian card with the App-owned release-check button.

## 0.1.22

- Add the legacy compatibility entity `binary_sensor.internet_status` to the Internet App MQTT Device Discovery contract.
- Make the compatibility entity a direct alias of the canonical `binary_sensor.dh_internet_app_internet` state: both use the same retained state topic, `internet_up` value, connectivity availability gate, and ON/OFF payload contract.
- Keep the canonical entity unchanged and keep the compatibility alias out of the reference Recorder package to avoid duplicate history.

## 0.1.21

- Require explicit statistics-collection consent via the existing `telemetry_enabled` App option (default `false`) before any runtime state, MQTT client, or telemetry client is initialized.
- Log `Statistics collection consent not granted. Stopping application.` and stop when consent is absent or disabled; keep the existing persisted option, installation identity, and all other settings unchanged during upgrades.
- Use the standard English configuration consent label and data-scope description in both available App locales.
- Continue telemetry protocol v1 with policy version 2 after consent; keep transport failure isolation, retry scheduling, existing MQTT identities, and monitored data unchanged.

## 0.1.20

- Persist the consecutive automatic Speedtest failure streak across App restarts and reset it after any successful manual or automatic Speedtest.
- Keep the pre-Speedtest connectivity guard authoritative: confirmed Internet unavailability skips Ookla entirely and does not advance the automatic failure streak.
- Tag Speedtest failure machine events with the execution source and current automatic failure streak.
- Keep every Speedtest failure available in the machine event/log path while suppressing user notification for automatic failures 1–4 and 6+; the reference notification packages alert exactly on the fifth consecutive automatic failure.
- Keep failed manual Speedtest notifications immediate.

## 0.1.19

- Enforce the released App version as required runtime contract data; remove `unknown` and stale local version fallbacks.
- Keep connectivity entities unavailable until a real probe succeeds and distinguish probe-execution failures from an observed Internet/router outage, so an unavailable probe mechanism cannot trigger recovery.
- Validate every schema-v2 machine event at the producer and publish authoritative retained incident state before `connection_lost` / `connection_restored` transient events.
- Fail loudly when existing recovery, outage, traffic, thresholds, Speedtest, recent-results, server-catalog, discovery or telemetry persistence is malformed instead of silently replacing it with healthy defaults.
- Preserve telemetry installation identity on state corruption by rejecting invalid persisted UUID/token data rather than generating a new installation.
- Require explicit units on mapped traffic/rate sources, reject invalid explicit App configuration instead of coercing/clamping it, and represent absent optional Speedtest metadata as `null`.
- Keep the Supervisor slug, MQTT namespace/device identity, Home Assistant entity IDs, recovery modes and Recorder publication cadence unchanged.

## 0.1.18

- Migrate production Home Assistant delivery to the canonical versioned GHCR image repository `ghcr.io/digitalhouses/digitalhouses_internet_app`.
- Keep the canonical Supervisor slug, MQTT namespace/device identity, Home Assistant entity identities, App options and persistent `/data` state unchanged.
- Add repository validation for the immutable image metadata and document current-production backup/restore acceptance without requiring a downgrade to an older App release.

## 0.1.17

- Promote DigitalHouses Internet App from Home Assistant `experimental` stage to `stable`.
- Keep the canonical App slug `digitalhouses_internet_app` and all existing MQTT, device, unique-id and Home Assistant entity identities unchanged.
- Add repository validation so the Internet App cannot silently regress back to an experimental stage.

## 0.1.16

- Remove the temporary HA App slug-migration runtime after successful migration and rollback acceptance.
- Remove the writable `/share` mapping and `DH_SLUG_MIGRATION_MODE` from the canonical App configuration.
- Remove `slug_migration.py`, its migration-only tests and shutdown/export hooks from the production image.
- Keep only the canonical Supervisor slug `digitalhouses_internet_app`; repository validation now rejects migration runtime/config regression.
- Canonicalize the internal Python logger name to `digitalhouses_internet_app` without changing MQTT, device, unique-id or Home Assistant entity identities.

## 0.1.15

- Make the completed canonical slug migration marker authoritative over any later bridge bundle refresh.
- Fix rollback verification: starting/stopping the legacy `0.1.12` bridge App rewrites the shared bundle with a new timestamp/hash, which must not make the already-migrated canonical App fail or re-import old state.
- Validate the completed marker's schema/product/source/target identity before ignoring the shared bridge bundle.
- Preserve newer canonical runtime state across legacy rollback tests and subsequent canonical restarts.

## 0.1.14

- Fix canonical slug import for Supervisor's real options lifecycle: persisted App options become visible inside `/data/options.json` only after the canonical container is started again.
- When migrated options are not yet active, apply them through `/addons/self/options`, write a pending migration marker and stop cleanly instead of entering `state: error`.
- On the next start, verify the expected options are mounted before restoring telemetry identity and all explicit App-owned runtime state.
- Recover the real `0.1.13` field case where Supervisor already accepted the migrated options before the old importer failed waiting for an impossible hot-update.
- Keep completed imports idempotent so the bridge snapshot cannot overwrite newer canonical state.

## 0.1.13

- Complete the controlled Home Assistant App slug migration to the canonical `digitalhouses_internet_app` identity.
- On first canonical-slug start, import the verified bridge bundle from `/share/digitalhouses_internet_app/slug-migration-v1/bundle.tar.gz` before the normal runtime starts.
- Restore the previous App options through the App's own Supervisor API, then restore telemetry identity and all explicit App-owned runtime state atomically.
- Keep MQTT/device/unique-id/Home Assistant identities unchanged under `dh_internet_app`; the legacy `digitalhouses_internet` installation remains a stopped rollback target until migration acceptance.
- Preserve the migration bundle and import marker so repeated starts cannot reapply the bridge snapshot over newer canonical state.

## 0.1.12

- Add the controlled bridge phase for the Home Assistant App slug migration from `digitalhouses_internet` to `digitalhouses_internet_app`.
- Export the current App options, telemetry identity/schedule and explicit `/data/runtime` state to one atomic SHA-256-validated migration bundle under `/share/digitalhouses_internet_app/slug-migration-v1/`.
- Refresh the bridge bundle at App start and graceful shutdown; export failure is isolated from normal Internet monitoring/recovery.
- Add the canonical-side importer now, but do not activate it until the subsequent canonical-slug release. The importer applies options through the App's own Supervisor API before restoring state and is idempotent.
- Keep MQTT, device, unique ID and Home Assistant entity identities unchanged under `dh_internet_app`.

## 0.1.11

- Send one immediate best-effort telemetry heartbeat when the persisted App setting changes from `telemetry_enabled: false` to `true`, even if the previous successful heartbeat is still inside its normal 24-hour interval.
- Consume that enable transition after the first attempt so ordinary restarts cannot create a heartbeat storm; a failed opt-in heartbeat keeps the existing one-hour backoff across restarts.
- Log successful telemetry heartbeats at INFO level without installation identity or token data.
- Add regression coverage for re-enable, restart suppression and failure-backoff persistence.

## 0.1.10

- Add explicit opt-in DigitalHouses Telemetry Protocol v1 support with `telemetry_enabled: false` by default.
- Persist a random per-installation UUID/token and heartbeat schedule in `/data/telemetry.json`; send only protocol version, policy version, `digitalhouses_internet_app`, App version and installation UUID.
- Send normal heartbeats every 24 hours ±30 minutes with one-hour failure backoff in an isolated worker so telemetry cannot affect Internet monitoring or recovery.
- Add authenticated telemetry deletion through `button.dh_internet_app_delete_telemetry`.
- Admit `digitalhouses_internet_app` to the shared telemetry protocol/stats-server allowlist and distinguish it from the legacy `digitalhouses_speedtest_app` product in the Stats dashboard.
- Block the built-in `*-local` development version from sending production telemetry.

## 0.1.9

- Reduce Home Assistant Recorder churn from `sensor.dh_internet_app_problems` by removing the per-publish `updated_at` attribute; the entity now changes only when the problem count/list changes.
- Reduce Recorder churn from `sensor.dh_internet_app_availability_month` by exposing only the stable `month` attribute and rounding the HA entity state to two decimals.
- Keep the full outage payload and exact `elapsed_seconds`, `online_seconds`, `offline_seconds` and outage durations on the App-owned outage MQTT payload; only the Recorder-facing availability entity is made low-noise.

## 0.1.8

- Simplify Home Assistant notifications to the same direct model used by `dh_pve_app`: machine event → `trigger.id` → `choose` → direct local action.
- Replace the Notification Envelope / secondary `dh_internet_app_notification` layer with `dh_internet_app_notification_local_package.yaml`.
- English example calls `persistent_notification.create` directly; the Russian site-local package calls `script.write2log` directly.
- Remove duplicated machine-event schema validation and `contract_error` presentation logic from Home Assistant. Required machine-event correctness remains producer-owned.
- Keep the Internet App machine-event schema and MQTT Event entity unchanged.

## 0.1.7

- Guard Router Download/Upload one-decimal MQTT templates against optional `null` telemetry values so an unavailable mapped source becomes unavailable cleanly instead of rendering an invalid numeric template.

## 0.1.6

- Simplified Speedtest runtime status to `idle | running`; the last attempt outcome is now exposed separately as `last_result=success|error|no_connectivity` while successful measurements remain persistent.
- Rounded Router Download/Upload rate entity states to one decimal place.
- Expanded the Recorder whitelist with Speedtest status metadata, quality thresholds, recovery state/cycle, aggregate Problems and Router WAN state while keeping rich list/history entities out of Recorder.
- Explicitly regression-tested that the current-month outage sensor publishes the complete monthly outage list without truncation.
- Restored a robust one-row-per-result Markdown pattern for the Recent Speedtests reference table.

## 0.1.5

- Migrated Internet App notifications to the repository Events and Multilingual Notifications Standard and DigitalHouses Notification Envelope v1.
- Added strict event-specific schema validation before localization; malformed machine events now emit explicit `contract_error` notifications instead of receiving silent fallback values.
- Made English and Russian locale packages contract-identical, moved Russian presentation to the canonical `examples/packages/locales/ru/` layout, and removed raw machine-payload forwarding.
- Kept notification delivery installation-owned: reusable locale packages stop at the transport-neutral `dh_internet_app_notification` Home Assistant event.

## 0.1.4

- Persist pending Internet outage detection from the first failed connectivity check, including the debounce attempt count, so App restarts do not lose the true outage start time or restart confirmation from zero.
- Confirmed outages now start at the first failed check; transient failures that recover before confirmation are discarded.

## 0.1.3

- Backfilled Recent Results `updated_at` from the newest persisted `tested_at` when upgrading legacy runtime state created before 0.1.2.

## 0.1.2

- Fixed Recent Results `updated_at` so it changes only when the persisted Speedtest history changes, not on every MQTT state publish.

## 0.1.1

- Fixed startup on Home Assistant base images that provide paho-mqtt 1.x by adding runtime compatibility with both paho-mqtt 1.x and 2.x callback APIs.
- Kept the MQTT v2 callback API when available while accepting the legacy four-argument `on_connect` callback on paho-mqtt 1.x.

## 0.1.0

- Renamed repository directory to `dh_internet_app` while keeping HA App slug `digitalhouses_internet`.
- Fixed MQTT Event discovery to pass schema-v2 JSON events directly to Home Assistant.
- Preserved active outage state across App restarts and calendar-month rollover.
- Expanded EN/RU App configuration descriptions for all user-facing options using the official nested `fields` translation format.
- Hardened MQTT v2 connection callback handling and documented all dashboard card dependencies.
- Persisted Stop Recovery, completed recovery cycles and active cooldown across App restarts for the same outage.
- Hardened switch recovery so a power-restore attempt is made even if the turn-off API response fails.
- Marked optional Router telemetry unavailable when its mapped HA source is absent/unavailable and filtered it from the reference dashboard.
- Extended the HAOS shutdown timeout to protect switch power restoration during normal App Stop/Restart.
- Added explicit MQTT Device Discovery cleanup when optional Router/Traffic mappings are removed.
- Fixed Router traffic unit normalization so bit/s and byte/s units cannot collapse into the same lowercase key.

- Created DigitalHouses Internet App as a new Home Assistant App product with canonical `dh_internet_app_` MQTT/Home Assistant identity.
- Added Internet/router reachability, current-month outage history and App-owned monthly availability calculation.
- Added `smart` and `both` recovery modes with guarded `button` / `switch` actions, countdown, Stop control and structured events.
- Added Version and Started-at runtime diagnostics.
- Added official Ookla Speedtest with periodic/manual execution, Download, Upload, Ping, Jitter, Packet loss and compact status metadata.
- Added persistent quality thresholds, low download/upload/high ping evaluation, aggregate Problems diagnostics and schema-v2 performance events.
- Added Recent Results persistence with the latest 20 successful tests and per-test quality thresholds.
- Added optional cumulative router traffic accounting with current-month totals and 12-month history.
- Added optional WAN state and current Router Download/Upload rate bindings while keeping the total external HA binding contract at seven including recovery.
- Added preferred Ookla server IDs, automatic fallback and on-demand server list refresh.
- Added reusable Home Assistant Recorder, notification and dashboard presentation examples.
