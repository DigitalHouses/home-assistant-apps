# DigitalHouses Telemetry Protocol v2

Status: normative. Policy 3.0. HAOS Apps using DH Lib Telemetry 1.0.0 or compatible, and Linux Agents using DH Lib Telemetry 1.1.0 or compatible.

`POST https://telemetry.digitalhouses.vip/v2/heartbeat`

Headers: Content-Type: application/json; Authorization: Bearer generated token (hex, at least 32 bytes); X-DH-File-Token: optional old token, only when IDs differ and the file contains a valid credential. HTTPS only. Never transmit Machine ID or log credentials.

```json
{
  "schema": 2,
  "telemetry_policy_version": 3,
  "product": "digitalhouses_system_globals_app",
  "version": "0.1.35",
  "generated_id": "550e8400-e29b-81d4-a716-446655440000",
  "file_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

generated_id is a product-scoped reproducible UUIDv8. file_id is UUIDv4, UUIDv8 or null. No extra fields. Product allowlist and semantic version validation are shared with v1. The wire format is identical for Apps and Agents: no platform or raw Machine ID field. For Linux Agents the sole local source is /etc/machine-id, validated as nonzero 32 hexadecimal characters. No fallback or OS identity modification. The existing telemetry state file and authenticated v1 credentials are reused; MQTT identity is unchanged. Policy 3 authorization and canonical release gates apply before sending. Invalid or unavailable identity suspends telemetry, not the Agent runtime.

The server authenticates the existing generated ID before touching any old record. If generated ID is absent, create it with the supplied generated token hash. If file_id differs, load the old record for the same product. Only a matching old token authorizes moving all its heartbeat rows to generated_id, retaining the earliest created_at and deleting the old installation record. If old ID is absent or old token invalid/missing, leave any old record untouched. If both records exist and both tokens match, merge under generated_id. All changes and current heartbeat commit together; no additional DB tables or alias records.

HTTP 204 means accepted; the client then atomically rewrites its existing identity file. Repeating the request appends another heartbeat but does not create another installation. Wrong new token for existing ID: 401, no mutation. Invalid payload: 422. No v2 delete/reset or migration endpoint. Privacy requests handled separately.

V1 and v2 run in parallel in one database. V1 behavior is unchanged, including independent UUIDv4 installations and authenticated deletion. If an old client resumes reporting the already-replaced UUIDv4, v1 can register it anew: no permanent alias table is maintained. Normal client upgrades cease v1 reporting. No automatic cross-product or cross-site linking without matching old credentials.

Client derivation, file storage and scheduling are defined in the DH Lib Telemetry standard. The server does not know Machine ID and cannot verify derivation itself. Country and timestamps remain server-derived. See [Product Telemetry Policy](PRODUCT_TELEMETRY_POLICY.md).
