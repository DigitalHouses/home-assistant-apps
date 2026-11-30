# DH PVE Technical Debt

This document tracks implementation debt, verification tasks and proposed extensions for DigitalHouses PVE Agent (`digitalhouses_pve_agent`).

**Planning baseline:** released 0.6.0, documentation audit 2026-11-30 (PR #784 merged). Items here are follow-up work, not changes to the current production contract. Confirm each issue against current `main` before changing code. Proposed events are design candidates, not existing or approved public contracts.

## TD-001 — Stop unconditional legacy Device Discovery cleanup on every startup

**Status:** Open — historical report; reverify against current main before implementation.  
**Observed in production:** 2026-09-17 / 2026-09-18  
**Release at time of report:** 0.5.1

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

**Status:** Released in 0.6.1; HOME checkpoint/MQTT verified. Samsung 850 EVO 1TB support added in 0.6.2; live wear notification acceptance pending.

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

**Status:** Verified existing producer/discovery/transport and notifications; observation time and unique IDs after counter resets corrected in released 0.6.1; HOME isolated SMART/MQTT acceptance passed; live HA delivery pending.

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

## TD-004 — Complete PVE diagnostic events: agent CPU overload, OOM and memory pressure

**Priority:** High. **Status:** Implemented CPU Discovery/notifications, OOM and PSI start/clear in released 0.6.1; HOME runtime/checkpoint migration passed; live HA notification acceptance pending.

### Agent CPU overload

The existing collector, problem binary and problem aggregate already detect agent CPU overload. The producer generates `agent_cpu_overload_started` and `agent_cpu_overload_cleared`, but these types are absent from the diagnostic MQTT Event Discovery and canonical notification package.

- Register both existing types in Discovery and handle them in the canonical notification package and applicable locale/admin examples.
- Preserve existing cgroup measurement, thresholds (strictly above 80% for 300 s, strictly below 40% for 120 s), sampling and debounce semantics.
- Audit delivery across MQTT loss/reconnect; current-state reconciliation must not be confused with historical event delivery.
- Test start, recovery, cancelled transitions, duplicate handling and event-time context.

### OOM / memory pressure

Host kernel OOM, LXC cgroup OOM and PSI episodes are already collected for incident history. Evaluate emitting semantic events from the same confirmed incident/episode records, without a second scanner or additional polling.

Candidate types (final names and conditions require design review):

- `host_oom_detected`
- `lxc_oom_detected`
- `memory_pressure_started`
- `memory_pressure_cleared`

Use stable incident identity, observation time, source (host or CT), relevant measured values and existing thresholds. Do not invent an OOM inside a VM from host memory usage. Avoid duplicate alerts for the same incident, historical backfill, incomplete observations and short transient pressure. Determine appropriate default notification behavior before adding recovery notifications.

**Acceptance:** producer, Discovery, schema-v2 payload, locale packages and regression tests agree; existing history, retained state, collection cadence and resource consumption are preserved.

## TD-005 — Finish guided UPS/NUT setup in canonical dashboards

**Priority:** High. **Status:** Implemented in 0.6.3: canonical RU/EN guide integrated; software tests and live visual/hardware acceptance pending. No global automatic Fix because no safe backend aggregate action exists.

Review the released guided USB/NUT setup backend, its existing MQTT entities and historical Preview v13. The canonical RU and EN UPS Views do not expose the full setup flow.

- Reuse existing setup status, driver selector, stage action buttons and capability/permission binary sensors. Do not create another configuration mechanism.
- Restore the agreed flow: USB detection → NUT installation → driver → Server → PRIMARY → Monitor → shutdown activation.
- Display the exact stage state and error/reason; expose fixes only when supported and permitted. Preserve mutually exclusive operations and the existing safe activation checks.
- Support the existing agreed OK/Problem presentation and conditional global Fix action only where the current backend can safely support it. Verify physical UPS health separately from PVE shutdown readiness; online power alone is not proof of ready protection.
- Preserve existing shutdown budget, guest sequence, history, battery tests, policy settings, charts and accepted layout.
- Existing SNMP/network configurations must not be overwritten by the USB setup flow.
- Integrate both RU and EN Views and update relevant metadata, compatibility docs and tests.

**Acceptance:** stage actions and visibility match backend capabilities, missing NUT/USB states are understandable, failure reasons are visible, RU/EN behavior is equivalent, and existing commissioned installations are unaffected. Hardware commissioning is a separate supervised acceptance gate. Do not change NUT shutdown policy.

## TD-006 — Notification package parity and end-to-end event contract

**Priority:** High. **Status:** Implemented structured producer/Discovery/notification contract and RU/EN/admin parity in released 0.6.1; HOME runtime/checkpoint migration passed; live HA notification acceptance pending.

Audit baseline: 50 event types handled by the canonical Russian package (17 PVE, 32 UPS, one backup failure), plus an hourly Replace Battery reminder. English and opt-in admin examples differ in coverage. Recheck against current main.

- Create one authoritative test/registry contract covering supported event producers → public MQTT Discovery types → canonical notification handlers → applicable RU/EN and opt-in admin examples.
- Ensure schema-v2 machine facts remain agent-owned; localized text and delivery remain HA-owned. Use event-time facts rather than reconstructing historical events from current sensors.
- Check Backup Failed coverage and the separate opt-in backup admin handler; ensure there is no duplicate delivery or automation ID conflict.
- Check hourly Replace Battery reminder parity and cancellation when replacement is no longer required.
- Ensure English alternatives and `script.write2admins` examples match the intended behavior. Keep admin delivery opt-in; do not add private script dependencies to canonical packages.
- Explicitly document intentional non-notifying events (e.g. successful backup available for user automations), rather than treating every event as requiring an alert.
- Preserve existing MQTT IDs, topics, QoS 1/non-retained semantics, current-state reconciliation and outbox behavior; acknowledge at-least-once duplicates and HA-offline delivery limits.

**Acceptance:** tests catch missing registrations and missing required notification handlers; existing tests remain meaningful; RU/EN examples are consistent with documented policy. Coordinate TD-002, TD-003, TD-004 and TD-008 so no parallel event infrastructure is introduced.

## TD-007 — Dashboard compatibility and resource maintenance

**Priority:** Medium. **Status:** Open — audit.

- Recheck canonical RU and English alternative Views, stable paths, metadata, localization, entity IDs, action/condition/template parity and graceful handling of missing entities on older installed agents.
- Audit Examples/Preview resources and distinguish historical examples from current production Views; do not delete still-useful references without review.
- Verify DH Sync independently distributes the intended canonical resources. English alternatives currently support manual import; automatic locale distribution is not assumed and is not part of this task without a separate decision.
- Preserve accepted dashboard layout and existing Recorder behavior.
- Update documentation and capture current real screenshots after visual acceptance; distinguish illustrative graph segments from recorded telemetry.

**Acceptance:** no regression in installed-agent compatibility, RU/EN display behavior or canonical Sync delivery; links and resource metadata are consistent.

## TD-008 — Advanced UPS and shutdown diagnostic events

**Priority:** High. **Status:** Design required — proposed extensions, not confirmed runtime defects.

The existing 32 public UPS event types already have canonical notification handlers. Preserve these and the native NUT safety path. The following additional diagnostic candidates require confirmation against actual collectors, state transitions and persisted history before implementation:

| Candidate event | Purpose |
| --- | --- |
| `shutdown_readiness_lost` | Loss of confirmed shutdown readiness |
| `shutdown_readiness_restored` | Recovery of confirmed readiness |
| `battery_test_failed` | Confirmed failed battery-test result |
| `shutdown_execution_failed` | Verified failure to initiate FSD; distinguish failure from uncertain outcome |
| `pve_unclean_shutdown_detected` | Newly detected confirmed unclean host shutdown |
| `guest_shutdown_timeout_exceeded` | Confirmed actual guest shutdown over its configured historical timeout |
| `guest_shutdown_timeout_warning` | Confirmed guest shutdown close to its configured timeout |
| `shutdown_budget_increased` | Candidate only; agree meaningful increase threshold and notification policy first |

Design rules:

- Reuse the existing readiness, battery-test, shutdown-history, timeout assessment and FSD execution evidence. Unknown data, first observation, failed telemetry and an unconfirmed historical result must not be misrepresented as a newly confirmed incident.
- Preserve historical guest IDs, configured timeout and actual duration, and use the existing assessment boundaries rather than inventing new ones.
- Check startup while already on battery, including persisted previous state, first-observation baseline and reconciliation. Decide how to notify an ongoing outage without replaying old incidents or generating duplicates.
- Keep native Low Battery, configurable charge threshold and calculated runtime threshold (shutdown budget + reserve), shutdown ordering and NUT FSD authority unchanged.
- Distinguish FSD commitment, native FSD status and execution failure. Never introduce additional shutdown commands or uncontrolled retries as a notification feature.
- Select which events need default notifications, deduplication and recovery; agree names and conditions before implementing.
- Validate using recorded/synthetic observations and mocked commands. Do not intentionally unplug mains, discharge a battery, trigger live FSD or stop production guests to test notifications.

**Acceptance:** confirmed new incidents have stable identity and event-time context; repeated observations and restart/reconnect do not generate new false incidents; event contracts and notification packages match TD-006. Native shutdown behavior and existing event catalog are unchanged.

## TD-009 — Cache First / minimum subprocesses

**Priority:** High; performance work precedes TD-008. **Status:** Backup History and Coverage native reader implemented for 0.6.4; HOME PVE 8.4.21 native/API parity passed in read-only candidate comparison. GMKtec PVE 9.2.28 native/API parity passed for two VMs with empty backup history; nonempty PVE 9 history and post-upgrade whole-service CPU measurement pending. 0.6.5 suppresses false static scans from volatile kv/sdn and uses installed package version directly. 0.6.6 adds passive cached preflight and bounded QGA temperature batching; exact running-ID parity verified on HOME and GMKtec. Physical multi-disk acceptance and sustained 0.6.6 CPU measurement pending.

- Audit the actual CPU cost of every recurring external command, including children in the systemd service cgroup.
- Prefer native PVE cache/configuration/events and Linux interfaces; explicit source-specific compatibility fallback.
- Preserve collector/event cadence, semantics, and all NUT shutdown safety checks.
- First increment: eliminate the three routine pvesh requests and task log requests on supported local backup sources. Legacy cron and pools retain read-only API compatibility. See [PVE Cache First](../../digitalhouses_pve_agent/docs/PVE_CACHE_FIRST.md).
- 0.6.5 audit: real SDN status counter changes without configuration changes caused false static invalidation; ignore kv/sdn only. Replace routine pveversion -v with the installed package record. Keep live QGA, SMART, NUT and safety preflight; measure remaining cost before another change.
- 0.6.6: passive preflight uses complete fresh local RRD (30 s) with live compatibility fallback. Critical CLI/root apply checks remain live. Batch guest temperature reads up to four disks, preserve per-disk outcomes and avoid repeat on timeout.
- 0.6.7: Files First PCI/USB passthrough reader for supported direct selectors and simple validated local mappings; preserve native helper fallback. Read-only schema parity passed on HOME (8 VM configs, 2 PCI/1 USB assignments) and GMKtec (2 VM configs, no assignments). Physical mapping and nonempty PVE 9 acceptance remain pending.
- 0.6.8: direct Backup Pool membership from user.cfg/.vmlist, including nested pools; supported Legacy Cron jobs preserve PVE SHA-1/ordinal identity and schedule. Synthetic native parser parity on PVE 8/9; actual history/coverage parity HOME (10 runs/1 job) and GMKtec (0 runs/jobs), no fallback. Real nonempty pools/legacy jobs not present on either host.
- 0.6.9: passive RRD fallback uses local QEMU runtime PID/process identity and LXC abstract command socket membership; repeated observation and inventory validation, then original CLI fallback on uncertainty. Exact read-only running-ID parity HOME (2 VM/6 LXC) and GMKtec (1 VM/0 LXC). Critical UPS preflight remains live. QGA unchanged.
- Approved six-target Files First implementation complete through 0.6.9; sustained production acceptance and whole-service CPU observation pending.
- Defer shared RRD snapshots and unrelated low-cost micro-optimizations unless measurement justifies them; preliminary 0.6.5 HOME CPU is 3.89% (484 s).
- Acceptance: PVE 8/9 data parity, missing/stale/mixed-version cases, regression/CI and post-release comparison of whole-service CPU. Target mean below 5% of one logical CPU in routine operation, not a hard limit or a promise.

## Additional candidates — not approved implementation scope

- Growth of critical SMART error counters: review with TD-002; do not duplicate existing SMART failure/health notifications.
- Persistent loss of SMART telemetry through QGA: evaluate after TD-003, avoiding transient-failure alerts.
- VM/LXC without backup job: existing dashboard is sufficient for now.
- Agent update errors: audit current 0.6.0 protected update/status contract first; no new notification assumed.
- Successful backup: retain as a user-automation event, not a default notification.

## Development order

1. **Event infrastructure:** TD-002, TD-003, TD-004, TD-006. Start with a current-main audit, explicit event/notification coverage matrix and reuse of existing checkpoint/outbox infrastructure. Fix confirmed omissions and separate new-event design decisions from defects.
2. **UPS setup and diagnostics:** TD-005. Integrate the existing backend into RU/EN Views.
3. **Performance (TD-009):** Cache First; complete native backup sources and audit remaining external commands before advanced UPS events.
4. **Advanced UPS events:** TD-008. Agree design, then implement and test incrementally.
5. **Technical cleanup:** TD-001 and TD-007. Reverify old findings and close only with evidence; dashboard compatibility checks also apply throughout earlier stages.

## Shared implementation and release gates

- Review current main, open PRs, current product standards, Events & Notifications, DH Sync, shared-library and Linux Agent management contracts before development.
- Maintain stable MQTT identity, configuration/state files, existing functionality and backwards compatibility. Avoid new polling, background processes or dependencies unless specifically justified and approved.
- Do not change the existing UPS safety path or protected installation/update/uninstall semantics as incidental work.
- Use focused PRs, regression tests and CI; document confirmed behavior and record test evidence/status per task. Update README, detailed guides, Views, Packages and metadata when required by a verified change.
- No production deployment, destructive tests, or changes to HOME/CORE during backlog preparation. Live acceptance and release are separate steps. No new release merely to publish this backlog.
