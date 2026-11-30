# DigitalHouses Network App

A local network inventory and device presence monitor for Home Assistant OS.

## Why this app exists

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

### Device inventory — English interface

![DigitalHouses Network App device inventory in English, showing device discovery sources and online status](images/devices-en.png)

*Actual Home Assistant OS Ingress, v0.1.33. Device names and network identifiers have been anonymized for privacy; discovery sources, statuses and device count are retained.*

## Installation

Requires Home Assistant OS. The app supports amd64 and aarch64.

1. Open **Settings → Apps → App store → Repositories** in Home Assistant.
2. Add [DigitalHouses Home Assistant Apps](https://github.com/DigitalHouses/home-assistant-apps).
3. Install **DigitalHouses Network App**, read Policy 3 and explicitly enable `telemetry_enabled` in Configuration before starting it.
4. Select **Open Web UI**; optionally enable **Show in sidebar**.

The app uses immutable GHCR delivery and shared telemetry and Sync libraries. Version 0.1.36 improves the Devices layout without changing discovery or storage. The Offline label means not currently observed, not proof of power-off. The English device inventory screenshot is available above. Do not replace an existing installation by deleting or recreating it.

## How to use

- **Devices:** search, filter and sort the inventory, edit custom names (stored in the existing note field), inspect discovered names and enable a Presence watch from an IP/MAC menu. Drag visible header dividers to resize columns.
- **Sources:** check scan health and distinguish empty results from errors.
- **Event log:** inspect new-device and monitored-availability events and copy HA automation trigger templates.
- **Settings:** configure shared scan intervals, confirmation thresholds and retention; export JSON diagnostics.
- **Help:** read explanations of positive evidence, Presence and MQTT event delivery.

The first discovery census is quiet for 120 seconds. After that, first positive discovery of a new device can generate a non-retained MQTT event. MQTT delivery acknowledgement means the broker accepted the event, not that a notification was delivered.

## Data, security and privacy

The inventory lives in `/data/network.sqlite3`. In-place updates must retain the App data directory. The app has a cold-backup policy; take a Home Assistant App backup before updates and never use Reset to perform an upgrade. Reset is destructive and requires explicit typed confirmation.

The management interface is administrator-only Supervisor Ingress. Host networking and NET_RAW are needed for on-link ARP discovery; no standalone management port is exposed. The app reads HA device trackers through the Supervisor API, does not require router credentials, and does not configure routers or other devices.

Diagnostics contain local device identifiers, addresses, notes, source details and event history. Review and redact them before sharing.

DH Stats telemetry requires explicit acceptance before activation (`telemetry_enabled: false` by default for new installations). Protocol 2 / Policy 3 sends only the product, version, protocol/policy numbers, product-scoped reproducible UUID and nullable previous UUID. HAOS Machine ID is never transmitted; no network inventory, IP/MAC addresses, names, notes or credentials enter the payload. The existing identity file is reconciled only after server acceptance. Without consent the App does not start. Telemetry service failures do not affect an activated App. There is no in-app reset/delete operation. Read and accept the [Policy 3 terms](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) before enabling or upgrading a previously enabled installation. Existing Policy 1 consent alone does not establish Policy 3 acceptance.

## Limitations

- Primary private IPv4 subnet only, /24 through /30; no VLAN discovery, IPv6 or networks larger than /24.
- No universal availability guarantee: sleeping devices, isolated Wi-Fi clients, proxy ARP and router tracker errors can limit accuracy.
- Service discovery enriches positively identified devices and does not establish presence by itself.
- Not a port scanner, traffic analysis tool, replacement for a network management system or a security vulnerability scanner.

## Documentation and feedback

- [Technical documentation](DOCS.md)
- [Changelog](CHANGELOG.md)
- [International release acceptance checklist](INTERNATIONAL_ACCEPTANCE.md)
- [Report an issue](https://github.com/DigitalHouses/home-assistant-apps/issues)

Feedback on real-world discovery accuracy, router integrations and false positives is welcome.
