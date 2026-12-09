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

## SMART disk visibility across temporary QEMU Guest Agent errors

A physical SATA/HDD disk assigned to a VM using PCI passthrough is monitored by running `smartctl` inside the guest via QEMU Guest Agent. A transient QGA timeout does **not** mean that the disk or ZFS pool disappeared. The existing `sensor.dh_pve_agent_disk_*_health` remains discoverable with state `TELEMETRY_UNAVAILABLE` and attributes `telemetry_available=false`, `telemetry_error`, `last_success_at`, and `last_known_health`. Other SMART measurement entities remain unavailable until fresh measurements resume; old values are not reported as current. Stable disk identity and history are retained. Authoritative permanent inventory removal is still handled independently.

## Fan monitoring and manual RPM reference

Fan RPM acquisition reads Linux hwmon directly from `/sys/class/hwmon/hwmon*/fan*_input`, with read-only local OpenIPMI fallback when hwmon exposes no tachometers. No sensor-reading command writes fan-control settings.

Every exported tachometer input starts as a candidate channel. A physical fan is confirmed after two consecutive valid `RPM > 0` FAST observations. Confirmed IDs are persisted separately so a real fan remains exposed after an App restart even when it is currently stopped at `0 RPM`. Unconfirmed zero-RPM channels remain internal candidates and do not create Home Assistant RPM entities.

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

Collection cadence is App-owned and does not accelerate because a resource becomes busy:

- `FAST` — 10 s: CPU, temperature/frequency, RAM, Swap, fans;
- `UPS` — 10 s: NUT runtime data;
- `SLOW` — 60 s: storage usage, disk temperature, GPU inventory/temperature, host runtime diagnostics and `/etc/pve/.version` check;
- `GUESTS` — startup inventory, lifecycle journal events and a 5 s follow-up; 300 s reconciliation while the journal follower is healthy, 60 s fallback otherwise. This does not change the independent UPS shutdown-budget refresh cadence;
- `HEALTH` — 1 h: full SMART/wear and genuinely heavy health diagnostics;
- `BACKUP` — 60 s: local-node `vzdump` native task indexes and only newly discovered or active task logs, asynchronously (Cache First; explicit API fallback for unsupported sources);
- `STATIC` — startup and detected PVE configuration-version changes. Manual Refresh is the explicit full refresh path: it rebuilds topology, rescans QGA-backed passthrough storage, and sequentially refreshes every PVE collector, including guests, host, CPU, memory, storage, fans, SMART/health, disk temperature and GPU inventory/temperature. If UPS is configured, the same main Refresh request also refreshes UPS state; the dedicated UPS Refresh remains available for UPS-only refresh.

The legacy `[ups] poll_interval_seconds` configuration key is accepted only for upgrade compatibility and is ignored; UPS collection remains fixed at 10 seconds.

Manual Refresh executes the requested recovery collection sequentially rather than creating a parallel burst. If the Agent started while a VM QEMU Guest Agent was unavailable, restore the guest first and press Refresh to rebuild passthrough disk inventory and SMART state without restarting the PVE Agent. Manual PVE Refresh, UPS Refresh and UPS Scan publish retained operation state (`idle`, `updating`, `error`) with start/finish timestamps, duration and error detail so Home Assistant can show real progress without timers. For the main Refresh button, `sensor.dh_pve_agent_refresh_state` remains `updating` across the complete PVE + configured-UPS flow; `sensor.dh_pve_agent_last_refresh` advances only after the complete flow succeeds.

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

The read-only observer watches enabled NFS storages and filtered journal entries every 15 seconds. Two offline observations within 60 seconds or a matching kernel NFS timeout confirm an incident. Recovery requires fresh PVE RRD evidence; silence is not recovery. No mount access or automatic repair is performed. See [Events](EVENTS.md) for notification details.

## Hardware profiles

- [Beelink/AZW IT8613E](../hardware/beelink/README.md)
- [GMKtec K15 and PVE 8/9 acceptance](GMKTEC_K15_PVE8_PVE9.md)
- Standard Linux hwmon and passive IPMI fallback.


## DH Lib Storage (Agent 0.7.5)

The pinned library owns local SMART acquisition/projection, temperature reads
and supported-device health classification. Existing PVE disk identities,
daily history, MQTT IDs/topics and disks.json are preserved. Unsupported
protocols keep compatible display/health handling; QGA is still product-owned,
with pure shared SMART parsing but no local kernel attribution.

The full SMART scan remains every 3600 seconds (plus startup/manual refresh),
temperature every 60 seconds (sysfs first, existing standby-aware fallback).
One full read per original scan entry; ambiguous paths are excluded from
library ownership, not from existing disk entities. Shared local diagnostic
collection reuses those observations, and performs applicable ZFS/LVM/kernel
and filesystem reads on the same hourly cycle. No new thread, timer, fast-loop
global scan, duplicate statvfs or replacement of PVE storage.cfg/.rrd.
Hourly bounded journal coverage can be incomplete; ownership gaps and failed
sources remain UNKNOWN. Standby/failure/unsupported results are not a fresh
healthy result. The existing full SMART read retains its previous arguments.

Storage state is separate (storage-diagnostics.json). The existing
disks.json checkpoint/outbox and QoS1 delivery own MQTT events. Overlapping
SMART/media/wear/NVMe/power and PVE capacity events retain their existing
owners; new storage integrity/interface/filesystem/metadata events are
published as storage_diagnostic on the existing Diagnostic topic. The
sensor.dh_pve_agent_storage_diagnostics entity holds hourly diagnostic
facts/active incidents; its status is not a replacement for individual
disk health. An empty, acknowledged disk outbox is not reread every five
seconds; startup, SMART collection and pending delivery retain the existing
checkpoint semantics. Existing notification automations are not rewritten here.

Owner acceptance: compare the existing Agent CPU graph and observed disk I/O
against 0.7.4 over equivalent normal operation including a full hourly cycle.
No CPU increase attributable to Storage is acceptable. Real physical device
parity and resource non-regression are not established by source delivery.

### Storage coverage (Agent 0.7.6)

Storage 0.2.1 forwards source-specific capability_details on the existing
Storage diagnostics entity. Verified no imported ZFS pools is N/A; an
unverified command result remains unknown. ext4 counters are deduplicated
per filesystem device, with per-mount read-only semantics preserved.
Uniquely named existing SMART observations are forwarded even when their
generation cannot be verified; the library rejects unverified ownership
and explains why. Ambiguous scan basenames remain explicit product context.
The RU/EN View shows these details, including unavailable/last-known
observations, without new acquisition or publication schedules.

### NVMe SMART coverage (Agent 0.7.7)

Storage 0.2.2 evaluates the already acquired local SMART report independently
of namespace topology. Existing controller paths such as /dev/nvme0 remain
unchanged. Stable report identity deduplicates shared diagnostics; verified
controller/namespace association is only required for local kernel and pool
attribution. Guest reports remain product-owned. No additional scan or read.
