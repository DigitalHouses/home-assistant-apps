# DigitalHouses Internet App

[![CI](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml/badge.svg)](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Type: Home Assistant App](https://img.shields.io/badge/type-Home%20Assistant%20App-41BDF5.svg)

**Monitor, diagnose and automatically recover your internet connection in Home Assistant.**

Track connectivity, speed, traffic and outages. Optionally let Home Assistant recover your ONT or router when connectivity is lost.

## Why I built this app

I wanted reliable internet monitoring in my own Home Assistant installation in Kazakhstan. Automatic Speedtest server selection occasionally chose a server in another country, including Poland. This produced misleading low-speed alerts, even when a manual test against a local server showed normal performance.

I wanted to choose several local providers in priority order, fall back when needed, and avoid declaring the internet down just because one ping target stopped responding.

## From Speedtest to Internet App

The [original DigitalHouses Speedtest project](https://community.home-assistant.io/t/digitalhouses-speedtest-preferred-ookla-servers-dual-connectivity-checks-and-performance-thresholds/1019636) began with those problems. Internet App extends that idea beyond speed tests: it tracks outages and traffic and can attempt to restore connectivity automatically.

## What can it do?

| Area | What the app provides |
| --- | --- |
| Availability | Independent ICMP checks of Google and Cloudflare plus local router reachability. |
| Quality | Download, upload, ping, jitter, packet loss when provided, editable download/upload/ping thresholds, preferred Ookla servers and fallback. |
| ISP & Public IP | Automatic provider name and public IP detection from successful Ookla tests, displayed on the Dashboard when available. |
| Traffic | Optional router counters, current transfer rates and WAN status; monthly traffic history. |
| Reliability | Current-month outage history, duration and availability; the last 20 successful speed tests. |
| Recovery | Optional automatic ONT or router reboot using existing Home Assistant buttons or switches. |
| Events & Automations | Nine events covered by ready-made English and Russian notification packages, plus a successful-test event for custom automations. |

A failed Speedtest is not an internet outage. Failed tests preserve the last successful measurement and its timestamp and do not send technical error notifications. Measurements represent the last successful test, not necessarily current speed.

## Dashboard

![DigitalHouses Internet App dashboard](https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_internet_app/images/internet_dashboard.png)

*Home Assistant dashboard running Internet App 0.1.28 (public IP address hidden).*

- [English dashboard (YAML)](dashboards/en/13_internet.yaml)
- [Russian dashboard (YAML)](dashboards/ru/13_internet.yaml)

The view combines live reachability, recent measurements, monthly availability, traffic and recovery controls. MQTT Discovery creates monitoring entities automatically. You can use them in your own dashboards and automations.

Install Mushroom and Button Card (5.0 or newer) through HACS to use the supplied dashboard. Import one language as a view under `views:` in your dashboard YAML. The view has the same path and entities in both languages.

## Ookla Speedtest

Internet App includes the **official Ookla Speedtest CLI 1.2.0** for AMD64 and ARM64. No separate CLI installation is needed. It measures Download and Upload (Mbit/s), Ping and Jitter (ms), and Packet Loss (%) when supplied by Ookla. The latest successful result is available through MQTT Discovery entities in Home Assistant.

### Automatic ISP & public IP detection

**Internet App automatically identifies your Internet Service Provider (ISP) by name and detects your public IP address** when Ookla supplies these values in a successful test. Both are shown directly on the supplied Dashboard, without requiring a separate public-IP service, router integration or manual ISP configuration.

The app also exposes the selected Speedtest server name, location and ID, the test timestamp and a link to the original Ookla result when available. These details are accessible as attributes of `sensor.dh_internet_app_speedtest_status` for your own dashboards and automations.

ISP and public IP information reflects the last successful test, not continuous detection of changes.

### Preferred server selection

Automatic server selection can choose a server that is unsuitable for your connection. You can specify several preferred servers in priority order to make tests more comparable.

The App refreshes the available server list on startup when its cache is empty or stale, then every 24 hours. This works even when periodic Speedtest is disabled. Use the Dashboard’s **Refresh servers** control (or `button.dh_internet_app_refresh_servers`) for manual refresh. The Dashboard lists provider, ID and location, retains the last successful list on failure, and displays the protective rate-limit deadline. If an Ookla request fails, automatic discovery is retried after 24 hours; offline/busy preflight skips are retried after five minutes without starting Ookla.

**Available Speedtest Servers** — illustrative data; use the IDs actually returned for your connection.

| № | Provider | ID | Location |
| ---: | --- | ---: | --- |
| 1 | Provider A | 68000 | Almaty, Kazakhstan |
| 2 | Provider B | 38516 | Almaty, Kazakhstan |
| 3 | Provider C | 56519 | Almaty, Kazakhstan |

Configure the preferred IDs in the App's Configuration tab (Edit in YAML if needed):

```yaml
speedtest:
  periodic_enabled: true
  interval_minutes: 30
  timeout_seconds: 240
  server_ids:
    - 68000
    - 38516
  automatic_server_fallback: true
```

The app tries the first server, then the second if execution fails, then automatic Ookla selection if fallback is enabled. The first successful result ends the sequence; low measured speed alone does not trigger fallback. An empty list uses automatic selection. With a nonempty list and fallback disabled, only the configured servers are tried. Even one server ID must be entered as a YAML list.

### Manual and scheduled tests

- Run a test manually from the Dashboard or with `button.dh_internet_app_run_speedtest`.
- Configure automatic tests every 5–720 minutes (default 30), or disable periodic testing.
- Both use the same execution logic and check Internet connectivity before starting Ookla.
- Failed or skipped tests retain the last successful result and timestamp; they do not create a misleading zero-speed reading or a new history row.

Use a conservative test schedule and review [Ookla CLI limits and terms](#ookla-cli-limits-and-terms) before enabling testing.

## Internet quality monitoring

Set your own acceptable performance limits directly in Home Assistant using the three MQTT Number entities. The app evaluates the latest successful measurement and publishes individual problem flags and an aggregate performance problem.

| Threshold | Default | Problem condition |
| --- | ---: | --- |
| Minimum download speed | 10 Mbit/s | Download below minimum |
| Minimum upload speed | 10 Mbit/s | Upload below minimum |
| Maximum ping | 200 ms | Ping above maximum |

Equality with a threshold is normal. Changing a threshold immediately reevaluates the last successful result without running another test. Jitter and packet loss are measurements, not configurable quality thresholds. Check the last test timestamp in time-sensitive automations; a successful result does not expire automatically.

### Recent Speedtests

The app retains the last 20 successful tests across restarts. Each record contains the measurements, ISP, server, original result URL, thresholds and problem flags at the time of testing. Later threshold changes do not rewrite historical results. The reference Dashboard displays the latest 10 rows.

Example (illustrative values; minimum Download and Upload 50 Mbit/s, maximum Ping 50 ms):

| Date | ⬇️ Mbps | ⬆️ Mbps | 📶 ms | Server | Status |
| --- | ---: | ---: | ---: | --- | --- |
| 29.11 18:30 | 197 | 195 | 3.1 | Server A | ✅ OK |
| 29.11 18:00 | 192 | 198 | 2.8 | Server A | ✅ OK |
| 29.11 17:30 | 24 | 193 | 4.2 | Server A | ❌ DL |
| 29.11 17:00 | 185 | 18 | 6.4 | Server B | ❌ UL |
| 29.11 16:30 | 178 | 190 | 125.3 | Server B | ❌ Ping |
| 29.11 16:00 | 196 | 194 | 3.2 | Server A | ✅ OK |

Performance problem events are generated when a problem begins, changes or clears, so Home Assistant automations need not implement their own threshold logic.

## Internet availability & outage statistics

Internet connectivity is checked independently of Speedtest. The app probes Google (8.8.8.8), Cloudflare (1.1.1.1) and the local router using ICMP. Either external target responding is sufficient for Internet reachability. An outage is confirmed only after the configured number of consecutive failed Internet checks (default 3); a probe execution error is not an observed outage.

The app keeps the complete outage history of the current local calendar month, including any ongoing outage, and calculates the number of outages, total downtime and Internet availability (uptime percentage).

**Monthly Statistics — November** (illustrative snapshot at the end of November 29):

| Metric | Value |
| --- | ---: |
| Internet availability | **99.97%** |
| Total outages | **3** |
| Total downtime | **00:11:27** |

**Internet Outage History**

| № | From | To | Outage duration |
| ---: | --- | --- | ---: |
| 1 | 29.11 14:32:10 | 29.11 14:35:22 | 00:03:12 |
| 2 | 27.11 08:15:00 | 27.11 08:21:45 | 00:06:45 |
| 3 | 23.11 02:10:00 | 23.11 02:11:30 | 00:01:30 |
| | | **Total** | **00:11:27** |

Availability is calculated using elapsed time since the beginning of the local calendar month, not the full future month:

`Availability (%) = (elapsed time − total downtime) / elapsed time × 100`

An ongoing outage contributes to downtime and is shown with `now` instead of an end time. The outage records and active incident survive App restarts; a continuing outage at a month boundary is counted from the new month's start. The reference Dashboard shows up to 10 recent outages while the monthly totals use the full retained history.

The MQTT entities `sensor.dh_internet_app_availability_month` and `sensor.dh_internet_app_outages_month` expose these statistics. The percentage describes observed Internet reachability, not an ISP contractual SLA or Home Assistant host uptime.

## Traffic accounting

Optionally map existing Home Assistant router sensors for cumulative Download and Upload counters. The app maintains monthly traffic totals for the current month and up to 11 previous observed months. It handles counter resets without subtracting traffic, persists accounting across restarts, and samples the configured sources every minute; steady-state cumulative MQTT totals are published at most every 15 minutes.

Live Download/Upload rates and WAN status can be mapped independently. They are router telemetry, not Ookla speed measurements. Basic Internet monitoring, Speedtest and outage statistics do not require these router integrations.

## Events, notifications & automations

**Internet App detects incidents and meaningful changes; Home Assistant decides how to respond.** In addition to monitoring entities, the app publishes structured MQTT events through the Home Assistant event entity `event.dh_internet_app_event`. You can react to an event directly instead of building templates to detect outages, calculate their duration or compare speed measurements against thresholds.

### Nine ready-to-use events

The supplied notification packages handle the following nine incident, recovery and performance events using Home Assistant's event triggers.

| Event type | Notification | Information included in the notification |
| --- | --- | --- |
| `connection_lost` | 🌐⚠️ Internet unavailable | Router reachability and failed check count |
| `connection_restored` | 🌐✅ Internet restored | Outage duration |
| `recovery_action` | 🔄 Internet recovery | ONT or router, cycle number, action and target entity |
| `recovery_stopped` | ⏹️ Internet recovery stopped | Reason for stopping |
| `recovery_exhausted` | 🌐⚠️ Recovery attempts exhausted | Completed cycles and cooldown duration |
| `recovery_error` | 🌐❌ Recovery error | Error details |
| `performance_problem_started` | 📉⚠️ Internet performance problem | Problem reasons, measured speeds and ping, configured thresholds |
| `performance_problem_updated` | 📉⚠️ Internet performance changed | Previous and current problem reasons, measured speeds and ping |
| `performance_problem_recovered` | 📈✅ Internet performance restored | Resolved problem reasons, measured speeds and ping |

Performance events describe changes in the detected problem, not every Speedtest measurement. A technical Speedtest failure is logged, not treated as an outage or a user notification event.

An additional event, `speedtest_completed`, is published after each successful test and includes Download, Upload, Ping, Jitter and Packet Loss. It is not handled by the supplied notification packages, but you can use it to trigger your own automations.

### Ready-made notification packages

Choose **one** of the supplied Home Assistant YAML packages:

- [English notifications](packages/locales/en/dh_internet_app_notification_local_package.yaml)
- [Russian notifications](packages/locales/ru/dh_internet_app_notification_local_package.yaml)

Both packages contain a complete automation with all nine event triggers, matching action branches and localized notification templates. By default, they use `persistent_notification.create` to display messages in Home Assistant. No Telegram bot or separate notification app is required.

For example, the English package can produce the following messages (illustrative values):

> 🌐⚠️ **Internet unavailable**  
> Internet connectivity is unavailable. Router reachable: yes. Failed checks: 3.
>
> 🌐✅ **Internet restored**  
> Connectivity restored after 04:32.
>
> 📉⚠️ **Internet performance problem**  
> Problems: low download. Download 18 Mbit/s (minimum 50) · Upload 95 Mbit/s (minimum 20) · Ping 12 ms (maximum 50).

To install manually, enable Home Assistant packages if necessary, place the selected YAML in your configured packages directory, check the configuration and restart Home Assistant. If DH Sync already installs the Russian notification package, do not add another copy.

### Make the events work for your home

The included automation uses this flow:

`Internet App → MQTT event → Home Assistant event trigger → matching action`

Keep the event triggers and message templates, and adapt the final action to your own notification service (for example, Telegram or Home Assistant Companion App notifications). You can also add independent automations for any event: pause internet-dependent tasks when connectivity is lost, resume them when it returns, or log recovery actions.

Detection and incident calculations remain inside Internet App. Notification language, delivery and additional actions remain under your control in Home Assistant. Remote notification delivery depends on the availability of the relevant network and service.

See [Events and notifications](DOCS.md#events-and-notifications) for the technical event contract.

## How automatic recovery works

Recovery is disabled by default. Once you configure suitable local Home Assistant entities and enable recovery:

- **Smart:** if the internet is unavailable but the router responds locally, the app targets the ONT. If the router is unreachable, it targets the router.
- **Both:** the app attempts to restart the ONT and then the router in each cycle.

A reboot button or a switch controlling the equipment's power can be used. Boot wait, retry delay, maximum cycles and cooldown limit how often equipment is restarted. A Stop Recovery button suppresses further attempts for the current outage. The app persists cycle limits and cooldown across restarts.

Use locally controlled recovery devices that remain reachable when the internet or router fails. Do not use a relay that loses its own control connection when it switches off the equipment. Test the power restoration path before enabling recovery; a hard power loss or unreachable switch can prevent the app from restoring power. Recovery cannot fix every ISP outage.

## Requirements and quick start

1. Use Home Assistant OS with Apps support on AMD64 or ARM64. Configure MQTT in Home Assistant and a Supervisor MQTT broker service (for example, Mosquitto).
2. Open **Settings → Apps → App store → Repositories** and add:

   ```text
   https://github.com/DigitalHouses/home-assistant-apps
   ```

3. Install **DigitalHouses Internet App**. Set the router IP to its local LAN address; no router integration or ONT is required for basic monitoring.
4. Review the [statistics policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and explicitly enable statistics collection consent. The app does not start monitoring without it.
5. Review the [Ookla terms](https://www.speedtest.net/about/terms) and [privacy policy](https://www.speedtest.net/about/privacy) before using Speedtest. Set the periodic interval, or disable periodic tests. Leave the preferred server list empty for automatic selection.
6. Start the app and check its MQTT device. Run a manual Speedtest only if permitted by Ookla's terms. Enable Start on boot and Watchdog after verifying operation.

The app works without DigitalHouses Sync or any other DigitalHouses app. Sync is optional; its current implementation selects Russian resources. Import the English dashboard and notification package manually instead of installing both languages.

For notifications, use the [English](packages/locales/en/dh_internet_app_notification_local_package.yaml) or [Russian](packages/locales/ru/dh_internet_app_notification_local_package.yaml) Home Assistant package. For history graphs, merge the [Recorder selection](packages/common/dh_internet_app_global_package.yaml) with your existing Recorder configuration as appropriate. Enable Home Assistant packages if you do not already use them.

## Optional router integration

Map existing Home Assistant sensors for cumulative download and upload together if you want traffic accounting. WAN state and live transfer rates can be added independently. The app does not discover or configure router-specific SNMP or API integrations for you.

## Ookla CLI: limits and terms

The official Ookla CLI is a separate proprietary component, not covered by this project's MIT license. Its standard license restricts use to personal, non-commercial use on a single personal computer. Commercial or embedded use requires appropriate authorization; see [Ookla licensing](https://www.ookla.com/speedtest-embedded). Review the license before using it in your environment.

Tests use bandwidth and count toward provider restrictions. Use a conservative schedule; there is no guaranteed daily quota. When Ookla reports a rate limit, version 0.1.28 stops fallback and pauses manual tests, automatic tests and server discovery for 24 hours, including across restarts. This is a local protective pause, not a promise of when Ookla will lift its limit. Do not try to bypass it.

## Privacy

The current DigitalHouses policy requires explicit consent to minimal statistics before monitoring starts. Statistics (Protocol 2 / Policy 3) contain the product, version, reproducible product-specific installation identifier and previous identifier for history migration, with protocol/policy versions; the source HAOS Machine ID is never transmitted. Country is derived server-side. No speed results, router data, IP fields, outage history, entity IDs or configuration are included in the telemetry payload. Monitoring continues if the statistics server is temporarily unavailable after consent. See the [telemetry policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md). Ookla has its own privacy terms.

## Moving from the original Speedtest App

Internet App is a separate product with different MQTT identities. There is no automatic migration of old entity IDs or Recorder history. Back up Home Assistant, record your old server IDs and thresholds, install and configure Internet App, update automations and dashboards to reference its entities, and disable the old app's scheduled tests to avoid duplicate Ookla calls. Preserve old history as needed.

## Documentation and feedback

- [Technical documentation](DOCS.md)
- [Implementation and migration details](docs/IMPLEMENTATION.md)
- [DH Sync compatibility](docs/DH_SYNC_COMPATIBILITY.md)
- [Changelog](CHANGELOG.md)
- [Report a bug or suggest a feature](https://github.com/DigitalHouses/home-assistant-apps/issues)

This is an independent community project, not affiliated with Home Assistant or Ookla. Feedback on different ISPs, hardware and recovery setups is welcome.

## Support

DigitalHouses projects are developed independently and provided free of charge.

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

Support is optional. Public features remain available to everyone.

[Support DigitalHouses on Ko-fi](https://ko-fi.com/digitalhouses)
