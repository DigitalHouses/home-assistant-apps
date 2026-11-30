# Architecture and Home Assistant integration

[Back to overview](../README.md)

## Architecture

The App is the source of truth for acquisition, calculations, thresholds, problem state, topology, UPS interpretation and effective policy. Home Assistant is a light client for UI, explicit Recorder history, notifications and user configuration input.

Normal data-source priority on Proxmox VE 8.x is:

1. `/proc` and `/sys`;
2. `/etc/pve` configuration and PVE-maintained cache/status files;
3. a subprocess only when there is no suitable cheap source;
4. `pvesh`/API actions only for rare or on-demand work, except for the
   explicitly bounded read-only backup history observer in its own worker.

A failed cheap parser/source is reported as unavailable/problem state. The daemon does not fall back permanently to heavy `pvesh`, `qm`, `pct`, `pvesm` or QGA polling loops.

## MQTT presentation

Collection and Home Assistant publication are separate concerns. Continuous telemetry is published through independent retained groups rather than one monolithic state object.

The normal publication windows are:

- `NORMAL` — 15 min;
- `DETAIL` — 5 min.

`DETAIL` is selected per domain and only changes MQTT presentation frequency. It never increases collector frequency, SMART frequency, NUT polling cost or command/API depth. Meaningful discrete changes publish immediately. Retained PVE problem state also updates immediately; only user-facing PVE problem/recovery machine events are delayed by the configured debounce.

Canonical Home Assistant entity prefixes are:

- PVE: `dh_pve_agent_*`;
- UPS: `dh_pve_agent_ups_*`.

The supported Home Assistant topology is one PVE Agent per Home Assistant instance. Every MQTT Discovery component therefore uses a deterministic Home Assistant identity: `unique_id = <entity object_id>_id`. The stable PVE machine/instance ID remains in the MQTT namespace and MQTT device identity for broker-level isolation and cleanup, but is not part of the Home Assistant entity `unique_id`. Multiple PVE Agents may share one MQTT broker when they are consumed by separate Home Assistant instances.

Legacy MQTT Discovery identities are removed through retained tombstones during migration so old and canonical entities do not coexist indefinitely.

## Canonical resources

See [DH Sync compatibility](DH_SYNC_COMPATIBILITY.md) for the MQTT declaration, Views and Packages. The published release bundles DH Lib Sync 1.1.0 and DH Lib Telemetry 1.1.0; see [pinned libraries](../LIBRARIES.md). Dashboard resources are independent of the installed agent release. Older agents may not expose newer entities.

The canonical Russian Proxmox View uses Mushroom, button-card, auto-entities, entity-progress-card-template and mini-graph-card; the UPS View uses Mushroom. Install required Lovelace custom cards in HA (DH Sync is not their installer). The two Views are not stand-alone dashboard panels. DH Sync owns placement and access.

## Identity and local storage

Product ID: `digitalhouses_pve_agent`. Service: `digitalhouses_pve_agent.service`. MQTT base: `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`. HA entities: `dh_pve_agent_*`.

Runtime: `/opt/digitalhouses/digitalhouses_pve_agent`; configuration: `/etc/digitalhouses_pve_agent`; state: `/var/lib/digitalhouses_pve_agent`. The local CLI uses a volatile snapshot under `/run/digitalhouses_pve_agent`.

## Backup monitoring

The same read-only history worker also resolves
configured backup job membership from PVE job and guest inventories.
Configured coverage is not proof of a successful or scheduled backup.
Disabled jobs do not cover guests; ambiguous selectors remain unknown.
The separate coverage sensor shares the existing retained MQTT history
payload, with its own bounded HA attribute view. No second task/log scanner
or duplicate failure notification is introduced.


The Proxmox View shows a compact collapsible `vzdump` run tree: date/time,
verified job name (or `vzdump` when unknown), result, elapsed time and
a size *only when its meaning is known*. Successful runs are collapsed by
default; failed, running and unknown runs expand to show actual VM/LXC
statuses. Skipped guests are not counted as completed. The native Proxmox
API reports task outcomes; job identity comes from the explicit scheduler
job ID in the task log, not inferred from coincidental schedules.

`sensor.dh_pve_agent_backup_history` carries bounded ready-to-render run
attributes. `number.dh_pve_agent_backup_history_limit` controls the last
1–50 runs (default 10) via persistent MQTT Number without restarting the
agent. `event.dh_pve_agent_backup` emits `backup_job_completed` and
`backup_job_failed` for newly observed terminal runs, not old completed
tasks during initial backfill. Events use QoS 1 and a persisted delivery
outbox, but broker ACK does not guarantee a Home Assistant event consumer
was online.

**Size semantics:** `archive` is the actual local archive file size
(from `archive file size`); `processed` is source data processed
(from `transferred`). PBS stored/compressed/deduplicated bytes are **not**
inferred from the PVE log; use PBS Agent for those. PVE 8.4.21's PBS
LXC logs report `root.pxar: had to backup X of Y`: `Y` is the
logical backup data size, while `X` and the compressed size describe
the incremental transfer. In the same way, a VM `transferred 32 GiB`
entry describes processed data even when 100% was reused. If size
cannot be verified, the tree leaves it empty. Without a confirmed
scheduler job ID, the branch says `vzdump · <storage>`, not the name
of a potentially unrelated configured schedule. Unavailable task
API/log data does not become a false backup success.

The observer reads active and archived tasks (`--source all`) using read-only native `pvesh get` operations at most once
per 60-second scan, with completed-log caching and one independent worker.
It does not create, run, delete or reschedule backup jobs; PVE/UPS core
collection and NUT protection are unaffected. It reads only the local
node's `vzdump` tasks. The frontend tree requires the already-used
`custom:button-card` component. See release notes for the status of live acceptance.

