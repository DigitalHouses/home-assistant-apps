# Local dashboard

DigitalHouses Stats exposes two separate local processes.

```text
Internet agents
  -> Cloudflare
  -> Cloudflare Tunnel
  -> 127.0.0.1:8080
  -> telemetry ingestion API

LAN browser
  -> http://192.168.11.254/
  -> nginx
  -> 127.0.0.1:8081
  -> local statistics API
```

The public telemetry process intentionally does not expose statistics routes.
The local statistics API listens only on loopback and nginx listens only on the
server LAN address.

## Local URL

```text
http://192.168.11.254/
```

## Local API

nginx maps the following browser paths to the loopback-only statistics API:

```text
/api/summary
/api/products
/api/versions
/api/countries
/api/history?days=30\n/api/installation-history?days=30
```

The underlying API process uses `/v1/stats/*` on `127.0.0.1:8081`.

Version and country distributions count each installation only in the value
from its latest heartbeat. The dashboard combines product and country views into one table, with full
English country names and all App/Agent counts shown under each country. The country header also shows the current country count and the most recently first-seen country, including the timestamp of its earliest recorded heartbeat (displayed in Asia/Almaty). Its
bottom Total sums known installations across countries. The `/api/countries`
response already includes `products` breakdown entries (no installation IDs
or tokens), so the API remains unchanged.
History is grouped by UTC calendar day.

## Installation

From the checked-out application directory:

```bash
chmod +x deploy/install-local-dashboard.sh
deploy/install-local-dashboard.sh
```

The installer:

- installs nginx;
- installs the dashboard API systemd unit;
- copies static dashboard assets to `/var/www/digitalhouses-stats`;
- installs an nginx virtual host bound to `192.168.11.254:80`;
- disables the Debian default nginx site;
- verifies both loopback API and LAN nginx health.

No JavaScript libraries, fonts, images, or CDN resources are required.


## Dashboard metrics

The dashboard summary shows:

- known installations;
- active installations over 24 hours, 7 days and 30 days;
- total accepted heartbeat count;
- the latest heartbeat time, rendered locally in the browser.

The 30-day installation chart renders one stacked column per UTC date,
oldest to newest. **Known** is the number of currently retained registrations
created before that day's cutoff. **Inactive** (grey, bottom) is the subset
with no heartbeat during the preceding rolling seven days; **Active 7d**
(green, top) is the remainder. The full column height equals Known.
Daily counts and dates are available on hover; axis dates are sparsely labelled.

**Inactive does not mean uninstalled**: a device can simply be offline.
Explicitly deleted registrations are removed from the registry, and the
current data model does not retain an audit record of deletions. Historical
totals therefore cannot reconstruct deleted registrations.

## Excluding own installations

The dashboard defaults to **Client**; **All** includes every installation and **My** includes only the UUIDv8 installations registered in the exclusion table.
To register an exclusion, use the installation's actual generated UUIDv8
(the same value stored as installation_id). For example, in PostgreSQL:

```sql
INSERT INTO "exclude" (installation_id, comment)
VALUES ('00000000-0000-8000-8000-000000000001', 'Example: HOME — Internet App')
ON CONFLICT (installation_id) DO UPDATE SET comment = EXCLUDED.comment;
```

The example UUID is illustrative; substitute the real generated ID. No foreign
key is required, so future installations may be excluded in advance. A
v2 identity is specific to the HAOS installation and product. Never collect
or transmit the original Supervisor machine ID or telemetry tokens. Removing
an exclusion restores its entire retained history in the statistics.

Since 0.4.32, accepted Protocol v2 installation events in the local LOG
include the canonical authenticated UUIDv8 as `installation_id` in Details
and the .log export. Copy it from Details for exclusion management. Ordinary
heartbeat traffic does not create additional journal events. Existing log
entries and Protocol v1 are unchanged; no source UUID, machine ID, token or
unauthenticated submitted value is recorded. The main message and toast
payloads remain unchanged; aggregated statistics never expose identifiers.

### Countries (0.4.23)

Countries is the second dashboard view. Scope labels are All / Clients / Ours;
the underlying API values remain all / client / my. All views use the same
scoped data and refresh queue. The Countries view ranks known, active (7d) or
new installations (7d), shows country and product breakdowns, regional shares
and the overall seven-day known-installation trend (UTC). New installations
are based on the retained registration's creation time, grouped by its latest
reported country; migration of an existing identity is not a new registration.
Country count excludes unknown codes; unrepresented territories remain in the
table and are reported outside map coverage. The local map uses Natural Earth
1:110m admin-0 countries v5.1.2 (public domain); its boundaries are illustrative.
No external map service or extra runtime dependency is required.

Country flag artwork is bundled locally from flag-icons 7.3.2 (MIT),
https://github.com/lipis/flag-icons, with its license in dashboard/assets/flags.
Trend values are available by hovering each day's chart band or focusing it
with the keyboard; dates follow the chart's UTC convention.

### Contextual views (0.4.26)

The shared header contains navigation, scope and status only. Each view has
one compact KPI strip. Products shows all observed products and a table with
known, active and new registrations, plus existing history and product share.
Countries retains its geographic overview. Versions shows reported version
distribution (not a release-adoption estimate). Tech shows the heartbeat
counters, latest heartbeat, protocol split and daily accepted heartbeat
history. All views use the same scope and refresh queue. Daily heartbeat
history uses UTC boundaries; today's KPI remains Almaty time.

### Updates (0.4.27)

- Updates 24h/7d/30d count strictly increasing Semantic Version transitions,
  observed at heartbeat reception. First observations, repeated heartbeats,
  build metadata changes, protocol-only changes and downgrades are not upgrades.
  A subsequent upgrade after a rollback counts as another event.
- Include the last heartbeat before the 30-day window so its first transition
  is not mistaken for a new registration.
- The release catalog uses public GitHub stable release tags and publication
  timestamps; the packaged snapshot is a fallback. The dashboard exposes
  freshness/coverage, not a fabricated date for products lacking metadata.
  GitHub receives no installation information. Cache refresh is bounded and
  requested only when Updates is open. No background process or DB migration.
- For each latest stable release, the fixed cohort is installations with a
  heartbeat in the 7 days before publication, reporting a lower version at
  that time. Adoption is first observed heartbeat at or above the release,
  including skipped versions. No new registrations are added to that cohort.
  Median delay covers observed adopters only, not unobserved installs.
- The speed chart uses elapsed hours through day 7, never future points.
  Current latest-version KPI is a separate snapshot: active 7d installations
  at or above the latest stable release divided by active 7d installations
  with known release metadata. Coverage is reported explicitly.
- All scopes apply to history and cohort. Recent events expose product,
  country, versions and reception time, never installation IDs or tokens.
  Daily history shows 30 UTC calendar dates; rolling KPIs use elapsed time.

### Versions (0.4.28)

Version distribution uses latest received heartbeat per installation, scoped
to All / Clients / Ours. The Versions view compares these versions with the
same stable GitHub release catalog used by Updates. The four mutually exclusive
statuses are Up to date (equal SemVer precedence), Outdated (lower), Newer
(higher) and Unknown (no verified release metadata). KPI and donut percentages
use all known installations as denominator, including Newer and Unknown.
Cached catalog status and timestamp remain visible. The existing versions
API remains unchanged; version-status is additive and requested only while
Versions is open. Expand/collapse state and table scroll survive refresh.

### Release detail (0.4.31)

Click a product name or status bar in Versions → Version status by product.
The centered modal shows the latest stable release, the same fixed eligible
cohort as Updates, and the exact cumulative first qualifying heartbeat times
from release publication to the current server time (no seven-day cutoff).
A Completed marker is shown only when every eligible installation has reported
the target version or higher; the last first-qualifying heartbeat defines the
completion time, not the actual upgrade execution time. If the cohort is empty,
completion is undefined. Subsequent rollbacks do not undo historical adoption.
The scope is inherited. The modal stays open during data refresh and refreshes
its current endpoint even without new heartbeats, at most every 30 seconds
through the existing summary poll. Close with Escape, X, or backdrop click.
No identifiers are returned by the read-only release-detail endpoint.


### Cache-first dashboard (0.4.33)

Only the selected tab and scope are fetched and rendered. Previously visited
tab/scope combinations appear immediately from their in-memory snapshot, with
the previous update time shown until fresh data arrives. Cold selections show
a loading state, never another scope's data. Navigation does not wait for an
unrelated tab's pending request; late responses cannot repaint the current tab.
The existing toast and summary refresh mechanisms remain in place. Opening
release detail fetches only that product's release-detail endpoint.

GitHub release refresh is single-flight, demand-driven, and nonblocking.
The existing seed or last snapshot is served while the catalog is refreshing;
the existing visible-page summary probe revalidates Versions/Updates while
refreshing, and at most once per minute for catalog-only changes. The network
budget and hourly/failed-request TTLs are unchanged. No new service, timer,
or database schema. DH Lib Journal 2.1.0 provides the top-right close link;
its original SQLite path, event history, flags adapter and toast settings
are retained.

### Product details (0.4.34)

Select a product name in the Products table to open its detail view, without
leaving the Products tab. The back button restores the overview and its
scroll position. Countries are grouped by the latest reported country and
versions by the latest reported version per retained installation; only
positive-count groups are displayed. Expand/collapse state is kept per
product. Known includes unknown-country installations; the country KPI
excludes the unknown group. Up to date means exact stable-version precedence
(equivalent to Versions); missing catalog data is shown as unknown.

The 30-day cumulative registration chart uses UTC days and counts only
currently retained registrations, with a baseline for older registrations.
The latest 50 registration events show the registration date in the local
timezone and the first recorded country/version (not a later upgrade).
Telemetry records installations, not GitHub downloads. An explicitly
deleted registration cannot be reconstructed. Product, scope and view
key the existing in-memory snapshot and refresh queue; there is no new
poll, DB schema, or external request from the browser. The new read-only
product-detail endpoint returns no installation identifiers.

### KPI dynamics and audience growth (0.4.36)

Use **Total**, not Known, for registered installations. Products, Countries
and Product Details prioritize Total and New 24h/7d/30d, then coverage and
activity. The corresponding product/country tables expose all three new
registration counters. New is based on the retained registration timestamp,
not download, heartbeat, upgrade or returning-installation counts. Zero
growth is shown as a dash in detail rows; zero-total groups remain omitted.
The country/version breakdown uses the latest reported country/version.

Every dashboard KPI opens a shared native dynamics dialog with 7/14/30-day
history, ending at the current sample, using 24-hour-spaced cutoffs and the
same rolling window as the selected KPI. The New metrics include the most
recent 50 registrations in that window with first reported country/version.
The current view and All/Clients/Ours scope are retained; Product Details
also supplies the selected product. Updates use the same SemVer upgrade
event reconstruction as the Updates tab. Technical KPIs expose accepted
heartbeats, Almaty-day heartbeat counts, sampled last-heartbeat age and v2
protocol share. No separate timer or service.

Version status history uses today's verified stable release catalog as a
fixed comparison reference; the historic release catalog is not retained.
It is explicitly labelled as such rather than claiming historic as-of-date
release status. All history is reconstructed from retained rows and the
current exclusion policy; deleted registrations cannot be reconstructed.

The new local read-only kpi-history API is requested only when a KPI dialog
is open. It validates the metric, scope, product and period, returns only
aggregate samples and bounded safe registration details, and never returns
installation IDs or tokens. Dialog requests have their own in-memory cache,
single-flight and stale-response protection. Existing charts and event-driven
dashboard refresh remain intact. No database schema change.
