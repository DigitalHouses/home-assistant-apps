# Changelog

## 0.1.19

- Automatically retry failed HA connections, registry reads and event subscriptions every 30 seconds; recover without restarting Notify. Add manual Reconnect and accurate readiness diagnostics.
- Compact shared Status with application version, HA timezone, telemetry, WebSocket, subscription counts and resource table with HA-local timestamps and load times in milliseconds.
- Preserve settings drafts and prevent stale HA catalog selections; keep strict recipient identity validation and existing queue semantics.
- Log HA connection, cache, subscription and graceful shutdown transitions; use a themed confirmation dialog for LOG clear.
- Adopt DH Lib HA 2.2.0, UI 0.11.1 and Journal 2.7.0; Telemetry 1.1.0 unchanged.
- No new transport or database schema; existing configuration, queue and history retained.

## 0.1.18

- Reliability audit: recover transient storage/startup errors; preserve accepted queue, uncertain delivery outcomes and internet transitions.
- Save settings without interrupting event subscription; reject stale revisions, protect damaged configuration and guard retention transactions.
- Protect storage admission with a 256 MiB live SQLite page budget and 64 MiB free-space reserve; existing accepted deliveries are preserved.
- Optimize pending indexes, presentation-only HA catalog cache and UI requests; preserve recipient identity checks.
- Correct message ID deduplication and retry deadlines after backward clock changes; expose runtime health and duplicate risk.
- Integration-specific recipient rate recommendations with short localized reasons; existing limits remain unchanged.
- Render recipient-specific icons, shared tree expansion controls, localized operation toasts and readable VACUUM sizes.
- Simplify English queued-message wording, show installed Stable version in Status, and content-version UI resources to prevent stale scripts after updates.
- Center the disabled manager screen, keep read-only history access, and use native persistent notification titles.
- English Supervisor configuration and absolute HTTPS artwork links. Adopt verified DH Lib UI 0.9.2.
- No new transport, no new database schema version; existing queue/history retained.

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
