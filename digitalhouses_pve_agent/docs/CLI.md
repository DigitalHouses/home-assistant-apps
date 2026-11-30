# Installation, CLI and operational management

[Back to overview](../README.md)

## Ansible deployment

Unattended installation was designed specifically for Ansible-managed deployments.
Use a pinned published release, protected credentials, and explicit acceptance of the telemetry policy. The following is a minimal example task sequence for an intentional install; it is not a complete idempotent fleet role. Supply the variables using Ansible Vault or another protected secret store. Never print passwords in task logs or pass them as arguments.

```yaml
- hosts: proxmox
  become: true
  vars:
    pve_agent_tag: digitalhouses_pve_agent-v0.5.109
  tasks:
    - name: Download the pinned PVE Agent installer
      ansible.builtin.get_url:
        url: "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/{{ pve_agent_tag }}/digitalhouses_pve_agent/install.sh"
        dest: /root/dh-pve-agent-install.sh
        mode: "0700"

    - name: Install PVE Agent (accepts disclosed telemetry policy)
      ansible.builtin.command:
        argv:
          - bash
          - /root/dh-pve-agent-install.sh
          - --non-interactive
          - --set
          - "mqtt_ip={{ mqtt_host }}"
          - --set
          - "mqtt_port=1883"
          - --set
          - "mqtt_username={{ mqtt_username }}"
          - --mqtt-password-stdin
        stdin: "{{ mqtt_password }}"
      environment:
        DIGITALHOUSES_SOURCE_REF: "{{ pve_agent_tag }}"
      no_log: true

    - name: Inspect local agent status
      ansible.builtin.command: dh-pve-agent status
      changed_when: false
```

Use an explicit install/update decision in the orchestration role. Do not rerun installation on every monitoring pass. Existing installations without Policy 3 acceptance require an explicitly initiated migration; background updates do not infer acceptance and abort before changing the host.

## Native CLI and unattended installation

The agent implements the [DigitalHouses Linux Agent Management Standard](../../docs/standards/DH_LINUX_AGENT_MANAGEMENT_STANDARD.md). The DH Sync 0.6.0 source contract publishes retained QoS 1 product identity without Dashboard placement on every successful MQTT connect/reconnect; dashboard resources are updated independently by DH Sync.

Root/admin commands after installing a release that includes the feature:

```bash
/usr/local/bin/dh-pve-agent status
/usr/local/bin/dh-pve-agent restart
/usr/local/bin/dh-pve-agent update
/usr/local/bin/dh-pve-agent set mqtt_ip=192.168.11.242 mqtt_port=1883
/usr/local/bin/dh-pve-agent set mqtt_password  # hidden terminal prompt
/usr/local/bin/dh-pve-agent --help
cat /root/dh-pve-agent.txt
```

UPS installation rule (v0.5.88): NUT may be disconnected or not yet configured. The installer and HA update runner print a warning and proceed, so the installed agent can report the unavailable UPS. A live unsafe UPS status (battery, low-battery, FSD or discharging), an already committed shutdown, and invalid shutdown evidence still block installation. The manual `dh-pve-agent restart` command continues to deny restarts when NUT status cannot be verified. This is an explicit availability tradeoff during installation; do not use the installer during a suspected power outage.

The update command uses GitHub Releases and the already-shipped independent update service. It does not depend on MQTT and waits for installation verification/rollback; when up to date it prints UP_TO_DATE.

During installation/update, if the selected UPS is served by local NUT, the installer binds the Agent's NUT connection to 127.0.0.1:3493. On a verified NUT netserver host, exactly one obsolete same-subnet LAN LISTEN entry may be corrected using the current vmbr0 IPv4, with a NUT config backup and safety validation before/after restart. Remote-only NUT and nonstandard binding arrangements are unchanged. The long-running Agent never edits NUT configuration.

The offline dh-pve-agent status GPU and DISKS sections include verified passthrough ownership, using existing topology only. A PCI-passed GPU displays the PCI BDF and owning VMID instead of an unavailable temperature; a guest SMART disk behind a passed SATA controller shows the controller PCI BDF and VMID when uniquely resolved. A physical block disk explicitly mapped to a VM using /dev/disk/by-id shows that disk path and VMID (when its host device path matches). Ambiguous storage-controller ownership never results in an invented PCI address. All changes are local diagnostic presentation only; no new MQTT sensors, polling or configuration writes.

The root-only dh-pve-agent status UPS section now prints configured local NUT endpoint, the selected SNMP transport address/version (only from /etc/nut/ups.conf; never credentials), live UPS manufacturer/model when reported, raw status tokens, battery runtime in minutes and load percentage. It uses the existing cached UPS sample and file reads only: no new NUT/MQTT/SNMP calls in CLI; on failure it shows connection details but does not fake current hardware values.

The CLI reads the single existing INI at `/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf`. Batch updates validate the entire effective config, preserve unrelated settings and metadata, and restart an active agent at most once. UPS safety denies unsafe restarts. The password value must not appear in process arguments. To send it from automation, use `mqtt_password=-` with redirected stdin and Ansible `no_log: true`.

`install.sh` accepts `--non-interactive`, repeated `--set key=value`, and `--mqtt-password-stdin` / `--ups-command-password-stdin` to read secret lines. It also supports an already provisioned native INI with no extra installer-specific schema. For example (secrets supplied by protected stdin, not an argument):

```bash
./install.sh --non-interactive --set mqtt_ip=192.168.11.242 \
  --set mqtt_port=1883 --set mqtt_username=mqttuser --mqtt-password-stdin
```

The UPS battery-test and beeper controls use bounded native NUT protocol messages, not upscmd -p arguments, to avoid exposing the NUT command password via the process list. Only previously allowed actions remain available.

The installed `/root/dh-pve-agent.txt` guide is mode `0600` and is recreated by interactive status; non-interactive status remains read-only. The existing MQTT Discovery device adds `sensor.dh_pve_agent_hostname` and `sensor.dh_pve_agent_ip` without renaming existing entities. If MQTT is unavailable, local PVE collectors and UPS/NUT protection continue; Paho retries every 60 seconds, with a 5-second connection timeout. Local `status` uses an atomic volatile snapshot under `/run/digitalhouses_pve_agent`, never launches QGA/SMART reads, and visibly marks unavailable or stale values. An agent release is not ready until live Proxmox/NUT acceptance checks pass.

[Changelog](../CHANGELOG.md) · [Engineering docs](../../docs/digitalhouses_pve_agent/)

The canonical product and runtime identity is **DigitalHouses PVE Agent** / `digitalhouses_pve_agent`: systemd service `digitalhouses_pve_agent.service`, filesystem roots under `/opt/digitalhouses/digitalhouses_pve_agent`, `/etc/digitalhouses_pve_agent` and `/var/lib/digitalhouses_pve_agent`, MQTT base `DigitalHouses/Global/digitalhouses_pve_agent/<instance>`, and Home Assistant entity prefix `dh_pve_agent_*`. Version 0.5.30 performs the corrected one-time controlled migration from the former `dh_pve_app` / `dh_app_pve_*` runtime, including deterministic cleanup of retained data owned by the legacy MQTT instance namespace.

Current source version: `VERSION` is `0.5.109`.
Proxmox VE 9.0 RRD key prefixes for node/VM/storage are supported alongside the PVE 8 prefixes (see changelog 0.5.94). A physical PVE 9.2 installation still needs live acceptance testing.
See [GMKtec K15 and PVE 8/9 acceptance checklist](GMKTEC_K15_PVE8_PVE9.md) for exact DMI/EC read-only handling, regression requirements, and the remaining live-host verification.
DH Sync 0.6.0 uses the existing instance-qualified retained MQTT `/sync` topic to identify the product and GitHub source only. Dashboard placement, order and access are controlled by DH Sync YAML; see [PVE Agent resources](DH_SYNC_COMPATIBILITY.md) and the [developer standard](../../docs/standards/DH_SYNC_DEVELOPER_STANDARD.md).
Agent CPU self-monitoring (v0.5.106): the existing Home Assistant sensor.dh_pve_agent_process_cpu_usage measures the complete dedicated systemd cgroup v2, including child processes, independently of host CPU usage. 100% means one entire CPU core; if the service counter is unavailable the measurement is unknown, not a process-only substitute. The MQTT entity ID is unchanged; measurement_scope identifies the new source. binary_sensor.dh_pve_agent_cpu_overload has device_class: problem and becomes ON after strictly above 80% for 300 seconds, then OFF after strictly below 40% for 120 seconds. The condition is part of the existing PVE Problems aggregate. Measurement is performed every 10 seconds in the existing main loop (including while MQTT is disconnected), without new subprocesses. The guided UPS setup inspection runs at startup, at most once per 120 seconds after completion, or following an explicit setup action/driver change; normal UPS safety polling is unchanged. The local dh-pve-agent status reports the latest usage and overload state. MQTT connectivity remains necessary for Home Assistant to receive fresh readings.


Host CPU breakdown (v0.5.107): six CPU time shares are calculated from the existing aggregate /proc/stat sample every 10 seconds and published together using the existing NORMAL (15 min) / DETAIL (5 min) CPU averaging windows. User excludes guest and guest_nice; IRQ includes softirq. Steal is included in total host time but not assigned to any of the six shares, so a nested host may show a gap below 100%. Invalid deltas produce unknown, not zero. The canonical Recorder package and two native 24-hour statistics graphs provide history; the existing host and service CPU usage sensors are unchanged.

UPS Debug logging: `switch.dh_pve_agent_ups_debug` (MQTT Discovery, default OFF)
records raw NUT observations every 2 seconds when enabled. It disables itself
72 hours after switching ON, including across agent/PVE restarts and without
HA/MQTT connectivity. The append-only JSON Lines trace is stored in
`/var/lib/digitalhouses_pve_agent/dh_ups_debug.log`, with five 10 MiB
rotated backups (approximately 60 MiB maximum). It records the initiating
values before a software FSD attempt, but never changes the NUT primary or
software shutdown guards. The user can switch it OFF at any time in HA.


VM USB passthrough configuration is resolved by the same read-only native Proxmox helper as PCI: `PVE::JSONSchema` and `PVE::QemuServer::USB`, including USB Resource Mapping. USB physical inventory stays sysfs-based; exact USB ports are assigned first, and ambiguous VID:PID matches remain unassigned until they can be identified without guessing. Errors are exposed as `usb_inventory_errors` and previous confirmed mappings are retained. No additional timer or MQTT entity identities.

PCI passthrough inventory uses the read-only bundled `bin/pve-pci-inventory` helper, invoking Proxmox's native Perl APIs at STATIC topology refresh / targeted VM rescan only. The helper resolves all functions of a PCI slot and unambiguous PCI Resource Mappings without parsing VM `hostpci` strings in Python. Ambiguous mapping alternatives and Proxmox API failures are logged and retained in the topology payload as `pci_inventory_errors`; previous disk/PCI identities are preserved rather than falsely deleted. PVE 8.4 validated; PVE 9 requires a live smoke test before declaring verified compatibility.

## Installation / update

Production install/update is release-tag only. Version 0.5.30 is the corrected controlled runtime-identity migration release: an existing `dh_pve_app.service` installation is stopped, its config/state are copied to canonical paths, retained messages owned by the exact legacy `<topic_prefix>/<instance>/#` namespace plus known legacy Discovery topics are tombstoned, the old default MQTT base is rewritten to the canonical base, the new service is validated and started, and only then are the legacy service/paths removed. Non-retained traffic, foreign instances and the canonical MQTT namespace are not targeted. If MQTT cleanup fails, canonical startup is aborted and the previous legacy service is restored; if canonical startup itself fails, the installer also restores the previous legacy service.

For the canonical runtime, install/update/reinstall never clears the current canonical MQTT namespace. Canonical retained MQTT cleanup is owned exclusively by the supported uninstaller.

```bash
TAG=digitalhouses_pve_agent-v0.5.109
DIGITALHOUSES_SOURCE_REF="$TAG" \
  bash <(curl -fsSL "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/$TAG/digitalhouses_pve_agent/install.sh")
```

The installer verifies that the tag is canonical and that `digitalhouses_pve_agent-v<version>` exactly matches the source `VERSION`. `BUILD_INFO` stores both the canonical release tag and the resolved full commit SHA.

Branch or arbitrary-SHA deployment is not a production path. It is available only through an explicit development/recovery override:

```bash
REF=<branch-or-full-sha>
DIGITALHOUSES_INSTALL_MODE=development \
DIGITALHOUSES_SOURCE_REF="$REF" \
  bash <(curl -fsSL "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/$REF/digitalhouses_pve_agent/install.sh")
```

On first install, the installer asks for Policy 3 acceptance before system changes, validates the MQTT port, collects host/port/username/password interactively, shows a password-safe summary and writes the configuration only after explicit `y/yes` confirmation.

After deployment verify the installed version/tag/SHA, `digitalhouses_pve_agent.service`, MQTT availability, canonical Home Assistant entities and UPS preflight before any UPS shutdown commissioning.

## Installed operational guide

After a successful install/update, the installer writes a short operational
reference to:

```text
/root/digitalhouses_pve_agent.txt
```

The canonical guide is stored in the repository as
`digitalhouses_pve_agent/digitalhouses_pve_agent.txt`. The installed copy is regenerated on every
successful update and is prefixed with the actual installed `version`,
`source` and `commit`.

The guide contains the normal install/update commands, service/log/config
commands, read-only UPS preflight, important paths and supported uninstall
commands. Supported uninstall removes the root guide after successful MQTT
cleanup so a stale reference is not left behind.

## Supported uninstall

The installer deploys an executable supported uninstaller at:

```bash
/opt/digitalhouses/digitalhouses_pve_agent/uninstall.sh
```

A normal uninstall records the service state and stops the service gracefully, then runs MQTT cleanup while the installed Python environment and source are still present. Only after cleanup succeeds does it disable/remove the unit and App runtime. The cleanup removes every retained topic owned by the exact canonical `DigitalHouses/Global/digitalhouses_pve_agent/<instance_id>/#` namespace and tombstones canonical plus known legacy PVE/UPS MQTT Discovery identities. It preserves:

- `/etc/digitalhouses_pve_agent/`;
- `/var/lib/digitalhouses_pve_agent/`.

This keeps configuration, identity and persistent state available for a later reinstall.

Full removal is explicit:

```bash
/opt/digitalhouses/digitalhouses_pve_agent/uninstall.sh --purge
```

`uninstall.sh --purge` performs the same MQTT cleanup first, then additionally deletes `/etc/digitalhouses_pve_agent/` and `/var/lib/digitalhouses_pve_agent/`. The product telemetry identity file in its separate existing directory is retained even on purge; privacy requests are handled separately.

If MQTT cleanup fails, uninstall aborts with a non-zero status and does not remove the unit, App files, configuration or state. If `digitalhouses_pve_agent.service` was active before uninstall, it is started again.

Uninstall does not modify NUT configuration/services, does not issue FSD or UPS output/load commands, does not remove shared OS dependencies, and does not modify Home Assistant or the MQTT broker.

## Product telemetry

DH Lib Telemetry 1.1.0 implements Protocol 2 / Policy 3. Read the [Product Telemetry Policy](../../docs/standards/PRODUCT_TELEMETRY_POLICY.md) before installing. A fresh interactive install asks for acceptance `[y/N]`; only Y/y proceeds. Explicit `--non-interactive` accepts the disclosed terms for a new installation or an explicitly initiated migration and sets:

```ini
[telemetry]
enabled = true
```

The existing INI remains the only configuration store. An installer-managed comment records Policy 3 acceptance; do not create or edit that comment manually. Refusal aborts before package, configuration or service changes. Policy 3 acceptance is mandatory for activation of this version. The old legacy-runtime exception is removed. The automatic updater never infers consent: without existing Policy 3 acceptance it aborts before changing the host or stopping the currently installed service. To migrate, explicitly run the installer interactively and answer Y, or use `--non-interactive` after reviewing the policy. Existing NUT protection is not reconfigured by this gate. CLI `dh-pve-agent status` displays TELEMETRY consent, enabled state and activation eligibility. Withdrawal via `dh-pve-agent set telemetry_enabled=false` stops the agent after the existing UPS safety guard permits it; the user must arrange alternative protection where needed.

Only canonical releases with valid authorization report. The product-specific ID and credential are derived locally using `/etc/machine-id`; the raw machine ID never leaves the host. The six protocol fields are schema, telemetry_policy_version, product, version, generated_id and file_id. The existing `/var/lib/digitalhouses/digitalhouses_pve_agent/telemetry.json` is reconciled only after HTTP 204 using its existing credential; authenticated migration preserves DH Stats history. No reset/deletion command is provided. Privacy/erasure requests remain separate under the policy.

The existing isolated worker performs best-effort startup reporting, then every 24 hours after success, or retries after one hour. Telemetry failure (including invalid identity, network or server failure) cannot stop the worker's owning runtime. The pre-existing Linux host identity requirement for MQTT and other monitoring is independent of telemetry; the installer does not create or repair machine-id. Development/recovery SHA builds do not report production telemetry.

The two pinned libraries and exact commits are documented in [LIBRARIES.md](../LIBRARIES.md).


## Agent status cards (UI v3)

The Russian Dashboard uses four independent Mushroom status cards:
**Problems**, **Updates**, **Refresh**, and **Restart**. The first card
remains visible and lists numbered PVE and UPS/NUT problems with suggested
actions, including an offline/unavailable agent. The other three cards are
conditionally visible only while their task is active (or, for Updates,
while a newer stable release is available). Existing control chips remain
separate, with confirmation on Update and Restart.

The [drop-in cards fragment](../examples/dh_pve_agent_status_cards_ru.yaml)
contains the five sibling items (four status cards and the controls).
The [standalone card](../examples/dh_pve_agent_card_ru.yaml) wraps those items
in a vertical stack; the [full Russian Dashboard](../examples/dh_pve_agent_dashboard_ru.yaml)
contains the exact same cards under its first section.

Only existing MQTT entities are used: the operation state, `started_at`,
stable versions, shutdown readiness, UPS state, and PVE problems. No extra
MQTT traffic, JS polling, `button-card`, timers, or release publication
date. Relative timestamps use HA's native `time_since()` template,
which refreshes approximately once per minute (not every second). A short
MQTT availability gap during Restart can momentarily hide its conditional
status; Problems then indicates the agent is offline. No operation is
reported as successful until the agent confirms completion.

The app-side operation contract still publishes a five-second success
result and persists errors for Problems to display; update and restart
safety preflights are unchanged.

## Update from Home Assistant

The PVE Agent exposes two non-retained MQTT commands in the existing DH PVE device:

- `button.dh_pve_agent_check_updates` checks GitHub Releases on demand.
- `button.dh_pve_agent_update` installs a verified newer, stable, published PVE Agent release.
- `binary_sensor.dh_pve_agent_update_available` is ON/OFF/unknown.
- `sensor.dh_pve_agent_latest_version` shows the latest release version (unknown if GitHub is unreachable).
- `sensor.dh_pve_agent_update_status` shows checking, queued, downloading, installing, verifying, rolling_back, idle, completed or error; details include the last error, check time, and separate historical `installation_status`/`installation_error`. After a fresh successful check, `idle` and `update_available=off` mean the installed version is current: a previous installation's `completed` must not override the latest check.

A release check runs at startup and every 24 hours, in a background thread. Automatic installation is disabled by default and can be enabled with `dh-pve-agent auto-update on` or `switch.dh_pve_agent_auto_update` in the existing PVE MQTT device. Both controls use one persistent preference at `/var/lib/digitalhouses_pve_agent/auto_update.json` (no restart, no new timer). An OFF-to-ON transition immediately starts a new GitHub Release check, or uses an already in-flight check; a newly verified release is installed through the existing UPS-gated updater. `dh-pve-agent auto-update off` disables it; `dh-pve-agent auto-update status` reports ON/OFF. A successful new release check can trigger exactly one automatic installation attempt through the existing updater and UPS preflight. A denied or failed attempt is not repeated in a tight loop. Manual check/update controls remain unchanged; other PVE agent operations keep priority. When auto-update is OFF, no automatic installation occurs; unrelated monorepo products, prereleases, drafts, tags without published GitHub Releases, branches and arbitrary commits are never offered.

Updates are carried out by a separate `digitalhouses_pve_agent-update.service` unit. Its small independent runner lives in `/usr/local/libexec`, outside the source tree being replaced. Before installation it verifies the Release and live NUT/UPS power, then copies the old agent runtime, configuration and units into `/var/lib/digitalhouses_pve_agent/update-backup`. A failed install/startup restores the previous installation. An interrupted transaction is recovered by the separate
`digitalhouses_pve_agent-update-recover.service`, required and started
before the protected agent service, without relaxing its filesystem sandbox. The last backup is retained for recovery. The updater never shuts down or restarts PVE, VMs, containers or NUT. It necessarily restarts **the agent process**, briefly interrupting monitoring and application-owned UPS logic.

A live unsafe UPS state blocks installation. The current installer/update runner may warn and proceed when NUT is unavailable or not configured; manual restart is stricter. Do not perform maintenance during a suspected power outage. HA confirmation is provided in the administrative dashboard example, not in MQTT itself: protect the installation MQTT topic using broker ACLs and restrict HA dashboard access. Commands with MQTT retain are rejected. A second installation request cannot run concurrently.

This mechanism is intentionally scoped to the Linux agent and does not replace the Home Assistant App update model. See the repository Release Policy for immutable source tags, version identity and exact-source provenance.

## Restart Agent

The diagnostic MQTT button `button.dh_pve_agent_restart_agent` restarts only the agent via controlled exit code 75 and systemd Restart=on-failure. It never restarts PVE, guests or NUT. Retained commands are rejected; unsafe/unknown UPS state or a committed shutdown denies restart. Use the administrative HA confirmation.

## Read-only preflight

A non-destructive UPS/NUT/PVE safety report is available without MQTT:

```bash
python -m app.main \
  --config /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf \
  --state-dir /var/lib/digitalhouses_pve_agent \
  --ups-policy-preflight
```

Preflight checks the selected UPS, NUT services/PRIMARY path, native Low Battery safety, fixed helper ownership/mode and relevant shutdown facts. It does not trigger FSD or modify `/etc/nut`.

## Safety boundary

Routine CI/deploy validation is non-destructive. It must not casually perform:

- live FSD;
- UPS output/load off;
- mains unplug tests;
- deep-discharge testing;
- Home Assistant initiated host shutdown.

Live shutdown commissioning is a separate reviewed gate after code, configuration, runtime budget and topology are validated.

