# Practical monitoring and UPS examples

[Back to overview](../README.md)

Historical captures and illustrative examples, not live measurements.

## VM / LXC and hardware passthrough

The topology tree brings guests and physical assignments together. Green means running; white means stopped. Example adapted from a real host, with guest names anonymized:

```text
PVE
├─ USB 8087:0026
│  └─ Intel Corp. AX201 Bluetooth
├─ VM 2/8
│  ├─ ⚪ 777 · Web VM
│  ├─ ⚪ 900 · Windows 11
│  ├─ ⚪ 1000 · HA Test
│  ├─ ⚪ 1101 · HA Demo
│  ├─ ⚪ 2001 · HA Lab
│  ├─ 🟢 2222 · Home Assistant
│  │  └─ USB 1a86:7523
│  │     └─ QinHeng CH340 serial converter
│  ├─ 🟢 2223 · Media Server
│  │  ├─ PCI 0000:00:02.0
│  │  │  └─ Intel Alder Lake-N UHD Graphics
│  │  └─ PCI 0000:00:17.0
│  │     └─ Intel Alder Lake-N SATA AHCI Controller
│  └─ ⚪ 99101 · HA Production
└─ LXC 6/9
   ├─ ⚪ 101 · PostgreSQL Test
   ├─ ⚪ 149 · Climate DB
   ├─ 🟢 1011 · Web Server
   ├─ ⚪ 1102 · Demo
   ├─ 🟢 1221 · Ansible
   ├─ 🟢 1224 · PostgreSQL
   ├─ 🟢 1237 · Uptime Kuma
   ├─ 🟢 10001 · WordPress
   └─ 🟢 10004 · Documentation
```

A disk behind a passed-through SATA controller is normally invisible to host SMART tools. With QEMU Guest Agent and smartctl available in the guest, the agent can retrieve physical disk SMART data, temperature and wear while preserving stable disk identity. A temporary guest-agent failure is reported as telemetry unavailable, not a missing or healthy disk.

PCI-passed GPUs remain identifiable with PCI address and VM owner; temperature and usage are not invented when the host cannot measure them. PCI/USB assignment inventory reads current VM configuration, mappings and sysfs directly for supported configurations. Complex or uncertain inputs retain the native Proxmox helper fallback; ambiguous ownership is never guessed.


## Advanced fan monitoring

Different fans have different physical limits. The agent detects real tachometers, exposes raw RPM, and supports a manually configured per-fan maximum RPM reference. This allows meaningful relative comparison.

| Fan (illustrative) | Actual | Reference | Relative |
| --- | ---: | ---: | ---: |
| FAN 1 | 1,800 RPM | 2,400 RPM | 75% |
| FAN 2 | 3,000 RPM | 6,000 RPM | 50% |
| FAN 3 | 900 RPM | 1,200 RPM | 75% |

Both RPM and RPM % are recorded, including the joint CPU/RAM/Swap/fan graph. A zero reference is not configured; its displayed percentage is a placeholder, not measured fan speed. Monitoring does not change physical fan speed or run automatic calibration.

Hardware support includes Linux hwmon, passive IPMI, [Beelink/AZW IT8613E](../hardware/beelink/README.md) and [GMKtec K15](GMKTEC_K15_PVE8_PVE9.md).

## OOM and memory pressure

High memory usage is not the same as actual memory pressure. The agent observes kernel OOM records, LXC cgroup counters and PSI stalls. It retains a 30-day incident history with bounded HA presentation. Guest-OS-only VM OOM events are outside host visibility. Example incident table (illustrative):

| Date | Source | Incident |
| --- | --- | --- |
| 29 Nov 03:14 | PVE | OOM kill |
| 28 Nov 11:20 | CT 1224 | Memory pressure |
| 25 Nov 08:42 | PVE | Memory pressure |

## Problems, events & notifications

The agent calculates problem states, exposing individual `binary_sensor` entities with `device_class: problem`, a count and list of active problems, and semantic transitions. Home Assistant does not need to reconstruct hardware diagnostics using custom templates.

```text
🟠 Proxmox — 3 active problems
├─ CPU temperature high
├─ Storage usage high
└─ SMART failed
```

The current canonical package handles **57 event types** plus an hourly replace-battery reminder. Events include CPU throttling, disk/GPU temperature, storage capacity, NFS, SMART failure/recovery, unsafe shutdown and wear increases, agent CPU overload, host/LXC OOM, memory pressure start/recovery, backup failures and a rich UPS event catalog. Events carry event-time context, use non-retained QoS 1, and selected categories have persistent delivery queues.

```text
🌡️⚠️ PVE: high disk temperature
NVMe · 78 °C · threshold 75 °C

💾⚠️ PVE: unsafe shutdown counter increased
12 → 13 (+1)
```

Illustrative English messages; the canonical notification package is Russian. The local automation flow is machine event → `trigger.id` → choose → direct action (`persistent_notification.create`). See the [complete event catalog and limitations](EVENTS.md), including delivery limitations and intentional omissions.

## Backup monitoring

Observe native PVE vzdump runs and their actual VM/LXC outcomes, durations and verified sizes. The Cache First reader uses PVE-maintained local configuration, inventory and task files; routine backup monitoring no longer starts Perl CLI tools for supported native sources. Supported legacy cron and backup pools are also file-based. Unsupported or unavailable sources use the existing read-only API fallback. Configured backup job coverage is separate from proof of a successful backup.

```text
29 Nov · 03:00 · Daily Backup
├─ ✅ VM 2222 · Home Assistant · 2:15
├─ ✅ VM 2223 · Media Server · 4:32
└─ ❌ CT 1224 · PostgreSQL · backup failed
```

Illustrative example. Successful jobs are collapsed; failed/running/unknown jobs expand. The history limit is 1–50 (default 10). A failed job triggers a notification; a successful job exposes an Event for optional automation. Logical processed bytes are not physical PBS stored bytes. No backup job is started or modified by monitoring.


### Three independent shutdown paths

```mermaid
flowchart TD
    A["On battery: charge ≤ configured threshold"] --> D["NUT FSD"]
    B["On battery: runtime ≤ shutdown budget + reserve"] --> D
    C["Native NUT Low Battery emergency path"] --> D
    D --> E["Proxmox guest shutdown sequence"]
    E --> F["Host shutdown"]
```

The two software triggers are alternatives (OR), not conditions that must both be met. The native NUT Low Battery path remains authoritative and is not replaced by the agent. The agent's software shutdown helper has a fixed NUT FSD action, not an arbitrary shell or remote power-off interface.

| Trigger setting | Range | Step |
| --- | --- | --- |
| Charge threshold | 10–30% | 5% |
| Additional runtime reserve | 60–900 seconds | 60 seconds |
| Native Low Battery | UPS/NUT policy | Device-dependent |

The software policy is edited in Home Assistant as a draft, confirmed and applied. Changes are reported only after successful activation. A displayed runtime threshold is a calculated value, not an independently fixed timeout.

### Dynamic shutdown budget

Real example from the author's UPS dashboard (29 November 2026):

| Budget component | Duration |
| --- | ---: |
| Running guests (8) | 12:20 |
| Proxmox host | 1:35 |
| **Shutdown budget** | **13:55** |
| Configured safety reserve | 3:00 |
| **Runtime trigger** | **16:55 (about 16.9 min)** |

The charge trigger in the same example is 20%. If line power is lost, either software threshold can request shutdown before the native low-battery emergency path becomes necessary.

The budget follows the configured shutdown order/timeouts, the running guest set and comparable clean shutdown history. Stopped guests are included in a separate configured-guest diagnostic budget, not the active UPS budget. The agent exposes readiness problems when guest timing is risky, including a measured shutdown close to its timeout.

### Where to configure guest shutdown in Proxmox

Select a **VM or LXC → Options → Start/Shutdown order → Edit**.

<img src="../images/guest_shutdown_order.png" alt="Proxmox Start/Shutdown order dialog: order 20, startup delay default, shutdown timeout 50 seconds" width="320">

- **Start/Shutdown order** defines ordering. Shutdown reverses startup order; guests with the same order form a shutdown stage.
- **Shutdown timeout** contributes to the configured time budget for the guest.
- **Startup delay** controls startup timing; it is not the shutdown timeout.

The agent derives the chain from Proxmox configuration; it does not require the user to maintain a second list in Home Assistant.

Real shutdown chain from the supplied dashboard (guest IDs only):

```text
[1224, 1237]
      ↓
[1011, 2222, 10001, 10004]
      ↓
[1221]
      ↓
[2223]
      ↓
PVE host
```

For example, a storage-provider VM may need to remain available until its dependents have stopped. The administrator is responsible for the guest order and timeouts; the agent shows the computed chain and potential risks.

### Shutdown history & readiness

Actual shutdown times are compared with configured values, guest by guest, without rewriting earlier records using today's configuration. An illustrative history:

```text
PVE · actual / configured
└─ 🟢 Normal shutdown · 1:42 / 5:15
   ├─ 🟢 VM 2222 · Home Assistant · 0:46 / 2:30
   ├─ 🟢 VM 2223 · Media Server · 0:41 / 2:30
   └─ 🟢 CT 1224 · PostgreSQL · 0:15 / 0:15
```

The history also shows power-failure shutdown records and available UPS hold-up evidence. Unknown measurements remain unknown. A healthy UPS does not prove that the host shutdown path is ready.

### Power quality & monthly outage history

The dashboard includes input/output voltage, battery charge, estimated runtime and load graphs. It separates real line-power failures from voltage regulation (AVR Boost/Trim) and other UPS modes.

The supplied dashboard showed three November outages and a total of 02:45:44 without line power:

| Date | Event | Duration |
| --- | --- | ---: |
| 29 Nov | Line power lost | ≈ 02:06:35 |
| 25 Nov | Line power lost | ≈ 39:00 |
| 24 Nov | Line power lost | 00:30 |

These are observed dashboard values, including its approximate-duration markers. Unknown power intervals are not treated as known uptime.

### Battery maintenance

Capability-driven controls support Standard (manual), Quick and Deep tests, stopping a test, separate Quick/Deep schedules, test-result history and the physical beeper where exposed. Scheduled tests can temporarily use a configured beeper mode; the original mode is restored after completion, failure or stop.

An hourly reminder is generated while Replace Battery remains active. Normal calibration with verified healthy input is not treated as an ordinary power outage for the status and discharge-event logic.

### Guided NUT setup & UPS diagnostics

The released agent contains a guided USB/NUT commissioning backend with Home Assistant MQTT entities for USB identification, driver selection, NUT service/server, PRIMARY, monitor and shutdown activation checks. It provides state, readiness and error reasons, including before UPS selection. The canonical RU/EN Electricity Views expose the [guided setup](UPS_GUIDED_SETUP.md) with independent protection readiness, stage-specific actions and detailed diagnostics. Existing SNMP/network installations are not rewritten by the USB wizard.

UPS diagnostics distinguish NUT connectivity, source of power, battery state, overload, replacement requirement, bypass and UPS mode. Shutdown readiness is assessed separately using the Proxmox configuration and local protection path. See [safe commissioning](UPS_SHUTDOWN_SETUP.md) before enabling or testing shutdown.

### UPS Events & notifications

The UPS diagnostic Event entity exposes **32 semantic event types**. All 32 have handlers in the current canonical Russian notification package. Each paired row below has a distinct event for entry and exit.

| Category | Notification coverage |
| --- | --- |
| Connectivity & power | NUT unavailable/restored; power state unknown/restored; line power lost/restored |
| Battery | Low, High, Replace Battery — start/clear; discharge milestones; fully charged |
| Operating modes | Bypass, Calibration, Output OFF, Overload, AVR Trim, AVR Boost, Forced Shutdown, Alarm — enter/exit |
| Protection | Software shutdown committed; applied trigger policy changed |

A power failure can produce a full sequence of notifications:

```text
🔌 Line power lost · charge 100% · runtime 54 min
🔋 Battery charge 90% · runtime 48 min
🔋 Battery charge 80% · runtime 42 min
🔌 Line power restored · outage duration 24:15
🔋 Battery fully charged · 100%
```

Illustrative English rendering of the Russian notification templates. Actual values are included when available. Discharge milestones are 90, 80, 70, 60, 50, 40, 30, 20 and 10%; each crossed threshold is handled once per discharge session. Multiple thresholds crossed between samples are combined into one event. The tracker persists discharge state across agent restarts.

Shutdown commitment includes the cause, battery charge/runtime, load, shutdown budget and reserve. Policy changes include old and new charge threshold/reserve values. Events carry event-time facts rather than recalculating an old notification from live sensors. Queued event delivery is not proof that Home Assistant displayed a notification before power-off.

See [UPS protection and shutdown policy](UPS_PROTECTION.md), [complete event catalog](EVENTS.md) and [manual NUT commissioning](UPS_SHUTDOWN_SETUP.md). Shutdown readiness changes and unsuccessful battery-test results are currently diagnostics, not separate standard notification events.
