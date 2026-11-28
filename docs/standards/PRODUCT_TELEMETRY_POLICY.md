# DigitalHouses Product Telemetry Policy 3.0

Status: normative policy. Public activation remains subject to the [Telemetry Privacy / Legal Review](TELEMETRY_PRIVACY_LEGAL_REVIEW.md) legal gate.

## Purpose and scope

Measure observed/active product installations, versions and countries for adoption and release support. Telemetry is not remote management, usage tracking or diagnostics. Counts are installations, not users or the complete installed base.

The registered products are defined by `digitalhouses-stats/digitalhouses_stats/product_registry.json`.

| Client | Protocol | Policy |
| --- | --- | --- |
| Existing applications and Linux Agents | [v1](TELEMETRY_PROTOCOL_V1.md) | 1 or 2 |
| HAOS Apps integrating DH Lib Telemetry | [v2](TELEMETRY_PROTOCOL_V2.md) | 3 |

Existing v1 clients, including Linux Agents, keep their existing behavior and credentials. Do not require a mass migration.

## Data and installation identity

Protocol v2 sends only schema, telemetry_policy_version, product, version, generated_id and nullable file_id. The product-scoped UUIDv8 and token are independently derived from HAOS Supervisor Machine ID locally. The Machine ID is never transmitted. The identifier is reproducible and pseudonymous, not anonymous, and is not a hardware attestation. Different products use different identifiers.

Only credential hashes are retained; credentials, IDs and raw requests must not be logged in the operational journal. Server receive time and the country derived from network metadata are stored. Source IP must not be retained in the telemetry database or controlled telemetry logging/analytics path. Do not transmit names, hostnames, HA UUIDs, serial numbers, IPs, device inventory, configuration or monitored values.

The existing local identity file is reconciled only after HTTP 204. No MQTT identity, extra state file or reset operation. Reinstall on the same HAOS identity reproduces the ID; a changed Machine ID or cloned HAOS may affect identity continuity. Missing old credentials cannot recover history.

## Participation and transparency

Inform users about purpose, fields, reproducible identity, country/IP handling, frequency, retention, operator/controller and contact, rights and deletion handling. Obtain necessary consent or other lawful authorization before sending. HA Apps retain the existing single `telemetry_enabled` switch (fresh default false); explicit acceptance is required before activation under the supported product model, where lawful. New policy 3 terms must be disclosed and accepted before transmission. No hidden reporting or additional activation UI.

Preserve existing agent configuration and policy 2 behavior: `[telemetry] enabled` defaults true for new installations, with operator disclosure; default-on is not proof of consent. Do not change protective PVE/UPS startup behavior without a safe migration. Existing policy-2 startup gate is unchanged: false stops activation without reporting, true enables supported runtime where lawful. Policy-1 releases retain legacy opt-in semantics.

Withdrawal of consent where required stops future telemetry. The applicable legal basis, controller identity/contact, user rights, infrastructure jurisdiction and legality of conditioning activation on consent must be resolved before broad mandatory rollout. Do not represent this technical policy as legal clearance.

## Timing and reliability

Best-effort heartbeat on startup, then every 24 hours after success (v1 retains its existing jitter); retry one hour after failure. Only canonical releases report. No startup/restart loops to force reporting. DNS, TLS, HTTP and other server/network failures must never block or degrade activated product operation.

## Retention and rights

No automatic time-based cleanup is currently enabled. Retain heartbeat history for longitudinal statistics subject to applicable legal rights and future documented retention changes. V2 identity reconciliation changes only the installation association and preserves history and the earliest registration date.

V2 has no user-facing reset/delete operation or deletion endpoint. Legally required access/erasure and other privacy requests are handled separately by the operator. Consent withdrawal is distinct from erasure. V1 authenticated deletion and policy-2 local credential rotation remain unchanged; subsequent reporting uses a fresh identity as before.

## Security and protocol ownership

HTTPS only; strict schema/product/version/UUID validation, small request body, rate limiting, per-installation token checks, one-way token hashes, no credentials in logs. A valid old token is required before changing any old record; a valid new token is required for an existing generated ID. Tokens are not attestation of an official binary. No remote command or configuration response.

Protocol v2 is defined in [Telemetry Protocol v2](TELEMETRY_PROTOCOL_V2.md) and implemented in [DH Lib Telemetry](https://github.com/DigitalHouses/dh-app-libraries). V1 remains defined in [Telemetry Protocol v1](TELEMETRY_PROTOCOL_V1.md). Existing policy versions remain valid for v1. No client may invent product-specific wire semantics.
