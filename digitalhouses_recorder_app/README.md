# DigitalHouses Recorder App

[![CI](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml/badge.svg)](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Type: Home Assistant App](https://img.shields.io/badge/type-Home%20Assistant%20App-41BDF5.svg)

**Understand what is happening inside your Home Assistant Recorder database.**

Monitor database health, disk space, history retention and the entities generating the most records — directly from a Home Assistant dashboard.

## Why I built this app

I've been using Home Assistant and, over time, kept running into the same questions about its Recorder database.

Sometimes I was running out of disk space. Other times the database was growing much faster than I expected, and I had to figure out which entity was responsible. I also wanted to know whether Recorder was still writing data, how much history I actually had, and how quickly the number of records was increasing.

I could investigate these things using SQL queries and server tools, but I wanted to see the answers in Home Assistant itself, without having to investigate the database manually every time.

That's why I built DigitalHouses Recorder App. It started as a practical tool for my own Home Assistant installations, and I decided to make it available to other users who face the same problems.

## What can it tell you?

| Question | What the app shows |
| --- | --- |
| Is Recorder still working? | Database connectivity, write activity and the age of the last recorded state. |
| Why is my database growing? | Database size, historical growth and record counts by hour and day. |
| Which entities produce the most records? | Top-N rankings for the last 24 hours and all retained history, with counts and percentage shares. |
| How much history do I have? | Earliest and latest recorded states, total records and history depth. |
| Am I running out of disk space? | Free and used space, disk usage history and a configurable warning threshold when storage monitoring is available. |

The app monitors Recorder rather than replacing it. It does not delete history, change Recorder's configuration, or modify its database tables. You decide what to do with the information.

## Dashboard

![DigitalHouses Recorder dashboard — English](images/recorder_dashboard_en.png)

*Earlier English dashboard preview on PostgreSQL. The current YAML has the revised four-column layout, compact settings and a row-count control.*

[View the Russian dashboard screenshot](images/dh_db_monitor.png).

The maintained dashboard is organized into four sections:

| Section | What you can see or control |
| --- | --- |
| Database health | Connection and write status, App controls, database identity, size, row count, history depth, first/last record and compact polling/stale-threshold settings. |
| Database storage | Used/free space, disk usage threshold, storage graphs and database growth. |
| Recorder activity | Total retained rows, new records per day and new records per hour. |
| Top Recorder entities | Rankings for the rolling last 24 hours and all retained history, with a shared row-count control. |

Monitoring entities are created automatically through MQTT Discovery. You can also use them in your own dashboards and automations.

- [English dashboard (YAML)](dashboards/en/10_recorder.yaml)
- [Russian dashboard (YAML)](dashboards/ru/10_recorder.yaml)

## Find the entities filling your database

Both Top tables show absolute row counts and the percentage of **all state rows** in the corresponding time window. The 24-hour table uses a rolling 24-hour window, not the current calendar day. The all-history table covers all retained state rows.

For example, an illustrative 24-hour ranking might look like this:

| Share | Records | Entity |
| ---: | ---: | --- |
| 🔴 20.00% | 20,000 | `sensor.example_fast_power` |
| 🟡 7.50% | 7,500 | `sensor.example_temperature` |
| 2.00% | 2,000 | `binary_sensor.example_motion` |

Yellow highlights entities contributing at least 5%; red highlights at least 10%. This helps identify candidates for less frequent updates or changes to your Recorder include/exclude settings. The App does not make those changes for you.

Use **Rows** above the tables to select 1–100 entries (default: 10). Starting with [Recorder App 0.2.2](https://github.com/DigitalHouses/home-assistant-apps/releases/tag/digitalhouses_recorder_app-v0.2.2), both rankings refresh automatically about three seconds after the last adjustment, without triggering a full database refresh. Normal background collection remains hourly for the 24-hour table and daily for all retained history. Expensive or failed queries may take longer or preserve the previous result.

## Supported databases

| Database | Connection |
| --- | --- |
| SQLite | Default Home Assistant database. No credentials required. |
| MariaDB | Supervisor MariaDB App or an external server. |
| PostgreSQL | Manual server connection. |

SQLite support and the English dashboard were introduced in version 0.2.0. Earlier versions support MariaDB and PostgreSQL. See [releases](https://github.com/DigitalHouses/home-assistant-apps/releases) for available versions.

SQLite has passed synthetic database tests with concurrent writes; live HAOS acceptance is still pending. See the [changelog](CHANGELOG.md#020) for details.

## Quick start

1. Make sure MQTT is configured in Home Assistant and a Supervisor MQTT service is available (for example, the Mosquitto broker App).
2. Open **Settings → Apps → App store → Repositories** and add:

   ```text
   https://github.com/DigitalHouses/home-assistant-apps
   ```

3. Install **DigitalHouses Recorder App**.
4. Select the database actually used by Recorder. Configure the connection for PostgreSQL or external MariaDB; SQLite requires no database credentials.
5. Review the [telemetry policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and enable the statistics consent option to activate the App under the current policy.
6. Start the App. Its monitoring entities appear automatically through MQTT Discovery.

### Add the dashboard

Install the following frontend cards through HACS:

- Mushroom
- Button Card (5.0 or newer)
- Mini Graph Card
- Entity Progress Card

Copy the [English](dashboards/en/10_recorder.yaml) or [Russian](dashboards/ru/10_recorder.yaml) standalone view into your Home Assistant dashboard YAML (as an entry under `views:`). Choose one language, not both. Use the [Recorder package](packages/common/dh_recorder_app.yaml) to retain the monitoring entities in Recorder history, merging its selection with your existing Recorder configuration if necessary.

DigitalHouses Sync is optional. It automatically maintains the Russian view and canonical packages from the repository's default branch; the English view can be imported manually. Dashboard-only changes do not require an App update. A managed view may overwrite local edits. No other DigitalHouses products are required for monitoring.

### Runtime settings

All four controls are available in Home Assistant and persist across App restarts.

| Setting | Default | Range |
| --- | ---: | --- |
| Health check interval | 1 min | 1–60 min |
| Recorder stale threshold | 300 s | 30–86,400 s |
| Disk usage threshold | 80% | 1–98% |
| Ranking rows | 10 | 1–100 |

Tap the compact monitoring cards to edit the interval or stale threshold; use the number controls for disk threshold and ranking rows. **Refresh** in App controls requests a full manual refresh; changing the row count only refreshes rankings in 0.2.2 or newer.

## Events and notifications

The App publishes structured transition events through `event.dh_recorder_app_diagnostic` and MQTT. Use them to send notifications, write logs or run your own Home Assistant automations.

| Event | Meaning |
| --- | --- |
| `db_connection_lost` | Database connection lost |
| `db_connection_restored` | Database connection restored |
| `recorder_writing_stopped` | Recorder writes are stale |
| `recorder_writing_restored` | Recorder writes have resumed |
| `storage_usage_high` | Disk usage reaches the configured threshold |
| `storage_usage_normal` | Disk usage returns below the threshold |

Events are emitted on transitions, not on every polling cycle. The App does not automatically send user-facing notifications.

See [the event contract and native Home Assistant notification example](DOCS.md#machine-event-contract). The optional [English](packages/locales/en/dh_recorder_app_notification_package.yaml) and [Russian](packages/locales/ru/dh_recorder_app_notification_package.yaml) notification packages provide storage alerts for installations that already have a site-specific notification helper; that helper is not required by Recorder App.

## Privacy and database access

Recorder metrics and database credentials stay local. SQLite is accessed through a read-only configuration mount and read-only database connections, with bounded queries to minimize impact on Recorder. For external databases, use a least-privileged monitoring account.

The current release policy requires explicit consent to minimal usage statistics (product, version, a reproducible product-specific installation ID and previous ID for history migration; Policy 3). The source HAOS Machine ID is never transmitted. It does not send your Recorder records, entity IDs, database credentials or monitoring metrics. The app continues to monitor Recorder if the statistics server is temporarily unavailable. See the [telemetry policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and [privacy review](../docs/standards/TELEMETRY_PRIVACY_LEGAL_REVIEW.md).

## Documentation and feedback

- [Technical documentation](DOCS.md) — configuration, MQTT entities, storage monitoring, runtime settings and migration details.
- [Changelog](CHANGELOG.md)
- [Report a bug or suggest a feature](https://github.com/DigitalHouses/home-assistant-apps/issues)

If you've ever had to investigate an unexpectedly large Recorder database, I'd be interested to hear what you found and which metrics would help you.

## Support DigitalHouses

If this App helps you understand and maintain your Home Assistant installation, you can support further development:

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

Licensed under the [MIT License](../LICENSE).
