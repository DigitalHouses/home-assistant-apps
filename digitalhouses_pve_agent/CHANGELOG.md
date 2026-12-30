# Changelog

## 0.7.12-dev.7

- Complete interactive MQTT initialize (#1019): inventory current, known legacy and obsolete PVE instances, confirm offline retirement, re-scan after local stop, protect active/unknown peers and ambiguous Discovery; restart the agent without deleting local histories or Recorder. No automatic cleanup, new telemetry or polling.
- Emit `battery_fully_charged` only above 99% after observed discharge and return to mains (#1037), once per recharge cycle across restart; charger status is diagnostic only.
- Reconcile canonical outage history View 1.0.12 (#1033) with DEV.6 role-aware SECONDARY and WalleCube controls; consolidated RU/EN View 1.0.13. Preserve native protection and existing MQTT identities. Owner field acceptance pending.

## 0.7.12-dev.6

- Add opt-in, persistent autonomous UPS output presentation (#1028), bound to the selected NUT name/host/port and OFF by default. Missing output-command access and the unreadable power-on delay become neutral only when enabled; raw NUT readiness, other warnings, Trigger Policy and native FSD are unchanged. SECONDARY remains read-only. RU/EN UPS View 1.0.8 retains canonical 1.0.7 duration formatting and DEV.5 readiness fixes. Real-device acceptance pending. UPS View 1.0.9 opens the native Home Assistant More Info dialog for the autonomous-output switch instead of toggling it inline; agent runtime is unchanged. View 1.0.10 shortens the label and adds WalleCube.

## 0.7.12-dev.5

- Refresh NUT command capabilities and native shutdown-policy observation after the first successful UPS sample and after a NUT recovery (#1025). Retry incomplete/inactive observations at most once per 120 seconds on the existing collection path; explicit refresh remains immediate. Do not report cached capabilities or an Enabled policy while telemetry is unavailable. Preserve local shutdown evaluation, command authorization, native NUT configuration and existing MQTT identities.
- Scope current UPS shutdown-readiness guest warnings to the complete current local PVE inventory, including stopped guests. When membership is unknown or incomplete, retain historical warnings. Keep all shutdown records intact; no new inventory reads, collectors or polling.

## 0.7.12-dev.4

- Add explicit interactive CLI `dh-pve-agent initialize` for migration recovery: reuse retained MQTT cleanup for the current instance and known historical product namespaces, remove PVE/UPS Discovery, and restore the service after cleanup or failure. Preserve INI, local histories/settings, native NUT and Recorder. Use the existing update/config locks and UPS restart guard. No automatic initialization, HA button, added entities or periodic work.

## 0.7.12-dev.3

- Reconcile Passthrough View rows against current cached guest topology. Ignore retired registry placeholders after a PVE migration while retaining configured disconnected or ambiguous USB devices. Publish the assignment identities in existing VM/LXC summaries and object availability on existing Passthrough sensors; no new collectors, sensors, topics or scans. RU/EN Proxmox View 1.0.11 remains compatible with older agents. Existing MQTT Discovery removal is unchanged.

## 0.7.12-dev.2

- Re-audit native NUT SECONDARY: retain safe local refresh/debug controls while excluding physical UPS commands, prevent stale scans and asynchronous readiness from reverting to invalid state, reject malformed or nonresponsive monitor evidence, and guard restart/update against actual native SECONDARY targets even without a saved selection. Preserve PRIMARY controls. RU/EN UPS View 1.0.6.
- Bundle DH Lib Storage 0.9.1 exactly (#44): retire absent physical identities only after verified complete local reconciliation; preserve pending/historical deliveries. No new storage probes, collectors or polling.
- Read-only live check: HOME dev.1 native SECONDARY preflight confirmed, CORE 0.7.11 PRIMARY online. Safe isolated DEV checks passed, owner live dev.2 acceptance and physical FSD/shutdown tests pending.

## 0.7.12-dev.1

- Discover externally configured NUT SECONDARY clients and use their native remote MONITOR endpoint without configuring NUT (#1012). Separate native protection readiness from PRIMARY-only Trigger Policy, FSD, tests and beeper controls; preserve existing collection and diagnostic cadence. Role-aware RU/EN Views. Owner acceptance pending; no physical power tests performed.

## 0.7.11

- Allow the independent transactional update runner to upgrade a DEV prerelease to the same-base or newer published stable version (#1002). Preserve downgrade rejection, explicit reinstall semantics, UPS guards, locking, backup, rollback and runtime verification. No collector or View changes.

## 0.7.10

- Consolidate the accepted dev.10 runtime: exact DH Lib Storage 0.9.0, dynamic local disk inventory, verified partial topology, effective ZFS capacity, session-scoped SMART/ZFS counter warnings, and structured scrub observations.
- Remove agent-owned NUT provisioning and discover externally configured local NUT automatically. Preserve native shutdown, Trigger Policy, battery tests, beeper, read-only diagnostics, and durable event delivery.
- Preserve existing MQTT identities and normal collection cadence. No ZFS maintenance commands exposed.
- Preliminary field acceptance on HOME and CORE: both dev.10 agents running, MQTT connected, one local physical disk each, SMART healthy, zero PVE problems, no restarts. HOME UPS online. CORE UPS USB/driver connection remains unavailable from before this update. Physical battery/shutdown tests and controlled performance comparison not performed.
- Canonical Views are intentionally unchanged in this release; their separate update follows. Legacy HA NUT setup controls are no longer supported by the agent.


## 0.7.10-dev.10

- Adopt exact DH Lib Storage 0.9.0 (#42/#43), including session-scoped cumulative SMART/ZFS counter warnings, independent event IDs, and native scrub observations.
- Pass through structured counter warnings and scan details in existing Storage Diagnostics; preserve existing event outbox and MQTT identities. No maintenance commands exposed, no new agent collectors or cadence.
- CORE/HOME owner acceptance pending. Canonical Views unchanged.

## 0.7.10-dev.9

- Consolidate the independently developed Storage and UPS candidates (PRs #999 and #997) on dev.4, with no additional runtime features.
- Adopt DH Lib Storage 0.7.2: reconcile physical inventory after topology changes (#40), retain verified PARTIAL mappings (#1000), and publish ZFS effective pool capacity in existing diagnostics (#41).
- Remove HA NUT provisioning/configuration writes and installer listener reconciliation (#942); retain read-only diagnostics, native NUT shutdown, battery tests, beeper and Trigger Policy.
- Discover externally configured local NUT automatically (#998); distinguish native PRIMARY readiness, telemetry, command authorization and FSD readiness. Use the matching local PRIMARY MONITOR account for supported commands where authorized; explicit credentials take priority. Do not change NUT configuration.
- Preserve existing confirmed-mains CAL exception for software Trigger A/B, including LB; observe manual, scheduled and vendor battery tests, preserve actual versus observed timestamps and avoid duplicate terminal results. Native NUT/hardware protection remains unchanged.
- Canonical Views intentionally remain at the dev.4 baseline until separate owner acceptance and View integration. The independent View candidates and both source PRs remain available.
- CORE/HOME acceptance of the combined agent pending.


## 0.7.10-dev.4

- Gate App-initiated UPS FSD on a fresh Native Shutdown preflight; commissioning, non-PRIMARY, invalid shutdown command/POWERDOWNFLAG and ambiguous NUT policy cannot be reported as ready.
- Require a complete local VM/LXC inventory for the active shutdown budget, using the existing fresh RRD or read-only runtime evidence. Incomplete inventory blocks Trigger B without disabling the independent charge guard.
- Unify safety-directive parsing so conflicting SHUTDOWNCMD, HOSTSYNC, FINALDELAY, POWERDOWNFLAG and selected MONITOR entries fail closed. Preserve existing MQTT entities, Recorder history and dashboard contracts.

## 0.7.10-dev.3

- Restore Python-produced `used_gib` to each existing PVE storage usage entity alongside `usage_percent`; keep `total_gib` as stable capacity metadata. Both numeric values use the same adaptive per-storage MQTT group, with no new entities, topics, collectors, polling or Recorder sensors.

## 0.7.10-dev.2

- Vendor DH Lib Storage 0.7.0 byte-for-byte from the exact PR #39 commit; the upstream release tag is still pending.
- Rebuild PVE storage projection for the compact physical-disk → filesystem / LVM-thin / ZFS topology. Match directory storage through the existing mount inventory, LVM-thin through existing LVM facts, and ZFS through existing pool diagnostic IDs. Keep PBS/NFS/CIFS and other remote storage separate; never infer a physical owner.
- Render the physical-disk → PVE storage tree in the RU/EN dashboards using the existing Storage Diagnostics entity. No new MQTT identities, collectors, polling, workers or commands.
- Preserve SMART identity, health, temperature, counters, power-cycle and unsafe-shutdown diagnostics unchanged.

## 0.7.10-dev.1

- Adopt the exact DH Lib Storage 0.6.0 release and expose its verified local topology through the existing Storage Diagnostics entity.
- Map native PVE directory, LVM/LVM-thin and ZFS storage configuration to verified topology nodes; keep remote storage separate and unresolved relationships explicit.
- Reuse the existing 15-minute PVE storage configuration sample and Storage-owned topology cadence. No new collectors, polling, workers, MQTT topics or entities.
- Preserve disk diagnostic IDs and event ownership; expose stable diagnostic object IDs for the dashboard to join SMART health with topology nodes.
- Keep stable auto-update safe for DEV SemVer prereleases: older stable releases do not downgrade a newer DEV build, and a matching stable release supersedes its prerelease.

## 0.7.9

- Publish MQTT component removal and final Discovery before clearing obsolete retained state topics. Keep the previous manifest until cleanup succeeds so an interrupted cleanup remains retryable. Avoid delivering empty state payloads to still-discovered retired disk entities where possible; broker PUBACK is not HA processing acknowledgement.

## 0.7.8

- Adopt exact DH Lib Storage 0.3.0. Use one scheduled update for local physical SMART, temperature, ZFS, Health, Delta, reasons and events; preserve local disk MQTT IDs and history. Remove QGA storage polling only after verified PBS handoff. Keep non-storage QGA and passthrough topology.
- Project the library durable event outbox into existing diagnostic and legacy SMART/power/wear envelopes; remove redundant SMART classifiers, counter calculations and event suppression.
- Read existing Proxmox storage capacity data every 15 minutes instead of every minute; startup and explicit manual refresh remain unchanged.
- Make the main PVE Refresh operational-only: refresh topology, guests, host, CPU, memory, storage capacity, fans, disk temperature and GPU; retain the last SMART/Storage diagnostics reports. Do not trigger full SMART, Storage diagnostics, UPS refresh or memory incident scans from this button. Keep their independent schedules, timestamps and dedicated UPS actions.
- No new polls, workers, MQTT identities, history changes or library-local modifications.

## 0.7.7

- Adopt exact DH Lib Storage 0.2.2: process existing local SMART reports by stable report identity, including NVMe controller scan entries such as /dev/nvme0, without requiring a namespace match for SMART itself.
- Keep verified controller/namespace ownership for kernel and pool attribution. Preserve original SMART scan/read commands, device paths, MQTT identities, history and existing Storage Diagnostics UI. No new polling, workers or additional SMART reads.

## 0.7.6

- Adopt exact DH Lib Storage 0.2.1: deduplicate ext4 counters per local block device, distinguish verified no-imported-ZFS-pools from failure, and include source-specific coverage reasons without new probes.
- Forward capability_details and already acquired unique SMART observations (including unverified generation); keep ambiguous scan names explicit. Existing local ownership checks, disk identifiers, checkpoints and MQTT topics remain unchanged.
- Show coverage status and reason per source, device-specific SMART reasons and journal gaps in the existing RU/EN Storage Diagnostics UI. Unknown is not a disk failure. No additional polling or worker.

## 0.7.5

- Integrate immutable DH Lib Storage 0.2.0. Replace duplicate SMART projection, full local scan/read, temperature reader and supported-disk health classification with shared implementation.
- Preserve existing local/guest disk IDs, MQTT entities/topics, daily statistics, checkpoints and persisted event outbox. Guest/QGA and unsupported device compatibility stay product-owned; missing observations do not imply recovery.
- Reuse the original 3600-second full SMART and 60-second temperature schedules. New local ZFS/LVM/ext4/kernel diagnostics use the same hourly observations, without another SMART read, duplicate capacity polling, new worker or fast-loop serialization of expanded diagnostic reports.
- Stop re-reading the disk checkpoint every five seconds after the durable event outbox is empty; collection and delivery retries remain unchanged.
- Add Storage diagnostics in both Proxmox Views and a storage_diagnostic event on the existing Diagnostic topic; retain legacy SMART/wear/unsafe-shutdown event ownership.
- CPU utilization must not increase relative to 0.7.4. Native build/delivery verification is separate from owner acceptance of CPU and physical device behavior after installation.

## 0.7.4

- Complete explicit local USB NUT commissioning with verified USB identity, CyberPower HID 60/120-second delay defaults, and native POWERDOWNFLAG on final shutdown activation. Existing NUT configurations are not silently migrated on update.
- Add compact native Home Assistant NUT settings: configured Role, Mode, USB identifiers and Monitor target, editable Off/On Delay and Monitor timing draft, Apply/Discard and result readback. Use the native NUT Enumerator for explicit driver maintenance and existing guarded backup/rollback.
- Correct missing SMART and optional fan telemetry presentation in both canonical Proxmox Views. Preserve existing MQTT identifiers and collector intervals.
- Retire obsolete examples and test instructions. Keep the operational INI template under config/.

## 0.7.3

- Retry invalid interactive installer fields and answers instead of aborting; handle malformed UTF-8 terminal input and preserve hidden password input.
- Let the operator correct staged MQTT settings, retry authentication, explicitly continue offline or cancel without downloading the source again. Reconfirm the actual destination before sending credentials.
- Preserve explicit telemetry refusal, protected stdin, unattended installation, update preference and existing monitoring/UPS behavior.

## 0.7.2

- Fix interactive installer access to the controlling terminal on PVE and SSH; keep MQTT password input hidden and preserve protected stdin.
- Prepare and confirm first-install settings before system package changes, check MQTT authentication when available, and let the operator choose automatic updates (default ON). Preserve the existing update preference.
- Report verified service and MQTT evidence, preserve the transactional update/rollback path, and avoid reinstalling a verified current version unless explicitly requested.
- Keep monitoring collectors, MQTT contracts, telemetry, UPS/NUT behavior and bundled library versions unchanged.

## 0.7.1

- Route agent CPU self-monitoring through the existing adaptive publication mechanism: NORMAL 15-minute averages, DETAIL 5-minute averages, independent 60-second rolling decision average with strict 5% entry / 3% recovery hysteresis.
- Keep 10-second cgroup acquisition, local CLI status, sustained overload detection and immediate problem transitions unchanged. Publish availability/overload edges and profile changes immediately; coalesce reconnect and failed publication into the next acquisition, without stale sample replay.
- Preserve MQTT topic, fields, entity IDs, Recorder configuration and existing resource profiles. No new polling or subprocesses.

## 0.7.0

- Add CPU Package Power (W) from Linux powercap RAPL package energy counters and monotonic sample intervals; no new subprocess or timer. Sum physical package domains only, exclude subdomains and duplicate MMIO sources. Unsupported, invalid or ambiguous samples remain unavailable.
- Publish through the existing adaptive CPU group, expose in CLI, Recorder and RU/EN temperature/power graphs. Preserve all existing entity IDs, polling, thresholds and CPU power-management settings.

## 0.6.9

- Passive UPS diagnostics: when the complete fresh PVE RRD snapshot is unavailable, read local QEMU PID/process identity and LXC command socket membership directly from runtime files.
- Verify inventory consistency and repeat runtime observations; incomplete, changing or unsupported input retains the existing live qm/pct fallback.
- Critical CLI/root activation preflight, NUT shutdown authority, QGA, polling intervals and MQTT contracts remain unchanged.

## 0.6.8

- Read supported Backup Pools directly from user.cfg and .vmlist, including direct membership of nested pools.
- Read common generated legacy vzdump.cron jobs without pvesh, preserving exact whole-file SHA-1 plus ordinal IDs, enabled state and normalized schedule. Invalidate parsed jobs when either configuration file changes.
- Preserve read-only API fallback for unsupported or malformed records. No change to backup execution, task history, MQTT contracts, polling or UPS protection.

## 0.6.7

- Files First PCI/USB passthrough inventory for supported current VM configuration, direct selectors and validated simple node-local mappings using sysfs.
- Preserve the existing native Proxmox Perl helper for unsupported, incomplete or inconsistent file input, including mediated devices and complex mappings. Existing schema, errors, ownership resolution and last-good topology semantics are retained.
- No new polling, dependencies, MQTT entities or changes to QGA, NUT, backup logic or critical UPS checks.

## 0.6.6

- Use complete, fresh local PVE runtime inventory for passive UPS setup preflight; retain live qm/pct fallback and independent authoritative preflight for CLI and root activation.
- Batch temperature-only SMART reads for up to four guest disks per QGA call. Preserve individual exit status, single-disk compatibility and standby behavior. Do not immediately retry an incomplete or timed-out guest operation.
- Keep monitoring intervals, MQTT, SMART health collection and NUT shutdown authority unchanged.

## 0.6.5

- Ignore volatile SDN status broadcasts in the pmxcfs static topology fingerprint; preserve genuine configuration, inventory and mapping invalidation. Prevent unnecessary full hardware/guest scans.
- Read installed pve-manager version from the local Debian package database instead of launching pveversion -v during normal inventory; preserve the existing fallback. No changes to monitoring intervals or UPS safety.

## 0.6.4

- Optimize Backup History and Backup Coverage with native read-only Proxmox job configuration, VM inventory, task indexes and logs instead of recurring Perl CLI launches. Keep the existing event/notification contracts and 60-second reconciliation. Explicit read-only API compatibility fallback for legacy cron, pools and unavailable or unsupported native data.

## 0.6.3

- Integrate the existing UPS guided setup into canonical RU/EN UPS Views; separate physical UPS health and PVE protection readiness, show capability-gated stage actions and diagnostic reasons.
- Suppress stale setup permissions during stage execution and until a fresh post-operation inspection. Preserve NUT safety and existing shutdown/history cards.

## 0.6.2

- Enable wear-increase Events for verified Samsung SSD 850 EVO 1TB ATA SMART attribute 177 (100 minus normalized value); initialize the baseline silently and ignore raw counter changes.

## 0.6.1

- Complete agent CPU overload start/recovery Discovery and notification coverage without changing sampling or offline reconciliation.
- Notify on verified SSD/NVMe wear increases and include unsafe shutdown observation time; persist event IDs and baselines atomically.
- Add host/LXC OOM and PSI start/recovery Events using existing memory diagnostics, with durable retry and no historical backfill.
- Align canonical and alternative notification packages, including backup failures and replace-battery reminders, and test producer-to-Discovery-to-notification coverage.

## 0.6.0

- Route installed-agent manual, CLI and background updates through the protected transaction.
- Check consent and stage configuration before creating rollback state; preserve runtime on preflight refusal.
- Persist retry and GitHub API rate-limit gates across restarts.
- Report actionable updater errors and preserve administratively disabled units.
- Simplify interactive status with MQTT health details only when needed, GPU/disk passthrough trees, auto-update state, and local quick-reference regeneration; retain --help for full CLI syntax.
- Replace duplicate root guides with one compact English CLI quick reference, generated from actual build metadata; safely retire verified legacy duplicates.

## 0.5.110

- Resolve the latest stable product release inside the permanent install.sh command; preserve exact release provenance and installer arguments.
- Offer Policy 3 acceptance in interactive CLI status, with safe agent-only activation and read-only non-interactive status.
- Default automatic updates to ON when no persisted preference exists; preserve explicit OFF.

## 0.5.109

- Fix Policy 3 activation: remove the legacy authorization bypass; deny startup without acceptance.
- Display telemetry consent and activation state in native CLI status.
- Require explicit acceptance on manual unattended installations and migrations; abort unaccepted background upgrades before host changes.

## 0.5.108

- Bundle DH Lib Telemetry 1.1.0 (Protocol 2 / Policy 3) and DH Lib Sync 1.1.0.
- Retain existing telemetry identity state, MQTT instance contracts, UPS protection and automatic update flow. Fresh installation requires disclosed acceptance; legacy runtime is preserved without automatically authorizing Policy 3 transmission.
- Remove the Protocol 1 deletion operation.

## 0.5.107

- Add six mutually exclusive host CPU time shares from the existing /proc/stat read: User (including nice, excluding guest), System, Guest (including guest_nice), IOWait, IRQ + SoftIRQ and Idle. Preserve existing host and agent CPU usage semantics and polling cadence. Invalid counter deltas do not fabricate values; steal is included in the denominator and appears as an unfilled share on nested hosts.
- Publish all six together in the existing adaptive CPU group, record them through the canonical DH Sync package, and add native stacked and line statistics graphs (24 hours) to the PVE dashboard, hidden on older agents without these sensors. No new polling, dependencies, alert thresholds or settings.

## 0.5.106

- Fix the UPS setup inspection self-rescheduling loop: successful and failed inspections respect the 120-second interval, while explicit setup operations and driver selections still trigger refresh. Failed inspection cannot authorize stale setup actions. Native NUT and emergency shutdown checks are unchanged.
- Measure whole-agent systemd cgroup v2 CPU including subprocesses rather than Python alone; keep existing sensor identity, per-core units and overload hysteresis, and publish unknown when the counter is unavailable.
- Use read-only journald lifecycle events for VM/LXC refresh, bounded current-boot shutdown history retries, and 300-second reconciliation with 60-second fallback. Preserve independent UPS budget refresh.
- Extend existing backup history with job coverage and per-guest durations, preserving previous history and notification behavior. Views remain compatible with released agents; no missed-schedule alerts are introduced.
- Regression tests cover the inspection cadence, errors, explicit actions and cgroup sampling. Full live lifecycle/shutdown acceptance of the newly integrated event-driven runtime remains pending; the heating defect is validated separately on the host.

## 0.5.105

- Simplify the aggregate status card: keep foreground presentation in memory, start clean after process restart, and observe the authoritative independent update worker without matching timestamps or restoring UI transactions. Existing checkpoint files are ignored; no manual cleanup required.
- Preserve actionable installer failures and UPS preflight denials, clear superseded errors, and leave unavailable historical durations unknown. Preserve MQTT fields, card layout, Refresh/check/restart controls and installer safety/rollback.
- Add regression coverage for the successful 0.5.104 CLI update with reordered timestamps, worker survival, actual rollback and missing UI history.

## 0.5.104

- Prevent software FSD during UPS calibration (`OB CAL`) only when fresh input voltage and frequency confirm healthy mains; absent, invalid or abnormal measurements and critical UPS flags retain the original protection. Preserve raw NUT status and native NUT handling.
- Exclude verified calibration from line-power outage statistics and on-battery problem/events. Preserve the v0.5.103 UPS layout and existing calibration presentation.
- Physical calibration acceptance remains required before stable deployment.

## 0.5.103

- Promote the guided USB UPS/NUT commissioning workflow and PVE shutdown history fixes from v0.5.100–0.5.102 into the regular stable PVE Agent release line. Keep the seven independent setup stages, USB identity reporting and retained HA MQTT setup diagnostics.
- Preserve fixed-command NUT configuration operations, OL-only commissioning checks, file backup and rollback, network/SNMP read-only protection, and existing standalone NUT shutdown safety. Do not run FSD or a real shutdown during setup.
- Carry forward shutdown-history parser v6 that excludes old manually stopped guests from reboot duration, automatically repairs prior v5 history from the previous boot journal, and maintains numeric VM/LXC ordering with actual-versus-planned totals.
- Publish updated canonical DH Sync UPS view and Dashboard Preview v13. Field acceptance of the remaining shutdown scenarios continues after publication; automatic upgrades remain subject to the existing opt-in and UPS preflight policies.
- Run UPS dashboard render/sort regressions in the existing repository validation job (with PyYAML and Jinja2), without changing shared workflows or installed agent dependencies.

## 0.5.102

- Fix prolonged host reboot history being recorded as many days: v6 journal parser recognizes systemd reboot start and PVE guest-service shutdown boundaries, excluding unrelated manual VM/LXC stops from earlier in the same boot.
- On agent restart, automatically reconcile the most recent previous-boot history from journal when saved data uses parser v5 or earlier. The existing shutdown-history state is preserved and corrected in place; no new host shutdown is required.
- Sort historical VM and LXC records together by numeric ID; sort the onboot shutdown table by numeric ID instead of shutdown order, keeping the separate chained shutdown order intact.
- Split the table footer into real shutdown duration and configured shutdown budget. Mark the table as listing onboot guests, distinct from guest records in history.
- Includes UPS Dashboard Preview v13 and canonical view updates within the PVE Agent project only. Existing NUT configuration, UPS safety policy, FSD flow and guest shutdown order unchanged.
- Field test of v6 replay and UI pending. This GitHub prerelease is not a stable auto-update candidate.

## 0.5.101

- Fix USB UPS/NUT guided PRIMARY configuration failing immediately after a successful NUT Server restart while `upsc` still reconnects. After a service start/restart, wait up to 12 seconds for a fresh, verified `OL` UPS status; continue to reject an explicit `OB`, `LB`, `FSD`, overload or discharging status immediately.
- Apply this bounded post-start readiness check only to NUT driver, Server and PRIMARY setup; preserve strict initial safety guards, shutdown activation conditions, backup and rollback.
- Regression tests for transient missing responses, unsafe status and bounded timeout. USB commissioning still requires live physical acceptance. The GitHub release remains a prerelease excluded from stable auto-updates.

## 0.5.100

- Add independent USB UPS discovery before NUT installation, including USB Bus/Device, VID:PID, product and serial; preserve existing SNMP/NUT monitoring in read-only mode.
- Add guided Home Assistant MQTT setup status, driver select and separate conditional actions: install NUT, configure driver, repair NUT Server, PRIMARY and Monitor, and activate PVE host shutdown. No combined setup-all action.
- Apply configuration in a root-only systemd oneshot with explicit OL safety checks, local config backups and rollback; do not initiate FSD, guest shutdown or live UPS shutdown during provisioning.
- Provide 4-column UPS Dashboard Preview v8 with mutually exclusive ready/repair cards and original PVE shutdown history, VM/LXC table and shutdown tree (planned fallback if history is empty).
- This is a GitHub **prerelease** for supervised USB UPS testing; not a stable auto-update candidate. Field acceptance for driver, NUT services and rollback is pending.

## 0.5.99

- Add the existing `sensor.dh_pve_agent_process_cpu_usage` and `binary_sensor.dh_pve_agent_cpu_overload` to the canonical DH Sync PVE Recorder include list. This retains agent process load and overload transitions for comparison with native `vzdump` history; no new collectors, polling, alerts, or changes to other products.

## 0.5.98

- Enrich existing QoS 1 `backup_job_failed` machine events with verified per-guest `name` and `error` plus task-level `error`. Preserve the UPID deduplication, no historical alert replay, successful event behavior, and the read-only backup observer.
- Extend the DH Sync canonical Russian PVE notification package with one separate backup-failure automation. Deliver a portable Home Assistant persistent notification. Provide a separate opt-in site package using existing `script.write2admins` without embedding site-specific delivery in canonical DH Sync resources. Summarize failed VM/CT IDs, real error reasons, skipped/unknown outcomes and successful guest count. Do not modify the existing PVE/UPS handlers or the site-owned notification script.

## 0.5.97

- Add read-only PVE `vzdump` execution history from native `pvesh` task/log APIs, explicitly including active and archived tasks (`source=all`). Each run exposes its verified start/result/duration, guest-level success/error/skipped states and known configured job ID/comment; unidentifiable runs remain `vzdump` instead of being guessed from schedule.
- Parse local archive file sizes separately from source data processed for PBS; never present logical transfer as newly stored PBS bytes. No size is fabricated when task logs cannot verify it.
- Confirmed the PVE 8.4.21 PBS `vzdump` log format against actual HOME task excerpts (2026-11-22). LXC `*.pxar: had to backup X of Y` now exposes the logical `Y` in GiB; VM `transferred X GiB` is likewise logical/processed, not new PBS disk usage. If Proxmox omits the job ID, the tree identifies `vzdump` plus the logged storage name instead of guessing a configured schedule.
- Add `sensor.dh_pve_agent_backup_history`, persisted MQTT `number.dh_pve_agent_backup_history_limit` (1–50, default 10), and QoS1 non-retained `event.dh_pve_agent_backup` for newly completed/failed tasks. Terminal events use persistent UPID deduplication; historical runs are not replayed as new alerts on first scan.
- Add the collapsible backup tree to canonical Russian Proxmox View 1.0.2: successful runs collapsed, failures/active/unknown expanded, and guest details on demand. Bound Home Assistant sensor attributes with failure-first detail retention. The independent observer runs at 60-second cadence; stable results do not trigger redundant UI redraws. Existing PVE/UPS monitoring and PBS Agent remain unchanged.
- PVE 8.4.21 task-list and task-log schemas were verified read-only against actual HOME backups, including 9/10 successful guests and failure of VM 99100. Production verification still requires the Home Assistant Lovelace tree and PVE 9 task-log acceptance; no production deployment has been claimed.

## 0.5.96

- Follow DH Sync 0.6.0 with identity-only retained MQTT `/sync`: remove the obsolete `dashboard` field, keeping the existing per-instance topic, QoS 1, retain and connect/reconnect publication.
- Publish portable Russian PVE/UPS notifications in `packages/locales/ru/dh_pve_agent_notification_local_package.yaml`; keep the optional site-specific `script.write2admins` example outside synchronization.
- Preserve the standalone Proxmox/UPS Views, shared HA package, existing MQTT telemetry and PVE/NUT monitoring. Replace obsolete Sync v1 documentation and add contract regressions; panel composition belongs to DH Sync.

## 0.5.95

- Announce `"dashboard":"dh-system"` in the existing retained MQTT `/sync` metadata for DH Sync multi-dashboard routing. Preserve the exact canonical instance-qualified topic, all previous metadata fields, QoS 1 and retained publication on connect/reconnect.
- Do not modify PVE/UPS Lovelace Views or Packages; DH Sync owns dashboard creation and placement. Add contract regression coverage, no new timers, MQTT connections or Home Assistant configuration steps.

## 0.5.94

- Immediately initiate the existing stable GitHub Release check when automatic updates are switched OFF -> ON via CLI or Home Assistant MQTT switch, instead of waiting up to 24 hours. An already running check is reused; a check temporarily blocked by an active updater is retried when the updater becomes available.
- Keep the existing one-shot auto-install trigger after a successfully verified new release, UPS safety preflight, transactional updater/rollback, manual controls, and 24-hour normal check cadence. No new services, timers, or unrelated product changes.

## 0.5.93

- Prevent a forever-running HA Restart card after a service restart when an unrelated initial collector publish is incomplete: finish the retained restart operation when the new agent has initialized and MQTT is connected.
- Prevent a forever-running HA Updates card after the updater has a terminal but unrelated/stale transaction, or when no worker transaction exists. Report a visible error without claiming a stale installation succeeded. Preserve the existing in-progress updater states and valid matching release completion.
- Keep the existing retained MQTT Agent Card, native `time_since` formatting, and dashboard layout unchanged. Do not add timers, pollers, services, or change other products.

## 0.5.92

- Support the Proxmox VE 9.0 RRD key schema (`pve-node-9.0`, `pve-vm-9.0`, `pve-storage-9.0`) alongside PVE 8 keys. PVE 9 appends data columns, so retain the existing parsing positions.
- Prefer current PVE 9 samples when both key generations exist during an upgrade, without treating stale samples as valid; keep PVE 8 read paths unchanged.
- Fix storage usage/availability reported as inactive or Unknown when the PVE 9 RRD cache publishes only the new keys.
- Add read-only parser and storage collector regressions for PVE 8/9, with no changes to MQTT entity IDs or other products. Live K15 acceptance still requires local host access.

## 0.5.91

- Add GMKtec NucBox K15 DMI-gated, read-only EC RPM fallback for the existing fan collector: CPU FAN (EC 0x35–0x36) and FAN2 (0x37–0x38). Retain hwmon/IPMI precedence, existing MQTT/CLI fan IDs, two-positive-sample confirmation, and fail-closed unavailable readings.
- Double-read exactly four EC bytes per existing fan cycle to reject torn/out-of-range observations; never enable EC writes, PWM control, arbitrary EC scans, or maximum-RPM calibration.
- On exact K15 installer detection, load ec_sys with write_support=N and persist its module load across reboot; remove only the owned module-load file on uninstall.
- Add PVE 8/9 version and additive pmxcfs schema regression tests under Python 3.13, plus live PVE 9.2 and PVE 8.4 acceptance checklist. PVE 9.2 native RRD/PCI/UPS live validation remains required before claiming verified platform support.

## 0.5.90

- Add `dh-pve-agent auto-update on|off|status` and `switch.dh_pve_agent_auto_update` to the existing PVE MQTT Discovery device. Both control the same persistent OFF-by-default preference in `/var/lib/digitalhouses_pve_agent` without restarting the monitoring agent.
- Reuse the existing 24-hour published-release checker and the existing UPS-gated systemd updater/rollback. Trigger one automatic installation attempt after a fresh successful check when enabled; do not add a timer, another update mechanism, or repeat denied installation attempts on each polling tick.
- Reject retained and malformed MQTT switch commands, publish authoritative retained state from the agent and preserve existing CLI and Home Assistant manual update controls.

## 0.5.89

- Publish DH Sync Discovery Contract v1 source metadata at `DigitalHouses/Global/digitalhouses_pve_agent/<instance_id>/sync` via the existing MQTT client, using QoS 1 with retained delivery on every successful connect or reconnect. The instance ID remains the existing configured ID or stable machine ID.
- Announce canonical product identity, installed running release version (from the same `VERSION` source used by Home Assistant diagnostics), fixed DigitalHouses GitHub repository and product path. Do not publish host addresses, credentials, client identity, release commit or dashboard update authorization.
- Preserve the previous availability/LWT, MQTT Discovery, entity IDs, reconnect backoff, UPS/NUT shutdown protection, recorder and dashboard behavior; no additional heartbeat, client connection or polling loop. DH Sync v0.1.0 uses this metadata for its read-only product catalog only.

## 0.5.88

- Monitor CPU time of the entire PVE Agent process (all threads), with 100% representing one fully busy CPU core and values above 100% possible on multicore use; sample every 10 seconds independently of MQTT.
- Publish a new sensor.dh_pve_agent_process_cpu_usage (%, measurement) without replacing the existing host-wide sensor.dh_pve_agent_cpu_usage. Local CLI status retains agent process CPU usage and overload state even without MQTT.
- Add binary_sensor.dh_pve_agent_cpu_overload with Home Assistant device_class: problem; ON after >80% continuously for 5 minutes, OFF after <40% continuously for 2 minutes, using monotonic time and resetting confirmation on missing/gapped samples. Include this binary in the existing PVE Problems aggregate and event stream, without separate dashboard cards.
- On MQTT reconnection, report the latest state rather than replaying outdated offline transitions. No external packages, hardware subprocesses, or additional collection loops.

## 0.5.87

- Extend the local read-only dh-pve-agent status with PCI passthrough ownership for GPUs: physical PCI BDF, VMID, and connection type from the existing native PVE topology. A GPU passed to a VM no longer appears simply as unavailable because the PVE host cannot read its temperature.
- Show VM disk attachment type separately from SMART health: a uniquely verified PCI storage controller BDF and VMID for SMART disks read via QGA, or the actual /dev/disk/by-id path and VMID for explicitly mapped physical block disks. Never guess an individual PCI controller if multiple assignments match.
- Reuse existing topology and persisted SMART metadata; no new collectors, guest commands, MQTT discovery entities, or configuration changes. Only the local CLI runtime-status whitelist and output are extended.

## 0.5.86

- Expand offline dh-pve-agent status UPS section with the configured NUT target, read-only SNMP protocol/version and physical UPS address from the locally selected NUT ups.conf, and live manufacturer/model when provided by the existing UPS sample.
- Show native NUT status tokens, battery runtime in minutes, and observed UPS load. No additional NUT/SNMP/MQTT calls, MQTT sensors, or UPS configuration changes; stale hardware telemetry remains unavailable and credentials are never printed.

## 0.5.85

- Add root-only CLI command dh-pve-agent update: check the newest published stable GitHub Release and use the existing independent systemd updater for a guarded backup, installation, verification, and rollback without MQTT. An already current release is a no-op.
- For a PVE-owned NUT server, point the agent at 127.0.0.1:3493 instead of a stale remote endpoint during installation/update, preserving existing credentials and UPS selection. Do not touch remote-only NUT installations.
- When an existing NUT netserver has exactly one obsolete same-subnet LISTEN IP, replace it with the live vmbr0 PVE IPv4, retaining localhost, ownership and a timestamped backup. Only run under confirmed local UPS line power, with shutdown safety preflight and rollback if NUT restart/validation fails. Leave nonstandard NUT layouts untouched.

## 0.5.84

- Permit first-time installation and updates with NUT/UPS unreachable or not yet selected, so the PVE Agent can diagnose and commission UPS monitoring. Emit an explicit warning rather than reject the entire installation.
- Continue rejecting installation/restart whenever a fresh UPS status confirms battery/low-battery/FSD/discharging, or a shutdown was committed; leave the interactive CLI restart fail-closed when NUT is unavailable.
- Apply the same missing-NUT behavior to the independent Home Assistant update runner; retain invalid configuration/shutdown evidence validation and test both paths.

## 0.5.83

- Clear stale MQTT errors after reconnection or a confirmed PUBACK; distinguish NUT sampling failure from a temporarily incomplete MQTT publication at UPS startup.

- Replace NUT UPS test/beeper `upscmd -p PASSWORD` command execution with bounded native NUT socket requests; credentials no longer appear in process arguments, and hardware-changing calls remain restricted to existing allowed actions.
- Add root-only DH PVE Agent CLI with fast offline status (CPU, memory, disks/SMART, fans RPM, GPU if available, UPS and MQTT), native batch INI editing, strict secret input, idempotent changes, and UPS-gated service restarts.
- Add unattended installer flags and preprovisioned-INI bootstrap with shared config validation, guarded updates, local root quick reference, and updater backup/rollback of CLI and guide.
- Continue local PVE/UPS polling and shutdown protection even when MQTT is unavailable at startup or reconnect; bound Paho retries/queue size and distinguish QoS1 PUBACK from local acceptance.
- Add hostname and route-selected IPv4 as diagnostics in the existing MQTT Discovery device, and a volatile atomic local status snapshot with per-sample freshness.
- Fix NVMe sysfs controller path derivation. This source change has not been published to a tagged release or deployed to a production host.

## 0.5.82

- Publish 0% as the numeric fan RPM-percent placeholder whenever a confirmed fan has a readable RPM but Max RPM is unconfigured (0). Actual raw RPM remains unaffected; missing tachometer readings are still unknown. When Max RPM is configured, the agent calculates the true percentage.
- Remove percent/state predicates from Auto-Entities fan-percent chart. It now simply includes every detected `sensor.dh_pve_agent_fan_*_rpm_percent` by entity-ID wildcard, independent of the setting. Add tests for unconfigured, stalled and calibrated fans.

## 0.5.81

- Expose agent-computed `rpm` and `rpm_percent` (plus configured `max_rpm`) as attributes of the established `fan_*_speed` entity while retaining its percent state and stable unique ID.
- Add independent numeric `fan_*_rpm_percent` sensors alongside existing `fan_*_rpm`, using the same grouped MQTT sample and no extra hardware reads. The default Recorder whitelist now stores raw RPM and RPM percent instead of duplicating percent history through `_speed`.
- Replace both fan chart Jinja scans with Auto-Entities wildcard filters for numeric `rpm_percent` and raw RPM sensors, preserve fan visibility when Max RPM is unset, and add Discovery/Recorder regressions. UI templates can read one fan entity's attributes rather than derive percent in HA.

## 0.5.80

- Fix Beelink/AZW IT8613 fan2 disappearing from MQTT Discovery after removing automatic fan calibration: the verified physical `it87.2608/fan2` tachometer is now confirmed even when it first reports 0 RPM (fan-stop). No PWM write or calibration is triggered.
- Keep the unused `fan3` channel subject to the standard two-positive-samples confirmation; do not create a fan when the tachometer channel itself is absent.
- Preserve existing RPM and manual 100%-RPM entities and fan identity, including persistence after restart. Add cold-start and unverified-channel regression tests.


## 0.5.79

- Replace fan automatic/active/passive maximum-RPM calibration with a per-fan Home Assistant MQTT `number` input (`mode: box`, 0..30000 RPM, 0 = unset). Store manual 100%-RPM values by stable fan ID in the App state and compute speed % only from that user-provided value; physical RPM remains available.
- Remove the calibration button, status and timestamp entities from Discovery and the Russian PVE dashboard. Keep legacy pending PWM-state recovery from interrupted old calibrations as a one-time safety measure; no new calibration or fan-control writes are triggered.
- Republish the individual fan state after a valid command, reject malformed/unknown/retained fan commands, and cover persistence, percent clamping, MQTT commands and grouped Discovery with regression tests.


## 0.5.78

- Keep the existing physical SMART disk-health entity online and discoverable during intermittent QEMU Guest Agent timeouts, failed guest `smartctl` calls, or transient guest storage-inventory errors. A retained passthrough disk no longer vanishes from HA because its individual SMART telemetry is unavailable.
- Report `TELEMETRY_UNAVAILABLE` instead of stale `HEALTHY`/SMART values on the disk-health entity while collection is interrupted. Include `telemetry_available`, `telemetry_error`, `last_success_at`, `last_known_health`, and guest source attributes for diagnostics. Other SMART measurements keep strict individual availability, so stale temperatures, wear and counters are not presented as fresh.
- Preserve disk identities, previous successful SMART records, baseline/event state, and automatic recovery when QGA resumes. A temporarily failing guest PCI inventory no longer counts as repeated authoritative disk removal; genuine confirmed removals retain the existing three-scan retirement policy.
- Improve the Russian PVE Dashboard disk card to explicitly report temporary SMART telemetry loss without marking the HDD healthy or physically missing. No changes to VM, ZFS, passthrough, or guest-agent configuration.

## 0.5.77

- Add **strictly read-only, capability-gated passive fan maximum RPM detection** for the verified ASRock Rack X570D4U-2L2T BMC 1.20 profile. Read current 16-byte fan duty using the ASRock AST2500 OEM `0x3a 0xda` getter. Only when a fan's matching physical channel is independently at 100% duty, collect a stable RPM plateau and save the denominator for the existing fan speed percentage sensor.
- Never switch the BMC to manual mode or write duty: the BMC firmware's documented mode getter `0x3a 0xd7` fails with IPMI completion `0xcc` and cannot prove original mode/restoration. Passive calibration runs only when the BMC naturally reaches 100%, not forcibly at agent startup. No `0xd6` or `0xd8` control commands. Unsupported boards/firmware and malformed readbacks fail closed.
- Before a verified full-duty observation, preserve RPM and `waiting_for_full_pwm` state, with no guessed percentages. Keep passive profiles out of the manual "Calibrate fans" control button. Existing Beelink/hwmon safe calibration is unchanged.

## 0.5.76

- Normalize CPU temperature into the existing MQTT entity across Intel `coretemp` packages and AMD `k10temp`/`zenpower` (`Tdie` preferred, `Tctl` fallback). Ignore unrelated GPU/NVMe sensors and invalid values.
- Preserve motherboard `hwmon` fan channel numbers and OEM labels in MQTT Discovery, with local BMC/IPMI as a read-only fallback when board hwmon exposes no operating chassis tachometer. Retain separate GPU hwmon fans, avoiding guessed IPMI↔hwmon merging.
- Exclude ASPEED BMC service consoles and known virtual VGA PCI devices from user-facing physical GPU inventory; retain physical Intel Arc and GPU ownership without manufacturing unavailable temperatures.
- Expose physical disk `capacity_bytes` through SMART health MQTT sensor attributes; display real capacity in the Russian dashboard. No fictitious HDD wear percentage.
- Show fan RPM in Cooling and 24h graphs before percentage calibration; add supported UPS battery-test buttons (standard, quick, deep, stop) with confirmations and last result, using existing NUT/MQTT controls. Bundled dashboard YAML updated; automatically updating manually managed HA dashboards is out of scope.

## 0.5.75

- Add capability-based Linux `hwmon/PWM` fan calibration adapter, using readable same-index tachometer and PWM control attributes rather than motherboard-model checks. Retain the tested Beelink IT8613 adapter as the first-priority profile and preserve its saved calibration.
- Handle standard PWM mode 0 as read-only full-speed measurement with no writes. Modes 1 (manual) and 2 (automatic) include guarded capture/maximum/restore code but **require independently verified fan-to-PWM wiring**; production does not authorize generic PWM writes. Matching sysfs numbering alone is insufficient. Unusual modes and BMC/IPMI fans remain RPM-only.
- Add isolated success, failure, interrupted-restoration, unsupported-control and profile-priority regression tests. No IPMI fan-control writes have been introduced.

## 0.5.74

- Preserve IPMI fan RPM values when the BMC flags a sensor as non-critical, critical, or non-recoverable. A confirmed stalled fan must remain visible with `0 RPM` instead of disappearing from MQTT discovery; missing or non-numeric readings remain excluded.
- Use the physical BMC header labels in MQTT Discovery (`FAN1`, `FAN3`) instead of renumbering them by discovery order. No fan-control commands or calibration behavior changed.

## 0.5.73

- Detect real server-board fans through the local BMC/IPMI tachometer interface when Linux hwmon exposes no `fan*_input` files. Read `ipmitool -I open sdr type Fan` only; never send fan-speed control commands or use IPMI network credentials.
- Ignore absent `No Reading` headers and non-RPM records; retain stable fan names, the existing two-positive-samples confirmation, MQTT Discovery and fan calibration safeguards. On ASRock Rack X570D4U-2L2T this exposes FAN1 and FAN3, while empty headers remain absent.
- Install `ipmitool` as a required packaged dependency. Fail closed if OpenIPMI is unavailable, the tool fails or exceeds the timeout. Add hardware-output fixture regression tests.

## 0.5.72

- Remove PVE-owned transcoding instrumentation: stop running intel_gpu_top in guests/host, remove QGA transcoding probes, state fields and the GPU transcoding MQTT Discovery sensor. Existing dynamic discovery removes the retired component and its retained telemetry.
- Preserve PCI GPU inventory, ownership and PCI-bound GPU temperature; keep normal QGA usage for unrelated PVE device inventory.
- The Russian PVE Lovelace dashboard optionally shows the original video/audio transcoding binary sensors from an available, running DH Plex Agent. No Plex dependency or new PVE entities; no media-specific monitoring is added to DH PVE Agent.
- Audio loudness analysis with no active Plex session is not misclassified as audio transcoding. Recorder uses Plex-owned binary sensors without duplicate PVE states.

## 0.5.71

- Emit `disk_unsafe_shutdowns_increased` as a non-retained, QoS1 PVE Diagnostic event whenever an existing SMART `unsafe_shutdowns` counter increases. Include disk identity, old/new values, delta, detection time and unknown cause; this works with or without UPS/NUT.
- Persist each new event **in the same atomic StateStore save as its SMART baseline**, and retry delivery through a disk event outbox on startup/reconnect; do not create events on initial discovery, missing counter or resets. Delivery is at-least-once; an `event_id` supports consumer deduplication.
- Advertise the event in Home Assistant MQTT Discovery and document handlers in the English, Russian and Russian `write2admins` example packages. Existing HA installations must add the new handler separately; no existing notification package is overwritten.
- Add regression tests for baseline, counter growth, unchanged/reset cases, MQTT failure, restart replay and event drain. UPS shutdown policy and monitoring remain unchanged.

## 0.5.70

- Fix Intel GPU transcoding telemetry for PCI-passthrough guests (confirmed on Alder Lake-N UHD GPU in VM2238): decode completed `intel_gpu_top -J` samples when the external timeout leaves the surrounding JSON array unfinished, rather than dropping the whole reading.
- Match exact Intel Video/VideoEnhance/Render/3D engine names as well as numbered `/0` variants. Do not silently report 0% when no Video engine is present.
- Keep existing QEMU Guest Agent read-only collection, PCI topology, MQTT entity IDs, and host/guest safety unchanged; add focused regression tests.

## 0.5.69

- Add opt-in `switch.dh_pve_agent_ups_debug` via UPS MQTT Discovery. Disabled by default, with a persisted absolute 72-hour auto-off deadline (restarts do not renew it).
- Record read-only raw NUT snapshots every 2 seconds in `/var/lib/digitalhouses_pve_agent/dh_ups_debug.log` (JSON Lines), rotating at 10 MiB with five backups and mode 0600. No additional Home Assistant packages or background systemd service.
- Record a synchronous diagnostic snapshot before the software FSD helper, without changing existing UPS protection or shutdown decisions. Diagnostic read/write failures never gate FSD.

## 0.5.68

- Expose the existing passive NFS incident status as a retained Home Assistant MQTT Discovery diagnostic sensor (`sensor.dh_pve_agent_nfs_problems`), without adding monitoring probes.
- Update the PVE Mushroom problems card to include NFS outages, their server and start time in the combined problem count and display.
- Keep the legacy PVE problems sensor, event topics and NFS incident persistence unchanged.


## 0.5.67

- Add read-only NFS availability monitoring from Proxmox journald with persistent incidents and deduplicated MQTT notifications.
- Require fresh PVE storage RRD data before recording recovery; avoid calls into NFS mounts and changes to backups/TrueNAS.
- Add Russian and English HA notification samples and regression tests for the Ruslan outage.


## 0.5.66

- Resolve VM USB passthrough configuration through Proxmox's native `PVE::JSONSchema::parse_property_string('pve-qm-usb')` and `PVE::QemuServer::USB::parse_usb_device`, including USB Resource Mapping, using the existing read-only PCI helper and scan cadence. Remove handwritten USB configuration parsing.
- Match physical USB devices against sysfs by exact port or by unique VID:PID only. Duplicate devices/VM selectors no longer get an arbitrary owner, and unassigned or ambiguous physical devices are not silently hidden.
- Preserve last-known USB mappings when native parsing fails, expose `usb_inventory_errors` and per-assignment resolution without changing existing MQTT entity IDs. Include regression tests using actual configurations from Ruslan and home sites plus duplicates and mapping failures.

## 0.5.65

- Replace handwritten Proxmox `hostpci` configuration parsing with one read-only native `PVE::QemuConfig` / `PVE::QemuServer::PCI::parse_hostpci` helper per STATIC topology refresh or targeted guest rescan; no new 60-second polling. Resolve slot/function passthrough and unambiguous PCI Resource Mappings using the authoritative native PCI function list.
- Retain previous PCI assignments and guest disk history on helper or mapping errors instead of guessing or tombstoning storage. Ambiguous multi-alternative mappings are reported and left unresolved; class/vendor identifiers, passthrough owner IDs, SMART monitoring and existing MQTT entity identities remain stable.
- Exercise native JSON validation, multi-function slots, mappings, ambiguity, transient errors and release contracts in regression tests. PVE 8.4 native parser confirmed on Ruslan VM700; PVE 9 live acceptance remains pending.

## 0.5.65

- Discover physical disks in TrueNAS/other VMs when Proxmox PCI passthrough uses a whole-slot address without a function suffix, such as `hostpci0: 0000:00:17`. The agent now resolves the slot to function 0 for topology discovery while leaving the VM configuration unchanged.
- Add parser and VM700 topology regressions for a physical SATA disk discovered through QEMU Guest Agent; preserve function-qualified PCI handling and normal SMART/HA publication.

## 0.5.63

- Prioritize foreground Check version and Install commands before potentially slow PVE collection, memory diagnostics and UPS background work in the agent main loop. An MQTT command wakes the loop, and the agent publishes the authoritative running transition as soon as that command is accepted. Preserve preflight and mutually exclusive operation gates.
- Make the compact unified button-card explicitly track the MQTT card, installed version, latest version and verified update availability via entity and triggers_update. State changes now request an immediate Home Assistant redraw rather than relying solely on the five-second idle timer.
- Keep the running stopwatch client-side at 100 ms (zero additional MQTT traffic), preserve the 5-second final status, conditional update chip, confirmation prompts and existing PVE problems card. No optimistic running state or extra MQTT entities are introduced.
- Add regressions for user-command priority and identical standalone/embedded Russian card configuration. Blocking synchronous collection already in progress can still delay command processing; it is not interrupted.

## 0.5.62

- Fix a race in the compact agent card after installation: the independent systemd updater completes verification and writes `update_worker.json: completed` *after* the updated agent has restarted, while a newer GitHub check can already have changed the aggregate update status to `idle`. Reconcile the current install operation directly against its persisted updater transaction on every loop iteration.
- Report `Версия установлена` with the final measured duration for five seconds when the verified worker result appears, or show the actual updater failure. Do not treat stale results, a different requested release or a mismatched running version as a successful installation.
- Recover an earlier stuck installation card after a newer stable version has been installed manually, without deleting MQTT Discovery, clearing retained topics or bypassing UPS safety controls.
- Timestamp local updater launch failures, preserve existing GitHub check and release-install behavior, and add regression coverage for `verifying` at startup, later `completed`, automatic GitHub check masking, rollback errors, stale worker results, version mismatch and UPS denial.

## 0.5.61

- Fix the unified card's running timer: use the browser's monotonic performance clock from the first observed operation state instead of subtracting the PVE host UTC timestamp from the browser wall clock. This eliminates visible overcount caused by clock skew without generating extra MQTT traffic.
- Keep the Restart countdown visible as 'Ожидание запуска агента…' while MQTT briefly marks the agent unavailable, and resume normal operation feedback after the agent reconnects.
- Persist the Linux monotonic start time and boot identity for Restart and Install so a service/process restart preserves accurate operation duration even if the host wall clock is adjusted. Fall back to the wall-clock timestamp for a different host boot or legacy state file; do not expose the internal clock checkpoint over MQTT.
- Align the Check version card result with the full user-visible command duration rather than just the GitHub HTTP request duration. The HTTP-only measurement remains available in the existing update diagnostic state.
- Cover time-skew, restart recovery, host reboot fallback, card YAML integrity and frontend timer formatting with regression tests. All previously agreed chip actions, five-second results and UPS protections remain unchanged.

## 0.5.60

- Introduce a compact unified PVE Agent control card with an App-owned operation state for Refresh, Check version, Install new version and Restart. The standalone Refresh card is replaced by the Refresh chip; the PVE problems card remains unchanged and first.
- Show a live tenths-of-a-second timer while a user-requested operation runs, retain the measured final duration for five seconds on success, and keep failures visible until the next command. Install and Restart require Home Assistant confirmation.
- Record the timestamp of successful scheduled or manual data collection independently of the canonical manual full-Refresh timestamp, without changing FAST/SLOW/HEALTH sampling or increasing MQTT publish frequency to 10 Hz.
- Persist operation context across agent restarts, confirm a successful restart only after the new agent is initialized and connected to MQTT, and retain UPS-related safety restrictions.
- Record the duration of automatic or user-requested GitHub release checks. Add a single diagnostic MQTT Discovery sensor for the unified card without replacing existing entity IDs.
- Provide an updated Russian dashboard and standalone compact card template; the live timer requires the custom Button Card frontend in addition to Mushroom. UI validation in Home Assistant is recommended before removing legacy cards.

## 0.5.59

- Restore the compact shutdown-readiness card layout while translating machine reason codes into human-readable Russian and keeping a direct link to the UPS/NUT setup guide.
- Make the UPS/NUT commissioning guide runnable directly from GitHub, with helper commands that work whether or not DigitalHouses PVE Agent is installed.
- Treat live NUT `ups.delay.start` as the primary observable restore-delay source for readiness, with configured `ondelay` as fallback; this removes false `power_restore_delay_unreadable` warnings on UPS transports such as SNMP/RMCARD that expose the delay at runtime.
- Extend the read-only UPS audit to report both live `ups.delay.start` and configured `ondelay` without changing NUT/PVE state.
- Existing correctly configured hosts require no NUT configuration change for the restore-delay readiness fix.

## 0.5.58

- Treat NUT `RB` / Replace Battery as a critical UPS problem while preserving edge-based machine Events (`replace_battery_started` / `replace_battery_cleared`).
- Add an hourly Home Assistant notification reminder while the canonical Replace Battery problem remains active; reminders stop automatically when the UPS clears the condition and do not fabricate repeated machine Events.
- Make UPS shutdown readiness actionable with human-readable HA guidance, a dedicated UPS/NUT commissioning guide, and safe read-only/package/staging helper tools that never perform FSD, arbitrary UPS output commands or a live shutdown test.

## 0.5.57

- Fix stale `completed` (or `error`) install-worker results overriding a newer successful Check updates operation. When the installed version is current, the live status is `idle` with `update_available=off`, rather than falsely reporting that another installation just finished.
- Compare persisted UTC check/worker timestamps, including after agent restarts. Preserve real in-progress install states and errors, and expose historical `installation_status`/`installation_error` separately in the update-status diagnostic attributes.
- Cover current-version checks, persisted restart state, newer install results, and check failures with regression tests.

## 0.5.56

- Align the UPS beeper capability binary sensor with actual MQTT Discovery of `switch.dh_pve_agent_ups_beeper`: require an ON command, an OFF command, NUT command credentials, and readable `ups.beeper.status` feedback.
- Keep `beeper_control` command-inventory diagnostics unchanged. Do not create feedback-less synthetic switches or assume a missing status means the beeper is off.
- Cover command-only, feedback-backed, incomplete, and unauthorized NUT beeper capabilities with regression tests.

## 0.5.55

- Add UPS power-quality intervals (Boost, Trim, Bypass and Overload) to the existing monthly line-power event history, using NUT's canonical status flags rather than device-specific rules or voltage thresholds.
- Preserve the outage counter, outage history and accumulated power-availability totals; present a unified chronological list of the latest 10 power events in HA with a new Event column.
- Persist complete current-month quality intervals alongside the existing line-power data; mark uncertain observations after agent restarts or NUT gaps, without inventing events before collection began.
- Publish new quality transitions immediately even while mains power remains online, preserving the normal low-frequency monthly statistics cadence.
- Extend regression tests for quality events, persistence, UNKNOWN states, MQTT publication and Markdown presentation.

## 0.5.54

- Persist individual observed city line-power outages (start, restoration, duration, uncertain transitions) alongside existing current-month UPS statistics, with backward-compatible migration and no fabricated historical events.
- Expose the 10 most recent current-month incidents as attributes on the existing UPS outage-count sensor; preserve authoritative whole-month totals and local incident records, including an outage active across midnight or interrupted NUT connectivity.
- Add a Russian Markdown outage table to the UPS dashboard and a standalone card; use literal multiline YAML with explicit Markdown row separators.
- Add regression tests for ongoing outages, closure, restart, NUT unknown states, month rollover, legacy saved state and bounded MQTT attributes.

## 0.5.53

- Recognize NUT `ups.test.result: Ok` as Passed and `InvalidTest` as Failed, regardless of UPS vendor or USB/SNMP transport. The previous parser left completed standard battery tests indefinitely Running.
- Preserve pre-test-result correlation: an unchanged old `Ok` never closes a new test prematurely; finish only after a fresh `TestInProgress` followed by `Ok` or another definitive result.
- Add state-machine and normalization regression tests. No UPS commands, scheduling, NUT settings or MQTT entity identities change.

## 0.5.52

- Support the NUT `test.battery.start` standard battery test as a separate manual-only capability and MQTT button, independent of USB/SNMP transport and manufacturer.
- Preserve existing Quick/Deep/Stop commands and schedules; never infer that the generic test is quick or map it to runtime calibration.
- Add capability, NUT credentials, MQTT and runtime regression tests without live UPS commands.

## 0.5.51

- Classify PSI memory FULL incidents only when the interval's stalled time reaches at least 5% of its actual elapsed duration (30 seconds per 10 minutes), proportional to configured or delayed scan intervals.
- Preserve every valid PSI interval, including zero and subthreshold microsecond deltas, locally for 30 days without publishing raw samples to Home Assistant; continue merging consecutive FULL intervals into one actionable incident.
- Keep OOM events unconditional, preserve legacy noisy pressure entries locally while excluding them from the HA incident table, and add regression coverage.

## 0.5.50

- Fix update and restart buttons crashing the PVE Agent on hosts with a configured UPS: `software_shutdown_committed` is a Boolean property, not a callable. The previous mocks incorrectly exposed it as a function.
- Treat UPS preflight exceptions as an explicit update error (fail closed), leaving the main agent alive and blocking the installation; add realistic property and exception regression tests.

## 0.5.49

- Fix the Proxmox kernel OOM journal scan by passing timezone-independent Unix timestamp arguments to journalctl (instead of ISO-8601 with microseconds/UTC offset, which journalctl cannot parse on the production host).
- Add a regression test reproducing journalctl's timestamp parsing failure.

## 0.5.48

- Add passive host/LXC OOM and PSI FULL memory-pressure diagnostics with 30-day retained local history, bounded HA event presentation and a configurable 10–60-minute MQTT poll interval.
- Run low-frequency kernel-journal and cgroup reads separately from the critical UPS polling loop; do not change guests or memory policy.
- Add the Russian HA memory-event table and regression tests for counter resets, duplicate OOM messages and PSI episode merging.

## 0.5.47

- Add manual Check updates and Install update MQTT buttons, update-available binary sensor, latest version and update-status diagnostic sensors in the existing PVE Agent device.
- Check stable published canonical GitHub Releases in a background thread at startup, every 24 hours and on request; unknown connectivity never means no update.
- Install upgrades through an independent systemd worker, with a verified release tag, strict NUT power preflight, root-only backup, post-start verification and automatic rollback/recovery.
- Reject retained command messages and concurrent installations; add administrative dashboard controls with an installation confirmation.
- Preserve configured MQTT identity and state, avoid changing PVE/VM/LXC or NUT services, and add regression tests.

## 0.5.46

- Возвращена отдельная диагностическая MQTT-кнопка `button.dh_pve_agent_restart_agent` в существующем устройстве DH PVE.
- По команде агент штатно завершает работу с кодом 75; повторный запуск выполняет `systemd Restart=on-failure`, без вызова `systemctl` из агента.
- Retained MQTT-команды отклоняются; повторные нажатия не накапливаются.
- Перезапуск блокируется при аварийном shutdown, неизвестном состоянии настроенного UPS или работе UPS от батареи/при разряде. Причина фиксируется в журнале.
- Добавлены регрессионные тесты MQTT, Discovery, UPS-защиты и systemd.

## 0.5.45

- Expose installed physical memory as `memory_installed_gib` on `sensor.dh_pve_agent_system`, sourced from the existing DMI/SMBIOS memory inventory instead of Linux `MemTotal`.
- Update the Russian hardware summary card to show installed RAM capacity, so a 16 GiB machine is presented as `16 GiB` even when the operating system reports a smaller usable-memory total.
- Keep `sensor.dh_pve_agent_memory_usage.total_gib` unchanged as the operating-system runtime memory capacity used for memory-usage telemetry.


## 0.5.44

- Make the main PVE Refresh operation state cover the complete user action, including the UPS follow-up phase. `sensor.dh_pve_agent_refresh_state` now stays `updating` until both PVE and configured UPS refresh work has finished.
- Run UPS Refresh as an explicit follow-up inside the global Refresh lifecycle instead of queueing an independent UPS refresh event from the MQTT button handler.
- Keep `sensor.dh_pve_agent_ups_refresh_state` independent: it changes to `updating` only during the UPS phase, while the global Refresh sensor remains `updating` across both phases.
- Preserve the dedicated UPS Refresh button and duplicate-press protection.

## 0.5.43

- Fix initial `sensor.dh_pve_agent_refresh_state` being `unknown` after Agent startup. Production uses `DynamicDiscoveryRuntime.startup()`, which bypassed the base runtime's operation-state initialization added in 0.5.42.
- Publish retained PVE Refresh operation state `idle` from the actual dynamic production startup after initial collection/Discovery, matching the already-correct UPS Refresh and UPS Scan startup behavior.
- Add regression coverage so the production dynamic startup must initialize the Refresh operation state.

## 0.5.42

- Add retained operation-state telemetry for manual PVE Refresh, UPS Refresh and UPS Scan with canonical `idle`, `updating` and `error` states plus `started_at`, `finished_at`, `duration_seconds` and `error` attributes.
- Suppress duplicate Refresh/Scan button presses while the same operation is pending or running; no queues of repeated heavy SMART/scan work are created.
- Expose `sensor.dh_pve_agent_refresh_state`, `sensor.dh_pve_agent_ups_refresh_state` and `sensor.dh_pve_agent_ups_scan_state` through MQTT Device Discovery.
- Update example dashboards so the action card itself becomes a grey `Обновление…` / `Поиск UPS…` panel while work is running, returns to its normal state on success and shows a red error state on failure.
- Keep UPS Scan distinct from UPS Refresh: Scan discovers/provisions NUT UPS devices; Refresh re-reads an already selected UPS.

## 0.5.41

- Clean up the experimental 0.5.37-0.5.39 recovery code and restore the 0.5.36 runtime model: no background QGA/storage recovery state, no SMART scheduler wake, and no MQTT Restart Agent control.
- Remove the temporary Restart Agent MQTT topic, event, Discovery button, exit-code handling and related contracts; normal systemd `Restart=on-failure` behavior remains unchanged.
- Restore `_probe_guest_storage()` to the 0.5.36 fire-and-forget scan semantics with no recovery-only boolean return/comment.
- Make the main Home Assistant Refresh button a full explicit refresh of every PVE collector, including topology, guests, host, CPU, memory, storage, fans, SMART, disk temperature and GPU.
- When UPS is configured, the same main Refresh request also triggers the UPS manual refresh; the dedicated UPS Refresh button remains available for UPS-only refresh.

## 0.5.40

- Simplify the exceptional QGA/passthrough recovery path: remove periodic background QGA/storage recovery retries and the one-shot SMART scheduler wake introduced in 0.5.37-0.5.39.
- Make Home Assistant Manual Refresh the explicit recovery action. Refresh now runs a full topology scan first, then normal host/guest collectors, full SMART, and disk-temperature collection sequentially.
- If the Agent started while a VM QEMU Guest Agent was unavailable, restore QGA and press Refresh; the topology scan rediscovers the passthrough disk and the same manual action immediately refreshes SMART/state/Discovery without restarting the Agent.
- Keep normal runtime lightweight: hourly SMART and 60-second guest/storage cadence remain unchanged, with no extra background retry loop for this rare boot-order edge case.

## 0.5.39

- Keep storage recovery pending after QGA returns until a targeted guest `lsblk` actually rediscovers at least one physical disk behind the storage-class passthrough controller.
- Retry only that targeted `lsblk` on the existing 60-second guest cycle when the first post-QGA guest-exec fails or the passthrough disk has not appeared yet; no new timer and no repeated SMART polling are added.
- Wake SMART exactly once after storage recovery completes, then clear the pending state.
- Add live-case regression coverage for `guest-ping` recovery followed by one transient `guest exec` failure and successful storage recovery on the next guest cycle.

## 0.5.38

- Fix QGA recovery cadence after startup: the existing 60-second guest-status scheduler is now authoritative, so recovery probes bypass the internal QGA cache throttle instead of potentially waiting a second polling cycle.
- Add a regression test for the real phase-offset case where the startup QGA probe happened 55 seconds before the next guest-status poll.
- Log successful QGA passthrough-storage recovery explicitly before scheduling the immediate SMART collection.

## 0.5.37

- Recover QEMU Guest Agent availability for continuously running VMs: when a storage-passthrough VM was discovered while QGA was unavailable, retry only the cheap guest ping on the existing 60-second guest-status cadence and run one targeted storage rescan when QGA becomes available.
- Restore passthrough storage sources such as the TrueNAS Samsung 850 EVO without requiring a VM restart or PVE Agent restart after a transient QGA timeout, then schedule one immediate SMART collection so Home Assistant does not wait for the normal hourly HEALTH cadence.
- Add diagnostic Home Assistant button `button.dh_pve_agent_restart_agent` on the dedicated `<instance>/restart` MQTT command topic.
- Handle Restart Agent as a graceful runtime shutdown with exit code 75; the existing systemd `Restart=on-failure` policy owns process restart, so the agent never invokes `systemctl restart` on itself.
- Add regression coverage for QGA recovery while VM status remains `running`, restart MQTT routing/subscription/Discovery, and the systemd restart contract.

## 0.5.36

- Add host USB inventory from Linux sysfs and enrich user-facing USB names with device descriptors plus the udev hardware database while excluding Linux root hubs.
- Add read-only VM `usbN` passthrough topology for `host=<VID:PID>` and physical-port targets without changing the existing PCI passthrough path.
- Preserve duplicate configured USB ownership exactly as written in Proxmox configuration, so the same `VID:PID` can be shown under multiple VMs instead of being silently collapsed.
- Expose unassigned attached USB devices as host-owned topology diagnostics and include USB plus PCI in VM `passthrough_count`.
- Extend MQTT Discovery and the Russian VM/LXC dashboard tree so host USB appears under PVE and every PCI/USB device is rendered as two branches: technical identifier first, human-readable device name second.


## 0.5.35

- Restore the product ownership boundary: canonical retained MQTT cleanup belongs to `uninstall.sh`, not to install/update.
- Remove the 0.5.34 clean-reinstall preflight that tombstoned the current canonical MQTT instance before service startup.
- Install, update and canonical reinstall now preserve the existing canonical MQTT namespace; uninstall remains responsible for deleting the owned instance subtree and known Discovery identities.


## 0.5.34

- Add a canonical clean-reinstall preflight for the supported uninstall/reinstall migration path: when saved canonical config exists but the runtime directory is absent, the installer runs the full current-instance MQTT uninstall cleanup before starting the service.
- This closes the 0.5.32 -> clean reinstall gap where the old uninstaller removed Discovery but left retained state/problems/settings/UPS topics under the canonical instance namespace.
- If pre-start MQTT cleanup fails, the service is not started, the newly staged runtime is removed, and saved config/state remain intact for a safe retry.


## 0.5.33

- Make Home Assistant entity identity deterministic for the supported one-PVE-Agent-per-HA contract: every final PVE/UPS Discovery component now uses `unique_id = <entity object_id>_id`, while MQTT instance/device ownership continues to use the stable machine/instance ID.
- Normalize public PVE diagnostics to `sensor.dh_pve_agent_version`, `sensor.dh_pve_agent_profile` and `sensor.dh_pve_agent_started`.
- Change uninstall MQTT cleanup from Discovery-only removal to a complete retained purge of the current `DigitalHouses/Global/digitalhouses_pve_agent/<instance_id>/#` namespace while preserving local config/state unless `--purge` is explicitly requested.
- Add cleanup for the pre-product retained Discovery ID `homeassistant/device/digitalhouses_proxmox_<instance_id>/config` alongside the canonical and later legacy device IDs.
- Persist a Discovery manifest and reconcile inventory-driven component removal at runtime. Removed storage/disk/GPU/fan/VM/LXC/passthrough components receive MQTT Device Discovery tombstones and no-longer-referenced retained state/problem topics are deleted without touching shared topics.
- Keep guest/passthrough SMART collection unchanged; disks visible through QEMU Guest Agent remain part of the supported PVE monitoring inventory.
- Add regression coverage for deterministic unique IDs, full uninstall purge, idempotent cleanup and dynamic retained-state removal across restart.


## 0.5.32

- Make the installed operational guide production-release-tag only and move branch/main/SHA deployment under an explicit development/recovery path.
- Apply the same release-tag-only production contract to the Beelink/AZW hardware-profile documentation.
- Fix the canonical operational-guide repository path and update the normal production install example to the current release.
- Add validator and release-contract regression checks so stale `main`/reviewed-SHA production instructions and old guide paths cannot return.

## 0.5.31

- Canonicalize Home Assistant automation aliases in the base and English/Russian local notification examples so Home Assistant derives `dh_pve_agent_*` entity IDs instead of recreating legacy `dh_pve_*` IDs.
- Add regression tests and product-validator checks that reject the old `DH PVE · ...` automation aliases.
- Update shared Application and Events/Notifications standards to use canonical PVE Agent entity identities and a public built-in `persistent_notification.create` delivery example.
- Align the current shutdown-history design amendment with the installed canonical `digitalhouses_pve_agent` runtime identity.

## 0.5.30

- Fix the controlled legacy-to-canonical runtime migration so retained MQTT data from the former instance namespace is removed instead of being left stale in the broker.
- Enumerate and tombstone only retained topics under the exact legacy `<topic_prefix>/<instance_id>/#` namespace, plus the known legacy PVE/UPS Discovery identities.
- Ignore non-retained traffic, foreign instance namespaces and canonical `dh_pve_agent_*` Discovery identities during migration cleanup.
- Run migration cleanup while the legacy service is stopped and before canonical service startup; abort canonical startup and restore the previous legacy service if cleanup fails.
- Keep ordinary uninstall behavior unchanged.

## 0.5.29

- Complete the controlled PVE Agent runtime naming migration to canonical product identity `digitalhouses_pve_agent`.
- Rename the Linux service and runtime paths to `digitalhouses_pve_agent.service`, `/opt/digitalhouses/digitalhouses_pve_agent`, `/etc/digitalhouses_pve_agent` and `/var/lib/digitalhouses_pve_agent`.
- Move the default MQTT base to `DigitalHouses/Global/digitalhouses_pve_agent` and Home Assistant identities to the canonical `dh_pve_agent_*` prefix.
- Keep migration compatibility for former `dh_pve_app`, `dh_app_pve_*`, `dh_pve_*` and `dh_ups_*` Discovery identities through retained tombstones.
- Require canonical `digitalhouses_pve_agent-v<version>` tags for production install/update; branch or SHA deployment requires explicit development/recovery mode.
- Make the required Version diagnostic fail loudly instead of synthesizing `unknown`, and remove required-field fallback for Version and Agent Started.
- Remove site-specific public example data and private `script.write2log` dependency from the Russian notification example.

## Unreleased

## 0.5.28

- Expose the current Proxmox guest timeout projection as `next_shutdown_timeout_seconds`, `next_shutdown_timeout_ratio` and `next_shutdown_assessment` on VM/LXC shutdown diagnostics.
- Keep `last_shutdown_*` immutable historical facts while `next_shutdown_*` describes how that measured duration would be assessed for the next shutdown under the current PVE timeout configuration.
- Make shutdown readiness consume `next_shutdown_assessment` and migrate the temporary 0.5.27 persisted `current_timeout_*` / `current_assessment` keys into the new `next_shutdown_*` shape without preserving the temporary names as a public contract.

## 0.5.27

- Recalculate shutdown readiness against each guest's current Proxmox shutdown timeout while preserving the timeout captured with the historical shutdown fact.
- Clear stale `near_timeout` readiness warnings immediately after a guest timeout is increased, without rewriting completed shutdown history.
- Keep forced/timeout shutdown results authoritative regardless of later timeout changes.

## 0.5.26

- Make new PVE shutdown-history records self-contained by snapshotting VM/LXC names during the boot and copying each name into the completed guest shutdown fact.
- Normalize legacy guest history from its own stored facts only: derive missing `timeout_ratio` and `assessment` from historical duration/timeout/result/forced values without consulting current guest configuration.
- Persist the legacy normalization during startup and keep completed history immutable when a guest is renamed later.

## 0.5.25

- Complete standalone VM/LXC shutdown facts with the guest's PVE shutdown timeout when the native task journal does not contain it, persisting that timeout with the measured fact instead of recalculating it later from changed configuration.
- Calculate and publish App-owned `timeout_ratio` plus `assessment = ok | warning | critical | unknown`; warning begins at 80% of the timeout and critical covers timeout/forced results or 100%+ usage.
- Route the ready assessment through guest presentation and MQTT Discovery so Home Assistant only formats the result and does not implement shutdown-health policy.

## 0.5.24

- Publish the first PVE Agent release from the canonical repository directory `digitalhouses_pve_agent/` after the repo-level product naming migration.
- Keep installed runtime compatibility unchanged: `dh_pve_app.service`, `/opt/digitalhouses/dh_pve_app`, `/etc/dh_pve_app`, `/var/lib/dh_pve_app`, MQTT `DigitalHouses/Global/dh_pve_app` and existing Home Assistant identities remain intact.
- Carry forward shutdown-history parser v5 and standalone `qm shutdown` / `pct shutdown` duration tracking from 0.5.23 under the canonical source layout.

## 0.5.23

- Parse native Proxmox `starting task UPID:...:qmshutdown|vzshutdown:<id>:` journal records so standalone `qm shutdown` / `pct shutdown` operations produce a real per-guest shutdown duration.
- Preserve the first task-start timestamp when Proxmox later emits the host-shutdown `Stopping VM/CT ... (timeout = ...)` line, while still attaching the configured timeout to that same shutdown transaction.
- Advance shutdown-history parser metadata to v5; standalone guest shutdown facts remain separate from PVE host shutdown history.

## 0.5.22

- Persist the shutdown plan that belonged to each PVE boot/shutdown cycle, including App-calculated planned/actual durations, running guest set and shutdown sequence, so historical UI never reconstructs old plans from current configuration.
- Add canonical `shutdown_status = correct | incorrect | unknown` while retaining the raw `shutdown_clean` evidence field for compatibility.
- Keep the active guest shutdown budget based only on currently running non-template VM/LXC, and additionally calculate the diagnostic all-configured-guest budget including stopped guests.
- Expose VM/LXC `onboot` on the normal guest status entity and publish the App-calculated running shutdown sequence.
- Track the latest completed shutdown of each VM/LXC within the current PVE boot, so a standalone guest shutdown updates its factual duration without requiring a PVE reboot; standalone guest stops do not become PVE shutdown-history entries.

## 0.5.21

- Make the Home Assistant `Refresh now` action a lightweight UI refresh: rebuild topology and refresh guest, host, CPU, memory, storage and fan state without waiting for full SMART/health, GPU/transcoding or disk-temperature collectors.
- Keep heavy collectors on their existing scheduled cadences; manual refresh timestamp now reflects successful completion of the selected UI-refresh set.

## 0.5.20

- Remove the remaining generic immediate PVE `problem_updated` MQTT Event from the public Event Discovery contract.
- Keep active-problem value changes immediate in retained problem/telemetry state while reserving transient PVE Events for explicit semantic start/recovery events after the configured debounce.
- No UPS/NUT, shutdown/FSD, threshold, collection-cadence or notification-delivery behavior changes from 0.5.19.

## 0.5.19

- Add event-time assessment snapshots to UPS machine events so notifications can show charge, remaining runtime, load, input/output voltage, transfer thresholds and outage duration from the actual event rather than rereading mutable Home Assistant sensor state.
- Replace generic user-facing PVE problem start/recovery notifications with semantic events for CPU temperature, CPU throttling, storage usage, disk/GPU temperature, fan-control restore failure and disk SMART health.
- Enrich PVE problem events with the measurements needed to assess them immediately: value/average/threshold, CPU temperature/frequency/load, storage free/used capacity, disk/GPU identity and temperature, fan state/RPM, and detailed SMART health evidence where available.
- Add configurable PVE problem-event debounce via `[events] pve_problem_debounce_seconds`, default 30 seconds. Retained problem state updates immediately; start/recovery machine events are emitted only after the state remains unchanged for the configured delay. Set 0 to disable.
- Debounce both problem start and recovery so short threshold crossings and rapid recovery flaps do not generate user notifications.
- Keep UPS/NUT collection cadence, FSD/shutdown ownership, shutdown thresholds and Home Assistant direct-delivery architecture unchanged.

## 0.5.18

- Replace the user-facing umbrella `ups_status_changed` notification path with explicit semantic UPS machine events and matching Home Assistant `trigger.id` values.
- Add direct events for NUT availability, unknown/restored power state, line-power loss/restore, low/high battery, replace-battery, bypass, calibration, output-off, overload, AVR Trim/Boost, NUT Forced Shutdown and UPS alarm enter/clear transitions.
- Keep battery discharge milestones, battery charge completion, software shutdown commit and UPS Trigger configuration changes as dedicated events.
- Make generic `problem_started/problem_updated/problem_recovered` notification triggers PVE-only; UPS notifications no longer require users to interpret status arrays.
- Rewrite EN/RU local notification packages so every user scenario has one obvious editable `title`/`message` block. The Russian site package still calls `script.write2log` directly.
- Keep UPS/NUT collection, FSD ownership and shutdown thresholds unchanged.

## 0.5.17

- Simplify Home Assistant notifications to the direct flow: machine event → `trigger.id` → `choose` → direct action.
- Replace the previous notification-event/envelope layer with `dh_app_pve_notification_local_package.yaml`.
- English example calls `persistent_notification.create` directly; the Russian site-local package calls `script.write2log` directly.
- Remove notification-layer schema revalidation and startup reconciliation from the live notification package. The producer owns machine-event correctness; no event means no notification.
- Keep PVE/NUT as the sole shutdown authority; runtime UPS/FSD behavior is unchanged.

## 0.5.16

- Fix invalid YAML indentation in both English and Russian notification packages that made the published 0.5.15 HA package fail `ha core check`.
- Adopt DigitalHouses Notification Envelope v1 for every `dh_app_pve_notification`: required `notification_schema_version`, `source`, `kind`, `severity`, `title` and `message`; every `contract_error` also carries `contract` and `failure_class`.
- Rename propagated machine-event schema metadata in localized notifications to explicit `source_schema_version`, keeping it independent from the notification envelope version.
- Consolidate UPS Trigger UI helpers into `dh_app_pve_package.yaml`; the standalone `dh_app_pve_ui_package.yaml` is removed. PVE HA installation now consists of the base package plus exactly one notification locale.
- Keep notification delivery installation-owned. Public packages do not depend on private `script.write2log`, Telegram, mobile notification targets or other site-specific delivery.
- Add CI coverage for final shipped HA package YAML syntax and the two-package artifact layout.
- Keep PVE/NUT as the sole shutdown/FSD authority; runtime UPS/FSD policy is unchanged.


## 0.5.15

- Harden Home Assistant startup problem reconciliation under the repository Contract Data Policy: fresh-publication timestamps, aggregate count/severity, active-list shape and required problem fields are validated before any notification is rendered.
- Replace startup reconciliation fallbacks such as timestamp/count zero, empty problem lists, generic warning severity and generic problem text with explicit `contract_error` diagnostics for freshness timeout, missing required state or malformed retained aggregates.
- Retire the temporary schema-v1 live problem notification fallback. The App has emitted schema-v2 machine events since 0.5.0; unexpected legacy events now fail visibly through the contract-error path.
- Require the UPS Trigger UI to close the editor only after a complete valid schema-v2 `config_changed` event, preventing malformed acknowledgements from being shown as a successful Apply.
- Keep PVE/NUT as the sole shutdown/FSD authority; this release changes only Home Assistant package validation/presentation contracts and release metadata.


## 0.5.14

- Fix the Home Assistant live machine-event notification path so sparse valid UPS events such as `battery_fully_charged` no longer render unrelated fields and collapse the entire `dh_app_pve_notification` event into an empty payload.
- Replace the universal live notification payload with event-specific schema branches. Required v2 fields are validated before presentation; a malformed machine event produces an explicit `contract_error` notification instead of synthesized defaults or a superficially successful blank message.
- Remove silent `default(...)` / defaulted schema-version handling from the live and `config_changed` machine-event contract boundary. Explicit null remains distinct from a missing required field; the legacy schema-v1 problem branch keeps only its documented optional values nullable.
- Keep PVE/NUT shutdown ownership and all FSD/UPS trigger behavior unchanged; this release changes only the Home Assistant presentation contract and its tests.


## 0.5.13

- Fix shutdown-history parser v4 scope handling so a strong-clean marker seen earlier in a long previous-boot journal cannot survive into the final host-shutdown transaction. Entering the final shutdown scope now resets prior clean evidence, and an unfinished guest sequence no longer reports a completed total duration.
- Force v4 reconciliation of deployed parser-v3 state so the 2026-09-24 incident is reparsed on upgrade instead of retaining the incorrect pre-FSD shutdown timestamp produced by 0.5.12.

## 0.5.12

- Fix shutdown-history parser upgrades so reparsing a previous boot replaces stale parser-derived shutdown timestamps and guest results instead of falling back to or merging legacy evidence. UPS/FSD context is preserved, while unproven clean shutdown, guest completion and zero-duration artifacts are cleared conservatively.

## 0.5.11

- Record UPS line-power state explicitly in Home Assistant Recorder and Logbook so mains-loss timelines can be reconstructed independently of the normalized UPS status sensor.
- Gate HA startup problem reconciliation on a publication from the current PVE agent process, localize retained UPS problems from schema-v2 `problem_id` values, and prevent blank live notification title/message delivery.
- Harden shutdown-history parser v3 against stale same-boot guest completion records and negative timestamps; a newer guest shutdown start resets old completion state instead of producing a false zero-second success, and an explicit host-shutdown-start boundary discards unrelated earlier guest operations from the same boot.
- Treat only strong final shutdown markers as clean-host evidence; `System is powering down` alone no longer marks a boot clean or supplies an optimistic host-shutdown timestamp.

## 0.5.10

- Fix sequential fan friendly-name numbering in Home Assistant MQTT Discovery by excluding fan-summary metadata from the index. A host with one confirmed fan now correctly publishes `Fan 1` instead of `Fan 6`; additional real fans are numbered `Fan 2`, `Fan 3`, ... while entity identities remain unchanged.

## 0.5.9

- Shorten Home Assistant MQTT Discovery fan friendly names to sequential `Fan 1`, `Fan 2`, ... labels. Fan diagnostic entities use the same short prefix while existing `unique_id` and `default_entity_id` values remain unchanged, preserving entity identity, history and automations.

## 0.5.8

- Add opt-in DigitalHouses telemetry client using protocol v1. Telemetry remains OFF by default, sends only schema/policy version, random installation ID, product and product version, authenticates with a per-installation token, persists scheduling identity, never sends unreleased branch/SHA builds, and performs network work outside the PVE/UPS monitoring loop.
- Add fan calibration and user-facing Fan Speed %. Supported hardware is calibrated once against real maximum RPM with persistent crash recovery and unconditional control restore; current RPM remains diagnostic. The first write-capable profile is the explicitly matched Beelink/AZW IT8613 `it87.2608 fan2/pwm2`; unsupported hwmon devices remain read-only.
- Add persistent upward-only max-RPM learning after three stable ordinary-operation samples above the calibrated ceiling, while ignoring isolated spikes and never automatically lowering the maximum.
- Add Home Assistant fan calibration diagnostics, serious restore-failure problem state, one shared manual calibration button, and Russian dashboard confirmation before the fan is driven to maximum speed.
- Add diagnostic `sensor.dh_app_pve_agent_started` as a Home Assistant timestamp representing the current agent process start, replacing the need for a continuously changing duration-style agent uptime value.

## 0.5.7

- Treat UPS as a first-class optional subsystem in Home Assistant: the always-present PVE device now exposes `binary_sensor.dh_app_pve_ups_configured` from persistent UPS selection state, so “no UPS on this host” is distinct from “configured UPS/NUT unavailable”.
- Make the standard UPS dashboard collapse to one neutral “ИБП не настроен” card when no UPS is provisioned, while preserving the full dashboard for configured installations.
- Add stable capability facts for Quick, Deep and Stop battery tests plus beeper control so HA presentation can hide unsupported controls without referencing missing entities.
- Harden first-install MQTT setup: validate the port as 1..65535, show a password-safe parameter summary, require explicit `y/yes` confirmation before writing the config, and repeat the full prompt after rejection.
- Harden installer bootstrap: detect/install `python3-venv`, repair an existing venv that has no pip, and use an immutable GitHub codeload archive for exact-SHA source installs so deployment does not depend on `github.com` Git transport.
- Document the Beelink/AZW IT8613E profile as a standalone repository workflow. The hardware-profile README carries reviewed-ref install/repair, read-only `--check` and rollback commands; the installed operational guide remains generic and links to the repository documentation.
- Add the repository-owned Beelink/AZW IT8613E host profile under `hardware/beelink/`: pinned upstream `it87` through Proxmox headers + DKMS, native boot autoload, hwmon/`fan2_input` verification, App collector verification and symmetric rollback while preserving the stock Proxmox kernel module.

## 0.5.6

- Fix the 0.5.5 fan Discovery regression where the first positive FAST sample was still unconfirmed and could therefore tombstone a real fan before the two-sample confirmation completed.
- Never derive MQTT Device Discovery component removal from the live set of unconfirmed hwmon candidates. Unconfirmed fan channels are omitted from normal Discovery instead of being published as tombstones.
- Preserve the existing two-consecutive-`RPM > 0` confirmation, persistent confirmed fan IDs and valid `0 RPM` semantics for already confirmed fans.
- Keep explicit Device Discovery tombstones available for authoritative migrations/removals, but do not infer physical fan absence from `0 RPM` or debounce state.
- Existing Home Assistant registry damage caused by the 0.5.5 remove/re-add race is treated as a one-time recovery problem; normal 0.5.6 runtime does not edit Home Assistant registry state.

## 0.5.5

- Make fan RPM discovery conservative while keeping FAST acquisition zero-subprocess: raw `/sys/class/hwmon/hwmon*/fan*_input` channels are candidates, and a physical fan is exposed only after two consecutive valid `RPM > 0` observations.
- Persist confirmed fan IDs in the PVE App state so confirmed fans survive App restart and continue to publish a valid `0 RPM` during fan-stop; unconfirmed zero-RPM tachometer inputs no longer create ghost Home Assistant entities.
- Keep fan identity stable across `hwmonN` renumbering by using chip + resolved underlying device + fan channel, while treating labels as presentation metadata.
- Expand the diagnostic fan summary with `candidate_count`, `confirmed_count` and `unconfirmed_count`; `count`/`detected` now represent confirmed current fans.
- Explicitly tombstone retained MQTT Device Discovery fan components before omitting them, so zero-RPM ghost fan entities created by older releases are removed during upgrade instead of remaining orphaned in Home Assistant.
- Document the Beelink S12 Pro / MINI S IT8613E case, where an external/newer `it87` exposes a real rotating `fan2` plus an unused `fan3 = 0` tachometer input, and keep `pwm*`/thermal cooling devices outside the fan-presence contract.

## 0.5.4

- Fix PVE STATIC change detection: `/etc/pve/.version` fingerprinting now ignores the volatile `kvstore.*.tasklist` counter while preserving all other revision fields.
- Prevent the 60-second SLOW cycle from falsely triggering repeated STATIC full scans (`pveversion`, `lscpu`, `dmidecode`, `lspci`, QGA `qm agent`/guest inventory) when only Proxmox task history changes.
- Preserve real configuration detection: changes such as `vmlist`, `storage.cfg`, `clinfo` or future non-`tasklist` revision fields still change the STATIC fingerprint.

## 0.5.3

- Fix startup publication for continuous metrics whose first collector sample is intentionally unavailable. When a numeric value first appears after an earlier missing sample, the publication engine now emits it immediately with reason `value_appeared` instead of waiting for the normal 5/15-minute telemetry window.
- In particular, `sensor.dh_app_pve_cpu_usage` no longer remains `unknown` after App restart while waiting for the next publication window; the second CPU sample can publish the first valid CPU usage value immediately.

## 0.5.2

- Add canonical `dh_pve_app/dh_app_pve.txt` operational guide. After every successful install/update, `install.sh` regenerates `/root/dh_app_pve.txt` with actual installed version/source/commit plus concise install/update, service/log/config, read-only preflight and uninstall commands.
- Remove `/root/dh_app_pve.txt` during supported uninstall only after MQTT cleanup succeeds, avoiding a stale operational guide after App removal.

## 0.5.1

- Add diagnostic `sensor.dh_app_pve_app_version` on the retained PVE diagnostics group. Its state is read from the App `VERSION` file and shares the same resolved release value as MQTT Discovery `device.sw_version` and `origin.sw_version`.
- Show `App <version>` in the standard PVE host summary between the Proxmox version and primary IP, while hiding the segment for unknown/unavailable version state.
- Add supported `/opt/digitalhouses/dh_pve_app/uninstall.sh`. Normal uninstall removes the service/App only after MQTT cleanup while preserving `/etc/dh_pve_app/` and `/var/lib/dh_pve_app/`; `uninstall.sh --purge` additionally removes configuration/state.
- Make uninstall fail-safe: publish canonical PVE/UPS availability offline, tombstone canonical plus legacy PVE/UPS MQTT Discovery using the App's Python identity/topic/config path, and abort local removal on any cleanup failure. A service that was active before a failed uninstall is started again.
- Keep uninstall outside NUT/FSD/UPS-output ownership and leave shared OS dependencies, Home Assistant and the MQTT broker untouched. CI now validates both installer and uninstaller shell syntax.

## 0.5.0

- **Breaking Event contract:** all new public `dh_pve_app` diagnostic/UPS Events use `schema_version: 2` and carry machine semantics only. App Event payloads no longer generate notification `title`, `message`, `summary`, `details`, `status_ru`, emoji or other localized presentation fields.
- Keep HA-first migration compatibility: install/update the v1+v2-compatible Home Assistant notification locale package before deploying App 0.5.0. The App emits v2 only; HA retains the temporary explicit schema-v1 fallback.
- Convert generic problem transitions to structured previous/current v2 payloads with machine metadata, numeric value/average/threshold facts, timezone-aware `observed_at` and active-problem count.
- Convert retained UPS problem observations/aggregates to machine-only facts and de-duplicate status-derived notifications so `on_battery`, `low_battery`, `overload`, `replace_battery` and `bypass` transitions are represented by canonical UPS status Events rather than duplicate generic Events.
- Add canonical UPS status normalization with deterministic precedence while preserving raw NUT tokens diagnostically. Charger semantics are normalized to `charging`, `discharging`, `floating`, `resting`, `idle` or `unknown`; direct `battery.charger.status` has priority over CHRG/DISCHRG fallback evidence.
- Add `sensor.dh_app_pve_ups_battery_charger_status` and move its Russian label/icon/color presentation into the standard HA UPS dashboard rather than Python-generated prose.
- Add persisted `ups_status_changed` transition tracking with previous/current canonical and raw status lists; first observation establishes a baseline and token-only charger noise does not invent a status transition.
- Add persistent battery discharge sessions with fixed milestones at 90/80/70/60/50/40/30/20/10 percent, aggregate large downward crossings into one `battery_discharge_level_crossed` Event and prevent duplicate milestones across restart.
- Add charge-cycle completion detection and `battery_fully_charged`. A direct charging -> floating/resting transition completes the cycle without requiring `battery.charge == 100`; legacy token-only devices use a guarded stable-idle fallback.
- Add a persisted idempotent machine Event outbox. Retained current state is published before transition Events, failed semantic Event publication is retried before advancing to a newer UPS observation, and restart does not lose pending semantic Events.
- Emit structured `shutdown_committed` only after the fixed software shutdown helper successfully commits, with machine reason/charge/runtime/budget/reserve facts. Native NUT FSD remains distinct and does not by itself create this Event.
- Emit structured `config_changed` v2 with OLD/NEW policy values and previous/current revisions after the durable Apply/reload/verification transaction completes.
- Expand UPS MQTT Event Discovery to `problem_started`, `problem_recovered`, `problem_updated`, `config_changed`, `ups_status_changed`, `battery_discharge_level_crossed`, `battery_fully_charged` and `shutdown_committed`; generic PVE Event Discovery remains the three problem transition types.
- Complete English/Russian HA-owned presentation for canonical UPS status enter/exit transitions, discharge milestones, fully charged, shutdown committed and config changes while preserving `binary_sensor.bs_global_system_boot_completed` as the notification gate.
- Keep UPS acquisition fixed at 10 seconds, Event QoS 1 / `retain=false`, shutdown predicates/helper ACL and the non-destructive validation boundary unchanged.

## 0.4.0

- Replace the previous heavy/adaptive collection direction with the canonical Proxmox VE 8.x file/cache-first runtime: `/proc`/`/sys` and `/etc/pve`/PVE caches are primary sources, while expensive subprocess/API paths are reserved for data that has no cheap source and are never used as permanent fallback loops.
- Freeze collection cadence independently from MQTT presentation: FAST 10 s, UPS 10 s, SLOW 60 s, HEALTH 1 h and event-driven STATIC refresh. Legacy `ups.poll_interval_seconds` remains load-compatible but is ignored and normalized to the fixed 10-second UPS cadence.
- Separate decision/publication windows from collection and move toward domain-local NORMAL/DETAIL MQTT publication, immediate semantic/problem transitions, retained grouped state and explicit Recorder-safe history.
- Migrate public MQTT Discovery identity to canonical `dh_app_pve_*` and `dh_app_pve_ups_*` entity IDs with retained legacy Discovery tombstones instead of leaving orphaned old entities.
- Move problem calculation and threshold semantics into the App, expose App-owned `binary_sensor` problem state and aggregate presentation, and use native MQTT Event entities for `problem_started`, `problem_recovered`, `problem_updated` and UPS `config_changed` transitions.
- Deliver diagnostic MQTT Events with QoS 1 and `retain=false`; Home Assistant Event Discovery also subscribes at QoS 1, while retained aggregate problem state remains the recovery source after HAOS downtime/reconnect.
- Add the reusable HAOS notification package: live `event.*` transitions are boot-gated by `binary_sensor.bs_global_system_boot_completed`, startup reconciliation reads only retained aggregate sensors, and the package emits a transport-neutral `dh_app_pve_notification` event with Russian `title`/`message` plus the original structured diagnostic fields.
- Add the separate HAOS Trigger v2 UI package and dashboard VIEW -> EDIT -> CONFIRM -> APPLY flow. Draft MQTT `number` changes never masquerade as active policy; the read-only `sensor.dh_app_pve_ups_trigger_policy` exposes committed active values and the editor closes only after successful `config_changed` confirmation.
- Keep reusable HAOS packages independent from site-private delivery such as `script.write2log`, Telegram targets and specific `notify.mobile_app` services; a site-local adapter may consume `dh_app_pve_notification` and choose the actual delivery transport.
- Preserve capability-driven UPS beeper/test controls while keeping arbitrary shell, arbitrary `upscmd`, UPS load/output-off and generic shutdown commands unavailable to Home Assistant/MQTT.
- Add UPS Trigger Policy v2: software shutdown is `charge threshold OR runtime <= shutdown_budget + reserve`, while native NUT Low Battery remains an independent emergency path and `ignorelb`/synthetic Low Battery overrides remain forbidden.
- Add cheap shutdown-budget acquisition from PVE cache/config plus comparable clean shutdown history and configuration fingerprints; regular Trigger B evaluation no longer requires `qm list`/`pct list` polling.
- Add a fixed immutable FSD boundary through `/opt/digitalhouses/dh_pve_app/bin/dh-pve-ups-policy-cmd dh-pve-ups-shutdown`; a software-trigger shutdown reason is recorded only after the fixed helper succeeds.
- Replace the former ONBATT/upssched mutation product path and root commissioning CLI with HA draft controls for charge threshold/runtime reserve plus an explicit Apply button. The long-running daemon keeps `/etc/nut` read-only and existing administrator NUT/upssched content is observational only.
- Make UPS policy Apply a durable two-phase transaction: preserve the previous active policy, request only a fixed `dh_pve_app.service` reload, complete through SIGHUP in the main loop, promote/reread/verify the target policy, publish synchronized state, then emit `config_changed` OLD -> NEW last. No-op Apply performs no reload/revision/event; failed or interrupted transactions roll back conservatively.
- Make Trigger Policy read-only presentation null-safe for Commissioning state where active/draft policy objects may not yet be populated.
- Remove the obsolete `ups_commission.py` and `ups_policy_apply.py` timer writer modules and their superseded ONBATT/upssched mutation tests while preserving read-only preflight, native Low Battery checks, fixed-helper ownership validation and the systemd `/etc/nut` sandbox.
- Add App-owned monthly city line-power statistics persisted on PVE in `line_power_statistics.json`, counting ONLINE, OFFLINE and UNKNOWN time without importing historical Home Assistant data.
- Publish monthly line-power statistics through dedicated MQTT Discovery entities with ONLINE updates every 600 seconds, OFFLINE updates every 10 seconds and immediate state transitions.
- Add the permanent UPS dashboard block `Городская сеть` with `Свет был`, `Света не было`, `Отключений` and `Доступность`, using App-owned monthly facts and remaining visible during an outage.
- Keep routine CI/deploy validation non-destructive: live FSD, UPS output-off, mains-unplug and deep-discharge validation remain a separate reviewed commissioning gate.

## 0.3.0

- Replace production monolithic PVE/UPS MQTT state publication with independent retained Recorder-facing groups so one resource update no longer refreshes unrelated Home Assistant entities.
- Add adaptive numeric publication profiles with default average windows of 30 seconds (`critical`), 60 seconds (`high`), 600 seconds (`normal`) and 3600 seconds (`quiet`), always clamped to the real source collector cadence.
- Separate rolling profile-decision windows from HA publication averaging and add hysteresis so transient raw spikes do not churn Recorder history or resource profiles.
- Make CPU, RAM, each physical disk, each GPU and UPS independently profiled; CPU throttling is immediately `critical`, while On Battery/Bypass and Low Battery/Overload trigger immediate UPS profile escalation.
- Average continuous numeric telemetry for normal HA history while keeping discrete/state/event changes immediate and change-only/static data out of periodic churn.
- Add `sensor.dh_pve_app_profile` and `sensor.dh_pve_last_publication` diagnostics, including successful transport retry reporting without resetting publication buckets.
- Add matching UPS diagnostics, `sensor.dh_pve_ups_app_profile` and `sensor.dh_pve_ups_last_publication`, on the grouped UPS diagnostics topic.
- Keep manual Refresh factual and immediate for all supported groups while preserving rolling decision history and normal averaging buckets.
- Route shutdown history into its own retained state group and keep existing shutdown cause/result semantics unchanged.
- Make the shutdown group self-contained by carrying the stable current VM/LXC shutdown configuration (`onboot`, shutdown order and effective timeout) used by shutdown diagnostic entities.
- Make continuous entity attributes Recorder-safe by removing volatile raw numeric attributes that duplicated changing telemetry.
- Retire the six legacy `*_publish_delta` Home Assistant runtime controls; ignore old persisted values and MQTT set topics safely and publish MQTT Discovery tombstones for removed entities during migration.
- Tombstone the legacy retained monolithic PVE and UPS state topics during migration so the broker namespace contains only the grouped production contract.
- Reduce the Home Assistant package to a simple Recorder-only package with broad `dh_pve_*` entity globs; remove the six unused threshold `input_number` helpers and their startup initializer so publication policy has one source of truth in the App.
- Convert UPS telemetry/status/config/tests/diagnostics to independent retained groups while preserving the existing Proxmox-owned NUT PRIMARY/FSD shutdown-safety architecture.
- Keep `sensor.dh_pve_ups_battery_runtime_minutes` as the canonical UPS runtime entity and remove the duplicate seconds-based Recorder entity while retaining raw seconds internally where compatibility requires it.
- Preserve existing raw collector intervals, dynamic entity identity, UPS shutdown ownership, commissioning safeguards, battery-test controls, shutdown history and reconnect behavior.
- Release after live validation on the production home Proxmox host: grouped MQTT migration passed, adaptive normal-profile suppression and Manual Refresh behavior passed, NUT configuration remained unchanged, and Home Assistant Recorder confirmed sparse natural writes rather than raw collector cadence.

## 0.2.0

- Promote the validated `0.2.0-alpha` UPS/NUT feature set to the stable production release without functional code changes.
- Confirm the Proxmox-owned NUT PRIMARY shutdown architecture, read-only Home Assistant observability, persistent shutdown history/readiness diagnostics, and battery-test controls as the production contract.
- Release after successful live deployment on Proxmox VE, production NUT policy validation with no operational issues, and full repository CI before and after integration to `main`.

## 0.2.0-alpha

- Add optional NUT-backed UPS monitoring as a second logical MQTT device, `DH PVE UPS`, while keeping one `dh_pve_app` process and MQTT connection.
- Scope UPS entity IDs under `dh_pve_ups_*` and use the stable Discovery device ID `dh_pve_ups_<instance>`.
- Add read-only UPS scan/selection with `button.dh_pve_scan_ups`; one discovered UPS is persisted while zero/multiple/error scans preserve any existing selection.
- Add capability-driven UPS telemetry for status, battery charge/runtime/voltage, load, input/output voltage/frequency, nominal power, hardware thresholds, test result, beeper and actionable status flags.
- Keep telemetry factual: do not derive active watts from load percentage and nominal real power.
- Add adaptive meaningful-change publication thresholds with tighter behavior while running on battery and immediate publication for discrete power-state changes.
- Isolate NUT failures from the main PVE monitoring runtime and preserve the last valid UPS capability inventory across transient failures.
- Add independent UPS refresh/reconnect handling and persistent last-successful refresh timestamp.
- Add capability-driven Quick/Deep/Stop battery-test controls with a local-time scheduler, safety gate and persistent test history.
- Default scheduled tests to Quick every 30 days at 12:00 and Deep every 180 days at 13:00, with Deep priority when both are due.
- Add NUT shutdown-policy preflight with PVE guest-shutdown budget calculation and native hardware Low Battery validation.
- Add explicit root-only `--ups-policy-commission` for rare administrative configuration of the Proxmox NUT PRIMARY shutdown policy.
- Keep the long-running `dh_pve_app.service` strictly read-only with respect to `/etc/nut`; systemd no longer grants `ReadWritePaths=/etc/nut`.
- Remove Home Assistant/MQTT shutdown-policy Apply controls and editable policy number entities. HA now observes the effective host policy only.
- Publish observed ONBATT wait and UPS restore delay as read-only sensors parsed from the actual NUT configuration.
- Preserve upgrade compatibility by ignoring the legacy `ups.policy_apply_enabled` config key without granting any runtime capability.
- Reuse the transactional NUT policy renderer/applier only from explicit commissioning, never from the daemon or MQTT event path.
- Make commissioning atomic writes preserve the owner/group contract of `/etc/nut` (normally `root:nut`) and mode `0640`; rollback restores content, mode, UID and GID.
- After restarting the UPS driver during commissioning, wait up to 10 seconds for the exact effective hardware restore delay reported by the hardware instead of performing a race-prone one-shot read.
- Keep the static `dh-pve-ups-policy-cmd` helper restricted to the owned `dh-pve-ups-shutdown` timer token and `upsmon -c fsd` action.
- Keep native hardware Low Battery authoritative; do not install `ignorelb` or battery threshold overrides.
- Add persistent PVE boot/shutdown history keyed by the kernel `boot_id`, so restarting or upgrading `dh_pve_app` does not create a false host boot event.
- Classify the previous shutdown as `normal`, `unclean`, `ups_power`, or `unknown`, keep `shutdown_reason` strictly as the observed cause, and keep the host `shutdown_clean` result separate from that cause. If no cause is known, `shutdown_reason` is `unknown`; clean/unclean/insufficient-evidence states are never encoded as causes.
- Treat missing previous-boot journal evidence as `unknown` and never invent a shutdown timestamp from an arbitrary last log line.
- Capture confirmed UPS/FSD facts and outage/FSD/guest/host timing intervals without assuming that every unclean boot was caused by a power failure.
- Read each VM/LXC effective shutdown timeout/order/onboot state and retain the previous shutdown duration, timeout ratio, result and forced/timeout state; use the Proxmox 180-second effective default when `down` is absent.
- Add dedicated `sensor.dh_pve_ups_guest_shutdown_budget` and `sensor.dh_pve_ups_shutdown_readiness` diagnostics. Readiness warns on forced/timeout/near-timeout guests, unavailable budget, a broken production NUT shutdown path, or a UPS-triggered host shutdown whose clean/unclean result failed or is unknown.
- Keep guest shutdown diagnostics read-only; `dh_pve_app` never rewrites VM/LXC `startup` or `down` configuration.
- Add the reusable `examples/dh_pve_shutdown_readiness_card.yaml` for previous host shutdown, timing chain, UPS readiness/budget and dynamic per-guest shutdown diagnostics.
- Add an advanced UPS dashboard with live state, effective shutdown-policy diagnostics, battery-test controls/scheduler, 24-hour graphs and a 72-hour event log.
- Update the shared HA package so Recorder includes all `sensor.dh_pve_*` / `binary_sensor.dh_pve_*` state plus UPS battery-test scheduler `number` / `time` entities.
- Make release/deploy validation non-destructive: verify service, MQTT, NUT telemetry, policy preflight and optional `OL → OB → OL` timer start/cancel only; do not require or invoke FSD/host shutdown testing.

## 0.1.0

- Introduce `dh_pve_app` as a native Proxmox VE Linux agent.
- Define the separate `DH PVE` MQTT device and `DigitalHouses/Global/dh_pve_app/<instance>` namespace.
- Add host, CPU, memory, storage, disk/SMART, GPU/transcoding, and fan collectors.
- Add autonomous VM/LXC inventory plus a shared passthrough topology cache.
- Add VM/LXC status polling and targeted guest rescans when a guest transitions to `running`.
- Collapse VM/LXC status polling to one Proxmox `/cluster/resources` query every 30 seconds instead of separate `qm list` and `pct list` calls every 10 seconds.
- Read guest configuration directly from pmxcfs under `/etc/pve/qemu-server` and `/etc/pve/lxc` on the normal path, keeping `qm config` / `pct config` only as fallbacks.
- Move expensive guest GPU telemetry to a 30-second schedule while retaining fast polling for cheap CPU/memory/fan collectors.
- Set the new-install SMART polling default to 60 seconds.
- Detect VM `hostpciN` passthrough and preserve LXC shared `/dev/dri` GPU ownership support without site-specific VM lists.
- Add guest physical-disk SMART collection through QEMU Guest Agent and reuse the existing stable disk ID, health, and daily-statistics pipeline.
- Move guest GPU ownership/telemetry onto the shared topology cache so GPU polling does not repeatedly reparse all guest configurations.
- Add read-only MQTT Discovery entities for VM/LXC status and summaries plus passthrough diagnostics.
- Add event-driven MQTT publishing with no synthetic state heartbeat and retained LWT availability.
- Add bounded Home Assistant runtime controls plus `button.dh_pve_refresh` and `sensor.dh_pve_last_refresh`.
- Make manual refresh rebuild full topology before guest-dependent SMART/GPU collection.
- Add stable disk identity, per-disk SMART fault isolation, three-scan missing-device confirmation, and daily disk statistics.
- Use storage `used / total` semantics for the Home Assistant UI contract.
- Add semantic `proxmox_*` metadata for monitoring entities, controls, runtime settings, guest inventory, and collector diagnostics.
- Add normalized fan detection status and acronym-safe collector names (`CPU`, `GPU`, `SMART`).
- Rebuild the production Lovelace view `examples/dh_pve_dashboard.yaml` as four continuous columns and add dynamic VM/LXC inventory.
- Dashboard dependencies are Mushroom, auto-entities, mini-graph-card, and Entity Progress Card; infrastructure health remains Python-owned rather than HA-template calculated.
- Add autonomous Proxmox installer, root-documented systemd service, persistent runtime state, repository validator, and CI coverage.
- Preserve the legacy Bash Proxmox-to-MQTT cron job during Phase 1 side-by-side validation.
- Reserve UPS/NUT monitoring for Phase 2 as a separate logical MQTT device owned by `dh_pve_app`.
