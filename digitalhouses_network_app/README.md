# DigitalHouses Network App

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE) · [Releases](https://github.com/DigitalHouses/home-assistant-apps/releases) · [Русский](README.ru.md)

**Know what's on your home network and when important devices are no longer observed.**

Local network discovery, persistent device inventory and IP/MAC presence monitoring, with a native Home Assistant OS web interface.

Free · Open source · Local-first · English and Russian UI

[Quick start](#quick-start) · [Features](#key-features) · [Notifications](#events-and-notifications)

[![Network App device inventory](images/devices-en.webp)](images/devices-en.webp)

*Actual HAOS Ingress, Network App 0.1.37, captured on 5 December 2026. Private device names and IP/MAC addresses replaced with demonstration identifiers; the interface, counts and observed states are unchanged.*

## Key features

| Feature | What you get |
| --- | --- |
| Network inventory | Discover devices through on-link ARP and existing HA router trackers, without additional router credentials |
| Device identification | Meaningful names from router data, Bonjour/mDNS and verified WS-Discovery computer names; IEEE MA-L/MA-M/MA-S registrant lookup by MAC prefix; SSDP service metadata |
| Custom names | Rename devices in place, retaining detected names separately; persistent UUID and IP/MAC history |
| New devices | NEW badge for 24 hours after first positive discovery and optional new-device events |
| Presence monitoring | Watch a specific IP or MAC address, with confirmation thresholds and optional notifications |
| Source-aware discovery | Independent source health, address conflicts/disagreements, evidence timestamps and conservative identity matching |
| Inventory maintenance | Automatic history retention and removal of eligible long-absent devices |
| Native HA integration | Optional MQTT Event entity, five event types and ready-to-use notification example |

The app scans the primary private IPv4 subnet. MQTT is optional for local inventory, but required for its Home Assistant MQTT events.

## Quick start

For Home Assistant OS on amd64 or aarch64.

[![Add DigitalHouses Store to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDigitalHouses%2Fhome-assistant-apps)

1. Add the [DigitalHouses repository](https://github.com/DigitalHouses/home-assistant-apps) via **Settings → Apps → App store → Repositories**.
2. Install **DigitalHouses Network App**.
3. Read the [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and enable `telemetry_enabled` in App Configuration after explicitly accepting the required terms.
4. Start the App and select **Open Web UI**; optionally enable **Show in sidebar**.

Use **Devices** to search, filter, sort and rename devices. Open an IP/MAC three-dot menu to configure a watch. **Sources** shows discovery health; **Event log** shows machine events and MQTT status. **Settings** holds scan intervals, confirmation thresholds, retention and diagnostic export. Language is selected in the header.

## How discovery and presence work

**Online** means a positive observation from ARP, the local interface or a Home Assistant router tracker. The Devices view also counts recent positive replies for configured ICMP watches on a currently resolved IP. Hover over the status to see the available positive observations by source. Offline means not currently observed, not proof of power-off. Unknown is separate.

Discovery combines independent sources. DHCP address changes, stale router records and service announcements can disagree. The app prioritizes fresh direct observations and does not merge devices merely because they share an IP. Service discovery enriches devices with verified address associations; an advertised service alone does not establish presence. The organization shown in the Manufacturer column comes from the IEEE MA-L/MA-M/MA-S registries: it identifies the registered block holder, not necessarily the device brand. Locally administered or randomized MAC addresses are not mapped.

Use the Columns menu to choose which columns are visible. Changes and column widths are remembered in the browser. Hover over a manufacturer to see its full name.

The initial inventory on a new database or after Reset is quiet until both HA router and LAN ARP sources have reported successful snapshots. There is no fixed two-minute timeout. Initial devices are visible without generating a flood of new-device events.

### Monitor important devices

Track an IP address (for a fixed infrastructure endpoint) or a MAC address (to follow a device across IP changes). Use a descriptive event label and enable notifications for the watch if desired.

| IP Presence | MAC Presence |
| --- | --- |
| ![IP Presence settings](images/presence-ip-en.png) | ![MAC Presence settings](images/presence-mac-en.png) |

A newly enabled watch requests a shared ARP scan. Every watch uses the same global scan results, not a separate per-device scanner. Initial confirmation is quiet; later confirmed transitions produce events. Missing, failed or ambiguous evidence is not treated as proven disappearance. A watch is not a port or service health check.

## Automatic maintenance

The SQLite inventory preserves device identities, observation history, user-assigned names (stored as the note field) and active watches across updates. Set these values in **Settings**:

| Setting | Default | Range |
| --- | ---: | --- |
| History depth | 30 days | 1–3650 days |
| Remove absent devices after | 30 days | 1–3650 days |
| Presence confirmations | 2 scans | 1–5 |
| Absence confirmations | 3 scans | 1–8 |

Daily retention removes eligible old history and long-absent devices. Devices with custom names or associated enabled IP/MAC watches are protected from automatic device removal; source freshness is checked first. The current Presence delivery-log path also limits the journal to 3000 entries when recording a transition; the pending Presence outbox is separate. See [technical notes](DOCS.md#0126--resource-efficiency-and-retention).

Default HA tracker polling is 60s, ARP 180s and mDNS/SSDP/WSD 300s. Scan intervals and watch confirmation thresholds are configurable globally.

## Events and notifications

Five machine event types are published to the automatically discovered `event.dh_network_app_network` entity when MQTT is available:

| Event type | Meaning |
| --- | --- |
| `device_discovered` | A newly observed device after the initial census |
| `tracked_device_reachable` | Watched IP observed again |
| `tracked_device_unreachable` | Watched IP no longer observed |
| `tracked_device_present` | Watched MAC present again |
| `tracked_device_absent` | Watched MAC no longer observed |

[![Network event log](images/event-log-en.png)](images/event-log-en.png)

The journal shows the event details, delivery attempts and broker acknowledgement. Copy event JSON or a native HA automation trigger. The MQTT event outbox retries pending publications; PUBACK confirms broker acceptance, not HA automation execution or actual notification delivery. Events use QoS 1, retain=false. Use `event_id` to handle duplicates.

### Ready-to-use notifications

The supplied [English HA notification package](examples/ha_packages/dh_network_notifications.yaml) covers all five event types using native `event.received` triggers and `persistent_notification.create`. No Telegram, private script or external notification service is required.

1. Enable HA MQTT and confirm `event.dh_network_app_network` exists (adjust the example if HA assigned a different ID).
2. Copy the package YAML into your HA packages directory. Its outer key is for `!include_dir_merge_named`; remove that key and unindent for `!include_dir_named`. Replace, rather than duplicate, the previous example.
3. Check HA configuration and restart as needed.
4. Enable `input_boolean.dh_network_notify_new_devices` for new-device alerts. For monitored addresses, enable **Track address** and **DH notifications** in the address menu.

The package is installed manually, not by Network App. The watch bell indicates notification intent, not successful delivery. Legacy events without the notification flag are ignored by the supplied example. Customize delivery actions for Telegram, email or [DH Notify](../digitalhouses_notify_app/README.md) if you need centralized queuing, retries and history.

## Data, privacy and limitations

- Primary private IPv4 subnet, /24–/30 only. No VLAN discovery, IPv6 or larger subnets.
- Sleeping devices, client isolation, proxy ARP and incomplete router data can limit observations. Not a traffic analyzer, port scanner or vulnerability scanner.
- Admin-only Supervisor Ingress. Host networking and NET_RAW are required for on-link ARP. No standalone management port or router configuration changes.
- Inventory persists at `/data/network.sqlite3`. Take a cold App backup before updates. Never use destructive Reset as an upgrade method.
- Diagnostic exports contain local identifiers and user data; review and redact before sharing.

Activation requires explicit [Policy 3 consent](../docs/standards/PRODUCT_TELEMETRY_POLICY.md). Telemetry sends limited product/version/identity protocol fields, not the network inventory, names, notes, addresses, credentials or events. An unavailable statistics server does not stop the activated App.

## Why I built this app

I wanted a lightweight way to identify the devices on my home network, give them useful names, notice new arrivals and monitor important equipment such as a network-connected Zigbee coordinator or a file server — without deploying another network management platform.

## Documentation and support

[Technical documentation](DOCS.md) · [Changelog](CHANGELOG.md) · [Live acceptance checklist](INTERNATIONAL_ACCEPTANCE.md) · [Report an issue](https://github.com/DigitalHouses/home-assistant-apps/issues) · [Explore DigitalHouses products](../README.md)

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

The project is free and open source. Support is optional.
