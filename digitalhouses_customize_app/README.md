# DigitalHouses Customize App

Local Home Assistant OS app for managing user-facing Device and Entity names through supported Home Assistant APIs.

**Status:** Design baseline only. Implementation and first release have not started.

## Planned capabilities

- Room-first Device / Entity tree grouped by Area.
- Independent Device and Entity display names.
- Explicit Apply through Home Assistant APIs.
- Capture existing names.
- Versioned JSON Import / Export for portability.
- Bulk naming, Find & Replace and templates with preview.
- Separate voice/platform aliases where a documented writable API exists.

DH Customize does not rename Entity IDs, Unique IDs, MQTT topics or Zigbee2MQTT names, and does not edit Home Assistant `.storage` files.

See [Product Specification](DOCS.md) and the [DH Customize Issues](https://github.com/DigitalHouses/home-assistant-apps/issues?q=is%3Aissue+is%3Aopen+label%3Aproduct%3Acustomize).

## Product identity

- Product ID: `digitalhouses_customize_app`
- HA entity prefix: `dh_customize_app`
- App slug: `digitalhouses_customize_app`
- Application type: `haos_addon`

Development follows the canonical [DigitalHouses Development Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/DEVELOPMENT_STANDARD.md).
