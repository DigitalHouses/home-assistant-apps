# DigitalHouses Sync App — 0.6.11

**Single standard:** [DH Sync Developer Standard](../docs/standards/DH_SYNC_DEVELOPER_STANDARD.md).

DH Sync publishes GitHub-owned Home Assistant panels and packages, using retained MQTT `/sync` as its **only product registry**.

- Admit every product whose canonical repository is under GitHub owner `DigitalHouses`, with no availability, product, or version filters.
- Read ordered panel definitions from `digitalhouses_sync_app/dashboards/*.yaml`. Each file controls its dashboard's title, icon, sidebar visibility, `require_admin`, and referenced Views.
- Read standalone Views from the MQTT-discovered product's `dashboards/ru/*.yaml`. A View can appear in multiple panels, with independent tab icon and title.
- Use the sequence of entries in each panel file as the tab order. MQTT `dashboard` is ignored.
- Apply dashboard content via Home Assistant's official WebSocket APIs (Storage mode), not direct `.storage` edits or local View YAML copies.
- Synchronize packages from `packages/common/*.yaml` and `packages/locales/ru/*.yaml`, with safe atomic writes and backups.
- Automatically request a quick HA configuration reload when packages change. Never restart HA or change other Apps/Agents.
- Automatically sync after retained MQTT changes and then hourly. The admin Ingress button **«Проверить и обновить»** forces a fresh GitHub scan and immediately applies changed dashboards/packages. No confirmation or navigation; the result and errors appear in the same compact Ingress. Counts cover packages, individual Views and dashboard metadata/order; products and technical details are collapsed by default.

**Clean start:** v0.6.0 does not migrate old dashboards, former View folders, or MQTT routing. Existing dashboard URLs present in the new YAML are updated; unrelated or legacy panels are not deleted automatically.

Tests: `PYTHONPATH=digitalhouses_sync_app/rootfs/app:digitalhouses_sync_app/tests python -m unittest discover -s digitalhouses_sync_app/tests -p 'test_*.py'`

## Telemetry (0.6.11)

DH Sync uses DH Lib Telemetry 1.0.0, [Product Telemetry Policy 3.0](../docs/standards/PRODUCT_TELEMETRY_POLICY.md)
and [Telemetry Protocol v2](../docs/standards/TELEMETRY_PROTOCOL_V2.md).
Only product, released version, reproducible pseudonymous installation ID, previous ID
when present, and protocol metadata are sent. HAOS Supervisor Machine ID stays local.
The server derives country and keeps heartbeat history; see the policy for retention and rights.
The existing /data/telemetry.json is replaced only after HTTP 204. No deletion or reset
operation is available; privacy requests remain separate.

Explicit acceptance remains required: fresh installations default to telemetry_enabled=false.
Existing operators must review and accept Policy 3 before v2 transmission.
Only verified canonical releases report. One best-effort heartbeat at startup, then every
24 hours after success; retry after one hour on failure. Transport failure does not block
activated synchronization. Public rollout remains subject to the repository legal gate.

### Operational journal

The admin Ingress LOG uses shared DH Journal 1.1.0 (local SQLite at /data/dh_sync.db, latest 3000 records). Search, severity filter, RU/EN, full text export and confirmed clear. Legacy history is migrated on startup; unsafe legacy details are omitted. Debug is enabled by the App log_level setting. Toast notifications use the shared library; one meaningful sync result, no unchanged scheduled checks. Browser-local settings (enabled and 60 minutes by default) are in Technical information; language follows LOG. The journal is diagnostic only, never a registry or sync prerequisite.

Time presentation uses Home Assistant Core configuration `time_zone` (IANA). The last valid value is cached in `/data/ha_timezone` and refreshed on startup and existing sync cycles; UTC fallback is visible. No timezone option or dedicated polling. Stored timestamps remain UTC.
