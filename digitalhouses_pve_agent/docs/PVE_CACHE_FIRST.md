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

## 0.6.6: passive UPS and guest temperature

Historical implementation: guest SMART and temperature were superseded by local-only Storage 0.3.0 in Agent 0.7.8. Other QGA functions remain.

The dashboard commissioning inspection uses the local inventory and RRD only if the node and every local guest record are at most 30 seconds old, have valid running/stopped state, and agree with the local config inventory. Missing, stale, future-dated, inconsistent or unsupported records fall back to the existing live qm/pct reader. The CLI policy preflight and independent root activation preflight keep the original live reader. NUT checks and shutdown authority are unchanged.

Read-only live comparison of the candidate inventory reader: HOME PVE 8.4.21, 2 running VMs and 6 running CTs; GMKtec PVE 9.2.28, 1 running VM and no CTs. Exact running-ID parity with qm/pct on both hosts. This is not an actual UPS shutdown or activation test.

Temperature-only SMART commands retain `-A -j -n standby` and are grouped in bounded batches of 2–4 paths per running guest. Each disk has an explicit output frame and exit status. A completed malformed frame permits the existing single-disk compatibility path; a transport timeout or incomplete operation reports unavailable without immediate duplicate guest work. Single-disk commands and hourly full SMART health reads remain unchanged. Multi-disk QGA behavior covered by regression tests; physical multi-disk live acceptance remains pending.

HOME point measurements, whole service cgroup CPU as a percentage of one logical CPU: 0.6.1 14.2%, 0.6.4 9.8% over 784 seconds, 0.6.5 3.89% over 484 seconds. Different short observation windows including startup: preliminary, not a controlled benchmark. 0.6.6 post-release measurement is pending.

## 0.6.7: Files First PCI/USB passthrough inventory

Inspected the installed PVE 8.4.21 and 9.2.28 QemuServer PCI/USB parsers; both resolve direct selectors and node-local resource mappings, then validate hardware through PVE::SysFSTools. Read current VM configuration (not snapshot/PENDING entries), PCI vendor/device/class and single-path mapping subsystem/IOMMU/mediated-device facts from sysfs, plus USB port and VID/PID selectors and simple validated node-local mappings. Preserve the exact existing schema-1 output and downstream ownership/ambiguity resolution.

This is a conservative subset, not a reimplementation of the full PVE configuration grammar. Unknown/escaped options, mediated devices, complex mapping paths, multiple local alternatives, unreadable/changed hardware or inconsistent input fall back to the existing bundled native Perl helper for the requested batch; errors and last-good topology are handled by the existing path. No new polling or command execution on successful file reads. lspci catalog names and udev properties remain unchanged; QGA, UPS, backup and MQTT contracts are unchanged.

Read-only candidate comparison on HOME: all eight VM configs, two PCI and one USB assignment; exact normalized schema-1 parity, file-reader process CPU 0.001102 s. GMKtec: both VM configs, no PCI/USB assignments; exact parity, file-reader process CPU 0.000227 s. These are point measurements, not a comparative CPU benchmark. No real PVE 9 passthrough or physical resource mapping acceptance yet; regression tests exercise direct multifunction slots, current/pending sections, valid/invalid mappings and fallback.

## 0.6.8: Files First backup pools and legacy cron

Installed PVE 8.4.21 and 9.2.28 source audit: PVE::AccessControl parses pool records from user.cfg (PVE 9 adds network membership); PVE::API2::Pool and upstream PVE::API2Tools::get_resource_pool_guest_members use direct VM membership, not recursive child membership. Read only pool VMIDs and join .vmlist; do not expose ACLs, users, tokens or other unrelated data. Preserve empty pools and implicit parents, skip removed guests, apply existing node filtering. Nested pool compatibility fallback uses GET /pools with poolid. Duplicate or malformed membership declines to the API.

PVE::VZDump::Common::parse_vzdump_cron_config uses SHA-1 of the exact cron file plus a one-based job ordinal. The supported generated subset preserves these IDs, active/disabled state, positional VMIDs, all/exclude, pool, node, storage and normalized daily/day-of-week schedules. Unknown options, unusual quoting, malformed or unsupported schedules retain authoritative API fallback; the reader never executes cron text. Job cache keys both jobs.cfg and vzdump.cron. Modern jobs and history contracts remain unchanged.

Read-only synthetic comparison against the installed Perl parsers on HOME and GMKtec: three legacy jobs (explicit guests, disabled all/exclude, pool) and three pools (including nested/empty) matched consumed fields and membership. Read-only real history/coverage comparison with the candidate adapter and existing installed BackupReader matched on HOME (10 runs, one configured job) and GMKtec (zero runs/jobs), no native fallback. Neither host has real legacy jobs or pools; physical acceptance of these specific configurations is not demonstrated. No production file writes or backup runs.

## 0.6.9: passive guest-state runtime fallback

The approved Files First scope ends with passive UPS diagnostics: complete fresh RRD first, then local runtime files, then existing qm/pct live compatibility fallback. Installed PVE 8.4.21 and 9.2.28 QemuServer/LXC check_running entry points and public upstream Helpers/LXC sources were inspected. QEMU running identity uses its runtime PID file and process identity; LXC uses the abstract /var/lib/lxc/<vmid>/command socket table in /proc/net/unix. Cgroups are not needed as a substitute for those sources.

Verify local config membership against .vmlist before and after the runtime read, inspect QEMU PID, process start time, executable and matching -id/-pidfile, and compare two runtime observations. Missing/invalid source, stale or reused PID, unknown runtime guest or changing identity falls back to qm/pct. No runtime file writes and no socket connections. This is a passive estimate, not shutdown authority. Existing critical preflight still uses its original live CLI; no change to the shutdown budget formula or NUT checks.

Read-only exact running-membership comparison on HOME (2 VM, 6 LXC) and GMKtec (1 VM, 0 LXC) passed; runtime-reader CPU 0.002108 and 0.001111 seconds respectively. Point measurements exclude the inventory wrapper and do not establish whole-agent CPU savings. No live start/stop, migration or UPS activation test; changing and invalid observations are covered by synthetic regressions.

## Follow-up

Measure the whole service cgroup after upgrade using equal observation windows. Stop speculative optimization while the preliminary target is met. The six approved Files First targets are implemented through 0.6.9, with explicit compatibility and critical-safety fallbacks. Monitor production parity and whole-service CPU over sustained equal windows before further optimization. Shared RRD snapshots and other unrelated micro-optimizations remain deferred. Preserve live safety preflight and authoritative fallbacks. Do not relax UPS protection checks to improve the CPU graph.
