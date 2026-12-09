# Guided USB UPS / NUT setup — canonical UI

The guided commissioning backend is included in stable releases since 0.5.103. Since 0.6.3, canonical RU and EN UPS Views (1.0.2) expose the existing guided setup. The protection card is independent of physical UPS health; stage actions appear only for blocked protection and explicit capability ON. Unknown/missing setup data does not authorize actions. External/SNMP configurations are read-only. A single automatic global Fix is not implemented; operators perform allowed stages individually. During execution and until post-operation inspection, setup permissions are suppressed. Owner acceptance is separate from publication. Existing SNMP/network UPS configurations are read-only to this wizard.

## Home Assistant interface

The PVE device publishes setup status even when NUT is not installed or no UPS
has been selected:

- `sensor.dh_pve_agent_ups_setup` – one retained setup snapshot with USB
  manufacturer/model, Bus/Device, VID:PID, NUT driver/service, PRIMARY,
  monitor, shutdown readiness, errors and operation outcome;
- `select.dh_pve_agent_ups_driver` – select an available local NUT driver;
- `button.dh_pve_agent_ups_setup_install` – install NUT packages only;
- `button.dh_pve_agent_ups_setup_driver` – configure the selected USB driver;
- `button.dh_pve_agent_ups_setup_server` – repair NUT Server;
- `button.dh_pve_agent_ups_setup_primary` – configure local NUT PRIMARY;
- `button.dh_pve_agent_ups_setup_monitor` – start NUT Monitor;
- `button.dh_pve_agent_ups_setup_activate` – activate host shutdown.

Each action has a matching diagnostic binary sensor
`binary_sensor.dh_pve_agent_ups_setup_can_<stage>` for built-in
Lovelace conditional visibility. Only one stage can execute at a time.

The maintained [RU UPS View](../dashboards/ru/11_pve_ups.yaml) and
[EN UPS View](../dashboards/en/11_pve_ups.yaml) are the only UI sources.
The NUT settings card shows configured Role, Mode, Driver, USB identifiers,
Off/On Delay and Monitor timings. Numeric controls edit a draft; Apply
commits it, Discard cancels it. See [UPS shutdown setup](UPS_SHUTDOWN_SETUP.md).

## Local execution

Only a fixed MQTT `PRESS` command is accepted for each stage. Retained
commands and arbitrary shell arguments are rejected. The normal PVE monitoring
service keeps `ProtectSystem=full` and does not write `/etc/nut`.

Each accepted stage runs in the root-owned systemd oneshot:
`digitalhouses_pve_agent-ups-setup@<stage>.service`.
It is never enabled at boot. It validates the current hardware/state again
before changing anything. Result and failure are published through
`sensor.dh_pve_agent_ups_setup` attributes.

Allowed order: USB → install NUT → driver → NUT Server → PRIMARY →
NUT Monitor → activate shutdown. Each stage changes only its own settings.

The primary setup generates a private credential and leaves
`SHUTDOWNCMD "/bin/true"` until the final activation step. The latter
requires OL, working monitor, full existing preflight (except the deliberately
disabled SHUTDOWNCMD), and sets the real shutdown command and native POWERDOWNFLAG together. Neither this service nor its GUI
issues FSD, guest-stop commands, UPS output commands, or a live shutdown test.

NUT configs are backed up under
`/var/lib/digitalhouses_pve_agent/nut_setup_backups/`.
Failure during apply attempts rollback; a package-install failure or an
interrupted systemd process may still need administrator inspection.
No arbitrary existing multi-UPS, SNMP or custom remote setup is overwritten.

## Readiness and limitations

- The USB identifier uses Linux sysfs and a conservative set of known
  UPS vendors/product labels. If a device is not identifiable, setup remains
  blocked rather than treating an arbitrary USB peripheral as an UPS.
- Bus/Device addresses are diagnostic and may change after unplug/reboot.
  The serial number, when exposed by the device, is also published.
- Initial NUT package installation uses APT but does not upgrade the whole
  Proxmox host. Package post-install steps may manipulate systemd services.
- The driver list is derived from installed NUT executables, with a minimal
  fallback before installation.
- Live power-loss behavior is not demonstrated by a software release. Do not deliberately cut power on a production host.
- Existing UPS telemetry, trigger policy, PVE shutdown history and shutdown
  ordering remain unchanged. HA and MQTT are not on the safety shutdown path.
