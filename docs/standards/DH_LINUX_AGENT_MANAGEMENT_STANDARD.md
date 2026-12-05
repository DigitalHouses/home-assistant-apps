# DigitalHouses Linux Agent Management Standard

**Status: MANDATORY**  
**Applies to:** all DigitalHouses Linux/systemd agents, including PVE, PBS and Plex Agents.
**Compliance:** documentation is not implementation. An agent release must satisfy and test this contract before claiming compliance.

This is the normative shared standard for stable installation, automatic updates, CLI commands, native configuration, the root quick reference and Linux host identity in Home Assistant. Product-specific parameters remain defined in each agent's README. Do not introduce a second config database, management daemon or API.

## 0. Stable installation and automatic updates (mandatory)

Each agent must publish one permanent, version-independent bootstrap command for normal installation, update and reinstall, in its README, root quick reference and operator/Ansible documentation. The operator must not supply a version, tag, commit or source ref. The bootstrap automatically resolves the newest published stable GitHub Release for the specific canonical product ID, using semantic version ordering and pagination, excluding drafts, prereleases, unrelated products and tags without a published release. Repository-wide GitHub `latest` is not a product-specific resolver. Fail closed if a stable release cannot be resolved or verified; never fall back to installing an unpinned branch. A version-independent bootstrap may be fetched from a maintained permanent URL; it is only a release resolver/launcher, not the source of the installed agent. Resolve the selected tag to its immutable commit, verify the product VERSION and tag agreement, then execute that release's installer. Retain the version, tag and commit as build metadata. Explicit version/ref selection is reserved for documented development, diagnostics, recovery or reproducible test workflows, not normal installation instructions. See [Canonical Release Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md).

The bootstrap passes through native installer arguments, unattended configuration and protected secret input. Installation/update/reinstallation preserve existing configuration, telemetry identity and product data; do not erase disks or unrelated state. Use the existing restart safety, validation, transactional update and rollback mechanisms where applicable. No additional updater daemon or paid CI is required.

`auto-update` defaults to **ON** when no stored preference exists. Preserve an explicit persisted OFF (and ON) across upgrades and reinstalls. The existing CLI and MQTT controls share one preference. Automatic updates install stable releases only and respect product-specific safety gates, configuration and telemetry authorization. Unattended background updates are not fresh consent and must not silently activate telemetry, stop a previously functioning protective runtime due to missing new consent, or force a restart during an unsafe state. Manual and automatic mechanisms use the same stable-release eligibility rules. A failed resolution/update must be reported truthfully.

## 0.1. Unified update transaction (mandatory)

`install.sh`, CLI `update`, automatic updates and Home Assistant update controls are entry points to **one product-owned update mechanism**. The permanent `install.sh` resolves the stable release internally; no separate public bootstrap command is required. All entry points share the same stable-release eligibility, authorization, safety preflight, lock, transaction and result semantics. Fresh installation may initialize the product without an existing backup; update/reinstall of an existing installation must use the same protected transaction. Do not bypass rollback by invoking a destructive installer directly. `update` reports `UP_TO_DATE <version>` when current; an explicit reinstall may repair the same stable version. Do not downgrade or rewrite existing tags.

Required order for an existing installation:

1. Resolve and verify the target stable release, immutable source and version agreement. Obtain the product's update lock and revalidate current state before committing any operation.
2. Check telemetry policy authorization for the target. For a manual interactive request lacking acceptance, disclose the applicable terms and ask Y/N before starting a background worker or replacing anything. Y/y accepts; refusal or EOF leaves existing configuration and runtime intact. Existing authorization is reused without repeated prompts. Explicit unattended installation/migration follows the disclosed authorization contract in Policy 3; automatic updates and non-interactive status never infer consent. Automatic or non-interactive update without required acceptance reports `CONSENT_REQUIRED`, preserves the running old version and waits for explicit acceptance. Do not treat this as a failed installation or repeatedly attempt the same blocked update.
3. Check product-specific safety (including PVE UPS, committed shutdown and active operations). A denied preflight must not stop, restart or otherwise modify the working agent. Report the actionable cause.
4. Stage and validate target configuration and artifacts; prepare a recoverable backup. Backup creation alone is **not** evidence that installation mutated the running product. Track the durable transaction phase before the first live mutation, including prior service state. An interruption before mutation must only discard the unused transaction; do not restore files or restart the agent.
5. Commit the staged installation once, restart/start only the agent where appropriate, verify installed version/commit and actual service health. No restart of monitored infrastructure. Report `UPDATED` only after verification. If a failure occurs after mutation, roll back the affected files and restore the previous service state; verify recovery. Preserve data, unrelated configuration and telemetry identity; do not erase disks. If rollback fails, report that explicitly and prevent repeated automatic mutations until an operator resolves it.

### Retry and API rate-limit contract

Persist target release, last attempt/result, blocking reason and next eligible attempt (where applicable) using existing product update state, not an additional daemon or database. Restarting the agent or recovering a transaction must not clear the failed/blocked target or trigger an immediate automatic retry. In-memory timers alone are insufficient. Consent-required waits for explicit authorization; a failed installation is not retried in a tight loop (at most one automatic attempt per target per normal check interval, unless a relevant blocking condition is explicitly resolved). A new stable version or an explicit manual request may trigger a new attempt, subject to safety and server rate limits. Never turn an unavailable API or stale cached result into `UP_TO_DATE`.

For HTTP 403/429 rate limiting, honor GitHub `Retry-After` or `X-RateLimit-Reset` when present, otherwise use a conservative bounded backoff (at least one hour for rate limiting). Persist the next eligible API access time across agent restarts and share it between entry points; avoid redundant release-list and tag-verification requests. No busy loop or rollback/restart on network errors. Explicit operator requests must not override a known active server rate limit. Report the real reason in CLI/HA update status, without exposing credentials. Normal update checks retain the existing cadence; no extra poller.

### Migration and acceptance

Older installed CLI/updater versions cannot retroactively acquire new behavior. Provide a version-independent manual migration entry point that safely handles the old configuration and does not rely on an old updater to prompt. Do not silently disable legacy PVE/UPS protection or infer Policy 3 acceptance; follow the separate legal and migration gates. Test all entry points, explicit reinstall, preflight denial with unchanged service PID/config, failed post-mutation rollback, restart-resistant retry state, rate limit handling, consent refusal/acceptance, non-interactive input, and successful migration from the prior supported version. Apply per product; PVE is the operational reference after implementation and real acceptance.

## 0.2. Policy 3 consent through the CLI (mandatory target)

For agents migrated to Protocol 2 / Policy 3, where lawful and with a safe product migration, activation requires recorded authorization in the existing native configuration. No legacy activation bypass in the new activation contract; do not confuse authorization with successful heartbeat delivery. An authorized agent continues working when telemetry delivery fails. Follow [Product Telemetry Policy](PRODUCT_TELEMETRY_POLICY.md), including its legal review and protective-runtime migration requirements.

`status` always displays a TELEMETRY section (Protocol/Policy, consent, enabled, activation eligibility) including when stopped. If activation is blocked because acceptance is missing or withdrawn, and a controlling interactive terminal is available, disclose the current terms and ask `Accept telemetry Policy 3? [y/N]:`. Only Y/y grants acceptance. Record it atomically through the same native configuration and validation path as the installer, enable telemetry and safely activate or restart only the agent when permitted by its existing service/restart policy; never silently enable an administratively disabled unit or start an unrelated service. Report the actual resulting service and authorization states. Any other response or EOF preserves the current authorization state. A non-interactive `status` (Ansible, pipes, redirected output or monitoring) never prompts, waits for input, grants consent or modifies state; it reports the blocked state and an actionable instruction. A transient delivery failure must not prompt for consent again. Interactive acceptance, explicit unattended installation acceptance, and saved authorization must follow the same policy; do not infer new consent from a background update.

## 1. CLI

Install the product's executable in `/usr/local/bin/`:

| Product | Absolute CLI path | Root quick reference | Native config |
| --- | --- | --- | --- |
| Plex Agent | `/usr/local/bin/dh-plex-agent` | `/root/dh-plex-agent.txt` | `/etc/digitalhouses_plex_agent/digitalhouses_plex_agent.conf` |
| PVE Agent | `/usr/local/bin/dh-pve-agent` | `/root/dh-pve-agent.txt` | `/etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf` |
| PBS Agent | `/usr/local/bin/dh-pbs-agent` | `/root/dh-pbs-agent.txt` | `/etc/digitalhouses_pbs_agent/digitalhouses_pbs_agent.conf` |

Mandatory subcommands (using the product's full executable path):

- `status`: show installed version and commit, systemd service state/uptime, actual Linux hostname and primary IPv4 (or unknown), configured MQTT host/port, MQTT connected/disconnected state, last successful connection, reconnect interval, publication state, last successful publication/ACK (where known), relevant errors and product-specific status (for example Plex API). Work even when MQTT is offline or service is stopped; clearly distinguish live runtime status from a stale snapshot. Never equate local MQTT queue acceptance with broker acknowledgement.
- `restart`: restart **only** the existing agent systemd unit, not Plex/PVE/VMs or other services.
- `set key=value [key=value ...]`: native, idempotent config management. Support one or multiple key/value pairs.
- `--help` (and `-h`): list all CLI commands and every supported configurable key, validation constraints and the full reference URL.

## 1.1. PVE Agent is the operational CLI reference (mandatory)

**Copy the existing behavior, not an approximate imitation.** For the common
administrative interface, the **current maintained PVE Agent on `main`** is
the authoritative reference. Developers must inspect these sources **before**
designing or modifying the CLI of another Linux Agent:

- [PVE CLI implementation](../../digitalhouses_pve_agent/app/cli.py)
- [PVE CLI executable](../../digitalhouses_pve_agent/bin/dh-pve-agent)
- [PVE README and command reference](../../digitalhouses_pve_agent/README.md)
- [PVE CLI tests](../../digitalhouses_pve_agent/tests/)

Port the PVE presentation and behavior to PBS, Plex and future Linux Agents,
replacing only the product name, command/service/config paths and real
product-specific facts. Common text is shared **verbatim** wherever the action
and meaning are the same. Do not redesign labels, output layout, command
semantics, success/error messages or update formatting simply because another
presentation seems equivalent.

| Common action | Canonical PVE-facing behavior to reproduce |
| --- | --- |
| `status` | Compact, human-readable summary: `DigitalHouses <Product> Agent <installed-version> | commit <commit>` where verified; uppercase section headers; indented, aligned `Key: value` fields; stable order of applicable common sections such as `SYSTEM`, `TELEMETRY` and `MQTT`, followed by the relevant product monitoring blocks; explicitly distinguish LIVE from STALE/UNAVAILABLE. Read existing runtime state rather than triggering expensive probes. |
| `update` | Emit `UP_TO_DATE <installed-version>` if current; otherwise **before** installation emit `UPDATING <installed-version> -> <target-version>` and **only after actual version verification** emit `UPDATED <installed-version>`. Use a version, not the Git tag, as the final result. Preserve stdout flushing and nonzero failure behavior. |
| `restart` | Show `Restarted <product-systemd-unit>` only after a successful agent-only restart. Refuse to misrepresent an inactive agent as restarted. |
| `set` | Print exactly `CHANGED` or `UNCHANGED` with PVE-equivalent atomicity, safety, secret handling and conditional restart. |
| `auto-update on/off/status` | Report `CHANGED ON/OFF`, `UNCHANGED ON/OFF` or `ON/OFF` with the same meanings and persistence rules. |
| `--help` | Match the PVE usage-line structure, absolute binary paths, command explanations, full native config key reference, constraints, protected secret input and documentation link; list genuine product extensions separately. |
| Errors | Prefix user-facing failures with `ERROR:`, use a nonzero exit status, avoid Python exception class names/tracebacks and secret-bearing raw inputs; align the wording of equivalent failure scenarios with PVE. |

### Compact status layout (mandatory target)

Keep uppercase section headings and a single blank line between sections. Display the actual persisted AUTO UPDATE preference (Enabled: YES / NO / UNKNOWN), not an assumed default when the state is invalid. MQTT shows broker, CONNECTED and local connection time when the current publication is broker-acknowledged and error-free. If disconnected, awaiting acknowledgement, failed or unknown, expand the section with available last PUBACK, publication state, retry/timeout where relevant, and actual error. A connected socket is not proof of successful delivery. Preserve internal MQTT diagnostics and use host-local timestamps to seconds for displayed times; do not invent times or conceal errors.

For product-specific hardware passthrough, PVE displays GPU and DISKS as separate sections. Each physical device is the parent; show metrics and passthrough/shared assignment as branches, and the verified VM/LXC ID and name as a child. Distinguish direct disk passthrough from PCI controller passthrough and GPU PCI passthrough from shared DRI. Preserve unresolved/ambiguous owner states; no extra hardware probes, invented owners or stale metrics presented as current. Other agents adopt only applicable common presentation and their own genuine device hierarchy.

The final interactive status section is QUICK REFERENCE as specified in section 3. Use standard --help/-h for complete CLI syntax and keys. Do not advertise a redundant help subcommand.

**Product-specific exceptions are narrow.** PBS replaces PVE's hardware/UPS
sections with real datastore, snapshot, task, sync and capacity information;
Plex replaces them with real media/server facts. Domain-specific CLI commands
(for example PBS `check-update` or `telemetry-delete`) may be added without
changing common commands. Safety gates or runtime distinctions needed by the
product (such as UPS protection on PVE) remain product-owned. Never copy a
hardware probe, privileged action, unsafe assumption, unavailable datum or
secret merely for visual parity.

No new shared runtime library, CLI framework, daemon, configuration store or
product coupling is required. Reuse the proven implementation pattern locally;
each agent continues working independently. Preserve stable public CLI paths,
systemd units and Home Assistant MQTT identities.

**PVE is a moving, reviewed reference:** on every applicable CLI/HA-UI change,
reopen the current source on `main` instead of relying on a remembered
example or an old screenshot. If an existing PVE presentation contradicts
the repository's explicit safety/state contract, fix/resolve that conflict
in the reference and standard before propagating it; do not copy a defect.

## 2. Configuration

The existing INI configuration file remains the **single source of truth**. Direct editing and `set` are equally supported, including for Ansible. Every user-configurable native INI parameter must be manageable with `set`; short aliases are permitted and must map to the same actual INI field. E.g. `mqtt_ip` (or `mqtt_host` for a DNS name) maps to `[mqtt] host`. Document the complete mapping in GitHub.

`set` must validate **all** supplied values and cross-field constraints first, reject an invalid batch without partial writes, and atomically update only intended keys in the existing config while preserving other values, comments, owner and permissions. It must be safe to repeat: print `UNCHANGED` and perform no restart when values are already effective. For real changes, print `CHANGED` and restart the existing systemd agent **once if running**, but do **not** start an inactive agent. On failure print `ERROR`, return a nonzero exit status and do not report success. Configuration operations must not depend on MQTT or a monitored API being available.

Secrets: don't accept password values exposed in process arguments or shell history; provide hidden interactive entry and a safe non-argument automation mechanism (for example stdin). Never print passwords in `status`/`help` or logs. Ansible secret operations must use `no_log: true`.

The installer must support fully unattended provisioning using the already native configuration or installing CLI before configuration and activation; an interactive MQTT prompt must not be the only first-install path. Do not create a third installer-specific settings contract.

## 3. Root quick-reference TXT (mandatory)

Each Linux Agent installs **exactly one product-owned operator quick reference**, in English, as plain text. The canonical repository template is `<product_dir>/dh-<product>-agent.txt`; the installed file is `/root/dh-<product>-agent.txt`. PVE, PBS and Plex use the exact paths listed in section 1. The installer creates or refreshes this file on every successful installation, update or reinstall, using actual verified build metadata (Version, Source and full Commit), never a hard-coded release version or placeholder in the installed header. Interactive CLI status must also recreate or refresh the same file locally, atomically, without GitHub, MQTT or agent restart. Display at the end of successful interactive status:

```text
QUICK REFERENCE
  cat /root/dh-<product>-agent.txt
```

Non-interactive status remains read-only and never writes the file or grants consent. Do not print a success hint if guide creation fails. Preserve the existing telemetry consent safety gate. The operator can delete the guide and recreate it by running interactive status.

Use the following common section names and order. Keep the file compact, copy/paste friendly and CLI-first. Use absolute executable paths for agent commands, as in the existing CLI contract; shorter command names may be used in other operator-facing documentation. Normal operations use the CLI; native Linux commands are reserved for diagnostics.

| Section | Required contents |
| --- | --- |
| Header | DIGITALHOUSES <PRODUCT> AGENT; Version, Source, Commit from installed build. |
| MANAGEMENT | status, restart, update. Full syntax remains available through --help; no separate help command is required. |
| INSTALL / REINSTALL | One permanent version-independent stable installer command; no operator-selected version, tag or SHA. |
| AUTO UPDATE | auto-update status/on/off, default ON (explicit OFF remains preserved). |
| CONFIGURATION | Everyday set examples for MQTT host/port/username/password and log level where supported. Use only genuine configurable keys. Password example invokes hidden interactive entry without a literal value. Examples use documentation-only values, not site IPs or live credentials. |
| TELEMETRY | Applicable actual Protocol/Policy and CLI status command for consent/activation. Do not claim a newer policy before the product implements it. |
| DIAGNOSTICS | systemctl status and journalctl recent/live logs for the agent, plus recent logs for its independent updater. Use real installed unit names. |
| PATHS | Agent installation, native configuration and state paths. |
| DOCUMENTATION | Full product GitHub documentation URL. |

Canonical presentation (PVE example; build header is populated at installation, not copied literally):

```text
DIGITALHOUSES PVE AGENT
======================
Version : <installed version>
Source  : <installed source ref>
Commit  : <installed full commit SHA>

MANAGEMENT
----------
/usr/local/bin/dh-pve-agent status
/usr/local/bin/dh-pve-agent restart
/usr/local/bin/dh-pve-agent update

INSTALL / REINSTALL
-------------------
bash <(curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_pve_agent/install.sh)

AUTO UPDATE
-----------
/usr/local/bin/dh-pve-agent auto-update status
/usr/local/bin/dh-pve-agent auto-update on
/usr/local/bin/dh-pve-agent auto-update off
Default: ON

CONFIGURATION
-------------
/usr/local/bin/dh-pve-agent set mqtt_host=broker.example
/usr/local/bin/dh-pve-agent set mqtt_port=1883
/usr/local/bin/dh-pve-agent set mqtt_username=user
/usr/local/bin/dh-pve-agent set mqtt_password
/usr/local/bin/dh-pve-agent set log_level=info

TELEMETRY
---------
Protocol 2 / Policy 3
/usr/local/bin/dh-pve-agent status

DIAGNOSTICS
-----------
systemctl status digitalhouses_pve_agent --no-pager
journalctl -u digitalhouses_pve_agent -n 100 --no-pager
journalctl -u digitalhouses_pve_agent -f
journalctl -u digitalhouses_pve_agent-update -n 100 --no-pager

PATHS
-----
App:    /opt/digitalhouses/digitalhouses_pve_agent/
Config: /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf
State:  /var/lib/digitalhouses_pve_agent/

DOCUMENTATION
-------------
https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_pve_agent
```

PBS, Plex and future agents follow the same layout, substituting product name, actual executable, unit and paths, permanent installer URL and supported product-specific settings. Do not copy example protocol versions or commands that a product does not implement. Do not add a second long guide, historical release notes, hardware instructions, site-specific IPs, live credentials, commands dumping the native configuration or other secrets, or destructive maintenance examples. Full configuration reference, hardware/UPS instructions, recovery procedures and uninstall documentation belong in the product repository, not the root quick reference.

Migration: stop installing known duplicate product-owned legacy quick-reference files. Remove an existing legacy duplicate only when its ownership is established, after a successful installation/update, as part of the protected update transaction with appropriate rollback. Never remove arbitrary user TXT files. Preserve useful technical content in the product's GitHub documentation before retiring the duplicate. Update the displayed Guide path, README, installer, uninstall and backup/rollback contract consistently. Do not change runtime behavior or MQTT contracts to implement a documentation layout.

## 4. Host identity in MQTT Discovery

Every agent must expose the actual **Linux machine hosting that agent** as two diagnostic sensors in its **existing MQTT Discovery device**:

- Plex: `sensor.dh_plex_agent_hostname`, `sensor.dh_plex_agent_ip`.
- PVE: `sensor.dh_pve_agent_hostname`, `sensor.dh_pve_agent_ip`.
- Future agents: their established entity prefix plus `_hostname` and `_ip`.

Hostname comes from Linux, not the UI device name. IP is the Linux machine's primary applicable IPv4, preferably the local source address of the route to the MQTT broker. In a VM it must be the **VM IP**, not Proxmox's or the broker's address. If unavailable/ambiguous, report unknown/unavailable rather than guess. Refresh at startup, after MQTT reconnect and upon detected network-address change. Add the same values to local CLI `status`. Keep stable existing MQTT topics, HA device identifiers and unique IDs; do not create a second device or rename existing entities. These diagnostic values should not be recorded in Recorder by default.

## 5. Mandatory release acceptance

Before marking an agent compliant, test and document:

1. `status`, `restart`, `--help` with MQTT online/offline and service running/stopped; `status` does not misrepresent stale state.
2. Every native configurable key is supported by `set`; single/batch changes, input validation, atomic rollback on invalid input, idempotence, secret handling, exactly one restart for changed/running service, none for stopped/unchanged service.
3. Direct native configuration edits and unattended Ansible bootstrap; settings survive service/host restarts.
4. Exactly one compact English installed `/root/dh-<product>-agent.txt`, correct verified build metadata, canonical section order, fully qualified commands, permanent stable install command, no secrets/config dump or site-specific values, correct documentation link; verify refresh on update/reinstall and interactive status, read-only non-interactive status, and safe retirement of owned duplicate guides with rollback.
5. Correct host Linux hostname/IP diagnostic sensors, no new HA device identity, and accurate updates after IP changes and MQTT reconnect.
6. PVE-parity CLI **golden-output tests** for the applicable `status`,
   `update` (up-to-date, new version, completed, failed/rollback),
   `restart`, `set`, `auto-update`, `--help` and `ERROR:` paths. Compare
   the emitted section structure, field alignment, labels, message tokens,
   version pair and exit status to the current PVE reference under equivalent
   fixture states. Replace only product names/paths and real domain fields;
   explicitly document genuine exceptions.
7. Verify version-independent bootstrap selection (multiple products, semantic ordering, pagination, draft/prerelease exclusion, no eligible release and resolution failure); verify default ON and persistence of explicit OFF; test interactive Y/y, rejection/EOF, non-interactive read-only status, blocked activation, safe migration and continued authorized operation during delivery failure.
8. No misleading live/stale values, invented installed versions, false
   success after a worker exits without installing, changed semantics,
   or additional dependencies solely to imitate a CLI layout.

**Adoption is per product.** This standard establishes the required target;
its publication does not by itself mean PBS/Plex CLI output is already
equivalent to PVE, and does not silently fail unchanged products in CI.
Add product-specific tests and complete the actual port in each product's
focused implementation and release.

**Separate policy:** an agent's MQTT failure mode (`MQTT_PAUSED` etc.) is product-specific and is **not** imposed on all agents by this management standard.
