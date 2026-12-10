# Hardware, monitoring and diagnostics

[Back to overview](../README.md)

## Hardware inventory and CPU

System and motherboard identification, CPU topology (sockets, physical cores, logical CPUs and threads per core / SMT), memory modules, physical GPU, storage, cooling, and VM/LXC hardware assignments are available according to host capabilities. Hyper-Threading is Intel's name for SMT; threads per core are detected, not assumed.

CPU frequency is collected from available Linux cpufreq policies: current average, observed minimum/maximum and policy limits, driver and governor where available. Thermal throttling is detected from hardware counter changes, not inferred from temperature alone.

CPU Package Power (W), introduced in 0.7.0, uses Linux powercap RAPL package energy deltas over monotonic intervals; only physical package domains are summed. Unsupported, invalid or ambiguous samples remain unavailable. It is not whole-server power consumption.

The host CPU shares are User (including nice, excluding guest), System, Guest (KVM, including guest_nice), IOWait, IRQ + SoftIRQ, and Idle. Steal is included in the denominator but not shown as a separate share. The canonical Recorder includes all six; the stacked and individual 24-hour graphs deliberately omit Idle so active work is easier to inspect. Agent CPU measures the service cgroup including subprocesses: 100% is one logical CPU, not the whole host. Overload is asserted above 80% for 300 s and cleared below 40% for 120 s.

## Physical disk diagnostics

The UI distinguishes HDD, SATA SSD and NVMe; type determines the temperature policy and displayed measurements. SMART health is computed on the agent, independently of the adjustable temperature-notification thresholds.

| Health policy | Warning | Critical |
| --- | ---: | ---: |
| HDD temperature | 50 °C | 60 °C |
| SSD temperature | 70 °C | 80 °C |
| NVMe temperature | 75 °C | 85 °C |
| Wear used | 70% | 90% |

SMART failures and nonzero NVMe critical warnings are critical. Media errors, reallocated/pending/uncorrectable sectors and other supported error counters contribute to health; increases in concerning error counters are critical. An increase in unsafe shutdowns is a warning and has a separate event. Verified wear increases generate events, including crossed 70/90 percent thresholds; the first valid observation establishes a baseline without an event. See [Events](EVENTS.md) for supported sources and limitations. Missing attributes are unknown, not zero. The overall SMART failure notification is based on actual SMART pass/fail, not every health classification.

## CPU temperature and physical GPU inventory

The public CPU temperature entity is always `sensor.dh_pve_agent_cpu_temperature`. The collector chooses Intel `coretemp` package readings or AMD `k10temp`/`zenpower` (`Tdie` first, then `Tctl`) internally. Raw disk and GPU hwmon temperature channels are never substituted for CPU temperature.

Only physical, user-relevant PCI GPUs appear in the GPU inventory. BMC service VGA (ASPEED) and common emulated VGA devices are omitted; a real passed-through GPU remains visible with its VM owner. GPU temperature is reported only when available to the Proxmox host, never estimated across PCI passthrough.

## Local physical disk ownership

DH Lib Storage monitors physical disks accessible to the local PVE OS. Disks behind a passed-through controller are monitored by the local PBS Agent in the receiving VM. Verify PBS coverage before retiring guest monitoring; no QGA SMART or temperature fallback. Local MQTT IDs and history are preserved. Missing/stale evidence is unavailable, not healthy. The existing health sensor retains telemetry availability, error, last-success time and last-known health.

## Fan monitoring and manual RPM reference

Fan RPM acquisition reads Linux hwmon directly from `/sys/class/hwmon/hwmon*/fan*_input`, with read-only local OpenIPMI fallback when hwmon exposes no tachometers. No sensor-reading command writes fan-control settings.

Normal hwmon readings remain on the 10-second FAST cycle. The local IPMI fallback uses a 60-second cache only while all positive fan channels are already confirmed; new candidates, failed reads and zero-only reports retain FAST retries. Manual Refresh and startup fan-control recovery use a fresh IPMI read. This reduces regular BMC subprocesses without changing fan control; a change in a confirmed IPMI reading can take up to 60 seconds to be observed.

Every exported tachometer input starts as a candidate channel. A physical fan is confirmed after two consecutive valid `RPM > 0` hardware observations (not repeated copies of an IPMI cache entry). Confirmed IDs are persisted separately so a real fan remains exposed after an App restart even when it is currently stopped at `0 RPM`. Unconfirmed zero-RPM channels remain internal candidates and do not create Home Assistant RPM entities.

Stable fan identity uses the hwmon chip, resolved underlying device and fan channel rather than the volatile `hwmonN` directory number. The diagnostic fan summary reports confirmed `count` plus `candidate_count`, `confirmed_count` and `unconfirmed_count`.

On the verified Beelink/AZW IT8613 `it87.2608/fan2` channel, a readable **0 RPM** is an actual fan-stop state even at first startup. This physical channel is shown immediately in RPM-only monitoring and persisted as confirmed. This exception does **not** apply to the adjacent unused `fan3` input or arbitrary hwmon channels. No fan speed is changed.

Unconfirmed fan candidates are omitted from normal MQTT Discovery. They are never tombstoned merely because they are still in debounce or currently report `0 RPM`: neither condition proves that a physical fan is absent. Explicit Device Discovery tombstones remain reserved for authoritative migrations/removals that are independent of live fan-presence inference.

`pwm*` and `/sys/class/thermal/cooling_device*` are not used as proof of a physical fan or as RPM sources. Beelink/AZW driver installation, verification and rollback are documented separately in the [Beelink/AZW hardware guide](../hardware/beelink/README.md).

Each confirmed fan exposes a Home Assistant MQTT `number` entity named `Fan N 100% RPM`, with an ordinary numeric input box (0..30000 RPM). Enter the known physical maximum for that specific fan. The App persists the value by stable fan ID in `/var/lib/digitalhouses_pve_agent/fan_max_rpm.json` and reports `Fan speed % = current RPM / user-entered max RPM × 100` (rounded, capped at 100%). For example, 850 RPM with 1700 configured means 50%.

The existing `sensor.dh_pve_agent_fan_*_speed` remains as the compatibility/UI sensor: its state is the agent-calculated percent, and its `rpm`, `rpm_percent` and `max_rpm` attributes come from the **same MQTT sample**. Separate numeric `sensor.dh_pve_agent_fan_*_rpm` and `sensor.dh_pve_agent_fan_*_rpm_percent` entities are intended for Recorder and history graphs (only these two are in the package's fan Recorder whitelist). With an unset limit (max_rpm=0), the percent state is a deliberate numeric 0% placeholder so every confirmed fan appears in percentage graphs. This is **not** a measured 0% or proof of a stopped fan; inspect max_rpm to distinguish it. Actual raw RPM is always preserved independently.

**Max RPM = 0 means not configured**: the speed-% sensor publishes numeric 0 for an available tachometer, rather than becoming unavailable. If the tachometer itself cannot be read, percent stays unknown. No automatic learning, forced full-speed runs, calibration button, PWM duty changes, or BMC/IPMI fan-control writes are performed by the running App. Changing the number changes only the monitoring denominator and does not change the physical fan speed.

Legacy automatically calibrated maxima from `fan_calibration.json` are intentionally **not imported** into the manual values. For safety when upgrading from previous releases, the startup path can still restore fan control that was left pending by an interrupted **old** calibration. It never initiates a new one. Obsolete calibration diagnostics and button are retired via MQTT Discovery cleanup.

### Beelink / AZW IT8613E host profile

For Beelink/AZW mini PCs that require the newer upstream `it87` driver to expose IT8613E fan RPM, use the repository-owned host profile in `hardware/beelink/`.

The profile is intentionally separate from the generic App installer. It installs the pinned driver through the native Proxmox/Debian path — APT headers and DKMS, `depmod`, `modules-load.d` and `modprobe` — without replacing the stock Proxmox kernel module. It is idempotent, has a read-only `--check` mode, verifies `fan2_input` and the real `digitalhouses_pve_agent` collector, and includes a symmetric uninstall path.

See `hardware/beelink/README.md` for the standalone install/repair command, read-only `--check`, reboot handling and rollback. For production, the profile is taken from the same canonical release tag as the installed Agent. Development/recovery use of another ref must be explicit.

## OOM and Memory Pressure diagnostics

Passive, read-only memory diagnostics sample the host and running LXC guests every 10 minutes by default. Set `number.dh_pve_agent_memory_check_interval` in Home Assistant to 10, 20, 30, 40, 50 or 60 minutes. Kernel OOM messages and LXC cgroup-v2 OOM counters are always recorded without a threshold. PSI `full total` becomes a Home Assistant incident only when the increase reaches at least 5% of the actual elapsed observation window (30 seconds per 10 minutes, 180 seconds per hour); consecutive nonzero intervals are merged into one episode once the threshold is reached. Events seen only inside a VM's guest OS cannot be detected by the PVE host.

The agent retains 30 days of events **and every PSI interval delta, including zero and small delays**, at `/var/lib/digitalhouses_pve_agent/memory_diagnostics.json`. Raw PSI samples are local-only and never published to Home Assistant. Pressure events recorded before 0.5.57 remain in local 30-day history but are excluded from the new HA incident table because their severity was not verified against an elapsed observation window. `sensor.dh_pve_agent_memory_history` publishes the newest 60 events, the full count and a truncation indicator to avoid oversized Home Assistant attributes; an unreadable source is marked unknown rather than treated as healthy. Memory diagnostics are displayed in the [canonical Proxmox View](../dashboards/ru/10_pve_proxmox.yaml). No guest commands, memory tuning or restart actions are performed by this collector. OOM and PSI start/recovery events are documented in [Events](EVENTS.md).

## Fixed collection cadence

Native PVE acquisition and publication cadence remain App-owned. Storage acquisition deadlines are library-owned:

- `FAST` — 10 s: CPU, temperature/frequency, RAM, Swap, fans;
- `UPS` — 10 s: NUT runtime data;
- `SLOW` — 60 s: GPU inventory/temperature, host runtime diagnostics and `/etc/pve/.version` check;
- `STORAGE_CAPACITY` — 900 s: existing native Proxmox storage capacity data;
- `GUESTS` — startup inventory, lifecycle journal events and a 5 s follow-up; 300 s reconciliation while the journal follower is healthy, 60 s fallback otherwise. This does not change the independent UPS shutdown-budget refresh cadence;
- `STORAGE` — library-owned deadlines: SMART/topology/LVM/ext4 3600 s, temperature/kernel 60 s, ZFS 900 s; driven by the existing agent loop, no separate task;
- `BACKUP` — 60 s: local-node `vzdump` native task indexes and only newly discovered or active task logs, asynchronously (Cache First; explicit API fallback for unsupported sources);
- `STATIC` — startup and detected PVE configuration-version changes. Manual Refresh also rebuilds topology and refreshes operational PVE data: guests, host, CPU, memory, storage capacity, fans, cached disk temperature and GPU. Storage uses its ordinary update() and read-only Snapshot, never forced full SMART; UPS uses its own schedule and dedicated Refresh.

The legacy `[ups] poll_interval_seconds` configuration key is accepted only for upgrade compatibility and is ignored; UPS collection remains fixed at 10 seconds.

Manual Refresh collects the operational data sequentially. Topology retains unrelated QGA ping/status; Storage never executes a guest command. Manual Refresh does not force an early full SMART cycle. Memory incident scans are independent of the main Refresh. Manual PVE Refresh, UPS Refresh and UPS Scan publish retained operation state (`idle`, `updating`, `error`) with start/finish timestamps, duration and error detail so Home Assistant can show real progress without timers. The main PVE Refresh state covers only its requested operational collectors and publication; `sensor.dh_pve_agent_last_refresh` advances after that operation succeeds.

## Recorder

Recorder configuration is an explicit whitelist. Continuous history is kept only for useful metrics such as CPU, RAM/Swap, fan raw RPM and RPM %, storage usage, disk temperature/wear, GPU temperature and selected UPS telemetry/status.

Rich presentation, debug diagnostics, the static `sensor.dh_pve_agent_version` and `sensor.dh_pve_agent_started` metadata entities, and MQTT Event entities are intentionally not Recorder history.

Current-month line-power outage incidents are stored alongside the existing
monthly city-power statistics in `line_power_statistics.json`; the pre-existing
count and online/offline/unknown durations remain authoritative. The existing
`sensor.dh_pve_agent_ups_line_power_outages_month` exposes recent rows through
its `outages` attribute, with the full month's events retained locally.
NUT Boost/Trim/Bypass/Overload intervals are recorded in the same monthly event view without incrementing the outages counter. Uncertain observations and collection-start dates are explicit, and earlier
aggregates are not fabricated as individual incidents. Dashboard example:
[Canonical UPS View](../dashboards/ru/11_pve_ups.yaml).

## Passive NFS monitoring

The read-only observer checks local storage configuration every 15 seconds. When no NFS storage is enabled on this node, journal and RRD reads are skipped, the inactive cursor is reset once, and history, incidents and pending delivery are preserved. Monitoring resumes automatically when NFS is enabled. With enabled NFS storage, filtered journal entries are read every 15 seconds. Two offline observations within 60 seconds or a matching kernel NFS timeout confirm an incident. Recovery requires fresh PVE RRD evidence; silence is not recovery. No mount access or automatic repair is performed. See [Events](EVENTS.md) for notification details.

## Hardware profiles

- [Beelink/AZW IT8613E](../hardware/beelink/README.md)
- [GMKtec K15 and PVE 8/9 acceptance](GMKTEC_K15_PVE8_PVE9.md)
- Standard Linux hwmon and passive IPMI fallback.


## DH Lib Storage 0.5.0

One bound local LinuxSource and StorageMonitor use the existing collection loop.
Storage owns its acquisition deadlines; the PVE scheduler has no SMART or
disk-temperature task. The agent calls update() and reads snapshot() by reference.
The immutable library owns eligible physical disk discovery,
SMART and temperature collection, legacy disk identity, Health, Reasons, Delta,
ZFS/LVM/ext4/kernel diagnostics, persistent baselines and event generation.
The agent projects library facts into existing local MQTT IDs, product daily
statistics, retained groups and notification envelopes; it never runs a second
SMART parser, collector or baseline calculation.

Initial SMART and ZFS are coalesced by Storage. Temperature and incremental
Kernel Journal are due every 60 seconds, ZFS every 900 seconds, full SMART and
local integrity diagnostics every 3600 seconds. Native PVE RRD capacity retains
its independent 900-second schedule. No extra worker, timer, service, remote
statvfs, journal follower or guest Storage commands. Storage owns cursor,
generation/ownership checks and targeted refresh. Snapshot reads do not trigger
collection or repeated publication. PVE retains configurable product temperature
and logical capacity alerts, independent from common library diagnostic conditions.

The existing storage-diagnostics.json is retained. Trusted local legacy
checkpoints are supplied to the library on initial migration; guest baselines
are excluded. Existing daily data, last-known display evidence, pending product
events and local MQTT history remain intact. The library pending_events()
outbox is authoritative: the existing durable product queue accepts its events
before acknowledge(); previous queued events survive. Legacy SMART/power/wear
notification event types are projections of the library events, not a second
classifier. Threshold wear facts and other diagnostic events use the existing
storage_diagnostic envelope. The Storage diagnostics entity exposes independent
ZFS freshness and the latest common facts/active incidents.

Install and verify local PBS Agent coverage on receiving VMs before upgrading.
The PVE guest disk entities retire after this handoff; their history is not
automatically moved between agent namespaces. CPU and I/O acceptance must be
measured on the actual agents against comparable operation on 0.7.4, including
a full hourly cycle. Standalone library measurements are not agent acceptance.
