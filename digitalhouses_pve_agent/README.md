# DigitalHouses PVE Agent

[![CI](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml/badge.svg)](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Type: Linux agent](https://img.shields.io/badge/type-Linux%20agent-555555.svg)

**Know what is happening inside your Proxmox server — from hardware temperature to backup failures and UPS shutdown readiness — directly in Home Assistant.**

A native Linux agent running on the Proxmox VE host. It collects hardware and guest data, detects problems, publishes MQTT Discovery entities and provides Home Assistant Views, historical graphs and ready-to-use notifications. It is not an HA add-on and does not require HA for local collection or the NUT shutdown path.

Current source version: `VERSION` is `0.7.1`.

[Quick start](#quick-start) · [UPS protection](#ups-monitoring--intelligent-shutdown-protection) · [CLI](#native-cli--ansible) · [Events](docs/EVENTS.md) · [Documentation](#documentation) · [Changelog](CHANGELOG.md)

## Project history & acknowledgements

This project began with a simple question: how can I monitor the CPU temperature of my Proxmox server in Home Assistant?

When I first installed Proxmox VE, I came across a [video tutorial](https://www.youtube.com/watch?v=VMEYqal-lHw) by Alex Kvazis ([@kvazis](https://github.com/kvazis)), showing how a script could bring Proxmox hardware temperature readings into Home Assistant.

As my infrastructure evolved, new challenges appeared. Physical disks passed through with SATA controllers disappeared from conventional host SMART monitoring, and passed-through GPUs became difficult to identify. Cooling was another challenge: different hardware exposed fan data in different ways, and raw RPM values could not be compared meaningfully without a per-fan reference.

Each practical problem became another feature. What started as a single temperature sensor grew into a server monitoring, hardware inventory, diagnostics, backup monitoring and power protection solution.

Special thanks to Alex Kvazis for the inspiration and his years of contribution to the Home Assistant community.

## Home Assistant overview

[![DigitalHouses PVE Agent — English Proxmox monitoring dashboard](images/pve_dashboard_en.webp)](images/pve_dashboard_en.webp)

*Proxmox monitoring in Home Assistant: hardware inventory, VM/LXC topology, disk health, backup coverage, CPU breakdown and diagnostic history. Actual dashboard capture from agent 0.5.108; private labels anonymized and a short CPU history gap visually bridged for presentation. The bridged segment is illustrative, not recorded telemetry.*

[Proxmox View (EN)](dashboards/en/10_pve_proxmox.yaml) · [Proxmox View (RU)](dashboards/ru/10_pve_proxmox.yaml)

| What you can see | What the agent does |
| --- | --- |
| Hardware inventory | System, motherboard, CPU, RAM modules, GPU, physical disks, fans, PCI/USB |
| CPU & cooling | Frequency, temperature, throttling, CPU time shares, fan RPM and normalized RPM |
| VM / LXC | Status, resources, physical passthrough ownership |
| Disk health | SMART, temperature, wear, error counters, host and guest physical disks |
| Memory diagnostics | OOM and PSI pressure incidents over 30 days |
| Backup monitoring | Native vzdump history, per-guest duration/results and configured job coverage |
| Problems & events | Per-problem binary sensors, active problem aggregation, semantic MQTT Events |
| UPS & power | NUT status, battery, monthly power history, tests, shutdown readiness |
| Management | Local CLI, HA controls, transactional updates, Ansible deployment |

## Hardware inventory & CPU diagnostics

The agent exposes CPU model, sockets, physical cores, logical CPUs and threads per core (Hyper-Threading / SMT), motherboard and system identification, RAM inventory and physical peripherals where the host exposes these facts.

Agent CPU self-monitoring uses the existing NORMAL (15-minute) / DETAIL (5-minute) adaptive publication windows, entering DETAIL above 5% and returning to NORMAL below 3% on its independent 60-second rolling average. Acquisition and sustained overload detection remain at 10 seconds; local CLI shows the latest sample. MQTT availability and problem transitions remain immediate.

CPU frequency is a separate metric with history, alongside temperature, host usage and thermal throttling detected from hardware counters. CPU Package Power (W) is derived from read-only Linux powercap RAPL energy deltas in the existing CPU collector. The temperature/power graph uses separate axes. Unsupported hardware and invalid samples remain unavailable; package power is not wall-plug or whole-server consumption. CPU breakdown distinguishes:

| User | System | Guest (KVM) | IOWait | IRQ + SoftIRQ |
| --- | --- | --- | --- | --- |
| Applications | Kernel | VM execution | I/O wait | Interrupts |

Idle is also collected and recorded but omitted from the two 24-hour active-work graphs (stacked and individual lines). Guest time is not counted twice. Agent CPU is separately measured across its systemd cgroup, including subprocesses; 100% represents one logical CPU.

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

## SMART & storage health

| HDD | SATA SSD | NVMe |
| --- | --- | --- |
| Temperature and SMART | Temperature and wear | Temperature and percentage used |
| Reallocated/pending sectors | Lifetime and supported errors | Critical Warning, spare, media errors |
| Uncorrectable errors | Physical identity | Unsafe shutdowns, written data |

The dashboard recognizes disk types and adapts icons and available metrics. It distinguishes HEALTHY, WARNING, CRITICAL and unavailable telemetry. Separate temperature notification thresholds can be set for HDD, SSD and NVMe. SMART health considers error-counter growth, wear and temperature, not only the overall pass/fail flag.

Wear used is recorded; 70% is WARNING and 90% CRITICAL. Verified wear increases generate notifications; Samsung SSD 850 EVO 1TB attribute 177 is supported using its normalized remaining endurance; other ambiguous vendor-specific SMART attributes remain telemetry-only. SMART failure/recovery, temperature and unsafe-shutdown counter increase have native Events.

## Advanced fan monitoring

Different fans have different physical limits. The agent detects real tachometers, exposes raw RPM, and supports a manually configured per-fan maximum RPM reference. This allows meaningful relative comparison.

| Fan (illustrative) | Actual | Reference | Relative |
| --- | ---: | ---: | ---: |
| FAN 1 | 1,800 RPM | 2,400 RPM | 75% |
| FAN 2 | 3,000 RPM | 6,000 RPM | 50% |
| FAN 3 | 900 RPM | 1,200 RPM | 75% |

Both RPM and RPM % are recorded, including the joint CPU/RAM/Swap/fan graph. A zero reference is not configured; its displayed percentage is a placeholder, not measured fan speed. Monitoring does not change physical fan speed or run automatic calibration.

Hardware support includes Linux hwmon, passive IPMI, [Beelink/AZW IT8613E](hardware/beelink/README.md) and [GMKtec K15](docs/GMKTEC_K15_PVE8_PVE9.md).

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

Illustrative English messages; the canonical notification package is Russian. The local automation flow is machine event → `trigger.id` → choose → direct action (`persistent_notification.create`). See the [complete event catalog and limitations](docs/EVENTS.md), including delivery limitations and intentional omissions.

## Backup monitoring

Observe native PVE vzdump runs and their actual VM/LXC outcomes, durations and verified sizes. The Cache First reader uses PVE-maintained local configuration, inventory and task files; routine backup monitoring no longer starts Perl CLI tools for supported native sources. Supported legacy cron and backup pools are also file-based. Unsupported or unavailable sources use the existing read-only API fallback. Configured backup job coverage is separate from proof of a successful backup.

```text
29 Nov · 03:00 · Daily Backup
├─ ✅ VM 2222 · Home Assistant · 2:15
├─ ✅ VM 2223 · Media Server · 4:32
└─ ❌ CT 1224 · PostgreSQL · backup failed
```

Illustrative example. Successful jobs are collapsed; failed/running/unknown jobs expand. The history limit is 1–50 (default 10). A failed job triggers a notification; a successful job exposes an Event for optional automation. Logical processed bytes are not physical PBS stored bytes. No backup job is started or modified by monitoring.

## UPS monitoring & intelligent shutdown protection

A second major capability of the same PVE Agent is **integrated UPS monitoring and safe server shutdown**. The agent connects to NUT (USB or network/SNMP), observes the electrical supply and battery, and calculates how much time the currently running Proxmox guests and host need to shut down. Monitoring and local protection do not require Home Assistant or MQTT to be available, provided the agent and NUT are running and correctly commissioned.

The [Electricity View](dashboards/ru/11_pve_ups.yaml) brings together the current UPS state, voltage/load/runtime graphs, monthly power events, battery-test history, shutdown budget and sequence, actual shutdown history and the active trigger policy.

[![DigitalHouses PVE Agent — English UPS dashboard](images/ups_dashboard_en.webp)](images/ups_dashboard_en.webp)

*UPS monitoring in Home Assistant: electrical measurements, monthly outages, guest shutdown sequence and history, battery tests, shutdown readiness and the three shutdown conditions. Actual dashboard capture with private guest names anonymized.*

[UPS View (EN)](dashboards/en/11_pve_ups.yaml) · [UPS View (RU)](dashboards/ru/11_pve_ups.yaml)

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

<img src="images/guest_shutdown_order.png" alt="Proxmox Start/Shutdown order dialog: order 20, startup delay default, shutdown timeout 50 seconds" width="320">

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

The released agent contains a guided USB/NUT commissioning backend with Home Assistant MQTT entities for USB identification, driver selection, NUT service/server, PRIMARY, monitor and shutdown activation checks. It provides state, readiness and error reasons, including before UPS selection. The canonical RU/EN Electricity Views expose the [guided setup](docs/UPS_GUIDED_SETUP.md) with independent protection readiness, stage-specific actions and detailed diagnostics. Existing SNMP/network installations are not rewritten by the USB wizard.

UPS diagnostics distinguish NUT connectivity, source of power, battery state, overload, replacement requirement, bypass and UPS mode. Shutdown readiness is assessed separately using the Proxmox configuration and local protection path. See [safe commissioning](docs/UPS_SHUTDOWN_SETUP.md) before enabling or testing shutdown.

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

See [UPS protection and shutdown policy](docs/UPS_PROTECTION.md), [complete event catalog](docs/EVENTS.md) and [manual NUT commissioning](docs/UPS_SHUTDOWN_SETUP.md). Shutdown readiness changes and unsuccessful battery-test results are currently diagnostics, not separate standard notification events.

## Native CLI & Ansible

The CLI operates locally, even if MQTT or HA is down. Status reads a cached snapshot and explicitly reports stale/unavailable data. Actual output verified after installation and quick-reference regeneration on a running Proxmox host. Network addresses and VM name below are replaced with documentation examples; measurements are a point-in-time snapshot.

```text
root@pve:~# dh-pve-agent status
DigitalHouses PVE Agent 0.6.0 | commit f40676823b40d93481a7b96d7af4dc127705edb1

SYSTEM
  Service:   active/running | uptime 332s
  Hostname:  pve
  IP:        192.0.2.20

TELEMETRY
  Protocol:  2 | Policy 3
  Consent:   ACCEPTED
  Enabled:   YES
  Activation: ALLOWED

MQTT
  Broker:    192.0.2.22:1883
  State:     CONNECTED
  Connected: 2026-11-30 07:10:24

HARDWARE
  CPU:       57.0°C | usage 16%
  Agent CPU: 37% | overload OFF
  RAM:       12.57 GiB / 15.4 GiB (82%)

GPU
  Intel Corporation Alder Lake-N [UHD Graphics]
  └─ PCI Passthrough · 0000:00:02.0
     └─ VM 2223 · mediaserver

DISKS
  Samsung SSD 990 EVO 1TB
  └─ 54.0°C | SMART HEALTHY
  Samsung SSD 850 EVO 1TB
  ├─ 39.0°C | SMART HEALTHY
  └─ PCI Passthrough (controller) · 0000:00:17.0
     └─ VM 2223 · mediaserver

FANS
  FAN 2: 4115 RPM

UPS
  NUT:       ups@127.0.0.1:3493
  Link:      SNMP v1 -> 192.0.2.10 (configured)
  Device:    CYBERPOWER PR3000ELCDSL
  Status:    online (OL)
  Battery:   100% | runtime 65 min
  Load:      9%

MONITORING
  PVE problems: 0
  UPS problems: 0
  Data:      LIVE, 22s old

AUTO UPDATE
  Enabled:   YES

QUICK REFERENCE
  cat /root/dh-pve-agent.txt
```

- **MQTT:** healthy acknowledged publication uses the compact display; pending or failed delivery, disconnected or unknown states expand diagnostics with the last PUBACK, publication state, retry/timeout where applicable, and reported error. Connection timestamps use host-local time.
- **GPU / DISKS:** verified passthrough and shared device ownership are shown as branches under the physical device, with VM/LXC ID and name when available. Direct disk passthrough and PCI controller passthrough are distinct. Unresolved ownership is not guessed.
- **AUTO UPDATE:** the actual persisted preference is shown, including OFF or UNKNOWN if applicable; agent CPU usage is measured against one logical CPU core, not total host capacity.
- **QUICK REFERENCE:** interactive status recreates the English `/root/dh-pve-agent.txt` with installed Version, Source and Commit, even if it was deleted. Regeneration needs neither MQTT nor GitHub and does not itself restart the service. Non-interactive status remains read-only. Use `--help` for full CLI syntax and configuration keys.

| Command | Purpose |
| --- | --- |
| `dh-pve-agent status` | Local status |
| `dh-pve-agent update` | Stable release update with verification/rollback |
| `dh-pve-agent restart` | Restart agent only, subject to UPS safety |
| `dh-pve-agent auto-update on/off/status` | Manage auto-update (default ON) |
| `dh-pve-agent set key=value` | Validate and apply configuration |
| `dh-pve-agent --help` | Full CLI syntax and configuration keys |

The TELEMETRY section reports Policy 3 acceptance and activation eligibility, not proof of successful delivery to the statistics server. Interactive status regenerates the English quick reference; non-interactive status remains read-only.

Non-interactive installation was designed specifically for **Ansible deployments**: repeated configuration parameters, passwords over stdin, a single native INI, protected logs and explicit version control. See [CLI and Ansible examples](docs/CLI.md). The installed operational reference is `/root/dh-pve-agent.txt`, generated from `digitalhouses_pve_agent/dh-pve-agent.txt` with actual build metadata. Delete it if desired; interactive status recreates it.

## Quick start

Requirements: Proxmox VE host with root access, MQTT broker and HA MQTT integration. PVE 8.x was previously verified; PVE 9.x code support is present, but full live acceptance remains incomplete. Optional NUT and guest SMART access depend on hardware/configuration. Install the required custom Lovelace cards for the supplied Views.

Read the [Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) first. On a fresh interactive installation only Y/y accepts the disclosed Policy 3 terms. Explicit unattended installation accepts the terms. Policy 3 acceptance is mandatory for agent activation. Background updates without acceptance abort before modifying the host or stopping the previous installation.

Run on the Proxmox host:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_pve_agent/install.sh)
```

After installation, check `dh-pve-agent status`. On an existing installation, interactive status can also obtain Policy 3 acceptance and safely activate the agent; non-interactive status is read-only. The permanent installer selects the latest published stable release and uses the same protected transaction as CLI and automatic updates. For the first migration from an older installed updater, use the permanent installer. MQTT Discovery creates entities with the `dh_pve_agent_*` prefix. The MQTT base is `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`.

DH Sync delivers the canonical Russian Views and Packages; English Views are available for manual import as alternatives, with the same stable paths.  install [DH Sync](../digitalhouses_sync_app/README.md) and follow its panel configuration. See [PVE DH Sync resources](docs/DH_SYNC_COMPATIBILITY.md). Do not install duplicate notification automations. The canonical package `dh_pve_agent_notification_local_package.yaml` uses local HA notifications; manual admin-chat alternatives are documented separately.

The supported entity identity model is **one PVE Agent per Home Assistant instance**. Multiple agents can share an MQTT broker when consumed by separate HA instances. The agent uses bundled DH Lib Telemetry 1.1.0 and DH Lib Sync 1.1.0; see [Libraries](LIBRARIES.md).

### Runtime identity and safe maintenance

The canonical product and runtime identity is **DigitalHouses PVE Agent** / `digitalhouses_pve_agent`: systemd service `digitalhouses_pve_agent.service`, filesystem roots under `/opt/digitalhouses/digitalhouses_pve_agent`, `/etc/digitalhouses_pve_agent` and `/var/lib/digitalhouses_pve_agent`, MQTT base `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`, and Home Assistant entity prefix `dh_pve_agent_*`. Version 0.5.30 performs the corrected one-time controlled migration from the former `dh_pve_app` / `dh_app_pve_*` runtime, including deterministic cleanup of retained data owned by the legacy MQTT instance namespace.

For the canonical runtime, install/update/reinstall never clears the current canonical MQTT namespace. Canonical retained MQTT cleanup is owned exclusively by the supported uninstaller. The supported uninstaller cleans only the owned instance (`DigitalHouses/Global/digitalhouses_pve_agent/<instance_id>/#`) and its known Discovery topics; see [supported uninstall](docs/CLI.md#supported-uninstall).

Automatic updates default ON unless explicitly disabled; the persisted preference is preserved. The independent transaction runner protects consent, preflight, rollback, and disabled-unit state; rate-limit and retry gates survive restarts. Updates do not restart the host, guests or NUT. Read [installation and update](docs/CLI.md#installation--update), [telemetry](docs/CLI.md#product-telemetry) and [safety boundary](docs/CLI.md#safety-boundary) before commissioning.

## Documentation

**Shared Linux Agent operational UX:** PVE Agent is the canonical reference
for applicable CLI command text, `status` output, update/restart/version
feedback and the Home Assistant status/control card. The normative contract
is in [Linux Agent Management Standard](../docs/standards/DH_LINUX_AGENT_MANAGEMENT_STANDARD.md)
and [Unified Product Status Card Standard](../docs/standards/UNIFIED_PRODUCT_STATUS_CARD_STANDARD.md).


| Guide | Contents |
| --- | --- |
| [Monitoring](docs/MONITORING.md) | Hardware, CPU, SMART, fan, OOM, Recorder |
| [Architecture & HA](docs/ARCHITECTURE.md) | Collectors, MQTT, dashboards, backup semantics |
| [Events & notifications](docs/EVENTS.md) | Full event catalog, packages, limitations |
| [CLI & installation](docs/CLI.md) | Ansible, configuration, updates, uninstall and telemetry |
| [UPS protection](docs/UPS_PROTECTION.md) | NUT, battery tests, power history and shutdown policy |
| [USB guided setup](docs/UPS_GUIDED_SETUP.md) | Commissioning backend and canonical dashboard |
| [UPS shutdown setup](docs/UPS_SHUTDOWN_SETUP.md) | Safe manual setup and acceptance |
| [DH Sync compatibility](docs/DH_SYNC_COMPATIBILITY.md) | Canonical resources and ownership |
| [Changelog](CHANGELOG.md) | Release history |

## Support & license

Report reproducible bugs through [GitHub Issues](https://github.com/DigitalHouses/home-assistant-apps/issues). For security-sensitive issues see the [security policy](../.github/SECURITY.md). Released under the [MIT License](../LICENSE).

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)
