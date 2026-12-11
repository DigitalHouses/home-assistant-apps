# DH Customize App — Product Specification

**Product ID:** `digitalhouses_customize_app`  
**Entity prefix:** `dh_customize_app`  
**Application type:** `haos_addon`  
**Status:** Initial design baseline, 2026-12-11. Not yet implemented or released.  
**Development Standard:** Unified Development Standard v2.2, 2026-12-09.

## 1. Purpose

DH Customize is a local Home Assistant OS app for managing user-facing names of existing devices and entities. It provides a Room-first editor, applies names through supported Home Assistant APIs, and stores a portable JSON configuration that can be exported, imported and transferred to another installation.

The product manages presentation names. It does not rename technical identities or rewrite automations and historical data.

## 2. Functional scope

- Browse the existing Home Assistant device and entity structure, grouped by Area.
- Display Parent / Child device hierarchy where Home Assistant exposes it.
- Expand devices to view their entities, and include entities without an associated Device ID.
- Edit Device and Entity display names independently.
- Apply changed names through the supported Home Assistant API.
- Capture existing user-defined names into a draft.
- Export the complete configuration as versioned JSON.
- Import JSON with validation, preview and Merge behavior.
- Provide bulk editing with multi-select, table editing, Find & Replace, naming templates and preview.
- Keep voice-assistant/platform aliases separate from Home Assistant display names; support only documented writable mechanisms.
- Provide a clear state for each record: unmanaged, pending, in sync, Missing, Conflict, Offline or Error.
- Responsive desktop/mobile UI and RU/EN localization.

## 3. Naming model

The app manages the user-facing fields exposed by Home Assistant registries:

- Device display name: `name_by_user`.
- Entity display name: `name`.
- Entity and Area aliases where supported by the installed Home Assistant API.

Device and Entity names are independent. Do not copy the complete Device name into every Entity name; Home Assistant composes contextual display names.

Preserve the distinct states for an Entity name: unmanaged, inherited/default, and explicitly empty. The exact portable JSON representation must be finalized against the supported Home Assistant API before implementation.

## 4. Identity and registry mapping

- A configured Device name is anchored by a stable Entity ID. At runtime, resolve that Entity ID through the current Entity Registry to the current Device ID.
- Standalone entities are configured by Entity ID.
- Area names/aliases use the supported stable Area identity.
- Do not export internal Home Assistant registry UUIDs as portable identity.
- A Device with no suitable Entity anchor is visible but is not automatically manageable until a reliable identity rule is agreed.
- If an anchor is missing, retain the configuration and show Missing.
- If an anchor resolves ambiguously, or multiple anchors resolve to one Device, show Conflict and do not write.
- If a registry record is deleted and recreated while the logical Entity ID is preserved, the app may resolve the new Device ID and restore the saved name. Do not infer replacement from model, MAC address, manufacturer or proximity.
- Ordinary Zigbee disconnection, power loss or reconnection does not normally delete registry records and must not be treated as a replacement event.

## 5. Portable JSON configuration

Use one versioned UTF-8 JSON document stored in the app's `/data`. No separate SQL database.

The logical document contains Device, Entity, Area and platform/voice naming records. It stores stable logical identifiers, not Home Assistant's internal registry UUIDs. Exact schema and null/empty/unmanaged semantics are finalized in the API-contract Issue before implementation.

Import behavior:

- Validate the complete document before changing saved configuration.
- Preview new, changed, unchanged, Missing and conflicting records.
- Merge by stable logical key; retain unrelated saved records.
- Import changes the editor draft only. Home Assistant is changed only by explicit Apply.
- Invalid JSON or unsupported schema versions make no changes.

Export includes every saved record, including records currently Missing in Home Assistant. Internal registry UUIDs and credentials are never exported.

## 6. Apply and synchronization

- Apply is the only action that writes naming changes to Home Assistant.
- Apply only actual differences. Repeated Apply with no differences must not issue unnecessary writes.
- Persist valid desired configuration independently of Home Assistant availability.
- Reconcile at startup and on relevant registry changes using DH Lib HA's existing cache/events.
- Do not introduce periodic polling, a second HA WebSocket client, a separate reconnect loop or a second registry cache.
- Report per-record errors accurately. A failed record must not produce a false overall success.
- Draft edits, Capture and Import never write to Home Assistant automatically.

## 7. Voice and platform names

Voice naming is represented separately from the Home Assistant display name.

- **Home Assistant Assist:** support Entity and Area aliases through the supported HA API.
- **Yandex Alice:** support a separate Alice-facing name/alias only through the documented API or configuration mechanism of the installed Yandex Smart Home integration. Validate how changes affect already-exposed devices.
- **Apple Home / Siri:** do not claim automatic synchronization unless a supported interface can rename an already-paired accessory without reset or re-pairing. Never reset or re-pair HomeKit accessories to apply a name.
- If a platform name cannot be changed through a supported interface, show it as external/manual or unsupported. It must not cause the Home Assistant Apply operation to fail.

Platform-specific names and aliases must not silently alter Entity IDs or Home Assistant display names.

## 8. Architecture and reuse

- Home Assistant OS app with local Ingress.
- DH Lib HA owns the existing HA connection, registry access and native event subscriptions.
- DH Lib UI supplies existing shell, tree/table components and pickers where applicable.
- Product-specific naming rules, JSON schema, draft handling and Apply behavior belong to this product.
- If a required HA registry or alias operation is missing from the released DH library API, create an Issue in `DigitalHouses/dh-app-libraries` for the owning library profile. Do not patch or duplicate shared library code here.
- Use the established HAOS app packaging and release mechanisms in this repository.
- No direct `.storage` access, HA database edits, independent HA client, polling loop, separate SQL database, cloud dependency or embedded AI service.

## 9. Explicitly out of scope

- Renaming `entity_id`, `unique_id`, MQTT topics, Zigbee2MQTT device names or integration identifiers.
- Creating virtual entities or changing device integrations.
- Rewriting automations, scripts, dashboards, Recorder history or other references.
- Guessing physical-device identity when the logical Entity ID changes.
- Editing Home Assistant internal files or databases.
- Resetting or re-pairing Apple Home / HomeKit accessories to change names.
- An embedded AI naming service.

## 10. Open technical decisions

The exact Home Assistant registry API behavior, three-state Entity name semantics, Device anchor rules, registry events and voice-platform write mechanisms must be verified before implementation. Track these in the product Issues. Do not implement unsupported or guessed behavior.
