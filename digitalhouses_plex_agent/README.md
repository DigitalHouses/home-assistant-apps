# DigitalHouses Plex Agent


[![CI](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml/badge.svg)](https://github.com/DigitalHouses/home-assistant-apps/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Type: Linux agent](https://img.shields.io/badge/type-Linux%20agent-555555.svg)

**Required operational UI/CLI target:** reuse the actual maintained
[PVE Agent CLI and UI](../digitalhouses_pve_agent/README.md), including
applicable commands, **exact** user-visible messages, status structure,
version transition and HA card layout/text—not an independently designed
lookalike. PBS/Plex-specific monitoring, permissions and safety behavior
remain independent. Standards:
[Linux Agent Management](../docs/standards/DH_LINUX_AGENT_MANAGEMENT_STANDARD.md) ·
[Unified Product Status Card](../docs/standards/UNIFIED_PRODUCT_STATUS_CARD_STANDARD.md).
**This is a requirement for focused alignment; this documentation change
does not claim current CLI/HA implementations have full PVE parity.**

Native Linux agent for Plex Media Server workload, playback, transcoding and library observability in Home Assistant through MQTT Discovery.

DH Sync 0.6.0 discovers Plex Agent by retained MQTT identity; panel layout is managed exclusively by DH Sync YAML. Version **0.8.19** adds non-interactive provisioning and orders Plex after PVE/UPS. Version **0.8.18** adds DH Sync Discovery v1 retained MQTT source metadata. Version **0.8.17** introduces native CLI update, Debian 13 virtualenv recovery and self-process CPU overload diagnostics. Version **0.8.16** adds a compact media server hostname/IP Mushroom card to the Plex Dashboard. Version 0.8.15 makes System/Media storage bars compact like the PVE Agent dashboard. Version 0.8.14 shows the real Plex playback mode in a full-width Work card, alongside separate video/audio transcoding cards. Version 0.8.13 splits video and audio playback transcoding into two independent Mushroom cards while Work remains generic. Version 0.8.12 corrects the Plex Work dashboard tile using Plex API sessions and moves storage progress bars below their labels. Version 0.8.11 adds persistent, acknowledged Discovery lifecycle reconciliation and online recovery every 1800 seconds. Version 0.8.10 adds the VM system volume to the library storage progress bars and hides obsolete unavailable capacity entities. Version 0.8.9 fixes library storage visibility for restricted media folders without expanding agent permissions. Version 0.8.8 distinguishes background loudnorm audio analysis from playback transcoding and shows active scanners/audio analysis in one compact Mushroom card. Version 0.8.7 adds media-library filesystem capacity monitoring and progress bars. Version 0.8.6 introduced the native root/admin CLI, Linux host diagnostics and an event-blocked `MQTT_PAUSED` failure mode. It follows the [DigitalHouses Linux Agent Management Standard](../docs/standards/DH_LINUX_AGENT_MANAGEMENT_STANDARD.md); live VM acceptance and release publication remain separate release checks.

[Install / update](#install--update) · [Changelog](CHANGELOG.md) · [Engineering docs](../docs/digitalhouses_plex_agent/) · [Issues](https://github.com/DigitalHouses/home-assistant-apps/issues)

The public product name, repository directory, release identifier, installed Linux runtime, MQTT identity, telemetry product and Home Assistant entity namespace are **DigitalHouses Plex Agent** / `digitalhouses_plex_agent`. Version `0.7.0` completed the canonical identity migration that began with the Linux runtime cutover in `0.6.0`; `0.7.1` fixes the first-update installer path for that migration.

## Purpose

The agent answers two related questions:

> What was Plex doing when CPU temperature, VM/LXC CPU, GPU/video load, storage temperature, or thermal throttling changed?

> What content is Plex actually playing, on which client, and is it Direct Play, Direct Stream, or Transcode?

It runs beside Plex in the same VM, LXC, or Debian/Ubuntu Linux host. The Linux collector inspects local Plex processes; the local Plex API collector reads playback sessions and library counters. No Proxmox API or Plex account credentials are required.

## Discovery lifecycle (0.8.11)

The agent stores successfully acknowledged Device Discovery components and owned state topic references in `/var/lib/digitalhouses_plex_agent/discovery_manifest.json` using atomic StateStore writes. After a successful Plex library inventory and mount observation, startup, HA birth and MQTT reconnect synchronize one authoritative payload before monitoring states. Removed components first receive exact platform-only tombstones alongside all current components, then a clean final payload. API outages and unconfirmed inventories preserve the stored manifest; an invalid manifest pauses reconciliation and cleanup until repaired.

Discovery alone uses retained QoS1 with a bounded two-second PUBACK wait and one pending receipt reused across reconnects. Failures retry at ten-second intervals. Every 1800 seconds online, the agent republishes Discovery to repair deleted broker configuration. Ordinary metrics remain QoS0 and MQTT_PAUSED still blocks foreground collection while disconnected. Cleanup only clears removed state topics under the agent base plus slash when no remaining component references them; it never wipes MQTT, Discovery or availability. Entity IDs, System / Media storage bars and Audio Analysis are preserved.

## Dashboard

![Plex Monitoring dashboard](images/plex-dashboard.png)

Lovelace example: [plex-dashboard.yaml](examples/lovelace/plex-dashboard.yaml)

### DH Sync 0.6.0 — product source and canonical resources

Plex Agent publishes its identity and GitHub source through the **existing**
MQTT connection with **QoS 1, retain=true** on every successful connect/reconnect:

- Default instance: `DigitalHouses/Global/digitalhouses_plex_agent/sync`
- Additional instance: `DigitalHouses/Global/digitalhouses_plex_agent/<instance_id>/sync`

The retained payload has exactly six fields: `schema`, `product_id`,
`type`, running `version`, `repository` and `product_path`.
It does **not** specify `dashboard`, `panel`, `view`, order or access rights.
MQTT availability remains separate; going offline does not delete `/sync`.

The canonical Russian [Plex View](dashboards/ru/12_plex.yaml) remains a
standalone Lovelace View with stable `path: dh-plex-agent` and its approved
cards. The [common Recorder Package](packages/common/dh_plex_app_package.yaml)
retains the `dh_app_plex_monitoring_package` key and original entity IDs.
Both resources are versioned in GitHub independently of the agent release;
`examples/` resources are not installed by DH Sync.

**Only DH Sync** owns Dashboard YAML, sidebar access, View placement and
tab ordering. To include this view in a panel, provide DH Sync with
`product_id: digitalhouses_plex_agent` and `path: dh-plex-agent`.
Changing the panel does not require Plex Agent code or MQTT changes.
The view uses Mushroom, `auto-entities`, `button-card` and
`entity-progress-card-template` frontend custom cards.

See [Plex Agent DH Sync 0.6.0 contract](docs/DH_SYNC_COMPATIBILITY.md) and the
[authoritative developer standard](../docs/standards/DH_SYNC_DEVELOPER_STANDARD.md).

### Background processes (0.8.8)

`sensor.dh_plex_agent_background_processes` reports the number of listed Linux background processes; its `processes` attribute includes up to 24 records ordered by PID, with kind, label and filename (no per-process CPU updates). Only scanners and loudnorm audio analysis appear. The card hides at zero. `binary_sensor.dh_plex_agent_audio_analysis_running` carries no attributes. Legacy Transcoder running/count/CPU still include all Plex Transcoder processes; Video/Audio Transcoding sensors remain sourced from Plex API playback sessions.

### Library filesystem capacity (0.8.7)

The «Библиотеки» dashboard uses `auto-entities` and `entity-progress-card-template`
for one system root bar plus one bar per real library mount, grouping Plex API library paths that share it.
`sensor.dh_plex_agent_library_storage_<stablehash>_percent_used` exposes percent,
available/used/total GiB, mountpoint, library names and Plex storage provenance
on the existing device; retained JSON uses `state/library_storage`.
Local `os.statvfs` uses `used=(f_blocks-f_bfree)*f_frsize`,
`available=f_bavail*f_frsize`, `total=used+available`, matching df's user-available
capacity (reserved blocks excluded). No recursive scan or ZFS commands are used.
Collection runs about every 60 seconds, plus library changes, manual refresh and
reconnect, and pauses with MQTT. Failed publications retry the latest snapshot.
Missing paths, changed/unmounted previous mounts, permission errors and zero
capacity show unavailable, never 0% used. Paths resolving only to `/` are
conservatively unavailable to avoid substituting the root disk for a missing
media mount. Mount identity is remembered for the lifetime of the agent. An inaccessible
library subdirectory (EACCES) does not invalidate an otherwise measurable,
mounted dataset; no media-group membership or file access is required.


## Install / update

### First-install setup modes (v0.8.21+)

- **Interactive:** run `install-latest.sh` without installer options in a real terminal.
  If there is no saved MQTT configuration, the installer asks for broker host,
  port, username, password (hidden) and confirmation. Prompts use `/dev/tty`
  when available, or the original interactive standard input as a fallback.
  Prefer `bash <(curl -fsSL URL)` (Bash process substitution), which **preserves
  terminal stdin**. In consoles without `/dev/tty`, `curl URL | bash` cannot
  prompt because stdin is the script pipe and must not be read as answers.
- **Unattended:** passing any `--set key=value` or `--mqtt-password-stdin`
  automatically disables all prompts. Pass `--set mqtt_ip=HOST` for a first
  install; other unspecified keys use defaults or saved native INI settings.
  `--non-interactive` remains supported but is not required with `--set`.
  Missing required host fails clearly without making changes to services.

Existing native INI is reused during upgrades. Secret passwords must use
`--mqtt-password-stdin` with a secure stdin source, not a literal CLI argument.


Root CLI: dh-plex-agent update looks up the newest published stable Plex Agent release and invokes the existing independent systemd updater with transactional backup, startup checks and rollback. It works without MQTT, preserves the existing INI and returns UP_TO_DATE when already current.

Independent agent CPU diagnostics (not the Plex Server CPU metric): sensor.dh_plex_agent_process_cpu_usage shows per-core-normalized agent CPU utilization; binary_sensor.dh_plex_agent_cpu_overload shows a sustained 300-second overload above 80%, clearing only after 120 seconds below 40%; event.dh_plex_agent_cpu_diagnostic publishes live state transitions with QoS1 and without retain. A GPU problem retains precedence over CPU in the existing agent card. The sampler runs locally even while MQTT_PAUSED, without generating historical event replay or a new collector process.

**Recommended: install or update to the latest published stable Plex Agent release.** Users do not need to know the version or tag. The small bootstrap hosted on `main` finds the highest stable **Plex Agent** GitHub Release, excluding other products, drafts and prereleases, then downloads the actual installer from that release's canonical tag. The production installer still validates and records the exact tag and commit; `main` is a bootstrap entry point, **not** a production source ref.

From a root shell **inside the Linux media server**:

```bash
set -o pipefail
bash <(curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_plex_agent/install-latest.sh)
```

From a sudo-capable shell **inside the Linux media server**:

```bash
set -o pipefail
curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_plex_agent/install-latest.sh | sudo bash
```

When working from the **Proxmox root console**, execute the installer **inside the media VM**, not on PVE. For example, VM 2250 is `mediaserver-serzhan` (replace the VM ID for other installations):

```bash
qm guest exec 2250 --timeout 0 -- /bin/bash -lc 'set -o pipefail; curl -fsSL https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/main/digitalhouses_plex_agent/install-latest.sh | bash'
```

The guest must have QEMU Guest Agent, Python 3 and curl for the bootstrap. Unattended `qm guest exec` can now pass `--non-interactive --set mqtt_ip=...` or use a prepared native INI; no terminal is required. The installer preserves existing settings.

**For deliberate rollback or reproducible installs only**, an administrator can still choose a previously published, exact release tag through the original `install.sh` interface. Normal installs do not require it.

**Unattended first install / Ansible (v0.8.19+, automatic mode in 0.8.21):** The installer accepts the same native CLI setting names as `dh-plex-agent set`. It supports `--non-interactive`, repeated `--set key=value` and `--mqtt-password-stdin`. The MQTT password must be streamed via stdin, **never** supplied as a literal CLI argument. Example invocation after fetching the canonical `0.8.22` release installer on the guest:

```bash
DIGITALHOUSES_SOURCE_REF=digitalhouses_plex_agent-v0.8.22 \
  bash ./install.sh --non-interactive \
  --set mqtt_ip=192.0.2.24 --set mqtt_port=1883 \
  --mqtt-password-stdin < /run/secrets/dh_mqtt_password
```

Alternatively, Ansible can provision the native INI at `/etc/digitalhouses_plex_agent/digitalhouses_plex_agent.conf` (root-owned, mode `0600`) using the [example INI](examples/digitalhouses_plex_agent.conf.example) and then install without `--set`. The single native INI remains the source of truth; no second installer-specific settings contract was added. Existing settings and comments survive an update. Validation runs before installation changes services, and the prepared configuration is committed atomically. Tasks carrying credentials must use Ansible `no_log: true`. No interactive MQTT prompt is required in automated deployments, and a missing MQTT host fails before modifying the running agent.

The `install-latest.sh` bootstrap forwards these flags to the selected release installer; for reproducible Ansible provisioning, use an explicit published release tag. Run this installer **inside the Debian Media VM**, not on Proxmox PVE.

Every successful install/update adds `/usr/local/bin/dh-plex-agent` (root/admin executable) and the short `/root/dh-plex-agent.txt` reference. The CLI uses the installed virtualenv and works from any working directory.

The installer records the deployed product version, source tag/ref, and exact resolved commit SHA in:

```text
/opt/digitalhouses/digitalhouses_plex_agent/BUILD_INFO
```

Normal production installation rejects `main`, development branches, temporary refs, and arbitrary SHAs as the source ref. A non-release ref is available only through the explicit `DIGITALHOUSES_ALLOW_NON_RELEASE_REF=1` development/testing override.

Release provenance and publication follow the repository [Release Policy](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md).

## Canonical identity migration

Version `0.6.0` migrated the installed Linux service/filesystem identity from `digitalhouses_plex_monitoring` to `digitalhouses_plex_agent`.

Version `0.7.0` completes the separately deferred Home Assistant/MQTT cutover:

```text
MQTT base:  DigitalHouses/Global/digitalhouses_plex_agent
device ID:  digitalhouses_plex_agent_plex
entities:   sensor.dh_plex_agent_*
            binary_sensor.dh_plex_agent_*
            button.dh_plex_agent_*
```

On the first `0.7.x` canonical-identity update, the installer preserves the pre-migration configuration as a protected migration source, rewrites only the historical default MQTT base to the canonical base, starts the canonical service, and then removes retained data owned by the historical default namespace plus the old Discovery device identity.

If a site deliberately uses a custom MQTT `topic_prefix`, that custom state namespace is not deleted or rewritten. The old Plex Discovery identity is still tombstoned so Home Assistant cannot retain a duplicate legacy device.

The cleanup is idempotent and recorded in canonical persistent state. Historical service/config/state names remain only for migration detection, rollback artifacts, and release history.

## Unified Agent control card

The compact control card is in [`examples/lovelace/plex_agent_card_ru.yaml`](examples/lovelace/plex_agent_card_ru.yaml) and embedded at the top of the [Plex dashboard](examples/lovelace/plex-dashboard.yaml). It follows the production PVE Agent card layout and uses a local **one-second** timer during operations.

The canonical Plex MQTT device exposes `sensor.dh_plex_agent_card` (idle/running/success/error with persisted operation, timestamps, duration and collection freshness), `sensor.dh_plex_agent_latest_version`, `binary_sensor.dh_plex_agent_update_available`, and buttons `refresh`, `check_updates`, `update`, `restart_agent`. No Home Assistant automations, template helpers or second MQTT device are required.

Only published stable GitHub Releases newer than the installed version are eligible for installation; GitHub errors mean **unknown**, not "up-to-date". A non-retained MQTT command is required; retained commands are rejected. A background checker runs outside the media collection loop. Release installation is delegated to a systemd path-activated, root-owned runner outside the application source tree; it validates the Release, takes a protected backup and restores it after install failure. Interrupted updates are recovered before agent startup. Main agent stays unprivileged.

Restart via UI exits with code 75 and relies on `Restart=on-failure`. Both Restart and Install confirm success only after the new process resumes, preserving operation status. The results of user actions show for five seconds; errors persist until another action. Plex Media Server is not restarted.

**Security:** MQTT control topics are administrative endpoints; restrict them to trusted broker clients and protect access to the HA dashboard.

## Local Plex API authentication

On a standard Linux Plex installation the installer detects:

```text
/var/lib/plexmediaserver/Library/Application Support/Plex Media Server/.LocalAdminToken
```

The installer copies the token to a protected service-readable file:

```text
/etc/digitalhouses_plex_agent/plex_local_admin_token
```

The copy is owned by `root:digitalhouses_plex_agent` with mode `0640` and is initially refreshed on install/update. When the local Plex API responds with HTTP 401, the unprivileged agent writes a rate-limited request in its private state directory; a path-activated **root-owned, one-shot systemd helper** validates Plex's current `.LocalAdminToken` against `127.0.0.1:32400/status/sessions` and atomically updates the protected copy if the token changed. On the next sampling cycle (default 10 seconds) the agent reads the updated copy and resumes without restarting Plex or the agent. Refresh requests are throttled to one per minute if authentication continues to fail. If the original token is missing or rejected by Plex, the helper retains the existing copy and the API status stays in error until the next successful request. The main agent cannot read the original Plex token and cannot run arbitrary commands as root; the original token permissions are unchanged. Tokens are never stored in MQTT state, logs, or the repository. Custom token file paths are not automatically synchronized.

The API collector connects by default only to:

```text
http://127.0.0.1:32400
```

Existing 0.1.x configuration files continue to work: the `[plex_api]` section has defaults and does not have to be added manually.

## Configuration

```text
/etc/digitalhouses_plex_agent/digitalhouses_plex_agent.conf
```

Default telemetry/publication and Plex API settings:

```ini
[general]
instance_id = plex
instance_name = DH Plex
poll_interval_seconds = 10
cpu_window_seconds = 60
log_level = info

[telemetry]
enabled = false
cpu_change_threshold = 5
high_load_threshold = 80
high_load_publish_interval_seconds = 60

[plex_api]
enabled = true
base_url = http://127.0.0.1:32400
token_file = /etc/digitalhouses_plex_agent/plex_local_admin_token
timeout_seconds = 3
library_refresh_seconds = 3600
```

### Native CLI

Run as root (or through `sudo`):

```bash
/usr/local/bin/dh-plex-agent status
/usr/local/bin/dh-plex-agent restart
/usr/local/bin/dh-plex-agent help
/usr/local/bin/dh-plex-agent set mqtt_ip=192.0.2.10 mqtt_port=1883
/usr/local/bin/dh-plex-agent set log_level=info
/usr/local/bin/dh-plex-agent set mqtt_password
# Automation: send a single password line over protected stdin:
/usr/local/bin/dh-plex-agent set mqtt_password=- < /root/protected-mqtt-password
```

`status` works with MQTT unavailable and with the service stopped. It shows version/commit, systemd state and uptime, real Linux hostname and route-selected host IPv4, configured broker, MQTT state, last connection/error, publication diagnostics and Plex API status. A runtime snapshot is identified as stale when it cannot be matched to the currently running service; historical `CONNECTED` must not be read as live broker health. Runtime status is written atomically without credentials to `/var/lib/digitalhouses_plex_agent/runtime_status.json` at transitions and a moderate heartbeat cadence. QoS 0 local publication success is **not a broker ACK**; a QoS 1 ACK is reported only when known.

`restart` affects only `digitalhouses_plex_agent.service`. `set` uses the existing INI as the only source, validates the entire batch (including cross-field constraints) before writing, preserves unrelated values/comments and owner/mode, and atomically replaces the file. Effective unchanged values print `UNCHANGED` with no restart. Changed values restart the agent exactly once if running; an inactive agent stays inactive. Failures print `ERROR` and exit nonzero; a failed restart rolls the config back and reports the failure. Direct INI edits remain supported; restart the agent after direct edits to apply them.

Never put passwords in arguments: `mqtt_password=value` is rejected. Bare `mqtt_password` uses hidden interactive input; `mqtt_password=-` reads stdin. Keep secret automation tasks `no_log: true`; never share config output. Values must be single-line; duplicate aliases for the same INI key in one batch are rejected.

All **21** native settings are supported (the host has two aliases):

| CLI key | Native INI key | Default / validation |
| --- | --- | --- |
| `instance_id` | `[general] instance_id` | `plex`; `^[a-z0-9][a-z0-9_]*$`; changing it changes the existing instance namespace |
| `instance_name` | `[general] instance_name` | `DH Plex`; display name |
| `poll_interval` | `[general] poll_interval_seconds` | `10`; 2–300 seconds |
| `cpu_window` | `[general] cpu_window_seconds` | `60`; at least poll interval, at most 3600 seconds |
| `log_level` | `[general] log_level` | `info`; debug/info/warning/error |
| `telemetry_enabled` | `[telemetry] enabled` | `true` for new agents; `false` prevents normal runtime |
| `cpu_change_threshold` | `[telemetry] cpu_change_threshold` | `5`; greater than zero |
| `high_load_threshold` | `[telemetry] high_load_threshold` | `80`; greater than zero |
| `high_load_interval` | `[telemetry] high_load_publish_interval_seconds` | `60`; at least poll interval |
| `plex_api_enabled` | `[plex_api] enabled` | `true`; boolean |
| `plex_api_url` | `[plex_api] base_url` | `http://127.0.0.1:32400`; nonempty when enabled |
| `plex_api_token_file` | `[plex_api] token_file` | `/etc/digitalhouses_plex_agent/plex_local_admin_token`; native file path |
| `plex_api_timeout` | `[plex_api] timeout_seconds` | `3`; 0.5–30 seconds |
| `library_refresh` | `[plex_api] library_refresh_seconds` | `3600`; 60–86400 seconds |
| `mqtt_ip` / `mqtt_host` | `[mqtt] host` | Required; broker IP or DNS host |
| `mqtt_port` | `[mqtt] port` | `1883`; integer 1–65535 |
| `mqtt_username` | `[mqtt] username` | Empty; optional |
| `mqtt_password` | `[mqtt] password` | Empty; hidden prompt or `=-` stdin only |
| `mqtt_topic_prefix` | `[mqtt] topic_prefix` | `DigitalHouses/Global/digitalhouses_plex_agent`; nonempty |
| `mqtt_discovery_prefix` | `[mqtt] discovery_prefix` | `homeassistant`; nonempty |
| `mqtt_keepalive` | `[mqtt] keepalive_seconds` | `60`; integer 10–3600 seconds |

Boolean values follow native INI syntax (`true/false`, `yes/no`, `on/off`, `1/0`). Numeric values must be finite. Batch related fields together, for example `set poll_interval=90 cpu_window=180 high_load_interval=90`, so cross-field validation sees the complete intended configuration.

### MQTT outage and host identity

At startup without a broker, or after connection loss, the existing service remains alive in **`MQTT_PAUSED`**. Foreground process sampling, GPU state reading, Plex API calls and state publication suspend in a blocking event wait. The separate GPU helper keeps running; required product telemetry has its own independent background runner. Paho's background network loop reconnects with a fixed **60-second retry delay** and **5-second connect timeout**; starts are not guaranteed exactly 60 seconds apart. Reconnection wakes foreground work promptly, restores control subscriptions and Discovery, and collects a **fresh snapshot** before current-state republishing.

New publications are never enqueued while disconnected. Semantic state groups retain their latest values, not an unbounded history. Pending QoS 1 messages are limited; GPU diagnostic events remain in their persistent outbox until PUBACK, with bounded foreground waits. The outbox keeps at most **32** events and drops the **oldest** on overflow, retaining the newest diagnostics. QoS 1 retries can produce duplicates after an uncertain disconnect; event IDs allow consumers to deduplicate. Broker acknowledgement does not prove Home Assistant consumed an event.

The existing MQTT Discovery device adds diagnostic `sensor.dh_plex_agent_hostname` and `sensor.dh_plex_agent_ip`. Hostname is the actual hosting Linux machine's hostname. IPv4 is the local source address selected for the route to the configured MQTT broker, or unknown if undetermined; a Plex VM reports its own address. Identity refreshes at startup, on reconnect and on detected network changes, with a moderate network check cadence rather than every 10-second collection. Existing device IDs, topics and entity IDs stay stable. No Recorder configuration is changed by these additions.

### Usage telemetry

For a **new Linux Agent installation**, telemetry is enabled by default under
DigitalHouses policy v2:

```ini
[telemetry]
enabled = true
```

If explicitly set to `false`, Plex Agent logs the reason and does not start its
normal service runtime; this does **not** mean that temporary telemetry-server
unavailability can stop Plex Agent. Existing explicit settings survive upgrade.
The installer describes the transmitted fields: product, version, random
installation ID. See the [DigitalHouses telemetry policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md).
Public default-on rollout remains subject to the repository legal gate.

On an exact canonical release build, Plex Agent sends only the protocol-v1 fields: schema version, telemetry policy version, a random installation UUID, product `digitalhouses_plex_agent`, and released product version. It does not send hostname, Plex token, library/media information, hardware inventory, MQTT settings, LAN address, or other site/customer data.

The persistent telemetry identity is stored separately from source code at:

```text
/var/lib/digitalhouses/digitalhouses_plex_agent/telemetry.json
```

It survives service restart and product update. Normal cadence is approximately once per 24 hours with jitter; failures back off and never affect Plex/MQTT monitoring.

To delete this installation's retained server-side telemetry record:

```bash
/opt/digitalhouses/digitalhouses_plex_agent/.venv/bin/python -m app.app \
  --config /etc/digitalhouses_plex_agent/digitalhouses_plex_agent.conf \
  --telemetry-delete
```

See the shared [Product Telemetry Policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) and [Telemetry Protocol v1](../docs/standards/TELEMETRY_PROTOCOL_V1.md).

CPU sensors use a machine-wide **0-100%** scale. The agent sums Plex process CPU time and divides it by the number of logical CPUs available to the Plex host/VM. On a 4-vCPU VM, one fully occupied logical CPU therefore appears as 25%. The configured `high_load_threshold = 80` means 80% of the whole machine CPU capacity.

## Playback contract

Every playback session contains a normalized top-level content type:

```text
content_type: video | audio
```

This is intentionally separate from Plex media types such as `movie`, `episode`, and `track`. Home Assistant automations can use the dedicated binary sensors without parsing session attributes:

```text
binary_sensor.dh_plex_agent_video_playback_active
binary_sensor.dh_plex_agent_audio_playback_active
```

`sensor.dh_plex_agent_playback_sessions` exposes session attributes such as title, year, artist/album for music, series/season/episode for TV, user, player, platform, state, LAN/remote location, bandwidth, playback mode, codec decisions, and hardware-transcode details when Plex supplies them.

Playback mode is normalized as `Direct Play`, `Direct Stream`, `Transcode`, or `Unknown`.

## Libraries

The API collector reads `/library/sections` and publishes both an aggregate library sensor and stable per-library entities based on the Plex section ID.

Example:

```text
sensor.dh_plex_agent_libraries
sensor.dh_plex_agent_library_1
sensor.dh_plex_agent_library_2
sensor.dh_plex_agent_library_3
```

The state of a per-library sensor is the count of playable leaf content:

- movie library: movies;
- TV library: episodes, with show and season counts in attributes;
- music library: tracks, with artist and album counts in attributes.

Library attributes also contain `content_type: video|audio`, Plex library type, title, section ID, and path. Counters refresh after the first successful API collection, on manual Refresh, after Plex Scanner finishes, and periodically according to `library_refresh_seconds`.

## Main entities

With default `instance_id = plex`:

```text
sensor.dh_plex_agent_activity
sensor.dh_plex_agent_current_item

binary_sensor.dh_plex_agent_server_running
binary_sensor.dh_plex_agent_scanner_running
binary_sensor.dh_plex_agent_credits_detection
binary_sensor.dh_plex_agent_intro_detection
binary_sensor.dh_plex_agent_thumbnail_generation
binary_sensor.dh_plex_agent_transcoder_running

sensor.dh_plex_agent_playback_count
sensor.dh_plex_agent_playback_sessions
binary_sensor.dh_plex_agent_playback_active
binary_sensor.dh_plex_agent_video_playback_active
binary_sensor.dh_plex_agent_audio_playback_active
sensor.dh_plex_agent_video_transcoding
sensor.dh_plex_agent_audio_transcoding
binary_sensor.dh_plex_agent_video_transcoding_active
binary_sensor.dh_plex_agent_audio_transcoding_active
sensor.dh_plex_agent_playback_started_at
sensor.dh_plex_agent_libraries
sensor.dh_plex_agent_library_<section_id>

sensor.dh_plex_agent_cpu
sensor.dh_plex_agent_scanner_cpu
sensor.dh_plex_agent_transcoder_cpu

sensor.dh_plex_agent_gpu_video
sensor.dh_plex_agent_gpu_render
sensor.dh_plex_agent_gpu_video_enhance
sensor.dh_plex_agent_gpu_frequency
sensor.dh_plex_agent_gpu_temperature
sensor.dh_plex_agent_gpu_rc6
sensor.dh_plex_agent_gpu_status
sensor.dh_plex_agent_gpu_driver_status
binary_sensor.dh_plex_agent_hardware_transcode_active

sensor.dh_plex_agent_transcoder_count
sensor.dh_plex_agent_scanner_actions
sensor.dh_plex_agent_process_count
sensor.dh_plex_agent_collector_status
sensor.dh_plex_agent_api_status
sensor.dh_plex_agent_version
sensor.dh_plex_agent_uptime
sensor.dh_plex_agent_started_at
sensor.dh_plex_agent_last_boot
sensor.dh_plex_agent_publication_profile
sensor.dh_plex_agent_last_publication
sensor.dh_plex_agent_last_refresh
button.dh_plex_agent_refresh
```

`sensor.dh_plex_agent_current_item` remains a Linux **workload** sensor. It describes media files currently being processed by Plex processes; it is not a list of user playback sessions.

## Standalone Intel GPU telemetry

Plex Agent collects Intel GPU engine telemetry locally on the same Linux host/VM as Plex. It does not require DH PVE or the Proxmox API. On supported Intel DRM/i915 systems it exposes Video, Render/3D, Video Enhance, actual GPU frequency and RC6 residency from `intel_gpu_top`.

### GPU and kernel-driver events for Home Assistant

The optional Home Assistant notification source is
`event.dh_plex_agent_gpu_diagnostic` (MQTT Discovery, attached to the existing
Plex Agent device). The agent **only emits events**, not push notifications or
Home Assistant notification automations. Configure message routing/recipients
on the HAOS side.

The event stream uses the existing PVE Agent diagnostic convention:
`schema_version: 2`, `event_type`, `event_id`, `observed_at`,
`category: gpu`, `severity`, `object_id`, `object_name`,
`problem_id`, `previous`, `current`, `gpu_status`, `driver_status`,
`driver_name`, `pci_address`, and `gpu_available`.

| Event type | Meaning |
| --- | --- |
| `gpu_unavailable` | Intel GPU was expected but became unusable |
| `gpu_restored` | Video GPU telemetry is functional again |
| `gpu_driver_unbound` | PCI Intel GPU lost its kernel driver binding |
| `gpu_driver_restored` | The driver bound again |
| `gpu_driver_changed` | Bound kernel driver changed (for example i915 → xe) |

Events are transition-only: two consecutive matching sampling cycles are
required, no repeats every tick, and **no startup healthy event**. An initial
broken GPU does emit an event after confirmation; no GPU installed at initial
startup is not an error. Driver disconnect and GPU unavailability in the same
snapshot are coalesced into one event. The last confirmed state and a small
pending-event outbox are persisted in
`/var/lib/digitalhouses_plex_agent/gpu_events.json`, so restarts and
temporary MQTT outages retain pending events. Events publish
QoS 1, `retain: false` (unlike the retained status sensors), and leave the outbox only after broker PUBACK. The outbox is bounded to 32 events (drop oldest on overflow). Uncertain delivery can be retried with the same event ID; consumers can deduplicate.

For HA automation, use a **state trigger** on
`event.dh_plex_agent_gpu_diagnostic` (the state changes to an event timestamp).
Read the `event_type` attribute to distinguish alert and recovery. Existing
Plex Agent state sensors remain the current source of truth. Event delivery
does not guarantee receipt when Home Assistant was offline; do not treat this
diagnostic event as a safety interlock.

Intel GPU diagnostics distinguish the PCI-bound kernel driver from actual GPU operation. `sensor.dh_plex_agent_gpu_driver_status` reports whether a driver is bound (`bound`, including the `driver_name` attribute), not whether video engines work. The existing `sensor.dh_plex_agent_gpu_status` reports `ok` or the concrete data-collection failure. The dashboard displays a separate `Intel GPU · состояние` block with both facts.

When an Intel GPU is present but telemetry indicates a failure, the agent control card reports a persistent background `problem` with the relevant reason, rather than remaining green. Active Refresh / Check / Update / Restart operations retain their existing foreground status and finish messages; the problem reappears when they finish until GPU metrics recover. An unsupported machine without Intel GPU is not treated as faulty. The card does not claim the driver itself failed merely because GPU telemetry failed.

GPU temperature is published only when Linux exposes a real hwmon sensor attached to the GPU. CPU/SoC temperature is never relabeled as GPU temperature. On systems such as the current Alder Lake-N Plex VM, GPU load can be available while GPU temperature remains unavailable.

The separate video/audio transcoding entities use Plex session stream decisions, not the existence of a transcoder process or GPU activity. Video subtitle burn-in counts as video transcoding; an audio-only AC3-to-AAC conversion leaves the video flag OFF even when Plex uses a Direct Stream session. Flags are ON if any session transcodes the respective stream. When Plex API is unavailable, both binaries become unavailable, not OFF.

`sensor.dh_plex_agent_video_transcoding` and `sensor.dh_plex_agent_audio_transcoding` provide UI-oriented mode states (Idle / Direct Play / Direct Stream / Transcoding / Unknown) and per-session details (title, user, source/target codec where reported by Plex). **Do not record these rich UI sensors**. The corresponding `binary_sensor.dh_plex_agent_{video,audio}_transcoding_active` entities carry only ON/OFF, with no JSON attributes, and are suitable for Recorder history. The maintained **full replacement** for legacy `dh_plex_app_package.yaml` is at `examples/packages/dh_plex_app_package.yaml`: it updates `dh_plex_*` to the canonical `dh_plex_agent_*` IDs and records only selected numeric/compact states. It excludes per-session UI details, GPU diagnostic attributes and `event.dh_plex_agent_gpu_diagnostic` from Recorder. Copy it over the existing package; do not enable it alongside the narrow `examples/packages/dh_plex_agent_recorder_package.yaml` example. Do not overwrite a site's other Recorder packages or global Recorder policies. GPU notifications are configured separately using the new MQTT event entity.

`binary_sensor.dh_plex_agent_hardware_transcode_active` comes from Plex playback-session semantics; the GPU sensors independently show measured hardware activity.

`sensor.dh_plex_agent_last_boot` is the Linux host/VM boot timestamp and therefore survives Plex Agent restarts. `sensor.dh_plex_agent_started_at` is the current agent process start timestamp; `sensor.dh_plex_agent_uptime` remains a separate low-level duration diagnostic for compatibility.

`sensor.dh_plex_agent_playback_started_at` is the earliest first-observed start timestamp among the currently active Plex playback sessions. Internal session identities remain private to the agent and are persisted only under `/var/lib/digitalhouses_plex_agent/` so an agent restart does not reset an ongoing session timestamp. When no playback is active, no playback-start timestamp is reported.

On Linux hosts where i915 PMU access requires elevated privilege, only the dedicated `digitalhouses_plex_agent_gpu_helper.service` receives `CAP_SYS_ADMIN`. The main `digitalhouses_plex_agent.service` remains unprivileged. The helper has no MQTT or Plex API responsibility; it writes a timestamped local state file that the main agent reads and rejects when stale.

## Publication policy

Plex uses the same Linux Agent runtime model as DH PVE: **collection cadence and Recorder publication cadence are independent**.

The process namespace and playback endpoint are sampled every 10 seconds by default. Sampling remains fixed when the publication profile changes.

MQTT state is split into retained semantic groups:

- `activity` — Plex Server / Scanner / Transcoder state and current workload;
- `cpu` — total, scanner and transcoder CPU on a machine-wide 0-100% scale;
- `playback` — playback sessions, playback start timestamp, video/audio activity and hardware-transcode state;
- `libraries` — library inventory and counters;
- `gpu` — local Intel GPU engine/frequency/temperature telemetry when available;
- `diagnostics` — collector/API state, agent version, agent start/uptime, server boot timestamp, publication profile and last publication.

Continuous CPU and GPU samples use adaptive Recorder-facing presentation windows without changing the fixed acquisition cadence:

- `NORMAL` — one averaged publication per 15 minutes while idle;
- `DETAIL` — one averaged publication per 5 minutes for Scanner activity or sustained high CPU without playback;
- `PLAYBACK` — one averaged publication per 30 seconds while Plex playback is active or Plex Transcoder is running.

Entering or leaving `PLAYBACK` publishes CPU and GPU immediately. Activity, playback and library semantic changes also publish immediately and do not wait for an averaging window.

Manual Refresh publishes a current snapshot of all groups. MQTT reconnect collects a fresh snapshot promptly and restores current groups and Discovery. Home Assistant reconnect also restores Discovery and current states. Failed group publications are retried independently while connected; foreground monitoring pauses while MQTT is unavailable.

The diagnostics group publishes a lightweight uptime heartbeat once per minute when no other publication refreshes diagnostics. Playback bandwidth alone does not trigger a playback publication. Playback position is deliberately not published, avoiding high-frequency Recorder writes.

## Collector independence

The two collectors fail independently:

```text
/proc                         -> workload / CPU / scanner / transcoder
127.0.0.1:32400/status/sessions -> playback sessions
127.0.0.1:32400/library/...      -> libraries and counters
```

A Plex API failure does not stop Linux workload monitoring. A process-visibility failure does not prevent successful API playback/library updates.

The Home Assistant Plex integration is not required for playback count or library counters since version 0.2.0.

## Activity classification

Known scanner signatures include:

- Credits: `--server-action credits`, `--creditsTempDataPath`, Credits log suffix;
- Intro: `--server-action intro` or `intros`;
- thumbnails/indexing: `--server-action index`, `--index`, `-b`, `--chapter-thumbs-only`.

Unknown Plex Media Scanner work remains visible as generic `scanner` activity and its `--server-action` values remain visible in `sensor.dh_plex_agent_scanner_actions`.

`Plex Transcoder` means a transcoder process exists. It does **not** by itself prove that a user playback session is being transcoded. Playback mode comes from the Plex session API.

## Operations

```bash
systemctl status digitalhouses_plex_agent
journalctl -u digitalhouses_plex_agent -f
```

## Filesystem

```text
/opt/digitalhouses/digitalhouses_plex_agent/
/etc/digitalhouses_plex_agent/digitalhouses_plex_agent.conf
/etc/digitalhouses_plex_agent/plex_local_admin_token
/var/lib/digitalhouses_plex_agent/
/var/lib/digitalhouses/digitalhouses_plex_agent/telemetry.json
journald
```


## Support and license

Report reproducible bugs or feature requests through the repository [Issues](https://github.com/DigitalHouses/home-assistant-apps/issues). Security-sensitive reports follow the repository [security policy](../.github/SECURITY.md).

DigitalHouses Plex Agent is provided under the repository [MIT License](../LICENSE).
