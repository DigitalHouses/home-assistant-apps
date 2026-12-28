# DH Actions — Technical Debt

Items in this document require a separate design decision before implementation.

## TD-001 — Sensitivity Keeper: automatic restoration of detection sensitivity

**Status:** Deferred — owner decision required.
**Date:** 2026-12-01.
**Context:** sensor commissioning; some Zigbee presence/motion devices lose configured sensitivity.

### Agreed initial scope

- Expose only detection sensitivity, when a verified Zigbee2MQTT device supports a writable sensitivity parameter.
- Use the reported Exposes type, range, step and allowed values; numeric and enum values are supported by the design.
- Explicitly apply the desired value and persist the user's target in Actions configuration, separately from live device state. Display actual / target; do not claim an actual value before device feedback.
- Use the standard Home Assistant motion icon (`mdi:motion-sensor`) for the sensor.
- Do not automatically send the saved sensitivity on startup, reconnect, online transition, or deviation. No periodic polling, automatic retries, distance changes or hardware delay changes.
- Initial manual apply/save is implemented in DH Actions 0.4.17; automatic restoration remains deferred.

### Deferred decision

Decide whether and when to restore a stored sensitivity automatically, including after startup, device recovery, or observed drift. Consider explicit opt-in, manual changes through Zigbee2MQTT, verified fresh state, availability and bounded retries. Use the existing event-driven MQTT path; avoid periodic polling or repeated commands.

The initial manual apply/save feature must not silently enable any automatic restoration. Revisit this item after real commissioning and observation of devices losing settings.
