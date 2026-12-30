# Events and notifications

[Back to overview](../README.md)

The canonical package handles 57 event types: 24 PVE diagnostic, 32 UPS diagnostic and one backup failure. A separate hourly reminder covers active Replace Battery. This is a static coverage count, not a guarantee of delivery when HA is offline.

| PVE diagnostic | Event types |
| --- | --- |
| Agent CPU overload | `agent_cpu_overload_started`, `agent_cpu_overload_cleared` |
| Disk wear increase | `disk_wearout_increased` |
| OOM | `host_oom_detected`, `lxc_oom_detected` |
| PSI FULL pressure | `memory_pressure_started`, `memory_pressure_cleared` |
| CPU temperature | `cpu_temperature_high`, `cpu_temperature_normal` |
| CPU throttling | `cpu_throttling_started`, `cpu_throttling_cleared` |
| Storage usage | `storage_usage_high`, `storage_usage_normal` |
| NFS | `storage_nfs_unavailable`, `storage_nfs_restored` |
| Disk temperature | `disk_temperature_high`, `disk_temperature_normal` |
| GPU temperature | `gpu_temperature_high`, `gpu_temperature_normal` |
| Fan control restore | `fan_control_restore_failed`, `fan_control_restored` |
| SMART | `disk_smart_failed`, `disk_smart_restored` |
| Unsafe shutdown counter | `disk_unsafe_shutdowns_increased` |

| UPS diagnostic | Event types |
| --- | --- |
| NUT | `nut_unavailable`, `nut_restored` |
| Power state | `power_state_unknown`, `power_state_restored` |
| Line power | `line_power_lost`, `line_power_restored` |
| Low battery | `low_battery_started`, `low_battery_cleared` |
| High battery | `high_battery_started`, `high_battery_cleared` |
| Replace battery | `replace_battery_started`, `replace_battery_cleared` |
| Bypass | `bypass_started`, `bypass_ended` |
| Calibration | `calibration_started`, `calibration_ended` |
| Output | `output_off`, `output_restored` |
| Overload | `overload_started`, `overload_cleared` |
| AVR trim | `trim_started`, `trim_ended` |
| AVR boost | `boost_started`, `boost_ended` |
| FSD | `forced_shutdown_started`, `forced_shutdown_cleared` |
| Alarm | `alarm_started`, `alarm_cleared` |
| Discharge milestones | `battery_discharge_level_crossed` |
| Charge completion | `battery_fully_charged` |
| Shutdown commitment | `shutdown_committed` |
| Policy change | `config_changed` |

Backup Event entity: `event.dh_pve_agent_backup`. It exposes `backup_job_completed` (available to custom automations) and `backup_job_failed` (standard notification).

## Scope and limitations

Agent CPU overload uses the existing cgroup monitor (>80% for 300 seconds, <40% for 120 seconds) and problem debounce. Offline CPU transitions are not replayed; the retained current state is reconciled after reconnect.

Disk wear events require a physical WWN/serial and matching, explicitly interpretable SMART percentage source. An increase emits one event (including all crossed 70/90 percent thresholds), with info/warning/critical severity based on the current wear. NVMe percentages may exceed 100. Samsung SSD 850 EVO 1TB ATA attribute 177 (Wear_Leveling_Count) is explicitly supported using 100 minus its normalized value, not the raw counter. Other ambiguous normalized ATA wear attributes remain telemetry-only. First discovery, lower/unchanged values, missing readings and a changed metric source do not emit events. Storage owns the verified baseline and wear-growth event; the existing product queue preserves the event ID and notification envelope.

Host and LXC OOM events distinguish confirmed kills from unconfirmed OOM observations. A host kernel kill of a QEMU process is a host event, not proof of a VM-internal OOM. PSI FULL episodes start at 5% of the actual valid sampling interval and clear on a valid zero-FULL interval; unavailable/reset counters and guest restart do not imply recovery. Both transitions notify. The existing memory history and its outbox commit together; first activation suppresses historical backfill. New disk and memory events keep their IDs on retries and can be delivered more than once; local persistent notifications use the event ID. A broker acknowledgement is not HA receipt.

Readiness, battery-test results and backup coverage remain diagnostics, not guaranteed alerts. Backup completion is intentionally available for custom automations without a default notification.

The canonical locale package is Russian. Manual English and Russian local examples have the same event coverage; opt-in admin chat uses its separate backup handler and hourly replacement reminder. Do not install duplicate automation IDs.

## Problems and diagnostics

Problem calculation is App-owned. Home Assistant does not scan `states.sensor`, wildcard all entities, rebuild topology or calculate thresholds.

Current problems are exposed as `binary_sensor` entities with `device_class: problem`. Aggregate problem state and compact presentation are separate retained sensors.

The installed App release is exposed as diagnostic entity `sensor.dh_pve_agent_version`. Its state comes from the same `VERSION` value used by MQTT Device Discovery `device.sw_version` and `origin.sw_version`. The standard PVE dashboard shows it in the host summary as `App <version>` and hides that segment if the entity is unavailable or unknown.

The current agent process start is exposed as `sensor.dh_pve_agent_started` with Home Assistant `device_class: timestamp`. Its value is fixed for the lifetime of the running agent process and changes only after an agent restart, allowing Home Assistant to present the age natively instead of publishing a continuously changing uptime duration.

Native MQTT Event entities are used for diagnostic transitions:

- `event.dh_pve_agent_diagnostic`;
- `event.dh_pve_agent_ups_diagnostic`.

PVE problem events are semantic: CPU temperature high/normal, CPU throttling started/cleared, storage usage high/normal, disk/GPU temperature high/normal and fan-control restore failed/restored. SMART failed/restored and disk counter growth are projected from Storage events, not independent product transitions.
The independent `disk_unsafe_shutdowns_increased` Event is emitted when SMART detects a positive increase in the existing `unsafe_shutdowns` baseline, regardless of UPS/NUT presence. It includes `event_id`, `object_id`, `previous_value`, `current_value`, `delta` and `observed_at` (detection time, **not** necessarily the shutdown time). An unknown or reset counter does not fire an event. Storage commits its own baseline and pending event in storage-diagnostics.json. The product preserves the library event ID in its existing durable disks.json outbox before acknowledging Storage, and retries delivery after MQTT reconnection or Agent restart. Delivery is **at least once**; duplicate deliveries are possible if a crash occurs between broker acknowledgement and outbox checkpoint, and receivers may deduplicate using `event_id`. No power-loss cause is inferred.
 Changes while a problem remains active are reflected immediately in retained problem/telemetry state; no generic transient `problem_updated` Event is published. UPS Event Discovery uses explicit user-semantic events: NUT unavailable/restored, power-state unknown/restored, line-power lost/restored, enter/clear events for low/high battery, replace-battery, bypass, calibration, output-off, overload, AVR Trim/Boost, Forced Shutdown and alarm, plus `battery_discharge_level_crossed`, `battery_fully_charged`, `shutdown_committed` and `config_changed`.

New public App events use `schema_version: 2` and contain machine semantics only: IDs/enums, previous/current state, numeric values, thresholds, timestamps and reason codes. Events also carry an event-time assessment snapshot when relevant. For example, an UPS line-power event carries charge/runtime/load/voltage facts captured with that event, while a PVE temperature or storage event carries the current value plus threshold and useful capacity/CPU context. Home Assistant therefore does not reread mutable telemetry sensors to explain an old event. App event payloads do not generate notification `title`, `message`, `summary`, `details`, localized labels, emoji or `status_ru`. Runtime Event messages are non-retained, published with MQTT QoS 1 after the synchronized retained current-state bundle, and Home Assistant subscribes to the Event topics at QoS 1 through MQTT Discovery.

The retained problem binaries and aggregate sensors are the authoritative current-state/reconciliation contract. Event entities describe what just happened; they are not used as retained state. Retryable UPS semantic events use a small persisted outbox so an MQTT publish failure does not silently advance semantic state past an undelivered Event.

PVE start/recovery events are debounced independently from retained state:

```ini
[events]
pve_problem_debounce_seconds = 30
```

The default is 30 seconds; valid values are 0..3600 seconds and 0 disables debounce. The problem binary/aggregate changes as soon as the App confirms the collector state. A user-facing start or recovery Event is published only if that state remains unchanged for the full debounce interval. If it flips back during the interval, the pending Event is cancelled.

## PVE boot recovery notification

The canonical Common Package restores the last observed kernel boot ID in
`input_text.dh_pve_agent_last_boot_id`. The Russian notification package
reconciles the retained `sensor.dh_pve_agent_shutdown_history` at HA startup
and on changes to that sensor. On first discovery it records a baseline
without replaying an old shutdown. When `current_boot.boot_id` changes, it
creates a local persistent notification using the most recent completed
history record, then records the new ID. The notification ID is derived from
the boot ID so a retry updates the same notification. HA/Agent restarts and
MQTT reconnects with the same boot ID do not produce a new notification.

Clean/unclean classification comes from the Agent; an UPS shutdown commitment
is not proof of a clean shutdown. Unknown or missing evidence is presented
as unconfirmed, not as power loss. The notification confirms a new OS boot,
not a physical power-off, and is delivered when HA is available. This
reconciles the latest observed boot, not every boot while HA was offline.
Delivery and deduplication depend on HA's restored helper/notification state;
no receipt while HA is offline or exactly-once delivery across lost HA
storage is claimed. No new MQTT Event, MQTT entity or Agent release is needed.

## Home Assistant notification layer

App events contain machine facts only. The Home Assistant notification layer is intentionally simple:

```text
machine event
→ trigger.id
→ choose
→ direct action
```

Canonical DH Sync 0.6.0 resources are:

- `dashboards/ru/10_pve_proxmox.yaml` — Proxmox View, stable path `dh_pve_agent`;
- `dashboards/ru/11_pve_ups.yaml` — UPS View, stable path `dh_pve_agent_ups`;
- `packages/common/dh_pve_agent_package.yaml` — shared HA helpers, Recorder and Logbook;
- `packages/locales/ru/dh_pve_agent_notification_local_package.yaml` — portable Russian notifications via `persistent_notification.create`.

DH Sync installs the canonical Packages automatically. Do not manually install a duplicate notification package with the same automation ID. The source YAML and its optional header version are managed through GitHub; panel composition is managed only by DH Sync.

Site-specific notification delivery is configured at the site. Do not install duplicate automations with the same automation ID.

PVE backup failures: the agent publishes the existing non-retained
`event.dh_pve_agent_backup` / `backup_job_failed` event with the UPID,
`job_name`, overall `error`, and verified guest-level `id`, `kind`,
`status`, optional `name` and `error`. The canonical Russian notification
package adds one independent handler delivering a local persistent HA
notification with failed VM/CT IDs, errors, and successful-guest count.
Site-owned automation can consume the same backup event for additional delivery channels.
Older failures from initial startup are not replayed as new alerts.

Event data is read directly from `trigger.to_state.attributes`. Events remain transient; states remain available through MQTT sensors. No legacy YAML migration is required.

## UPS status, charger and battery semantics

Canonical UPS status is derived from NUT tokens into stable machine states such as `online`, `on_battery`, `boost`, `trim`, `bypass`, `overload`, `low_battery` and `replace_battery`. Raw NUT status tokens remain available diagnostically. NUT `RB` / `replace_battery` is a critical UPS problem. The machine Event remains edge-based (`replace_battery_started` / `replace_battery_cleared`); the bundled local Home Assistant notification packages add a separate hourly reminder while `binary_sensor.dh_pve_agent_ups_replace_battery_problem` remains ON.

Canonical charger state is exposed as `sensor.dh_pve_agent_ups_battery_charger_status` with machine values `charging`, `discharging`, `floating`, `resting`, `idle` or `unknown`. `battery.charger.status` has priority. `CHRG`/`DISCHRG` are charger fallback evidence only when a direct charger status is not available; a present but unknown direct value is not overridden by token fallback.

Battery discharge notification milestones are fixed machine events at 90, 80, 70, 60, 50, 40, 30, 20 and 10 percent. They are independent from the configurable shutdown charge threshold. A large downward jump may report multiple crossed milestones in one Event, and persisted discharge-session state prevents duplicate milestones after restart.

`battery_fully_charged` means the reported `battery.charge` is a valid percentage greater than 99 (up to 100), with confirmed line power (`OL`, not `OB`), after observed battery operation and at least one valid charge sample at or below 99 during that cycle. Emit once per such discharge/recharge cycle; online percentage oscillations and charger-status changes never rearm it. Startup with no pending cycle emits nothing; missing or invalid charge cannot complete a cycle. The persisted checkpoint retains pending cycles and discharge milestones across restart. Upgrade from legacy charger-based completion state uses only an existing observed discharge session as evidence of a pending cycle; otherwise it waits for the next observed battery operation. A short outage with no observed sub-threshold charge does not generate a full-charge event. The existing v2 payload reports `detection_source: charge_percent` and actual previous/current charge and charger status; the latter is diagnostic context only.

`shutdown_committed` is emitted only when the App's software shutdown helper has actually committed the configured shutdown path. Native NUT FSD remains a separate fact and does not by itself imply an App `shutdown_committed` Event.

## Example notification (illustrative)

> 🌡️⚠️ PVE: high disk temperature — NVMe  
> Temperature: 78 °C · threshold: 75 °C.

The distributed Russian package formats its own localized text. Event-time facts are passed by the agent; Home Assistant does not reconstruct past events from mutable sensors.

