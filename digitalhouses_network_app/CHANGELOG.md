# Changelog

## 0.1.39

- Show the IEEE MAC-block registrant in a separate Manufacturer column when a globally administered unicast address matches the bundled MA-L, MA-M or MA-S registry. Prefer the most specific prefix; leave randomized/local MACs and unmatched addresses blank.
- Add a Columns menu with instant visibility changes, browser-local preferences, and a reset to defaults. Manufacturer supports sorting, search, resizing and a full-name tooltip.
- Simplify manufacturer and Online tooltips: full organization name, and relative times of available positive ARP, HA, local-interface and configured ICMP observations. Recent ICMP replies on the verified current IP count as Online in the Devices view; a failed ping never overrides other evidence.
- Adopt published DH Lib Sync 1.1.0 and DH Lib Telemetry 1.1.0; HAOS interfaces and protocol contracts unchanged.
- Bundle a local compressed IEEE registry snapshot. No network lookup, database migration, new scanner or additional service.

- Add a covering SQLite index for HA router and ARP identity lookups; no inventory migration or data changes.

## 0.1.37

- Edit custom device names inline with Save/Cancel and Enter/Escape, preserving the draft during background refreshes. Keep the existing UUID-based note API and show save errors in the row.
- Separate delivery status and attempt count in the Event log with a stable vertical layout.
- No backend, data, discovery, Presence, telemetry or MQTT changes.

## 0.1.36

- Use the available Ingress width on Devices, Sources and Event log; Settings and Help retain readable widths.
- Expand the Devices table to fill available space while preserving column resizing and horizontal scrolling on narrow displays.
- Rename the not-observed status and filter to Offline in the UI with an evidence caveat; Unknown remains separate. No changes to discovery, SQLite, Presence, telemetry or MQTT contracts.

## 0.1.35

- Streamline Devices: prioritize editable custom names above discovered names using the existing note field; remove the separate Note column without changing stored data.
- Make column-resize handles and IP/MAC menus visible; highlight open menus, preserve scroll position, and keep the table header visible while scrolling.
- Add quick filters, notification intent indicators, and relative last-observed times with exact timestamps retained.
- Show elapsed time since first positive discovery on NEW hover; the 24-hour window is unchanged. Suggest the custom name for new Presence notification labels without overwriting saved labels.
- No discovery, SQLite schema, event payload, telemetry or Sync changes.

## 0.1.34

- Integrate unmodified DH Lib Telemetry 1.0.0 (Protocol 2 / Policy 3) and DH Lib Sync 1.0.0 using the existing workers, MQTT client, and telemetry state file.
- Apply the shared activation standard using the existing consent switch (fresh default false); without consent no runtime starts. Preserve saved values on upgrade; Policy 3 must be disclosed and accepted before transmission. Telemetry transport failures do not block activated runtime. Remove the legacy local deletion command as required by the shared standard.
- Keep Go, Ingress, SQLite, discovery, Presence and existing MQTT event contracts unchanged.

## 0.1.33

- Internationalization candidate: add RU/EN language selection in Ingress, browser-local language preference, localized UI labels, settings, errors, event descriptions and help. Retain machine identifiers and user-provided data.
- Complete English and Russian Supervisor configuration translations.
- Add localization regression coverage and public-facing documentation.
- Register the candidate for the shared immutable GHCR delivery pipeline on amd64 and aarch64.
- No scanner, data schema, Presence engine, MQTT contract or telemetry participation changes. Stable release approved by the maintainer without a separate release candidate; final live HAOS acceptance remains pending.

## 0.1.32

- Add **optional, explicitly enabled** DH Stats HTTPS telemetry using the same wire schema 1 and legacy telemetry policy 1 currently used by DigitalHouses PVE Agent. New and upgraded Network App installations have `telemetry_enabled: false` by default; when disabled, no installation ID is created, no heartbeat is sent and LAN discovery, Presence, MQTT and Ingress continue normally.
- When enabled in HAOS App options, the isolated telemetry worker sends only `schema`, `telemetry_policy_version`, `installation_id`, `product` and `version` to `https://telemetry.digitalhouses.vip/v1/heartbeat`. It persists a random UUIDv4 and 256-bit token, reports roughly once a day with bounded jitter and failure backoff, and never transfers scanned devices, IP addresses, hostnames or secrets in the payload.
- Preserve the installation identity across App updates and restarts; allow authenticated record deletion (and identity rotation) with `python3 /app/telemetry.py --delete` inside the App container. Disabling telemetry stops future requests without affecting Network App operation.
- Admit the canonical `digitalhouses_network_app` identifier to DH Stats through the shared registry. Live server visibility still requires deploying the updated Stats registry and enabling the App option on a test installation.
- This is an **experimental source-built App Store update** and an opt-in telemetry policy-v1 pilot, **not** the mandatory policy-v2 rollout. The stricter v2 activation/legal and immutable production-release requirements remain separate, pending decisions. DH Sync, network discovery and persistent inventory are unchanged.

## 0.1.31

- Announce DigitalHouses Network App to DH Sync 0.6.0 using retained QoS 1 MQTT `DigitalHouses/Global/digitalhouses_network_app/sync` after every successful broker connect/reconnect. The payload carries only canonical product identity, running version and the GitHub resource source; no Dashboard/View placement, credentials, home IPs or availability checks.
- Reuse the existing optional MQTT worker and preserve the existing event and Home Assistant MQTT discovery topics, Ingress scanner, inventory, notes, Presence and SQLite data. No data migration or new timers required.
- Add regression tests covering the payload and connect/reconnect behavior. This remains an experimental, source-built Home Assistant App Store update; the production GHCR migration is out of scope.

## 0.1.30

- Repair pre-0.1.29 inventories where an earlier Bonjour poll already updated `mdns_hosts.hostname` but left `devices.display_name` stale. On uniquely ARP-confirmed mDNS observations, infer the legacy name is Bonjour-derived only when the device has no HA router identity and no WSD name/endpoint; preserve UUID, MAC, Notes, Presence and timestamps.
- Keep legacy labels with any evidence of an authoritative router or WSD origin untouched. Add regression coverage for both the stale-source-row recovery and the source-precedence guard.

## 0.1.29

- Refresh a device's Bonjour-derived name and hostname after a verified mDNS hostname change (for example, `pve-2.local` to `pve-serzhan-home.local`). Keep the same UUID, MAC, identity history, Notes, Presence and observation timestamps; no inventory reset is needed.
- Persist separate sources for the visible name and hostname. Meaningful Home Assistant router labels take precedence; verified WSD and unrelated legacy labels are not replaced by Bonjour. Router MAC/entity-ID placeholders no longer overwrite discovered names.
- Upgrade existing SQLite inventories in place. For pre-upgrade names without provenance, only replace a legacy name if it matches the previously saved Bonjour hostname. Cover rename, source precedence, restart and schema migration with Go regressions.

## 0.1.28

- Fix Ingress `NEW` badge: load persisted first-positive device timestamps during every normal inventory refresh (including initial page load and 30-second polling), not only after editing a Note.
- Keep the existing 24-hour visibility rule, first-census notification suppression and device identities unchanged.
- Add a regression test exercising normal page load, badge visibility and expiry.

## 0.1.27

- The Ingress header now displays the **running application version** returned by the existing `/api/status` endpoint instead of a hardcoded version string. This prevents the header showing an older release after an update.
- Remove the duplicated HA and ARP polling interval cards from the upper Settings overview: these values are already editable in the Global Settings form below.
- Preserve the rest of the Settings overview, source/discovery counters, diagnostic JSON export, Reset action and all saved settings.
- Add a UI regression test for dynamic runtime version display and the absence of duplicate interval cards.


## 0.1.26

- Add two independent persisted global settings: **History depth (days)** and **Remove absent devices after (days)**, both defaulting to 30 (range 1–3650), with in-place migration and preservation of existing inventory, notes, subscriptions and confirmation state.
- Daily transactional cleanup removes old events, acknowledged delivery records, metadata and stale address history; pending MQTT events, device-birth deduplication records, and active monitor state remain untouched. Historical limits by row count no longer silently override the 30-day policy.
- Absent-device cleanup only considers `not_observed` hosts past the positive observation threshold, with healthy fresh ARP evidence and (for HA-linked hosts) fresh HA source status. Notes and enabled MAC/IP Presence subscriptions, including historically associated IPs, protect devices from deletion. Related foreign-key rows are deleted atomically. Negative-only router trackers no longer recreate purged records on every poll.
- Optimize IPv4 reconciliation to update only changed mappings rather than blanking and rewriting all device IPs on every scan; retain the identical winner/ambiguity rules.
- Replace five full snapshots on every Ingress refresh with a single inventory endpoint; full diagnostic exports remain explicitly available.
- Preserve existing IP disagreement event semantics; the journal is now governed by retention days rather than a per-scan cap.
- Remove recurring SQL history cap/delete work from scan and MQTT workers. Scanning intervals and Presence confirmation thresholds are unchanged.
- Explicitly close the Python worker's SQLite connection after each cycle; a connection context manager alone commits/rolls back but does not close the handle.


## 0.1.25

- The IP/MAC Presence three-dot menu now has an **optional user-defined label** such as **Мой ноутбук** and an explicit Save button. Save subscribes to the selected IP/MAC and stores label + notification preference atomically.
- Persist aliases in SQLite `presence_subscriptions.label`, with a safe idempotent migration from 0.1.24 that retains all existing subscriptions, monitoring state, names and Notes. The label is keyed to the watched address rather than a mutable inventory device identity.
- Renaming a live subscription does not change its activation timestamp, start any discovery scan, reset the Presence confirmation baseline or generate a spurious transition event. Existing clients that omit `label` preserve its previous value.
- Outgoing Presence MQTT machine events optionally carry `label` without altering event_type, watch_id, address, event ID rules, or existing HA automations. The Ingress event journal shows a human-friendly name plus the target address, while retaining copyable raw JSON and HA trigger.
- Example local Home Assistant notification package now prioritizes label, then detected device name, then the IP/MAC address. It uses intelligible Russian messages, not raw `discovery_arp` jargon.
- Labels are optional, trimmed, limited to 80 Unicode characters and reject control characters. Empty label uses the original address fallback.
- Note: existing custom Home Assistant notification automations may still need to be adjusted to read `label`; this app does not overwrite user-installed HA automations.


## 0.1.24

- Fix missing green **Presence eyes** after reopening Devices or a periodic refresh: the UI now reloads persisted IP/MAC subscriptions from the Ingress Presence API before rendering device rows. Existing SQLite subscriptions and event history remain untouched.
- The IP/MAC three-dot menu now closes on clicking outside or pressing Escape; clicking inside or using another address trigger retains correct interaction.
- Remove the top-header **Показатели** dropdown completely. Move every item of its content to the **Параметры** tab: device/source/scan counters, health status, IP disagreement count, the native diagnostic JSON download and fallback preview/copy, plus destructive inventory Reset.
- Keep all five navigation tabs in the header, and globally configurable scan intervals in the same Settings tab.
- Include regression tests for repeated Devices reloads restoring stored subscriptions, outside-click/Escape semantics, and complete relocation of metrics, diagnostics and Reset.
- User-supplied diagnostic JSON (0.1.23) verified 5 active confirmed subscriptions (3 IP + 2 MAC), 4 broker-acknowledged outbound events, and no queued/retrying events: eye disappearance was a UI state-loading regression, not lost monitoring data.


## 0.1.23

- Fix event journal **Copy HA trigger**, **Copy JSON** and event_type buttons. An absent HTML title no longer throws before calling the clipboard; buttons have explicit accessible copy labels. Add DOM click tests with multiline JSON and YAML.
- Replace Ingress sandbox-sensitive JavaScript Blob download with a **native, user-clicked server attachment** (GET /api/diagnostics/download). No file is written to disk; attachment has a timestamped JSON filename, no-cache headers, and remains restricted to the authenticated Ingress path.
- Add **Показать JSON** fallback preview and **Скопировать весь JSON**; the read-only JSON is selectable even when the browser disallows downloads or clipboard access. Do not claim a download succeeded when the app cannot confirm it.
- Expand the diagnostic report with temporary bounded debug data: global scan and Presence settings, all opted-in watches and states, legacy monitoring states, recent 150 MQTT delivery entries, outgoing queue counts, event status counts, and scan/source evidence. No credentials or passwords.
- Keep device UUID, Notes and prior monitoring config intact; no live HAOS deployment.


## 0.1.22

- Enabling a new IP/MAC Presence subscription immediately schedules one out-of-cycle **global LAN ARP scan**. Concurrent activations coalesce, and periodic/on-demand scans serialize to avoid overlapping scanners. Changing notification settings alone never forces a scan.
- New subscriptions enter visible **Working** state before the UI action is acknowledged. After the first completed qualifying scan, the interface shows the observation and confirmation progress (e.g. 1 of 2 positive observations) instead of misleading blank/unknown readings. The initial baseline remains quiet and does not emit a false transition event.
- A scan that began before subscription activation is excluded even if it completed afterwards; true scan-start timestamps preserve sub-second ordering. Source failures become unknown rather than offline.
- An active Presence eye exposes understandable status, scan time, last positive and last change; the interface refreshes active progress without waiting for the normal 30-second inventory refresh.
- Hovering or focusing the Online state now shows an explicit date and time (with seconds) of the latest accepted positive ARP/HA router observation. The icon does not pretend that ICMP Ping was performed.
- Regression tests for scan coalescing, working/confirming state, stale scan rejection, source failures and Online timestamps.


## 0.1.21

- Ingress top navigation: Devices, Sources, Event Journal, Global Settings, and plain-language Help; the legacy YAML Monitor editor is removed from navigation while its files remain compatible.
- IP/MAC three-dot menu: copy address, subscribe to IP Presence or MAC Presence, and record an opt-in for an external DigitalHouses HA notification package. Active subscriptions show a green eye with status/last-check/last-seen/transition hover details.
- Global scan intervals and presence confirmation thresholds persist in SQLite; the shared scanner schedules re-read intervals without restarting the App.
- New Presence engine reads completed global LAN ARP scans, counts each successful scan once, distinguishes unknown on source failures, and publishes presence transitions with stable machine event IDs and durable QoS 1 outbox. No new per-device scanner.
- New MQTT delivery journal includes exact event_type, event_id, JSON, broker acknowledgements, copyable Home Assistant trigger snippets, and search/filter controls. Internal IPv4 disagreement diagnostics are excluded.
- Retains existing device UUIDs, Notes, IPv4 evidence and old YAML monitoring configuration; does not modify the client's running instance.
- The HA notification delivery package remains an external opt-in; enabling that preference only sets metadata until installed.


## 0.1.20

- **Ingress inventory table:** resize any of the seven data columns by dragging its header edge; keyboard arrows resize, Home or double click resets individual column widths. Widths are bounded, stored only in browser localStorage, survive refresh and stay independent for different browsers.
- **Copy full cell value:** a small copy icon appears on hover or keyboard focus for name, IP, MAC, observation, source list, last Online, and nonempty Note; copies full original text rather than truncated display, with clipboard API and legacy fallback, plus accessible success/failure feedback.
- UI-only deduplication of accidentally repeated whole-name labels from some router trackers (e.g. `Express 7 Express 7`), preserving actual names, UUIDs and SQLite history.
- New Node regression tests for width controls, persistence, safe escaping, copy feedback and clipboard fallback. No server state, HAOS or scan behavior changed.


## 0.1.19

- Count independent HA device_tracker observations only when the REST state carries a fresh, new `last_reported` revision; repeated REST reads of the same cached snapshot do not advance 2/3 debounce, and missing/aged reports become unknown, not a false absence.
- ARP monitoring now accepts only explicit per-MAC `ipv4_evidence` from the ARP scanner. A local-interface / `lan_positive` row is not an ARP reply.
- Track MQTT broker connection generations and republish retained watch Discovery/state even when disconnect and reconnect occur between monitor worker cycles.
- Add regression coverage for duplicate/stale tracker snapshots, genuine ARP evidence and short MQTT reconnects. No monitoring targets are enabled by default; inventory UUIDs, Notes and Online rules remain unchanged.


## 0.1.18

- Add separate monitored_devices YAML configuration editor under Ingress, preserving nested method-grouped scalar/mapping syntax and optional UTF-8 Russian labels; strict validation precedes atomic update of /data/monitored_devices.yaml. No monitored devices enabled by default.
- Add independent ICMPv4, ARP, HA device_tracker and TCP monitoring, persistent per-method state and 2-success/3-failure transition debounce, unknown handling for source failures, and no changes to inventory Online/Not observed semantics.
- Publish per-watch retained MQTT state/discovery and QoS 1 non-retained tracked-device machine transition events with event_id deduplication and local SQLite journal; optional MQTT failures do not stop monitoring.
- Add monitoring-state Ingress table, regression tests and a backward-compatible SQLite schema v10; existing UUIDs and Notes are preserved.


## 0.1.17

- End the first-install and post-Reset notification baseline only after successful HA router tracker AND LAN ARP source snapshots, not after an arbitrary two-minute timer. Pending initial-census births remain silent throughout delayed scans or MQTT reconnects.
- Persist the detection source at the first positive observation (ARP, HA router tracker or local interface); later source enrichment cannot rewrite the original event provenance.
- Add deterministic `event_id` to transient `device_discovered` events so MQTT QoS 1 retries can be deduplicated after a crash between PUBACK and SQLite outbox acknowledgement.
- Add backward-compatible SQLite schema v9 migration without touching established device IDs, Notes, first-positive times or prior outbox state; explicit Reset restarts the census gate.
- Add regression coverage for baseline completion, restart, first evidence, MQTT event idempotency and active-census event suppression.


## 0.1.16

- Add a 24-hour NEW badge driven by persistent first-positive evidence; not-home/unknown sources do not count as newly online.
- Add MQTT Event Discovery and durable QoS1 `device_discovered` publisher (non-retained event, retained discovery, optional MQTT service); existing inventory and initial/reset census are suppressed from event notifications.
- Persist event outbox in SQLite schema v8 and expose first-positive timestamps for Ingress.
- Retain previous UUIDs/Notes, all scanners and current Online/Not observed semantics.
- Grouped monitored_devices configuration is deliberately not enabled until native HAOS configuration schema compatibility is verified.

## 0.1.15

- Fix Reset confirmation prompt displaying literal `\n` instead of an actual line break.
- Add a browser test for the rendered prompt and cancellation without an API call.
- No changes to Reset semantics or database schema.

## 0.1.14

- Add guarded Reset button to the Ingress `Показатели` panel; requires typing `RESET` and final explicit confirmation.
- Atomic SQLite reset of all 16 inventory, Notes, identity, discovery, source and event tables. Preserve schema version, addon config and hardware settings; errors roll back.
- Reject in-flight scan results begun before reset using an epoch gate, then immediately restart discovery (router, ARP, mDNS/SSDP/WSD). Maintain normal background pollers.
- Ingress-only JSON API with exact request challenge, custom header and bounded body. Unit tests cover permission/confirmation, fresh UUID/Notes after reset, rollback, and stale results; Ingress JS tests cover UX.

## 0.1.13

- Remove the large orange explanatory notice from the collapsed-by-default `Показатели` menu, while retaining the concise neutral Online-vs-ping statement and independent real-conflict warning in the main view.
- Simplify JSON diagnostic export confirmation: remove `Пришли его в чат для анализа.`.
- Put `Устройства (N)` and the search field in one flexible row, with search immediately to the right of the device count; keep input focus across periodic refresh and filtering, and hide this row on other tabs.
- Keep all eleven counters, export, existing source data and persistence unchanged.

## 0.1.12

- Refactor Ingress to a persistent compact header with product name, always-visible Devices / Sources / Events navigation, and a keyboard-accessible `Показатели` disclosure. All 11 existing metric cards, explanatory source notice and JSON diagnostic export are collapsed in the header by default and shown when opened. A serious active conflict warning remains outside the collapsed panel.
- Clarify `Online` as presence observed via ARP, HA router tracker or Local Interface, **not** successful ICMP ping. Retain backend status values and history semantics without inventing ICMP results.
- Preserve notes, JSON export, table sorting/filtering, API, polling cadence, source/UUID/identity models and database schema.
- Add Ingress markup regression tests for visible navigation, closed-by-default metrics, accessible disclosure and absence of invented ping claims.

## 0.1.11

- Accept the explicitly observed Windows WSD `pub:Computer` suffix `/NotJoined` (example `VIEW71/NotJoined`), in addition to `/Workgroup:` and `/Domain:`; the result is a verified computer name, **never** the generic WSD `FriendlyName`.
- Regression tests cover real `VIEW71/NotJoined` metadata, malformed suffixes, unrelated SOAP replies, endpoint mismatch, and the existing Workgroup/Domain forms.
- No changes to WSD network access policy, IP/MAC matching, Notes, UUIDs, SQLite schema, or existing Samba settings. The media server is being reinstalled independently via Ansible: its changing MAC/device identity is **not** reconciled or merged automatically.

## 0.1.10

- Extend WSD pilot with tightly scoped, read-only Windows WS-Transfer Metadata Get. Accept verified `pub:Computer` hostnames only; never use generic `FriendlyName` (often the Windows publication service title).
- Correlate SOAP request/response IDs and endpoint UUID; allow only IP-literal advertised WSD ports 5357 (Windows) or 3702 (wsdd2), bound timeouts/payloads, disable proxy and HTTP redirects.
- Preserve UUID/Notes/history and existing meaningful names, only upgrade an empty/MAC-placeholder display name; store verified provenance in additive SQLite v7 `wsd_names`.
- Fix Linux wsdd2 interoperability: canonical literal `wsa:` SOAP request headers and `wsdp:Device` Probe type, bare `application/soap+xml` HTTP content type, metadata port 3702 in addition to 5357.
- WSD badge and diagnostic export include the observed computer name. Hide 32-char opaque mDNS IDs from Name without losing source records.

## 0.1.9

- Register the host OS default-route LAN IPv4/MAC as direct positive `Local Interface` evidence; fixes HAOS own .33 being omitted from active ARP and wrongly assigned an ASUS Media Bridge Wi-Fi MAC via imported router trackers.
- Protect names, UUIDs, IP histories, Notes, and existing devices; local source takes precedence over router IP assertions and records any discrepancy as a non-alarming local event.
- Add active multicast **WS-Discovery** SOAP ProbeMatches collection, strict source/correlation/response bounds, no remote metadata GET, no fabricated computer name. Match device only through fresh unique ARP or Local Interface.
- New source badge, diagnostics endpoint, and additive SQLite schema v6 for retained WS-Discovery metadata; no new device creation from WSD, no secrets read from arbitrary URLs, no new privileges.
- Automated tests for local source identity, IPV4 precedence, preserved Notes and truthful WSD SOAP records.

## 0.1.8

- First column is dynamic sequential row number (recomputed after active filtering and sorting); the second is the discovered device name, followed by IP, MAC, Presence, sources, last Online and Note.
- The Name column shows **only a verified human-readable name from the existing inventory**: MAC-formatted names (colon-, dash-separated, or 12-hex without separators), UUID and IPv4 placeholders are represented as an em dash. The underlying MAC, hostname and identity values remain available in their own columns and diagnostic JSON.
- Note cell is a compact, single-line action: `Добавить` for empty notes, or the actual note text (click to edit) for existing notes. Long notes are visually truncated with full text available in hover tooltip; the editable underlying note is never truncated.
- Every row is visually constrained to one line, using tooltips/ellipsis and horizontal scroll if needed, to keep 30+ devices readable.
- Preserve sorting of all seven data columns, search by MAC/notes, stable device UUIDs, Note editing and diagnostic export with display columns matching the new layout.
- Browser JavaScript tests cover name placeholders, actual discovered names, sort/filter row indexes, compact Notes, and HTML injection escaping. No DB schema/permissions/scanner changes.

## 0.1.7

- Persist event transitions for IPv4 source disagreements, especially HA Router Wi-Fi Media Bridge MAC/IP observations versus fresh direct ARP, without treating them as confirmed duplicate-IP faults or sending notifications.
- Suppress the attention-grabbing IPv4 warning for ARP-versus-router discrepancies while retaining a neutral count and detailed local Events history.
- Native bounded SSDP M-SEARCH discovery on the primary local IPv4 network, with conservative fresh-ARP binding, read-only service metadata and unmatched diagnostics.
- Never fetch LOCATION/XML or store sensitive URL path/query components. No SSDP-only device creation, name/presence mutation, new capabilities or changes to HAOS ingress policy.
- Additive schema v5; previous UUIDs, notes, identity history and SQLite content persist.
- UI: SSDP counters, source badges and helpful event descriptions. New regression tests for safe SSDP parsing, verified joins and deduplicated event transitions.

## 0.1.6

- IP address is now the first column in the Ingress inventory; removed the wide Bonjour services column.
- All published services, instances and ports appear on hover/focus of the compact `mDNS · N` badge.
- Added clickable ascending/descending sorting for **every device column**: IP, name, MAC, Presence, sources, last Online, Note.
- IPv4 ordering is numeric across octets; rows missing an IP remain last in either direction, default is ascending IP.
- Active search/sort survives the regular browser refresh without losing text-input focus.
- Diagnostic JSON `browser_view` includes selected sort column, direction and visible device UUIDs in the actual on-screen order.
- Added a browser JavaScript regression suite; no backend, schema, scanner, credential, permission, UUID or Note changes.

## 0.1.5

- Added native Go Bonjour/mDNS DNS-SD service discovery on the primary LAN, using legacy-unicast queries without Nmap or extra HAOS privileges.
- Hostnames and service types/ports are attached only to uniquely identified, fresh ARP-confirmed devices; no IP-only/hostname-only device merging.
- Multiple Bonjour services remain under one host; unresolved mDNS observations are retained separately in diagnostics.
- Source health and counters, device services in Ingress, and exported matched/unmatched mDNS records.
- Existing UUIDs, notes, router-provided names and Presence remain unchanged by Bonjour.
- No mDNS TXT collection; IPv6 NDP, SSDP and HA events remain future milestones.

## 0.1.4

- Introduced source-scoped positive IPv4 evidence rather than overwriting the current device IP with every router claim.
- Fresh ARP-backed MAC ↔ IPv4 observations take precedence over conflicting Home Assistant tracker IPs.
- Current IPv4 is withheld for stale or unresolved records, but UUID, MAC, Note, identity history and previous IPs remain unchanged.
- Added conflict evidence, winning-source explanations and current IP summaries to diagnostic JSON; no duplicate MAC merging.
- Display last ARP scan count separately from historically observed ARP clients, with visible IPv4 conflict count.
- New regression tests for conflicting router/ARP MACs, address changes, stale claims, duplicate ARP claims and Note preservation.
- No new privileges, raw network scan scope, mDNS/Bonjour or HA events in this release.

## 0.1.3

- Added a **Save diagnostics (.json)** button in the Ingress Web UI for sharing reproducible app observations with support.
- Included complete device inventory and notes, MAC/IP identity histories, source health, current/previous observations and latest 200 events.
- Added active UI tab, selected search filter, visible UUIDs and displayed counters to browser-downloaded snapshots; files are local and are not uploaded.
- Added **Discovered via** badges for each device, showing historical HA Router and ARP source associations.
- Added diagnostic schema v1, read-only API endpoints, privacy notice and automated export tests.
- No new network privileges, changes to scanning or changes to device identity matching.

## 0.1.2

- Added bounded native Go ARP discovery of the primary on-link LAN (no Nmap, no external ARP command).
- Enabled `host_network` and the minimal `NET_RAW` capability only; Ingress uses Supervisor-assigned dynamic port.
- Restricted HTTP access to the authenticated Supervisor Ingress peer; direct LAN connections to the host-network port are rejected.
- ARP observations merge into the persistent SQLite device registry by MAC; UUID, notes and IP history remain intact.
- Ambiguous Proxy ARP MACs are reported as degraded and skipped; source failures never mark devices Offline.
- New scan interval setting (180 seconds by default) and LAN ARP Source diagnostics. IPv6 NDP, mDNS/Bonjour and SSDP remain future stages.

## 0.1.1

- Added read-only import of router-backed Home Assistant `device_tracker` entities through the Supervisor Core REST API.
- Devices persist in SQLite with MAC/HA entity identity and IPv4/IPv6 history; existing notes survive restart/update.
- Added configurable poll interval (default 60 seconds), per-source health and real device/source views.
- Unknown/unavailable tracker states no longer imply offline. Missing/failed HA API never triggers a mass-offline transition.
- No independent LAN scanner or HA event publication yet.

## 0.1.0

- Created DigitalHouses Network App as a standards-compliant experimental HAOS App.
- Added Ingress Web UI, Go/SQLite foundation, persistent device/event schema and read-only inventory API with note editing for existing device records.
- Added repository registration, documentation, product-specific validation and tests.
- No scanning, HA router integration, presence inference or event transmission in this preview.
