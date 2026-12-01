# DigitalHouses Documentation

This directory separates ecosystem-wide standards from product-specific engineering records.

## Engineering philosophy

**Occam's Razor · Native First · Minimal Sufficient Architecture.**

Prefer the simplest design that preserves the required behavior, reliability, security and reproducibility. Remove redundant checks, processes, dependencies and abstractions; use native platform capabilities before introducing custom infrastructure. Keep tests with the product, check only affected components where the scope is known, and build a verified release artifact once. Do not weaken contracts to make CI faster. See the [Repository Governance](standards/REPOSITORY_GOVERNANCE.md) and [Release Policy](standards/RELEASE_POLICY.md) for normative requirements.

## Target engineering architecture

[DigitalHouses Engineering Architecture](standards/ENGINEERING_ARCHITECTURE.md) — approved DEV-centric CI / GitHub-native CD direction, exact-revision quality gate, risk-based AI review and migration acceptance. The current governance and release policy remain active until cutover.

## Shared standards

- [DigitalHouses Application Standard](standards/DIGITALHOUSES_APP_STANDARD.md) — common contract for DigitalHouses Home Assistant Apps and Linux agents.
- [DigitalHouses Product Naming Standard](standards/PRODUCT_NAMING_STANDARD.md) — canonical product IDs, repository directories, App slugs, entity prefixes, release identity, and compatibility migration rules.
- [DigitalHouses Contract Data Policy](standards/CONTRACT_DATA_POLICY.md) — required/optional runtime data semantics, explicit contract failures, and repository-wide prohibition of silent fallback across contract boundaries.
- [DigitalHouses Events & Notifications Standard](standards/EVENTS_AND_NOTIFICATIONS_STANDARD.md) — machine events from the public product; direct local Home Assistant routing via `trigger.id` → `choose` → final delivery action.
- [DigitalHouses Manual Refresh Standard](standards/MANUAL_REFRESH_STANDARD.md) — unified product-level Refresh semantics, runtime-owned progress/error state, success-only last-refresh timestamp, and duplicate suppression.
- [DigitalHouses Operation UI Standard](standards/OPERATION_UI_STANDARD.md) — common action-card UX for long-running operations: runtime-owned `idle/updating/error`, live progress/error presentation, and no frontend timers.
- [DigitalHouses Linux Agent Management Standard](standards/DH_LINUX_AGENT_MANAGEMENT_STANDARD.md) — exact PVE CLI as reference for all Linux Agents, including status text, update/restart output, help and tests.
- [DigitalHouses Unified Product Status Card Standard](standards/UNIFIED_PRODUCT_STATUS_CARD_STANDARD.md) — single status/control card for active Apps and Agents: `idle/running/success/error`, version, health, Refresh/Check/Install/Restart, and Agent/Supervisor boundaries.
- [DigitalHouses Release Policy](standards/RELEASE_POLICY.md) — product versions, release tags, GitHub Releases, immutable artifacts, and release provenance.
- [Immutable Delivery, Compact Backup and Telemetry Standard](standards/IMMUTABLE_DELIVERY_AND_TELEMETRY_STANDARD.md) — mandatory target architecture and rollout for all current DigitalHouses products.
- [DigitalHouses Product Telemetry Policy](standards/PRODUCT_TELEMETRY_POLICY.md) — consent, privacy, retained-history lifecycle, deletion, and telemetry boundaries.
- [Telemetry Privacy / Legal Review](standards/TELEMETRY_PRIVACY_LEGAL_REVIEW.md) — jurisdictional legal-risk gate for mandatory public telemetry, including Kazakhstan, EU/EEA and conditional California scope.
- [DigitalHouses Telemetry Protocol v1](standards/TELEMETRY_PROTOCOL_V1.md) — shared heartbeat/delete wire contract and server semantics.
- [DigitalHouses Telemetry Implementation Guide](standards/TELEMETRY_IMPLEMENTATION_GUIDE.md) — practical checklist, persistence/timing rules, production architecture, and current rollout status for product-specific implementation work.
- [DigitalHouses Repository Governance](standards/REPOSITORY_GOVERNANCE.md) — `main`, pull requests, CI, merge strategy, and branch lifecycle.

## Product engineering records

- [DigitalHouses Network App](../digitalhouses_network_app/DOCS.md) — Ingress runtime, device registry and planned discovery/presence/event contracts.

- [DigitalHouses PVE Agent](digitalhouses_pve_agent/) — architecture specifications, implementation plans, audits, and technical debt for the PVE agent.
- [DigitalHouses Plex Agent](digitalhouses_plex_agent/) — architecture specification and implementation plan for the Plex agent.

Product README files remain the source for installation and user-facing operational documentation. Files under the product documentation directories are engineering design records and may describe historical implementation states.
