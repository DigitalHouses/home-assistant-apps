# DigitalHouses Recorder App

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE) · [Releases](https://github.com/DigitalHouses/home-assistant-apps/releases) · [Русский](README.ru.md)

**Continuous health and performance monitoring for your Home Assistant Recorder database.**

Monitor whether Recorder is still writing, how fast the database grows and whether storage is running low — with historical trends, periodic state-record rankings and diagnostic events for your automations. Supports SQLite, MariaDB and PostgreSQL.

Free · Open source · Read-only database monitoring · English and Russian dashboards

[Quick start](#quick-start) · [Features](#key-features) · [Notifications](#events-and-notifications)

[![Recorder dashboard on PostgreSQL](images/recorder_dashboard_en.webp)](images/recorder_dashboard_en.webp)

*Actual Recorder App 0.2.2 dashboard on PostgreSQL, captured on 5 December 2026. Entity names in the rankings have been anonymized; measured values and graphs are unchanged.*

## Key features

| What you want to know | What the app shows |
| --- | --- |
| Is Recorder working? | Database connection, last recorded state and write activity |
| Why is the database growing? | Database size, growth history, records per hour/day |
| Which entities generate the most records? | Top entities over the last 24 hours and all retained history, exact counts and percentage shares |
| How much history do I have? | Total retained state rows, oldest/latest state and history depth |
| Am I running out of space? | Used/free filesystem space, history and configurable threshold when storage monitoring is available |
| Using SQLite? | Main database and WAL sizes separately, automatic local filesystem monitoring |

Recorder App monitors your database; it does not purge history, change Recorder settings, add indexes or modify Recorder tables. It monitors state records, not every kind of Home Assistant event or long-term statistic.

### How it complements Home Assistant 2026.12

Home Assistant 2026.12 introduced a built-in [database usage report](https://github.com/home-assistant/core/pull/190600) under Settings → System → Storage. It analyzes table sizes and estimates storage usage by entity and statistic on demand. DH Recorder complements that report with scheduled monitoring, growth and recording-activity history, rolling 24-hour state-record rankings and diagnostic events. Its rankings count state rows, not estimated storage bytes. The current app uses its own read-only database queries; it does not use the new report API.

## Quick start

For Home Assistant OS on amd64 or aarch64. A Supervisor MQTT service and the Home Assistant MQTT integration are required.

[![Add DigitalHouses Store to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FDigitalHouses%2Fhome-assistant-apps)

1. Add the [DigitalHouses repository](https://github.com/DigitalHouses/home-assistant-apps) via **Settings → Apps → App store → Repositories**.
2. Install **DigitalHouses Recorder App**.
3. Select the database actually used by Recorder. SQLite is the default for new installations and needs no database credentials.
4. Read the [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and enable `telemetry_enabled` in App Configuration after explicitly accepting the required terms.
5. Start the App. Monitoring entities appear automatically through MQTT Discovery.

### Dashboard

Install these frontend cards through HACS: Mushroom, Button Card (5.0+), Mini Graph Card and Entity Progress Card (`entity-progress-card-template`).

- Import the [English view](dashboards/en/10_recorder.yaml) or [Russian view](dashboards/ru/10_recorder.yaml) as one entry under your dashboard's `views:`.
- Use the [Recorder package](packages/common/dh_recorder_app.yaml) to retain monitoring history, merging its Recorder selection with your existing configuration as needed.
- Optional [DH Sync](../digitalhouses_sync_app/README.md) maintains the canonical Russian view and packages. English import is manual. Synced resources may overwrite local changes.

No other DigitalHouses product is required for monitoring.

## Supported databases

| Recorder database | Database connection | Filesystem monitoring |
| --- | --- | --- |
| SQLite | Standard local database, read-only | Automatic, no SSH |
| MariaDB App | Supervisor MariaDB service | Automatic via Supervisor |
| External MariaDB / PostgreSQL | Configure database connection | Optional SSH with a normal monitoring account |

Select the actual Recorder database; a leftover SQLite file may not be the active database. For external storage monitoring, verify the filesystem path or specify it explicitly if automatic detection cannot determine the database location. Database monitoring continues without optional storage metrics.

SQLite uses read-only connections, query-only mode, live WAL access and a best-effort two-second query budget. It does not create a missing database. Large queries may time out; full live HAOS and large production database acceptance remains pending. See [SQLite details](DOCS.md#sqlite-read-only-operation) and [storage configuration](DOCS.md#storage-monitoring).

## Track the entities generating the most state records

Both rankings show exact state row counts and their share of the corresponding state history, rather than just the percentage among displayed rows. The 24-hour ranking uses a rolling window; all-history covers retained rows.

Yellow highlights contributions of at least 5%; red highlights at least 10%. Use these rankings to decide whether an overly chatty entity needs a change to its update frequency or Recorder configuration. The App never changes those settings for you.

The **Rows** control selects 1–100 entries for both rankings. Since [0.2.2](https://github.com/DigitalHouses/home-assistant-apps/releases/tag/digitalhouses_recorder_app-v0.2.2), changes request a ranking-only refresh after a three-second debounce.

### Collection and runtime settings

The App separates frequent health checks from expensive queries. The usual schedule at the default health interval is:

| Metrics | Default cadence |
| --- | --- |
| Connection and last record | 1 min |
| Hour/day counters and database size | 5 min (SQLite file sizes also checked during health checks) |
| Filesystem capacity | 5 min |
| Total rows and history depth | 1 hour |
| Top entities, rolling 24h | 1 hour |
| Top entities, all retained history | 24 hours |

Larger or failed queries can take longer or preserve the last successful result. Diagnostic measurement timestamps help identify old data. **Refresh** requests a full manual refresh. The four runtime controls persist across App restarts:

| Setting | Default | Range |
| --- | ---: | --- |
| Health check interval | 1 min | 1–60 min |
| Stale threshold | 300 s | 30–86,400 s |
| Disk usage threshold | 80% | 1–98% |
| Ranking rows | 10 | 1–100 |

Write activity is inferred from the age of the latest recorded state, not from an independent Recorder process heartbeat.

## Events and notifications

Six transition event types are available through `event.dh_recorder_app_diagnostic`:

| Problem | Recovery |
| --- | --- |
| Database connection lost | Connection restored |
| Recorder writing stopped / stale | Writing restored |
| Disk usage high | Disk usage normal |

Events report changes after the initial observation, not repetitive alerts on every poll. They are non-retained MQTT messages, and a transition during MQTT downtime may be missed. The App does not send user-facing notifications by itself.

- [Native HA storage-notification example](DOCS.md#machine-event-contract) — uses persistent notifications, no custom script required.
- Existing [English](packages/locales/en/dh_recorder_app_notification_package.yaml) and [Russian](packages/locales/ru/dh_recorder_app_notification_package.yaml) packages cover the two storage events and need an existing site-specific notification helper or adapted delivery actions.
- Use the other four events in your own Home Assistant automations. For centralized queues, retries and delivery history, [DH Notify](../digitalhouses_notify_app/README.md) is an optional destination you can configure via HA automations.

## Privacy and operation

Database monitoring is read-only. Use a least-privileged database account for external servers. App telemetry requires explicit [Policy 3 consent](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) before activation; it sends only the limited product/version/identity protocol fields, not your database contents, entity IDs, metrics or credentials. An outage of the statistics service does not stop activated monitoring.

## Why I built this app

I wanted to know how Recorder was behaving over time, without repeatedly opening SQL tools: whether recording was still working, how quickly the database was growing, and which entities generated the most state records. This dashboard makes those observations available directly in Home Assistant.

## Documentation and support

[Technical documentation](DOCS.md) · [Changelog](CHANGELOG.md) · [Report an issue](https://github.com/DigitalHouses/home-assistant-apps/issues) · [Explore other DigitalHouses products](../README.md)

[![Support DigitalHouses on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/digitalhouses)

The project is free and open source. Support is optional.
