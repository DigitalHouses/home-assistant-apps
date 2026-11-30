# DigitalHouses Network App

A local network inventory and device presence monitor for Home Assistant OS.

**Know what's on your network. Keep it simple. Stay native to Home Assistant.**

## Why I created this app

I wanted a lightweight and simple way to see what was happening on my home network.

Many devices and servers appeared without recognizable names, sometimes identified only by their MAC addresses. I wanted to be able to identify them, add my own notes and maintain a persistent network inventory.

I also wanted to know when a new device appeared on my network and receive notifications through Telegram or Home Assistant's persistent notifications. Another important requirement was monitoring the availability of specific devices, such as network-connected Zigbee coordinators, file servers and other essential smart home infrastructure.

I tried several existing network monitoring solutions. Although powerful, many of them were more complex and resource-intensive than I needed. Some required a separate container or additional infrastructure.

That led me to create DigitalHouses Network App — a lightweight application integrated directly into Home Assistant through Ingress.

Instead of implementing its own notification system, the application generates machine-readable events that can be processed by native Home Assistant automations. This allows users to decide what should happen, when and how they want to be notified.

The goal was never to build another comprehensive network management platform, but to make everyday network visibility simple, accessible and native to Home Assistant.

## How discovery works

A smart home may contain dozens of network devices. Router trackers, ARP observations and advertised service names do not always agree: DHCP addresses change, old router entries remain, and some devices never answer ICMP ping.

Network App combines these independent sources without treating every report as equally reliable. It retains a persistent inventory and helps you understand what was discovered, why it was associated with a device, and when the device was last positively observed.

## Features

- Bounded ARP discovery on the primary local Ethernet interface, independently of HA router integrations.
- Read-only import of existing Home Assistant router device trackers.
- Bonjour/mDNS, SSDP and WS-Discovery enrichment with source attribution and conservative identity matching.
- Persistent SQLite inventory: stable device IDs, MAC/IP history, notes and positive observations.
- Sortable, searchable device table, quick filters, NEW badges, event journal and JSON diagnostics. NEW remains visible for 24 hours from first confirmed discovery; hover to see how long ago it occurred.
- Optional IP/MAC Presence watches using confirmed global ARP scans, with configurable confirmation thresholds.
- Optional MQTT machine events and DH Sync announcement. MQTT is not required for local discovery.
- Russian and English Ingress UI; change the language in the header. The browser remembers the choice. Device names, notes and machine identifiers are not translated.

**Online is not ping.** It means a positive observation from ARP, the local interface or a Home Assistant router tracker. Presence watches use fresh successful ARP scans; failed or ambiguous scans do not establish absence.

## Screenshots

Actual Home Assistant OS Ingress, version 0.1.37. Device names and network identifiers have been replaced with demonstration values; the interface, counters, sources and event delivery states are retained.

### Device inventory

![DH Network App 0.1.37 device inventory with custom names, quick filters, online/offline status and discovery sources](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_network_app/images/devices-en.png)

### IP and MAC Presence configuration

Select the three-dot menu next to an IP or MAC address to configure individual tracking, optional DH notifications and an event label. The label is suggested from the custom device name when creating a new watch.

| IP Presence | MAC Presence |
| --- | --- |
| ![IP Presence configuration](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_network_app/images/presence-ip-en.png) | ![MAC Presence configuration](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_network_app/images/presence-mac-en.png) |

### Event log

![DH Network App 0.1.37 event log showing new-device events, MQTT acknowledgements and delivery attempts](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_network_app/images/event-log-en.png)

## Installation

Requires Home Assistant OS. The app supports amd64 and aarch64.

1. Open **Settings → Apps → App store → Repositories** in Home Assistant.
2. Add [DigitalHouses Home Assistant Apps](https://github.com/DigitalHouses/home-assistant-apps).
3. Install **DigitalHouses Network App**, read Policy 3 and explicitly enable `telemetry_enabled` in Configuration before starting it.
4. Select **Open Web UI**; optionally enable **Show in sidebar**.

The app uses immutable GHCR delivery and shared telemetry and Sync libraries. Version 0.1.37 includes a full-width inventory, inline custom name editing and the updated event log without changing discovery or storage. The Offline label means not currently observed, not proof of power-off. The English device inventory screenshot is available above. Do not replace an existing installation by deleting or recreating it.

## How to use

- **Devices:** search, filter and sort the inventory, edit custom names inline using the pencil, Save or Cancel (Enter or Escape); clear the custom name to restore the detected name. Inspect discovered names and enable a Presence watch from an IP/MAC menu. Drag visible header dividers to resize columns.
- **Sources:** check scan health and distinguish empty results from errors.
- **Event log:** inspect new-device and monitored-availability events and copy HA automation trigger templates.
- **Settings:** configure shared scan intervals, confirmation thresholds and retention; export JSON diagnostics.
- **Help:** read explanations of positive evidence, Presence and MQTT event delivery.

The first discovery census is quiet for 120 seconds. After that, first positive discovery of a new device can generate a non-retained MQTT event. MQTT delivery acknowledgement means the broker accepted the event, not that a notification was delivered.

## Events and Home Assistant automations

Network App publishes five machine event types via MQTT to the automatically discovered Home Assistant entity `event.dh_network_app_network` (MQTT integration required).

| Event type | When it is generated |
| --- | --- |
| `device_discovered` | A new device is positively observed for the first time after the initial quiet census. |
| `tracked_device_reachable` | A monitored IP address becomes positively observed again; also used by legacy ICMP/TCP checks. |
| `tracked_device_unreachable` | A monitored IP address is no longer positively observed; also used by legacy ICMP/TCP checks. |
| `tracked_device_present` | A monitored MAC address becomes present again; also used by legacy presence checks. |
| `tracked_device_absent` | A monitored MAC address is no longer observed; also used by legacy presence checks. |

Current IP/MAC Presence watches use successful global ARP scans and configured confirmation thresholds. Initial watch baselines are quiet; subsequent confirmed changes generate events. A negative event does not prove that the device is powered off.

Events include `event_id`, `event_type`, `observed_at` and applicable source/target attributes. Presence changes include `previous`, `current`, `reason`, `check_method` and, for current watches, `notifications_requested` and an optional custom `label`. Internal diagnostic records are not additional published machine event types.

The Event log lets you search by IP, MAC or event name, filter delivery status, expand the original JSON and copy a native HA automation trigger. Events are sent to `DigitalHouses/Global/dh_network_app/event` with MQTT QoS 1, without retention. MQTT acknowledged (PUBACK) confirms broker acceptance only, not automation execution or notification delivery. Use `event_id` to handle duplicate deliveries.

### Ready-to-use Home Assistant notifications

[English local notification package](https://github.com/DigitalHouses/home-assistant-apps/blob/main/digitalhouses_network_app/examples/ha_packages/dh_network_notifications.yaml) · [Download YAML](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_network_app/examples/ha_packages/dh_network_notifications.yaml)

The example uses native `event.received` triggers, one branch per event type and the built-in `persistent_notification.create` action. No Telegram, custom scripts or external notification service is required.

1. Enable the HA MQTT integration and confirm that `event.dh_network_app_network` exists. Adjust the example entity ID if HA assigned a different one.
2. Copy the YAML into your HA packages directory. The outer package key is designed for `packages: !include_dir_merge_named packages`; for `!include_dir_named`, remove that key and unindent its contents. Replace any previous Network notification example rather than running both.
3. Check HA configuration and restart HA as required to load the package.
4. Turn on `input_boolean.dh_network_notify_new_devices` for new-device notifications. For tracked addresses, enable **Track address** and **DH notifications** in the app's IP/MAC menu. Legacy events without the notification flag are ignored by this example by default.

All five event types have distinct notification titles. The custom watch label is used when available, and the notification ID is derived from the event ID. The app itself does not send persistent notifications or install this package. Customize each branch or use the same event entity in your own native HA automations.

## Data, security and privacy

The inventory lives in `/data/network.sqlite3`. In-place updates must retain the App data directory. The app has a cold-backup policy; take a Home Assistant App backup before updates and never use Reset to perform an upgrade. Reset is destructive and requires explicit typed confirmation.

The management interface is administrator-only Supervisor Ingress. Host networking and NET_RAW are needed for on-link ARP discovery; no standalone management port is exposed. The app reads HA device trackers through the Supervisor API, does not require router credentials, and does not configure routers or other devices.

Diagnostics contain local device identifiers, addresses, notes, source details and event history. Review and redact them before sharing.

DH Stats telemetry requires explicit acceptance before activation (`telemetry_enabled: false` by default for new installations). Protocol 2 / Policy 3 sends only the product, version, protocol/policy numbers, product-scoped reproducible UUID and nullable previous UUID. HAOS Machine ID is never transmitted; no network inventory, IP/MAC addresses, names, notes or credentials enter the payload. The existing identity file is reconciled only after server acceptance. Without consent the App does not start. Telemetry service failures do not affect an activated App. There is no in-app reset/delete operation. Read and accept the [Policy 3 terms](https://github.com/DigitalHouses/home-assistant-apps/blob/main/docs/standards/PRODUCT_TELEMETRY_POLICY.md) before enabling or upgrading a previously enabled installation. Existing Policy 1 consent alone does not establish Policy 3 acceptance.

## Limitations

- Primary private IPv4 subnet only, /24 through /30; no VLAN discovery, IPv6 or networks larger than /24.
- No universal availability guarantee: sleeping devices, isolated Wi-Fi clients, proxy ARP and router tracker errors can limit accuracy.
- Service discovery enriches positively identified devices and does not establish presence by itself.
- Not a port scanner, traffic analysis tool, replacement for a network management system or a security vulnerability scanner.

## Documentation and feedback

- [Technical documentation](https://github.com/DigitalHouses/home-assistant-apps/blob/main/digitalhouses_network_app/DOCS.md)
- [Changelog](https://github.com/DigitalHouses/home-assistant-apps/blob/main/digitalhouses_network_app/CHANGELOG.md)
- [International release acceptance checklist](https://github.com/DigitalHouses/home-assistant-apps/blob/main/digitalhouses_network_app/INTERNATIONAL_ACCEPTANCE.md)
- [Report an issue](https://github.com/DigitalHouses/home-assistant-apps/issues)

Feedback on real-world discovery accuracy, router integrations and false positives is welcome.

## Support

DigitalHouses projects are developed independently and provided free of charge.

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

Support is optional. Public features remain available to everyone.
