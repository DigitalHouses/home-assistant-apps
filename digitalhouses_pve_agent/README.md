# DigitalHouses PVE Agent

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE) · [Releases](https://github.com/DigitalHouses/home-assistant-apps/releases) · [Русский](README.ru.md)

**Proxmox health monitoring, ready-to-use alerts and autonomous UPS protection for Home Assistant.**

Detect hardware problems, monitor backups and prepare for power outages. A native Linux agent runs on the Proxmox VE host and creates entities through MQTT Discovery. Local diagnostics and correctly commissioned NUT protection continue even when Home Assistant or MQTT is unavailable.

Free · Open source · Local-first · English and Russian Views

[Quick start](#quick-start) · [UPS protection](#ups--autonomous-protection) · [Documentation](#documentation)

[![Proxmox dashboard](images/pve_dashboard_en.webp)](images/pve_dashboard_en.webp)

*Dashboard captured with agent 0.5.108. Private labels anonymized; a short CPU history gap visually bridged for illustration, not measured telemetry.*

## Key features

| Area | What you get |
| --- | --- |
| CPU & cooling | Temperature, frequency, thermal throttling, CPU usage breakdown, supported CPU package power, fan RPM and history |
| Disk health | SMART, temperature, SSD/NVMe wear, error counters, change notifications |
| Hardware | CPU, DIMMs, motherboard, GPUs, physical disks, PCI/USB passthrough ownership |
| Memory health | Host/LXC OOM and PSI pressure, 30-day incident history |
| VM / LXC | Status, resources, hardware assignment tree |
| Backups | Native PVE backup results, per-guest duration, configured job coverage |
| UPS | NUT, power history, battery tests, shutdown readiness and dynamic shutdown budget |
| Alerts | Ready-to-use notifications for 57 event types, including problem and recovery events |
| Operations | Local CLI, problem sensors, ready-to-use Views, automatic updates |

## Quick start

**Requirements:** root access on a Proxmox VE host, a reachable MQTT broker and HA MQTT integration. PVE 8.x was previously verified; PVE 9.x code support is present, but full live acceptance remains incomplete. The supported topology is one PVE Agent per Home Assistant instance. NUT is optional.

Before installation, read the [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md). Explicit Policy 3 consent is required for activation.

1. On the **Proxmox host**, run as root:

   ```bash
   bash <(curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_pve_agent/install.sh)
   ```

   Follow the installer prompts for telemetry consent, MQTT configuration and automatic updates (default ON). An existing auto-update preference is preserved; unattended first installs can specify `--auto-update on|off`. Change it later with `dh-pve-agent auto-update on|off`. If MQTT cannot be verified, an interactive first install asks whether to proceed. The installer selects the latest published stable release, not main-branch runtime code. A verified current version is not reinstalled by a plain manual invocation; use `--reinstall` for explicit repair.

2. Check `dh-pve-agent status`. Confirm the service and MQTT connection. MQTT Discovery creates HA entities automatically.

3. For the supplied Views, install the Lovelace custom cards Mushroom, button-card, auto-entities, entity-progress-card-template and mini-graph-card. [DH Sync](../digitalhouses_sync_app/README.md) synchronizes canonical Russian Views and Packages. English Views can be imported manually. MQTT entities work without DH Sync.

   | View | English | Russian |
   | --- | --- | --- |
   | Proxmox | [EN](dashboards/en/10_pve_proxmox.yaml) | [RU](dashboards/ru/10_pve_proxmox.yaml) |
   | UPS | [EN](dashboards/en/11_pve_ups.yaml) | [RU](dashboards/ru/11_pve_ups.yaml) |

   See [HA integration](docs/ARCHITECTURE.md) and [Views & Packages](docs/DH_SYNC_COMPATIBILITY.md) for setup and compatible Recorder/notification packages. Avoid duplicate automation IDs.

4. For UPS protection, use the [external NUT commissioning](docs/UPS_SHUTDOWN_SETUP.md). Verify shutdown readiness before enabling or testing protection.

## Hardware & storage health

Detect thermal throttling from hardware counters, OOM and memory pressure, and assess physical disk health using supported SMART attributes and changes.

DH Lib Storage monitors physical disks accessible to the local Proxmox OS. SMART and temperature of disks behind a passed-through controller belong to the local PBS Agent in the receiving VM. **Install and verify local PBS monitoring before upgrading from a release that monitors guest disks.** Local MQTT disk IDs and history are preserved; unavailable evidence is not a healthy reading.

Fan RPM can be compared against a manually configured reference per fan. CPU package power uses supported RAPL counters and is not whole-server power consumption. Unsupported measurements remain unavailable. See [hardware monitoring](docs/MONITORING.md).

## UPS & autonomous protection

[![UPS dashboard](images/ups_dashboard_en.webp)](images/ups_dashboard_en.webp)

*Actual dashboard capture with private guest names anonymized.*

NUT (USB or network/SNMP) provides power and voltage history, battery runtime, scheduled tests and shutdown diagnostics.

The agent estimates the time needed to shut down running guests and the host from configured order/timeouts and comparable clean shutdown history. An observed budget of **13:55** plus a **3:00** safety reserve gives a runtime trigger of **16:55**.

On battery power, either the charge threshold or calculated runtime threshold can request NUT FSD. The independent native NUT Low Battery emergency path remains authoritative. Correctly commissioned protection works without HA, MQTT or internet access.

Battery health is not proof of shutdown readiness. See [UPS protection](docs/UPS_PROTECTION.md) and [safe commissioning](docs/UPS_SHUTDOWN_SETUP.md).

## Backup monitoring

See native vzdump outcomes, per-guest duration and configured job coverage. Monitoring does not create or run backup jobs. Coverage and successful backups are not proof of a successful restore. For PBS datastore and maintenance history, use the independent [PBS Agent](../digitalhouses_pbs_agent/README.md).

## Events & notifications

**Install the agent and the supplied notification package — no need to build your own hardware-monitoring automations or notification templates for the supported events.**

The agent detects problems on the Proxmox host and publishes native MQTT Events with event-time context, including measured values, thresholds and changes where applicable. The supplied Home Assistant package turns them into human-readable notifications. Problem and recovery transitions use configurable debounce for applicable PVE problems to avoid alerts on brief fluctuations.

| Ready-to-use alert coverage | Event types | Examples |
| --- | ---: | --- |
| PVE diagnostics | 24 | CPU/disk/GPU temperature, throttling, SMART failure/recovery, wear increases, unsafe shutdowns, OOM, memory pressure, storage and NFS |
| UPS diagnostics | 32 | Power loss/restoration, battery levels, overload, alarms and shutdown commitment |
| Backup monitoring | 1 | Backup job failure |
| **Total** | **57** | Plus an hourly replace-battery reminder |

Illustrative English notifications:

```text
🌡️⚠️ PVE: high disk temperature
NVMe · 78 °C · threshold 75 °C

💾⚠️ PVE: unsafe shutdown counter increased
12 → 13 (+1)
```

The canonical package uses Russian HA persistent notifications; a manual English package is available. Use the supplied package as described in [Events & notifications](docs/EVENTS.md), or adapt its delivery actions to your preferred notification service. [DH Notify](../digitalhouses_notify_app/README.md) is an optional separate app for centralized delivery, retries and notification history; routing to it requires configuration. Selected agent event categories have persistent delivery queues. MQTT acknowledgement is not proof of HA receipt.

## Architecture & performance

**Cache First · Event Driven · Read Only where applicable · Minimum Subprocesses**

Prefer local Proxmox configuration and runtime data, Linux interfaces and existing events, with bounded reconciliation and read-only API fallback. Heavy SMART collection is separated from fast temperature sampling. Adaptive MQTT publication does not increase collection frequency. The agent measures its own CPU consumption, including subprocesses.

No extra remote Proxmox API token is required for monitoring. NUT provisioning is external; UPS operation and Trigger Policy are separate from passive monitoring. [Architecture](docs/ARCHITECTURE.md) · [Cache First](docs/PVE_CACHE_FIRST.md)

## Management

| Command | Purpose |
| --- | --- |
| `dh-pve-agent status` | Local status even without MQTT |
| `dh-pve-agent update` | Stable update with verification and rollback |
| `dh-pve-agent restart` | Restart agent, subject to UPS safety |
| `dh-pve-agent initialize` | Interactive rebuild, including explicitly confirmed obsolete offline PVE instances |
| `dh-pve-agent auto-update on/off/status` | Automatic updates (default ON) |
| `dh-pve-agent --help` | Commands and configuration |

Unattended Ansible deployment, version selection and protected secret input are supported. Routine updates preserve configuration and do not restart the host, guests or NUT. [CLI and maintenance](docs/CLI.md).

## Documentation

See [VERSION](VERSION) for the source version and [published releases](https://github.com/DigitalHouses/home-assistant-apps/releases?q=digitalhouses_pve_agent) for stable delivery.

<details>
<summary>Runtime identity and integration contracts</summary>

MQTT base: `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`; entity prefix: `dh_pve_agent_*`. Version 0.5.30 performs the corrected one-time controlled migration from the former `dh_pve_app` runtime. For the canonical runtime, install/update/reinstall never clears the current canonical MQTT namespace. Explicit retained MQTT cleanup is available through the supported uninstaller and interactive `initialize` command, scoped to the configured instance and its Discovery topics for uninstall; `initialize` additionally inventories canonical and legacy PVE namespaces and removes only explicitly confirmed, still-offline obsolete IDs. See [CLI](docs/CLI.md).

The canonical `dh_pve_agent_notification_local_package.yaml` uses machine events → `trigger.id` → choose → direct action (`persistent_notification.create`). See [Events](docs/EVENTS.md).

</details>

[Monitoring](docs/MONITORING.md) · [Architecture & HA](docs/ARCHITECTURE.md) · [Events](docs/EVENTS.md) · [CLI](docs/CLI.md) · [UPS protection](docs/UPS_PROTECTION.md) · [Safe NUT commissioning](docs/UPS_SHUTDOWN_SETUP.md) · [DH Sync resources](docs/DH_SYNC_COMPATIBILITY.md) · [PVE 8/9 acceptance](docs/GMKTEC_K15_PVE8_PVE9.md) · [Practical examples](docs/EXAMPLES.md) · [Changelog](CHANGELOG.md)

## Related projects

Optional independent products: [PBS Agent](../digitalhouses_pbs_agent/README.md) for backup server monitoring, [DH Notify](../digitalhouses_notify_app/README.md) for centralized notification delivery, and [Internet App](../digitalhouses_internet_app/README.md) for connectivity monitoring.

## Project history & acknowledgements

This project began with a simple question: how can I monitor the CPU temperature of my Proxmox server in Home Assistant?

When I first installed Proxmox VE, I came across a [video tutorial](https://www.youtube.com/watch?v=VMEYqal-lHw) by Alex Kvazis ([@kvazis](https://github.com/kvazis)), showing how a script could bring Proxmox hardware temperature readings into Home Assistant.

As my infrastructure evolved, new challenges appeared. Physical disks passed through with SATA controllers disappeared from conventional host SMART monitoring, and passed-through GPUs became difficult to identify. Cooling was another challenge: different hardware exposed fan data in different ways, and raw RPM values could not be compared meaningfully without a per-fan reference.

Each practical problem became another feature. What started as a single temperature sensor grew into a server monitoring, hardware inventory, diagnostics, backup monitoring and power protection solution.

Special thanks to Alex Kvazis for the inspiration and his years of contribution to the Home Assistant community.

## Support & license

Report reproducible bugs through [GitHub Issues](https://github.com/DigitalHouses/home-assistant-apps/issues). See [security policy](../.github/SECURITY.md) and [MIT License](../LICENSE).

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)
