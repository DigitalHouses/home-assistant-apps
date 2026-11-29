# DH Sync 0.6.12 — Documentation

The active specification is [DH Sync Developer Standard](../docs/standards/DH_SYNC_DEVELOPER_STANDARD.md).

MQTT retained `/sync` supplies product identity; GitHub YAML supplies panel composition and product resources. No migrations, compatibility gates, manual confirmation, or source-provided panel routing. Views are published through HA's supported Storage dashboard WebSocket API; packages use atomic file sync. Other Apps/Agents are not changed.

Telemetry uses DH Lib Telemetry 1.0.0 and Protocol 2 / Policy 3. Read and accept the [policy](../docs/standards/PRODUCT_TELEMETRY_POLICY.md) before enabling the existing telemetry_enabled option. See [README](README.md) for details.
