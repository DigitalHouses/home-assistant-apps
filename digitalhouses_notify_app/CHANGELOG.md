# Changelog

## 0.1.18-dev.8 — recipient rate recommendations

- Pre-fill new recipient rates from the confirmed integration type and display a localized reason next to the numeric field, including when unlimited. Preserve existing and manually edited values.

## 0.1.18-dev.7 — stabilization (#935)

- Retry transient SQLite startup failures with one cancellable delayed retry; preserve the backlog and stop retrying when disabled or closed. Permanent corruption remains fail-closed.

- Serialize retention policy cutover with individual cleanup transactions; obsolete cleanup stops after settings change.
- Partial pending index and presentation-only HA catalog cache reduce repeated scans; preserve uncertain delivery and uncommitted internet transitions.

- English Supervisor configuration labels and absolute HTTPS README images.
- Preserve enabled event subscription on settings edits; revision-checked saves and preserve invalid configuration files.
- Recover transient storage errors, mark interrupted delivery outcomes unknown, show dispatcher health and protect queue admission with storage budget.
- Deduplicate identical message IDs across HA transport timestamps; bound retry deadlines on backward wall-clock changes.
- Coalesce state reads, bound timeouts, validate length settings and reuse shared clipboard helper; expose duplicate risk in message summary.

## 0.1.18-dev.6

- Render product-owned SVG recipient icons through the existing TreeTable renderIcon callback. Select by confirmed HA registry integration platform; use a neutral message icon when unknown. Pin DH Lib UI 0.9.2 (rollback of 0.9.1). DEV.5 was never exposed in the catalog.

## 0.1.18-dev.4

- Show VACUUM Toast and History sizes in decimal KB or MB with two decimals; raw API bytes and existing journal records are preserved.

## 0.1.18-dev.3

- Correct Enable Notification Manager confirmation question (RU/EN).
- Journal Toast for saved settings/recipient changes, manager state and observed internet status/recovery. No new transport or database.

## 0.1.18-dev.2

- Center the disabled Notification Manager state on Messages and Settings; keep explicit read-only history access, Status and LOG.
- Use native HA persistent notification title and message fields for new individual deliveries when the title fits, preserving queued/frozen text, other recipients and database compatibility.

## 0.1.18-dev.1

- DEV-only build of PR #930: DH Lib UI 0.9.0, shared Expand All / Collapse All with preserved root.
- Separate installation and history; never enable both notification managers. No public Stable release.

## 0.1.17

- Fix notification consolidation: only messages delayed by an observed internet outage are consolidated after recovery. Normal online queues, rate limits and retries keep notifications separate. Existing frozen retry payloads and history are preserved.

## 0.1.16

- Promote the Home Assistant catalog stage from Experimental to Stable; no runtime or storage changes.

## 0.1.15

- Settings TreeTable workbench fills the available viewport, keeping the resizable editor and internal scrolling.

## 0.1.14

- Four-column message journal with HA-local timestamp and status emoji.
- Local internet outage, restoration and confirmed backlog delivery records, including per-recipient statistics. Transactional queue schema v4.

## 0.1.13

- New gold bell catalog icon and DH Notify banner.
- Adopt DH Lib Journal 2.5.0: semantic delivery status colors in Details, omit repeated complete message text.

## 0.1.12

- Positive limit checkboxes; require at least one history limit, retain the 100,000-record system ceiling.
- Localized consolidated batch heading; preserve retry payload and length budget.

## 0.1.11

- Configurable history record count and retention days, manual VACUUM with statistics and confirmation.
- Adopt DH Lib Journal 2.4.0 natural multiline message preview.

## 0.1.10

- Add explicit per-recipient unlimited message-rate checkbox and show the numeric limit only when limiting is enabled. Preserve existing rate settings.

## 0.1.9

- Per-recipient messages per minute, paced durable attempts, including retries and fragments. Compact two-column message history with visible rate-limit summary and full delivery Details.

## 0.1.8

- Correct the test notification title to DH Notify.

## 0.1.7

- Use library dialogs for confirmation and discarding drafts; label the default notification group consistently and move Application management to Status.

## 0.1.6

- Prefix internet-delayed outgoing batches with 🛜🚫 after a confirmed outage; persist the delay marker across restarts, respecting delivery length and frozen retries. Move Enabled to the first recipient setting.

## 0.1.5

- Add the dh_notify_app root to the settings tree and align recipient fields in a single vertical label/control grid, with date and time first.

## 0.1.4

- Move all settings into the Parameters tree. Discover DH Internet App through its canonical MQTT entity registry identity; recommend the app or a manually selected binary sensor, without changing existing choices automatically.

## 0.1.3

- Use library Explorer, TreeTable, resizable split view and Editor Area for recipient settings. Separate common parameters and keep selection, tree state and existing recipient configuration.

## 0.1.2

- Remove the house-name field and prefix from new notifications. Legacy recipient settings remain compatible; existing queue entries and message history are unchanged.

## 0.1.1

- Open the shared read-only Message Viewer on launch and move notification configuration, app management, and toast settings to Settings.
- Use standard DH typography and show recipients under the default routing group in the shared TreeTable.
- Edit the selected recipient while keeping the draft, selection, and tree view during refresh and Save.

## 0.1.0

- Initial experimental standalone Home Assistant App for fresh installations.
- Dispatches local `dh_notify` events through a durable, per-recipient queue with retries and message history.
- Includes English and Russian notification settings, LOG and MESSAGES.
