# DH PVE Technical Debt

This document tracks confirmed implementation debt for `dh_pve_app`.
Items here are follow-up work, not changes to the current production contract.

## TD-001 — Stop unconditional legacy Device Discovery cleanup on every startup

**Status:** Open  
**Observed in production:** 2026-09-17 / 2026-09-18  
**Current production release:** 0.5.1

### Problem

Normal `dh_pve_app` startup still publishes retained tombstones for legacy PVE and
UPS Device Discovery topics even after those legacy devices have already been
removed.

Home Assistant therefore logs warnings such as:

- `No device components to cleanup for dh_pve_<instance_id>`
- `No device components to cleanup for dh_pve_ups_<instance_id>`

The warnings are harmless but repeat on normal App restarts and create
unnecessary log noise.

### Current implementation

- PVE startup cleanup is reached through
  `DhPveRuntime.startup() -> clear_legacy_state() -> clear_legacy_pve_discovery()`.
- UPS startup calls `clear_legacy_ups_discovery()` before
  `ups_runtime.startup()`.
- The legacy tombstones are therefore sent again on every fresh App process
  startup.

### Desired follow-up

Make legacy Discovery cleanup migration-aware / one-shot instead of an
unconditional normal-start operation.

Do not weaken the supported uninstall contract: uninstall MQTT cleanup must
continue to tombstone canonical and legacy PVE/UPS Device Discovery topics
unconditionally before local removal.

### Acceptance criteria

1. A normal restart after migration does not publish redundant legacy Device
   Discovery tombstones.
2. Home Assistant no longer logs `No device components to cleanup` for the
   retired `dh_pve_*` / `dh_pve_ups_*` device identities on each restart.
3. An installation upgrading from a legacy identity still receives the required
   one-time cleanup.
4. Canonical PVE and UPS Discovery/availability behavior is unchanged.
5. Supported uninstall still performs unconditional canonical + legacy
   Discovery cleanup and preserves its existing fail-safe behavior.
6. Regression tests cover both first migration cleanup and subsequent normal
   startup behavior.


## TD-002 — Complete disk wearout change events and notifications

**Status:** Open — audit 2026-11-30 (0.5.107).

### Current gap

SMART collection already exposes wear used percent, Recorder retains disk wear,
and disk health evaluates wearout at 70% (WARNING) and 90% (CRITICAL).
The canonical diagnostic MQTT Discovery and notification package do not expose
a dedicated `disk_wearout_increased` event. Review earlier implementations and
tests before adding new code; reuse the existing SMART checkpoint and event
outbox where applicable.

### Desired follow-up and acceptance

- Confirm existing wearout detection, persistence and any earlier unpublished
  or incomplete implementation.
- Publish a semantic schema-v2 `disk_wearout_increased` event only for a verified
  increase on the same stable physical disk identity; include previous/current
  wear percent, delta, disk identity and observation time.
- Review dedicated threshold-crossing events at the existing 70% and 90%
  boundaries; avoid duplicate alerts for the same observation.
- Register supported event types in MQTT Discovery and handle them in the
  canonical notification package and applicable opt-in examples.
- Persist the baseline/outbox; no false events on first discovery, counter
  resets, missing data, transient QGA failures or unchanged observations.
  Preserve at-least-once QoS 1 non-retained event semantics.
- Cover host and QGA passthrough disks, restart/reconnect and regression tests.
  Do not add polling or alter existing SMART and unsafe-shutdown behavior.
- Document only released, verified functionality.


## TD-003 — Audit existing unsafe shutdown counter events and notifications

**Status:** Open (verification and documentation; no confirmed runtime defect).

The existing `disk_unsafe_shutdowns_increased` event already compares SMART
counter values, persists pending events, publishes through MQTT and has a
canonical HA notification handler. Do not replace this working mechanism.

### Follow-up

- Verify the end-to-end path from host and QGA-backed SMART collection through
  stable disk identity, checkpoint/outbox, MQTT Discovery and HA notification.
- Review regressions for initial baseline, unchanged/reset/unavailable counters,
  transient QGA failures, restart/reconnect and duplicate delivery.
- Verify previous/current counters, delta and observation time in notifications;
  do not infer power-loss cause or actual shutdown time from counter changes.
- Document the existing feature and its delivery limitations in the user guide.
- Coordinate shared event infrastructure with TD-002; fix only verified gaps.
  Do not intentionally cause an unsafe shutdown for acceptance testing.

## Documentation audit follow-up (0.5.108)

- **TD-004:** complete agent CPU overload event Discovery/notification coverage; audit OOM/PSI events and decide which merit default notifications. Verify code-to-Discovery-to-canonical-package contract tests; distinguish intentional omissions.
- **TD-005:** reconcile canonical UPS View with the guided setup backend and historical Preview v13; verify physical status versus shutdown readiness, without modifying safety policy.
- **TD-006:** review notification examples/locale parity (backup failure and replace-battery reminders); preserve opt-in admin delivery and avoid duplicate automations.
- **TD-007:** review View metadata and historical examples, including compatibility with installed agent versions. Capture current dashboard screenshots after visual acceptance.

These are follow-up tasks, not changes to the current production contract.

- **UPS event audit follow-up:** review whether loss of shutdown readiness, failed battery tests, unexpected host shutdown, guest timeout overruns and FSD execution failures merit new notifications; review first-observation behavior when starting on battery. Do not change native NUT safety or add events until the design is reviewed.
