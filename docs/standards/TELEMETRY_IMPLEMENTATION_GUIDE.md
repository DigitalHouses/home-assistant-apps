# DigitalHouses Telemetry Implementation Guide

Status: implementation guide.

**Protocol 2 / Policy 3:** HAOS Apps integrating DH Lib Telemetry 1.0.0 or later and Linux Agents migrating to DH Lib Telemetry 1.1.0 or later use [Protocol v2](TELEMETRY_PROTOCOL_V2.md) and [Policy 3](PRODUCT_TELEMETRY_POLICY.md). The v1-specific rules below remain unchanged for unmigrated v1 clients; they do not prescribe random IDs, deletion/reset, or activation changes for v2.
Normative privacy and wire requirements are defined by:

- [DigitalHouses Product Telemetry Policy](PRODUCT_TELEMETRY_POLICY.md)
- [DigitalHouses Telemetry Protocol v1](TELEMETRY_PROTOCOL_V1.md)
- [DigitalHouses Release Policy](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md)

Use this document as the starting point in every product-specific implementation discussion.

### Linux Agents: Protocol 2 / Policy 3 migration

- Pin DH Lib Telemetry 1.1.0 or a tested compatible release by exact tag and commit; use its explicit `linux_machine_id` provider. No other identity source or hardware fingerprint.
- Reuse the existing state file (for PVE: `/var/lib/digitalhouses/digitalhouses_pve_agent/telemetry.json`), existing worker, canonical release verification and existing `[telemetry] enabled` setting. No extra processes, MQTT identity changes, or v2 reset/delete control.
- Preserve current defaults and operator settings. Explain the new pseudonymous product-scoped identifier, version and migration fields in the existing documentation/consent flow. Obtain verifiable Policy 3 authorization before reporting; default-on, prior-policy acceptance and unattended upgrades do not constitute new acceptance. No silent opt-in, second switch or separate consent file.
- Failed authorization, malformed or unavailable Machine ID, DNS/TLS/HTTP errors or a denied heartbeat must not stop or degrade previously working PVE/UPS safety or monitoring. Reuse the existing worker; retry after one hour on delivery/identity failure. After success, report every 24 hours.
- Report only the exact v2 payload; transmit no raw Machine ID. Replace the existing identity file only on HTTP 204, preserving server-side history when the old token authenticates.
- Test disabled/unaccepted and non-release builds, valid and invalid Machine ID, old-file migration with and without a valid token, failure isolation, and actual pilot acceptance before broader activation. The existing legal gate remains in force.

The remaining sections describe the legacy v1 contract unless explicitly stated otherwise; the Policy 3 and v2 standards above take precedence for migrated products.

## 1. Current production architecture

```text
DigitalHouses product
    -> HTTPS POST /v1/heartbeat
    -> Cloudflare
       -> derives country
    -> Cloudflare Tunnel
    -> DigitalHouses Stats
       -> FastAPI ingestion API
       -> PostgreSQL
```

Public endpoint:

```text
https://telemetry.digitalhouses.vip
```

The public telemetry process accepts ingestion/deletion only. Statistics are not part of the public API.

Current server behavior:

- heartbeat history is append-only;
- server receive time is authoritative;
- country is derived server-side;
- source IP is not stored in the telemetry database;
- there is currently no automatic retention cleanup;
- authenticated deletion removes the installation and all of its heartbeat history.

## 2. Current protocol v1 product allowlist

The production server allowlist is derived from the canonical product registry:

`digitalhouses-stats/digitalhouses_stats/product_registry.json`

All registry entries with `telemetry_allowed: true` are accepted before their clients necessarily start reporting. This intentionally lets development products exist in the Stats catalog with zero observed installations and prevents product/server rollout ordering from causing an avoidable `422 unsupported product`.

Registry admission does not prove product-side compliance. A supported policy-v2 client must be implemented as required telemetry, release-gated, failure-isolated, and transparent before it contributes production observations. Policy-v1 clients remain accepted during migration.

### Internet App naming

The canonical repository, release and telemetry identifier for DigitalHouses Internet App is:

```text
digitalhouses_internet_app
```

The legacy `digitalhouses_speedtest_app` identifier remains a separate product identity and is not reused for the new Internet App. Release Policy, telemetry protocol/server allowlists, product payload and documentation use `digitalhouses_internet_app` consistently.

## 3. Required client payload

Heartbeat:

```http
POST /v1/heartbeat
Authorization: Bearer <installation_token>
Content-Type: application/json
```

```json
{
  "schema": 1,
  "telemetry_policy_version": 1,
  "installation_id": "550e8400-e29b-41d4-a716-446655440000",
  "product": "digitalhouses_pve_agent",
  "version": "0.5.10"
}
```

No additional fields are allowed in protocol v1.

The client must not send:

- country;
- source/public IP;
- hostname;
- customer/site/project name;
- Home Assistant UUID;
- MAC address;
- LAN IP;
- coordinates/city;
- entity IDs;
- device inventory;
- MQTT configuration;
- credentials;
- serial numbers;
- arbitrary diagnostics.

## 4. Installation identity

Every fresh installation creates:

```text
installation_id    UUIDv4
installation_token cryptographically secure random 256-bit secret
```

Requirements:

- created once;
- persisted across restart and upgrade;
- restored with supported backup/restore;
- not regenerated because the product version changes;
- token must never be logged;
- token file/state must be owner-only where the platform supports permissions.

Recommended persistence:

Linux Agent:

```text
/var/lib/digitalhouses/<product>/telemetry.json
```

Home Assistant App:

```text
/data/telemetry.json
```

An equivalent persistent representation is acceptable if it has the same lifecycle guarantees.

Suggested state shape:

```json
{
  "schema_version": 1,
  "installation_id": "...",
  "installation_token": "...",
  "last_attempt_epoch": 0,
  "last_success_epoch": 0,
  "last_reported_version": "..."
}
```

Scheduling fields may differ internally, but restart storms must be prevented.

## 5. Простое согласие через существующий переключатель

Начальные значения различаются по типу продукта:

- **Home Assistant App:** существующий `telemetry_enabled: false` (`schema: telemetry_enabled: bool`) сохраняется **выключенным по умолчанию**, как прежде. Явное `true` подтверждает условия.
- **Linux Agent:** существующий `[telemetry] enabled = true` — **включено по умолчанию при новой установке**; `false` задаётся оператором для отключения. Никаких дополнительных переключателей и интерфейсов не вводить.

Для HA App возле переключателя, а для Linux Agent в штатной документации/инструкции установки указать: «Для статистики DigitalHouses отправляются: название приложения/агента, версия и случайный идентификатор установки.» и ссылку на полную политику.

При запуске:

- `telemetry_enabled = false` либо `[telemetry] enabled = false`: вывести причину отключения обязательной телеметрии в журнал, не запускать нормальный runtime, ничего не отправлять. Для App это также означает отсутствие принятия условий.
- `telemetry_enabled = true` либо `[telemetry] enabled = true`: обычный runtime с обязательной телеметрией.
- Если переключатель изменён на `false`, не позднее следующего запуска продукт прекращает работу. Ошибки сети и сервера статистики никогда не блокируют разрешённый runtime.

Не создавать отдельные consent-state-файлы, Ingress/веб-страницы активации, версии `accept_v2` или дополнительные переключатели. Для HA App принятие условий остаётся явным; для Linux Agent начальное `true` не считается юридическим согласием само по себе. Публичный rollout агентов с этим default ограничен общим legal gate и требованиями к правовому основанию. Не считать обновление уже существующей установки разрешением менять сохранённый оператором параметр.

Имеющийся протокол v1 передаёт случайный UUID установки, поэтому его нужно указать среди отправляемых данных. Рядом с переключателем описывать только данные, которые отправляет App/Agent; определение страны и другие внутренние операции сервера здесь не описывать. При законодательной необходимости отдельного механизма отзыва/удаления данных действуют требования Product Telemetry Policy и legal review; это не дополнительная кнопка штатного интерфейса.

Особое требование для UPS/PVE и другого критичного runtime: переход на остановку при `false` нельзя разворачивать неуправляемым обновлением, которое неожиданно выключит мониторинг/защиту. Публичный переход запрещён до закрытия юридического gate.

## 6. Scheduling contract

Normal successful cadence:

```text
24 hours ± 30 minutes
```

Allowed additional immediate best-effort heartbeat:

- on a fresh installation;
- after successful upgrade to a new released version;
- after authenticated deletion and local identity rotation.

Recommended failure backoff:

```text
>= 1 hour
```

Recommended HTTP timeout:

```text
5 seconds
```

Telemetry must run outside the product's critical monitoring/control path.

It must not be coupled to:

- normal polling loops;
- MQTT publish loops;
- Home Assistant state updates;
- health checks;
- device-control cycles.

## 7. Release-build rule

Production telemetry must represent released product versions, not arbitrary development checkouts.

For Linux Agents, the implementation should verify that installed build provenance resolves to the canonical release tag:

```text
<release_identifier>-v<version>
```

and a valid exact commit SHA.

For Home Assistant Apps, telemetry must come from the immutable released App/image provenance defined by the Release Policy.

Development/main/temporary builds should not contribute production adoption statistics.

## 8. Heartbeat success/failure behavior

Success:

```text
HTTP 2xx
```

Preferred server response is `204 No Content`.

On success, persist enough local state to avoid another heartbeat until the next scheduled window unless the version changes.

On failure:

- do not fail product startup;
- do not mark the product unhealthy;
- do not retry aggressively;
- emit at most a concise diagnostic log;
- continue normal product operation.

## 9. Authenticated deletion

Request:

```http
DELETE /v1/installation
Authorization: Bearer <installation_token>
Content-Type: application/json
```

```json
{
  "schema": 1,
  "installation_id": "550e8400-e29b-41d4-a716-446655440000",
  "product": "digitalhouses_pve_agent"
}
```

The client may treat both successful 2xx responses and `404 Not Found` as operationally complete deletion.

The server verifies the per-installation token. Installation ID alone is never sufficient authorization.

Server-side deletion removes:

- installation credential record;
- all retained heartbeat history for that installation.

For a policy-v2 client, successful deletion must also rotate the locally persisted UUID/token pair. Continued product use later reports under that fresh identity. Deletion is therefore an erasure operation, not an opt-out control.

## 10. Server-side storage semantics

The current production model intentionally keeps identity/credential state separate from observation history.

`installations`:

```text
product
installation_id
installation_token_hash
created_at
```

Primary key:

```text
(product, installation_id)
```

`heartbeats`:

```text
id
received_at
product
installation_id
version
country
telemetry_policy_version
```

Every accepted heartbeat appends one observation row.

The server does not trust a client timestamp. `received_at` is generated server-side.

The database does not contain a source-IP column.

## 11. Country semantics

The client never sends country.

Production flow:

```text
request source
    -> Cloudflare derives CF-IPCountry
    -> telemetry service validates/normalizes
    -> PostgreSQL stores two-letter country code
```

Missing, malformed, or non-country values are normalized to:

```text
XX
```

Do not add application-level IP geolocation while the trusted edge already provides country.

## 12. Statistics semantics

Even with required telemetry, counts are not guaranteed total users or the complete installed base because installations can be offline, blocked, modified, or otherwise unable to report.

Use:

```text
observed installations
active 24h
active 7d
active 30d
```

Current calculations:

- observed installation = retained row in `installations`;
- active 24h/7d/30d = installation with at least one heartbeat in that window;
- version distribution = latest heartbeat version for each retained installation;
- country distribution = latest heartbeat country for each retained installation;
- history = unique active installations and heartbeat count grouped by server UTC day.

The local dashboard is an operator tool and is currently available only on the DigitalHouses LAN.

## 13. Retention

Current production decision:

```text
No automatic telemetry retention cleanup is enabled.
```

Heartbeat history is retained to support long-term dynamics until:

- the installation performs authenticated deletion; or
- a future repository-level policy explicitly introduces retention.

Do not implement a product-specific retention assumption.

Any future retention change must update, together:

- Product Telemetry Policy;
- Telemetry Protocol;
- stats server;
- tests;
- operator/legal wording.

## 14. Minimum implementation tests

Every product telemetry integration must cover at least:

```text
fresh HA App install with telemetry_enabled false -> log missing consent, exit without starting runtime or transmitting telemetry
fresh Linux Agent install -> enabled defaults true (subject to legal rollout gate)
agent explicitly configured enabled=false -> log disabled mandatory telemetry, exit without runtime or heartbeat
user sets telemetry_enabled true -> runtime starts, identity generated and heartbeat scheduled
only actual boolean state controls activation; no separate accept_v2, consent file, or UI
switch set to false -> next start logs refusal and stops runtime
no telemetry-free supported runtime; switch false means product stops
accepted activation -> UUID/token created
restart -> same identity
upgrade -> same identity, new version
daily cadence -> no restart storm
failure/blocking -> product remains operational
malformed persistent identity -> visible contract error according to the shared contract-data policy
payload -> exact protocol v1 fields only with telemetry_policy_version=2
country -> absent from client payload
release provenance -> development build does not pollute production telemetry
successful heartbeat -> scheduling state persisted
delete -> correct product/ID/token request
delete success -> server history removed and client UUID/token rotated
continued use after delete -> later reporting resumes under fresh identity
token -> never logged
```

For Home Assistant Apps also test:

```text
backup/restore -> same installation identity
/data persistence -> survives App upgrade/recreation
```

## 15. Product integration checklist

Before implementation:

- [ ] confirm canonical product/release identifier;
- [ ] confirm server allowlist contains that identifier;
- [ ] confirm product version source;
- [ ] define persistent telemetry state location;
- [ ] retain existing telemetry_enabled bool (Agent: [telemetry] enabled);
- [ ] HA App default false (explicit acceptance); Linux Agent default true for fresh installs (legal gate applies);
- [ ] log refusal and terminate startup without telemetry when explicitly set to false;
- [ ] show accurate disclosure of all sent/derived fields next to switch, with link to shared telemetry policy.

Implementation:

- [ ] UUIDv4 + 256-bit token creation;
- [ ] strict protocol v1 payload with `telemetry_policy_version=2`;
- [ ] 24h ±30m schedule;
- [ ] failure backoff;
- [ ] release-build gating;
- [ ] independent background runner/task;
- [ ] authenticated delete + local identity rotation;
- [ ] secret-safe logging.

Verification:

- [ ] unit tests green;
- [ ] applicable verified local gate under the canonical Testing Standard;
- [ ] install/update test on real target;
- [ ] first real heartbeat visible in DigitalHouses Stats;
- [ ] version correct;
- [ ] country derived by server;
- [ ] no client country field;
- [ ] no IP persisted;
- [ ] HA App: no telemetry is sent before explicit acceptance; Linux Agent: public default-on rollout is legally cleared before enabling;
- [ ] refusal/disabled telemetry is logged and exits without starting runtime;
- [ ] true allows normal product and telemetry; false stops product, not telemetry alone;
- [ ] deletion removes installation/history and rotates local identity;
- [ ] continued use after deletion resumes later under a fresh identity.

## 16. Current rollout status

As of the current repository implementation:

| Product | Identifier | Production telemetry client |
| --- | --- | --- |
| DigitalHouses PVE Agent | `digitalhouses_pve_agent` | policy-v1 client implemented and verified; policy-v2 migration pending |
| DigitalHouses Plex Agent | `digitalhouses_plex_agent` | policy-v1 client implemented and verified; policy-v2 migration pending |
| DigitalHouses Recorder App | `digitalhouses_recorder_app` | policy-v1 client production-verified; policy-v2 migration pending |
| DigitalHouses Speedtest App | `digitalhouses_speedtest_app` | deprecated; superseded by `digitalhouses_internet_app`; policy-v2 retrofit intentionally not planned |
| DigitalHouses Backblaze App | `digitalhouses_backblaze_app` | policy-v1 client implemented; policy-v2 migration pending |
| DigitalHouses Internet App | `digitalhouses_internet_app` | policy-v1 client implemented; policy-v2 migration pending |
| DigitalHouses Climate App | `digitalhouses_climate_app` | separate repository; policy-v2 alignment pending |

This table is operational status, not a replacement for the normative protocol or Release Policy.


## 17. Product-chat handoff template

Use this when starting telemetry work in a product-specific development discussion:

```text
Implement/review telemetry for <PRODUCT> according to the repository shared contract:

docs/standards/TELEMETRY_IMPLEMENTATION_GUIDE.md
docs/standards/TELEMETRY_PROTOCOL_V1.md
docs/standards/PRODUCT_TELEMETRY_POLICY.md
https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md

First audit the current product implementation and report any contract mismatch.

Required constraints:
- existing telemetry_enabled bool (Agent [telemetry] enabled) remains the only switch: HA App default false, Linux Agent fresh-install default true; false -> log and exit; true -> normal runtime with mandatory telemetry; public default-on agent rollout remains legally gated;
- protocol v1 payload is exact with telemetry_policy_version=2; do not add product-specific fields;
- country is never sent by the client;
- persistent UUIDv4 + 256-bit token survive restart/upgrade/restore;
- 24h ±30m heartbeat with persisted scheduling and non-aggressive failure backoff;
- telemetry failure or blocking cannot affect core product operation;
- production adoption must not be polluted by development builds;
- authenticated deletion uses the shared endpoint, deletes retained history and rotates the local identity;
- continued product use after deletion resumes reporting under the fresh identity;
- tests cover identity, payload, timing, failure isolation, transparency and deletion.

Before enabling real telemetry, confirm the canonical product/release identifier is present in the shared stats-server allowlist.
Do not change shared telemetry semantics inside the product without updating the repository-level contract first.
```
