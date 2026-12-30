# UPS protection and shutdown analytics

[Back to overview](../README.md)

UPS is optional. The canonical Electricity View provides live status, load, battery charge and runtime, voltage/frequency history, monthly power events, UPS diagnostics, shutdown readiness, VM/LXC shutdown history, battery tests and policy settings.

## Guest shutdown configuration

In Proxmox select VM/LXC → **Options → Start/Shutdown order → Edit**. Configure order and shutdown timeout; startup delay is a separate setting. See the [practical example](EXAMPLES.md#where-to-configure-guest-shutdown-in-proxmox) and the dynamic budget example.

![Proxmox guest shutdown configuration](../images/guest_shutdown_order.png)

## Optional UPS UI contract

UPS monitoring is optional. On startup and while no UPS has been selected, the Agent uses its existing NUT discovery against the configured endpoint (local loopback by default). No [ups] section is needed for one local UPS. A configured explicit UPS name takes precedence; ambiguous discovery never picks an arbitrary UPS. Native PRIMARY readiness validates the actual NUT MONITOR account and local shutdown path independently of Agent command credentials. Battery tests and beeper use explicitly configured command credentials when present; otherwise the Agent resolves the matching local NUT PRIMARY account and its instant-command ACL in memory. No credentials are copied to App config, persisted, or published to MQTT. Remote endpoints still use explicitly configured credentials. Missing or insufficient command access does not invalidate native shutdown readiness. Local FSD requires its own existing preflight and fixed helper; Trigger B also requires the complete active guest budget. The always-present PVE device exposes `binary_sensor.dh_pve_agent_ups_configured` from the persistent UPS selection state:

- `off` — no UPS has been provisioned for this PVE host; the UPS dashboard should show a neutral “UPS not configured” card, read-only NUT diagnostics and UPS discovery;
- `on` + `binary_sensor.dh_pve_agent_ups_available = off` — a UPS is provisioned but NUT cannot currently read it; this is a real availability problem and must remain visible;
- `on` + UPS available — show the full UPS dashboard.

**UPS overview:** physical UPS status and PVE shutdown readiness are separate facts. The canonical View displays readiness in its dedicated section; a healthy UPS alone does not establish a ready shutdown path. The canonical View presents physical UPS state and shutdown protection separately; a healthy UPS alone does not establish readiness.

UPS controls that depend on hardware capabilities have stable diagnostic facts: `binary_sensor.dh_pve_agent_ups_standard_test_supported`, `binary_sensor.dh_pve_agent_ups_quick_test_supported`, `binary_sensor.dh_pve_agent_ups_deep_test_supported`, `binary_sensor.dh_pve_agent_ups_stop_test_supported`, and `binary_sensor.dh_pve_agent_ups_beeper_control_supported`. UI cards may use these facts for visibility instead of referencing an entity that the UPS does not support. The beeper binary is `on` only when both enable/disable commands are permitted and `ups.beeper.status` supplies feedback, exactly matching creation of `switch.dh_pve_agent_ups_beeper`; command inventory support alone does not imply an HA switch exists.

The optional MQTT configuration switch `switch.dh_pve_agent_ups_autonomous_output` (default OFF) is for explicitly configured equipment whose own firmware manages output-off and power restoration. The Agent persists the selection locally for the currently selected NUT endpoint (UPS name, host and port); a different endpoint defaults to OFF. It publishes the confirmed mode; the command is non-retained and changes presentation only. The canonical Views mark missing UPS command access as not required and a missing power-on delay as UPS-managed only while this switch is ON. The switch is not exposed or accepted by a SECONDARY runtime. The raw readiness issue remains published; unknown telemetry, all other readiness issues, native shutdown checks, battery alarms, thresholds and the FSD path are unchanged. The switch does not write NUT configuration, send UPS commands, guarantee automatic recovery, or turn off the UPS. Verify power restoration separately, including mains returning before the UPS removes output, and turn the switch OFF before replacing the UPS with a normally managed device, especially if the replacement reuses the same NUT endpoint. On older agents without this entity, Views keep the standard behavior.

## UPS / NUT ownership

Physical ownership is:

```text
UPS -> USB or SNMP/network -> Proxmox NUT
```

See the [CyberPower RMCARD205 network UPS field case](../hardware/cyberpower-rmcard205/README.md) for NUT 2.8.5, SNMPv1 Read/Write, guest/network shutdown ordering, safe diagnostics and rollback. Monitoring is validated; a real emergency UPS output-off cycle is not yet tested. The Agent configuration and MQTT contract are transport-independent.

Proxmox/NUT remains the shutdown authority. Home Assistant never decides to shut down Proxmox and does not expose generic shell, arbitrary `upscmd`, `load.*`, UPS output-off or arbitrary FSD controls.

NUT installation and configuration are owned by external infrastructure provisioning (Ansible for DigitalHouses sites). The Agent and its installer treat `/etc/nut` as read-only. Existing administrator NUT/upssched configuration may be observed for diagnostics, but the former App-managed ONBATT/upssched timer writer and root commissioning CLI are not part of the current product path.

Native UPS/NUT Low Battery behavior remains authoritative. The App does not install `ignorelb` and does not rewrite/synthesize hardware Low Battery thresholds.

## UPS Trigger Policy v2

Software shutdown uses two independent guards joined by OR, plus native NUT Low Battery:

```text
Trigger A: OB and battery.charge <= configured charge threshold
OR
Trigger B: OB and battery.runtime <= shutdown_budget + runtime reserve
OR
native NUT Low Battery emergency path
```

Editable policy values are:

- battery charge shutdown threshold: 10..30 %, step 5;
- runtime reserve: 60..900 s, step 60.

The current default runtime reserve is 180 seconds.

`shutdown_budget` is calculated by the App from current PVE shutdown configuration plus comparable clean shutdown history. The active guest budget uses only VM/LXC that are currently running. The App also calculates an all-configured-guest diagnostic budget, including stopped non-template guests, without inflating the active UPS budget. Before using the active budget, the Agent verifies that the local guest inventory, VM/LXC configuration files and runtime evidence are complete and consistent. It uses fresh PVE RRD data when complete, otherwise the existing read-only QEMU/LXC runtime evidence. If neither source proves the full inventory, the budget is unavailable and Trigger B is blocked; a partial guest list is never used as a smaller budget. This path does not run `qm list`/`pct list` every UPS poll. Budget/configuration fingerprints prevent unrelated historical shutdown samples from being treated as comparable.

PVE shutdown history stores the plan that belonged to each boot/shutdown cycle instead of reconstructing it later from current settings. Records expose App-calculated planned/actual shutdown times, the running guest set, shutdown sequence and `shutdown_status` (`correct`, `incorrect` or `unknown`). Per-guest `last_shutdown_*` facts are tracked independently, so a standalone `qm shutdown`/`pct shutdown` can update that guest's factual duration without creating a PVE shutdown-history record. The separate `next_shutdown_*` fields project that measured duration onto the guest's current PVE timeout and are used by shutdown readiness; historical facts are not rewritten when configuration changes. VM/LXC status entities also expose `onboot` for compact autostart presentation.

Storage backed by a VM/NAS through NFS/CIFS/SMB can extend the final host shutdown if the provider disappears before unmount. That dependency is treated as an explicit shutdown-budget risk and is not hidden by guest-duration history.

## HA policy workflow

The UPS trigger controls are MQTT Discovery configuration entities:

- `number.dh_pve_agent_ups_shutdown_battery_charge_threshold`;
- `number.dh_pve_agent_ups_shutdown_runtime_reserve`;
- `button.dh_pve_agent_ups_apply_trigger_policy`.

Changing a number changes only the draft. It does **not** change the active shutdown policy.

The canonical base package `packages/common/dh_pve_agent_package.yaml` and `dashboards/ru/11_pve_ups.yaml` implement a VIEW -> EDIT -> CONFIRM -> APPLY workflow. `sensor.dh_pve_agent_ups_trigger_policy` is the read-only committed-policy presentation entity; draft `number` entities are never shown as if they were active values. Opening the editor snapshots committed values, Cancel restores the draft, and only a complete validated schema-v2 `config_changed` Event closes the editor back to VIEW. UI state is validated as numeric before conversion; missing/invalid state or a draft acknowledgement timeout stops the script explicitly instead of coercing the value to zero or implying success.

A real Apply is a durable transaction:

1. validate draft;
2. persist a pending target while keeping the previous active policy;
3. request the fixed `digitalhouses_pve_agent.service` reload;
4. handle `SIGHUP` in the main loop;
5. promote and reread/verify the target policy;
6. publish synchronized current state;
7. publish `config_changed` OLD -> NEW last.

A no-op Apply does not reload the service, increment the policy revision or emit an event. Reload/request/verification failure rolls back to the previous active policy. An interrupted transaction is also recovered conservatively on startup.

The service reload command is fixed internally. MQTT cannot provide a service name or shell command.

## Native Shutdown readiness and software triggers

Before either software trigger can commit FSD, the Agent rechecks the actual local Native Shutdown path using the existing UPS preflight. Commissioning mode (`SHUTDOWNCMD "/bin/true"`), inactive Monitor, a non-PRIMARY role, an unsupported host shutdown command, missing/incorrect `POWERDOWNFLAG`, a stale `/etc/killpower` flag, an unsafe/missing helper or a failed preflight blocks App-initiated FSD. This check runs only when a software trigger is about to commit; it adds no polling loop.

Trigger A (charge guard) requires a ready Native Shutdown path but does not require the guest runtime budget. Trigger B (runtime guard) requires both Native Shutdown readiness and a complete available shutdown budget. If only the budget is unavailable, Trigger B is blocked while Trigger A and native NUT Low Battery remain independent.

Conflicting duplicate safety directives in `upsmon.conf` are reported as an invalid NUT policy. The Agent does not silently choose the first or last value for `SHUTDOWNCMD`, `HOSTSYNC`, `FINALDELAY` or `POWERDOWNFLAG`; multiple `MONITOR` entries for the selected UPS are also ambiguous.

## Fixed FSD boundary

When Trigger A or Trigger B commits, the App can only call the installed immutable helper:

```text
/opt/digitalhouses/digitalhouses_pve_agent/bin/digitalhouses-pve-agent-ups-policy-cmd dh-pve-ups-shutdown
```

The helper has one fixed action: NUT FSD through `/sbin/upsmon -c fsd`. There is no generic helper argument surface.

A software-trigger shutdown reason is recorded only after the fixed helper returns successfully. Failed helper execution is not latched as a successful shutdown commitment and may be retried on a later valid UPS sample.

## UPS battery tests and beeper

Supported controls are capability-driven:

- Refresh;
- Standard battery test (`test.battery.start`, manual-only, device-defined duration; not treated as Quick or Deep);
- Quick battery test;
- Deep battery test;
- Stop test;
- physical beeper switch when the UPS exposes paired beeper commands.

Quick and Deep schedules are independent. A scheduled test can temporarily set its configured beeper mode; the original physical beeper state is restored after completion, failure or stop. Manual tests use the current beeper state and do not apply a temporary override.

Test lifecycle uses the existing UPS sample and history (no extra polling).
Manual and scheduled starts use the same existing safety gate. A native CAL
flag or a recognized running test result indicates a test in progress; an
unchanged last result alone cannot prove completion. Tests observed outside
the Agent are recorded as Vendor (external origin, not necessarily firmware);
the actual type, start time or duration may be unknown. A changed terminal
result or changed reported test date is evidence of a new result, not proof
of the initiator. The first inactive sample is a baseline, not invented history.
An unresolved request can be retried deliberately; an observed active test
blocks another start. If the UPS reports no active test and there is no fresh
terminal result for ten minutes from the request (or from the first observed
end of an active test), the Agent closes the history record as Unknown. This
deadline uses existing successful NUT samples only, survives Agent restarts,
does not stop a physical test, and never expires an observed active test.
For this timeout, no duration, terminal battery readings or stale result are
attributed to the unconfirmed test. A host boot change during an open test is recorded as
Interrupted, separately from the last reported NUT result. The observation
timestamp is not the physical completion time.

Trigger A/B remain independent of the test history. OL is not an outage;
OB+CAL with independently corroborated healthy input uses the existing
calibration exception even when LB is present or the runtime is below budget.
Do not stop a Deep Test on a charge/runtime threshold. OB without CAL, missing
or unhealthy input evidence during OB+CAL, and other unsafe flags are not
suppressed by a test request or history. Native upsmon, FSD, hardware thresholds
and NUT configuration are unchanged. Device firmware can still cut output
during a test; software cannot guarantee continuity. NUT issue #2168 concerns
stale CAL in upsmon after calibration; package/backport verification belongs to
Ansible-HOME issue #145.

## UPS / NUT setup guide

For first-time UPS/NUT commissioning, driver selection, PRIMARY setup, Agent credentials, safe validation and final shutdown activation, see [UPS / NUT shutdown setup](UPS_SHUTDOWN_SETUP.md).

The commissioning helpers live in `tools/ups/`. The long-running Agent remains read-only with respect to `/etc/nut`.

## Monthly power history

The agent records confirmed line-power outage counts and duration, online/offline/unknown periods and Boost/Trim/Bypass/Overload intervals. Voltage regulation intervals do not increase the outage counter. Unknown periods are not treated as known uptime. Current-month rows are stored in `line_power_statistics.json`; the UI displays recent rows with aggregate facts. Older aggregate-only data is not fabricated into individual incidents.

## Debug logging

The optional `switch.dh_pve_agent_ups_debug` records raw NUT observations every 2 seconds, defaults OFF, and expires after 72 hours including across restarts. Logs rotate at 10 MiB with five backups. It does not change shutdown guards.


## Native NUT SECONDARY (shared UPS)

A host configured externally as a NUT SECONDARY uses the native MONITOR endpoint for read-only telemetry (when the agent uses its default local endpoint). Explicit remote endpoints remain authoritative; mismatches or ambiguous MONITOR entries do not establish protection readiness. Readiness requires available telemetry, active local upsmon, matching SECONDARY role/target, valid local shutdown command and power settings, and evidence of its existing authenticated connection via NUT client listing and local sockets. No extra LOGIN, local NUT server/driver, POWERDOWNFLAG or HOSTSYNC budget is required for a SECONDARY. Its local shutdown budget remains informational. Native upsmon handles shutdown; only the PRIMARY may own Trigger Policy, send FSD, run tests, or control the beeper. Local read-only refresh and debug logging remain available. Restart and update checks use the native SECONDARY MONITOR target(s) even without a persisted UPS scan selection and withdraw readiness while endpoint evidence is being refreshed. No NUT configuration or service is modified by these diagnostics.
