# DigitalHouses PVE Agent

[![CI](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml/badge.svg)](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Type: Linux agent](https://img.shields.io/badge/type-Linux%20agent-555555.svg)

**Know what is happening inside your Proxmox server — from hardware temperature to backup failures and UPS shutdown readiness — directly in Home Assistant.**

A native Linux agent running on the Proxmox VE host. It collects hardware and guest data, detects problems, publishes MQTT Discovery entities and provides Home Assistant Views, historical graphs and ready-to-use notifications. It is not an HA add-on and does not require HA for local collection or the NUT shutdown path.

Current source version: `VERSION` is `0.5.108`.

[Quick start](#quick-start) · [CLI](#native-cli--ansible) · [Events](docs/EVENTS.md) · [Documentation](#documentation) · [Changelog](CHANGELOG.md)

## Home Assistant overview

![DigitalHouses PVE Agent — Home Assistant dashboard](images/digitalhouses_pve_agent_dashboard_ru.png)

*Existing dashboard screenshot; some newer sections are illustrated below with text examples. Current canonical Views are [Proxmox](dashboards/ru/10_pve_proxmox.yaml) and [Electricity](dashboards/ru/11_pve_ups.yaml), in Russian.*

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

CPU frequency is a separate metric with history, alongside temperature, host usage and thermal throttling detected from hardware counters. CPU breakdown distinguishes:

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

PCI-passed GPUs remain identifiable with PCI address and VM owner; temperature and usage are not invented when the host cannot measure them. Native Proxmox PCI/USB resource mappings are resolved where unambiguous.

## SMART & storage health

| HDD | SATA SSD | NVMe |
| --- | --- | --- |
| Temperature and SMART | Temperature and wear | Temperature and percentage used |
| Reallocated/pending sectors | Lifetime and supported errors | Critical Warning, spare, media errors |
| Uncorrectable errors | Physical identity | Unsafe shutdowns, written data |

The dashboard recognizes disk types and adapts icons and available metrics. It distinguishes HEALTHY, WARNING, CRITICAL and unavailable telemetry. Separate temperature notification thresholds can be set for HDD, SSD and NVMe. SMART health considers error-counter growth, wear and temperature, not only the overall pass/fail flag.

Wear used is recorded; 70% is WARNING and 90% CRITICAL. Dedicated wear-increase notifications are not yet implemented. SMART failure/recovery, temperature and unsafe-shutdown counter increase have native Events.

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

The current canonical package handles **50 event types** plus an hourly replace-battery reminder. Events include CPU throttling, disk/GPU temperature, storage capacity, NFS, SMART failure/recovery, unsafe shutdown counter increases, backup failures and a rich UPS event catalog. Events carry event-time context, use non-retained QoS 1, and selected categories have persistent delivery queues.

```text
🌡️⚠️ PVE: high disk temperature
NVMe · 78 °C · threshold 75 °C

💾⚠️ PVE: unsafe shutdown counter increased
12 → 13 (+1)
```

Illustrative English messages; the canonical notification package is Russian. The local automation flow is machine event → `trigger.id` → choose → direct action (`persistent_notification.create`). See the [complete event catalog and limitations](docs/EVENTS.md), including intentional omissions and known coverage gaps.

## Backup monitoring

Observe native PVE vzdump runs and their actual VM/LXC outcomes, durations and verified sizes. Configured backup job coverage is separate from proof of a successful backup.

```text
29 Nov · 03:00 · Daily Backup
├─ ✅ VM 2222 · Home Assistant · 2:15
├─ ✅ VM 2223 · Media Server · 4:32
└─ ❌ CT 1224 · PostgreSQL · backup failed
```

Illustrative example. Successful jobs are collapsed; failed/running/unknown jobs expand. The history limit is 1–50 (default 10). A failed job triggers a notification; a successful job exposes an Event for optional automation. Logical processed bytes are not physical PBS stored bytes. No backup job is started or modified by monitoring.

## UPS, power history & shutdown protection

The optional UPS subsystem uses NUT via USB or network/SNMP. It monitors battery charge/runtime, load, voltage/frequency, charger state and status flags. Battery discharge events are available at 90, 80, 70, 60, 50, 40, 30, 20 and 10%; charge completion and battery replacement have separate semantics.

The Electricity View includes monthly power history, UPS diagnostics, battery-test history/scheduling and shutdown analytics. Example power event table:

| Date | Event | Duration |
| --- | --- | ---: |
| 24 Nov | Line power lost | 12 min |
| 26 Nov | AVR Boost | 4 min |
| 28 Nov | Line power lost | 37 min |

Monthly outage counts and online/offline/unknown durations are tracked; AVR intervals are not outages.

The agent compares configured shutdown budgets against observed clean shutdown history and running guests. Example (illustrative):

```text
PVE · actual / configured
└─ 🟢 Normal shutdown · 1:42 / 5:15
   ├─ 🟢 VM 2222 · Home Assistant · 0:46 / 2:30
   ├─ 🟢 VM 2223 · Media Server · 0:41 / 2:30
   └─ 🟢 CT 1224 · PostgreSQL · 0:15 / 0:15
```

Native NUT remains the shutdown authority; the software policy uses battery charge or remaining runtime against shutdown budget plus reserve. Home Assistant and MQTT are not required for the local protection path. A healthy UPS is not proof of shutdown readiness. Guided USB commissioning is implemented in the agent, but the current canonical View does not expose all its controls. See [UPS protection](docs/UPS_PROTECTION.md) and [safe commissioning](docs/UPS_SHUTDOWN_SETUP.md).

## Native CLI & Ansible

The CLI operates locally, even if MQTT or HA is down. Status reads a cached snapshot and explicitly reports stale/unavailable data. Real output from 0.5.107, with private addresses and commit abbreviated:

```text
root@pve:~# dh-pve-agent status
DigitalHouses PVE Agent 0.5.107 | commit 25b2b96...
SYSTEM
  Service:   active/running | uptime 22464s
  Hostname:  pve
  IP:        192.0.2.10
MQTT
  Broker:    192.0.2.20:1883
  State:     CONNECTED | retry 60s, connect timeout 5s
  Connected: 2026-11-29T17:40:36.739490+00:00
  PUBACK:    2026-11-29T23:52:24.736487+00:00
  Publish:   acknowledged
  Error:     none known
HARDWARE
  CPU:       41.1°C | usage 0%
  Agent CPU: 0% | overload OFF
  RAM:       10.12 GiB / 62.72 GiB (16%)
  GPU Intel Corporation DG2 [Arc A310]: PCI Passthrough | 0000:2f:00.0 | VM 2243
DISKS
  Samsung SSD 990 EVO Plus 1TB: 32.0°C | SMART HEALTHY
  Hitachi HDS724040ALE640: 35.0°C | SMART HEALTHY
    PCI Passthrough (controller) | 0000:2b:00.0 | VM 2243
FANS
  FAN 1: 1700 RPM
  FAN 3: 700 RPM
UPS
  NUT:       ups@127.0.0.1:3493
  Device:    CPS PR3000ELCDSL
  Status:    online (OL)
  Battery:   100% | runtime 76 min
  Load:      9%
MONITORING
  PVE problems: 0
  UPS problems: 0
  Data:      LIVE, 26s old
```

| Command | Purpose |
| --- | --- |
| `dh-pve-agent status` | Local status |
| `dh-pve-agent update` | Stable release update with verification/rollback |
| `dh-pve-agent restart` | Restart agent only, subject to UPS safety |
| `dh-pve-agent auto-update on/off/status` | Manage optional auto-update (default OFF) |
| `dh-pve-agent set key=value` | Validate and apply configuration |
| `dh-pve-agent help` | Command reference |

Non-interactive installation was designed specifically for **Ansible deployments**: repeated configuration parameters, passwords over stdin, a single native INI, protected logs and explicit version control. See [CLI and Ansible examples](docs/CLI.md). The installed operational reference is generated from `digitalhouses_pve_agent/digitalhouses_pve_agent.txt`.

## Quick start

Requirements: Proxmox VE host with root access, MQTT broker and HA MQTT integration. PVE 8.x was previously verified; PVE 9.x code support is present, but full live acceptance remains incomplete. Optional NUT and guest SMART access depend on hardware/configuration. Install the required custom Lovelace cards for the supplied Views.

Read the [Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) first. On a fresh interactive installation only Y/y accepts the disclosed Policy 3 terms. Explicit unattended installation accepts the terms; an existing installation without new consent retains its protective runtime without reporting product telemetry.

Run on the Proxmox host:

```bash
TAG=digitalhouses_pve_agent-v0.5.108
DIGITALHOUSES_SOURCE_REF="$TAG" \
  bash <(curl -fsSL "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/$TAG/digitalhouses_pve_agent/install.sh")
```

After installation, check `dh-pve-agent status`. MQTT Discovery creates entities with the `dh_pve_agent_*` prefix. The MQTT base is `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`.

DH Sync delivers the canonical Views and Packages; install [DH Sync](../digitalhouses_sync_app/README.md) and follow its panel configuration. See [PVE DH Sync resources](docs/DH_SYNC_COMPATIBILITY.md). Do not install duplicate notification automations. The canonical package `dh_pve_agent_notification_local_package.yaml` uses local HA notifications; manual admin-chat alternatives are documented separately.

One PVE agent per HA instance is the supported entity identity model. Multiple agents can share an MQTT broker when consumed by separate HA instances. The agent uses bundled DH Lib Telemetry 1.1.0 and DH Lib Sync 1.1.0; see [Libraries](LIBRARIES.md).

## Documentation

| Guide | Contents |
| --- | --- |
| [Monitoring](docs/MONITORING.md) | Hardware, CPU, SMART, fan, OOM, Recorder |
| [Architecture & HA](docs/ARCHITECTURE.md) | Collectors, MQTT, dashboards, backup semantics |
| [Events & notifications](docs/EVENTS.md) | Full event catalog, packages, limitations |
| [CLI & installation](docs/CLI.md) | Ansible, configuration, updates, uninstall and telemetry |
| [UPS protection](docs/UPS_PROTECTION.md) | NUT, battery tests, power history and shutdown policy |
| [USB guided setup](docs/UPS_GUIDED_SETUP.md) | Commissioning backend and preview status |
| [UPS shutdown setup](docs/UPS_SHUTDOWN_SETUP.md) | Safe manual setup and acceptance |
| [DH Sync compatibility](docs/DH_SYNC_COMPATIBILITY.md) | Canonical resources and ownership |
| [Changelog](CHANGELOG.md) | Release history |

## Project history & acknowledgements

This project began with a simple question: how can I monitor the CPU temperature of my Proxmox server in Home Assistant?

When I first installed Proxmox VE, I came across a [video tutorial](https://www.youtube.com/watch?v=VMEYqal-lHw) by Alex Kvazis (@kvazis), showing how a script could bring Proxmox hardware temperature readings into Home Assistant.

As my infrastructure evolved, new challenges appeared. Physical disks passed through with SATA controllers disappeared from conventional host SMART monitoring, and passed-through GPUs became difficult to identify. Cooling was another challenge: different hardware exposed fan data in different ways, and raw RPM values could not be compared meaningfully without a per-fan reference.

Each practical problem became another feature. What started as a single temperature sensor grew into a server monitoring, hardware inventory, diagnostics, backup monitoring and power protection solution.

Special thanks to Alex Kvazis for the inspiration and his years of contribution to the Home Assistant community.

## Support & license

Report reproducible bugs through [GitHub Issues](https://github.com/DigitalHouses/home-assistant-apps/issues). For security-sensitive issues see the [security policy](../.github/SECURITY.md). Released under the [MIT License](../LICENSE).

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)
