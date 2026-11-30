# PVE Cache First — native source contract

[Architecture](ARCHITECTURE.md)

**Principles:** Cache First · Event Driven · Read Only · Minimum Subprocesses.

## Upstream evidence

PVE Manager source revisions [8.4.1](https://github.com/proxmox/pve-manager/tree/2a5fa54a8503f96d) and [9.0.3](https://github.com/proxmox/pve-manager/tree/025864202ebb6109):
- `PVE/Service/pvestatd.pm`: baseline 10-second statistics loop and versioned RRD keys.
- `PVE/API2/Cluster.pm`: native inventory and RRD dump, then API formatting.
- `PVE/API2/Tasks.pm`: active tasks, archive index and previous index; UPID-based logs.
- `PVE/API2/Backup.pm`: modern jobs.cfg and legacy vzdump.cron.

Internal formats are version-sensitive, not a public stable API contract. Recheck against installed PVE package revisions when compatibility changes.

## 0.6.4 scope

| Source | Native reader behavior |
| --- | --- |
| /etc/pve/jobs.cfg | Parse only vzdump job fields consumed by the existing coverage and history logic; cache parsed text until changed. |
| /etc/pve/.vmlist | Local VM/LXC membership, with names from the corresponding current config section. Snapshot names are not mistaken for the active name. |
| /var/log/pve/tasks/active | Running/unsaved terminal records; saved records are already in archives. |
| /var/log/pve/tasks/index and index.1 | Read newest-first, deduplicate UPIDs and preserve terminal results. |
| /var/log/pve/tasks/<starttime-last-hex>/<UPID> | Existing task log limit and parser; validate the UPID before opening a file. |

The existing BackupReader, coverage selection, 60-second reconciliation, journald triggers, MQTT entities, history/outbox and notifications remain unchanged. No new polling. The existing in-memory cache of completed logs is sufficient because reads are now cheap.

Active legacy cron jobs and pool membership use the existing authoritative API. A malformed or unavailable native source triggers the existing read-only API path for that source, with a warning, not another collection loop. No write to PVE files, no backup execution, no change to NUT or UPS shutdown safety.

## Acceptance evidence

HOME, PVE 8.4.21, read-only candidate comparison: 1 job, 17 local guests, 53 backup task records, 836 lines across three logs, last 10 parsed history runs and coverage all matched the API. Candidate CPU time was 0.0303 s for reading 10 runs with zero fallback calls; earlier measured CPU cost of three mandatory pvesh requests alone was 2.47 s per scan. These are point measurements, not a guarantee of whole-service CPU reduction.

PVE 9: task/config formats reviewed in upstream 9.0.3 source; shared format regression cases cover active/archived/rotated tasks, token UPID, missing/invalid sources, fallback, rename and configuration changes. Live read-only comparison on GMKtec PVE 9.2.28 passed: two VMs, no jobs or vzdump tasks, history and coverage match the API, zero fallbacks. The comparison used the candidate adapter with the installed inventory parser. Nonempty backup history on PVE 9 remains unverified. No claim of measured PVE 9 backup performance.

## 0.6.5: avoid false static invalidation

On HOME, two consecutive /etc/pve/.version samples 10 seconds apart showed unchanged vmlist and configuration revisions, while tasklist advanced 4171 to 4173 and kv/sdn advanced 4155 to 4156. Upstream pvestatd broadcasts SDN runtime status. The existing fingerprint already ignored tasklist; it now ignores kv/sdn only, while actual SDN configuration files, mapping files, guest inventory and other revisions remain tracked. A regression drives five successive status-only updates without another static scan, then verifies that a real guest inventory change triggers a scan.

The host collector consumes the installed pve-manager version from /var/lib/dpkg/status, with the existing pveversion -v path retained only if the package record is unavailable or invalid. The published version remains the installed package version, as before.

The audit retains direct QGA probes on actual guest/topology transitions, live SMART/temperature reads through passthrough owners, on-demand native Perl PCI resolution, and qm/pct in UPS policy preflight. These are not equivalent to the ordinary RRD cache. No changes to NUT, safety preflight, polling cadence, or guest execution.

## Follow-up

Measure the whole service cgroup after upgrade using equal observation windows. Audit remaining qm/pct/pveversion and QGA calls individually. Do not relax UPS protection checks to improve the CPU graph.
