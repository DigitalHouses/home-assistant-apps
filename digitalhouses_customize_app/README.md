# DigitalHouses Customize App

DH Customize is a local Home Assistant OS app for managing user-facing names of existing devices and entities.

It stores desired names in a portable JSON configuration and applies them through supported Home Assistant APIs. Technical identifiers remain unchanged, so existing automations and integrations continue to use the same Entity IDs.

## Planned capabilities

- Room-first Device / Entity tree grouped by Area.
- Independent Device and Entity display names.
- Capture of existing user-defined names.
- Explicit, idempotent Apply through Home Assistant APIs.
- Portable versioned JSON Import / Export, including records currently Missing in Home Assistant.
- Restore saved names when a replaced device returns under the same logical Entity ID.
- Bulk naming with multi-select, filters, Find & Replace, templates and preview.
- Separate names/aliases for Home Assistant Assist, Yandex Alice and Apple Home / Siri, limited to each platform's supported mechanisms.

## Compatibility boundaries

DH Customize does not rename \`entity_id\`, \`unique_id\`, MQTT topics or Zigbee2MQTT names. It does not edit Home Assistant \`.storage\` files, rewrite automations, or create virtual entities.

Apple Home names remain external/manual unless a supported method can rename an already-paired accessory without reset or re-pairing. No reset or re-pairing is performed by this app.

See the [Product Specification](DOCS.md) for the functional model, UI, JSON behavior, platform boundaries and acceptance criteria.

## Product identity

- Product ID: \`digitalhouses_customize_app\`
- HA entity prefix: \`dh_customize_app\`
- App slug: \`digitalhouses_customize_app\`
- Application type: \`haos_addon\`

## Development

Implementation is tracked in [Issues #985–#990](https://github.com/DigitalHouses/home-assistant-apps/issues?q=is%3Aissue+is%3Aopen+Customize) and follows the canonical [DigitalHouses Development Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/DEVELOPMENT_STANDARD.md).
