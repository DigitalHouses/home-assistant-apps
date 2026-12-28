# HA transport migration — Actions 0.4.9

DH Lib HA 2.0.0, tag dh-lib-ha-v2.0.0, commit 99e352d34db05da449120b7ec344a43698c88cc7; Library Standard 1.15.0. Vendored library files are byte-identical to the tag.

One library connection owns transport, heartbeat, subscription, cache, registry and reconnect. The application event worker projects events onto the existing domain engines. It does not perform periodic Core requests. Supervisor operations still use REST. No configuration migration or MQTT topic changes.

A verified MQTT route is independent of HA Core. HA-dependent automations are suspended on loss of fresh data; pending unknown service outcomes are not replayed. Clock-only MQTT schedules retain a previously validated timezone. The last solar/light snapshot is display-only for at most 30 seconds; it never authorizes a command. The existing serialized action worker is retained, so an already outstanding HA service request may delay a subsequent key job until the bounded call returns.

## DEV validation

370 product tests passed, including a native loopback WebSocket outage and reconnect with simulated MQTT hardware. Explorer and Entity Picker browser tests passed. Repository validation passed.

Transport/projection microbenchmark: 3,000 synthetic sensor entities, approximately 10 state updates/sec, 20 seconds per version, loopback WebSocket peer, fake MQTT, mocked old REST config, isolated client subprocess. Not a full HAOS App benchmark; no physical devices or production services touched.

| Metric | 0.4.8 | 0.4.9 |
|---|---:|---:|
| CPU (percent of one logical core) | 0.71 | 0.26 |
| Mean RSS (MiB) | 42.05 | 41.93 |
| Peak RSS (MiB) | 42.09 | 41.94 |
| WebSocket connections including startup | 6 | 1 |
| get_states requests including startup | 4 | 0 |
| Reads of each registry including startup | 2 | 1 |

## HOME pilot gate — pending

Before upgrading, record the installed 0.4.8 version and CPU/RAM baseline under normal workload. Take a normal App configuration backup. Install 0.4.9 only on HOME. Verify a stable connection and no recurring HA polling. Restart HA Core, not the host, MQTT broker or Zigbee2MQTT. During the restart, physically press a verified Zigbee key controlling a verified MQTT light; confirm on/off on the actual device. Check a mixed binding and HA-native service recovery. Verify Journal disconnect/reconnect, no automatic replay and no transient SolarClock flicker during a brief reconnect. Compare CPU/RAM with the baseline under the same workload.

Direct Supervisor statistics were unavailable from the DEV SSH session (unauthorized). Real HOME restart, physical key acceptance and whole-App CPU/RAM comparison remain unverified. CORE must not be modified.
