# Changelog

## 0.1.1

- Open the shared read-only Message Viewer on launch and move notification configuration, app management, and toast settings to Settings.
- Use standard DH typography and show recipients under the default routing group in the shared TreeTable.
- Edit the selected recipient while keeping the draft, selection, and tree view during refresh and Save.

## 0.1.0

- Initial experimental standalone Home Assistant App for fresh installations.
- Dispatches local `dh_notify` events through a durable, per-recipient queue with retries and message history.
- Includes English and Russian notification settings, LOG and MESSAGES.
