# DigitalHouses Engineering Architecture

**Decision:** approved target architecture, 2026-12-01.

**Implementation status:** transition planned; the existing [Repository Governance](REPOSITORY_GOVERNANCE.md) and [Release Policy](RELEASE_POLICY.md) remain mandatory until the new quality gate and delivery workflow are accepted and those policies are explicitly updated.

**Scope:** DigitalHouses/home-assistant-apps. The upstream dh-app-libraries repository retains its existing local-development standard; no additional CI infrastructure is required there. No change to installed products, HOME or CORE is implied by this decision.

## 1. Engineering philosophy

Occam's Razor · Native First · Minimal Sufficient Architecture.

Human Architect · Autonomous AI Engineering · Risk-Based Validation · Minimal Release Infrastructure.

DEV-centric CI · GitHub-native CD.

Eliminate work that does not create quality. Do not merely relocate the existing CI complexity from GitHub to DEV. Keep objective product and interoperability contracts, use native Git and GitHub features, and avoid paid CI or a separate orchestration platform.

## 2. Responsibility boundaries

```mermaid
flowchart TD
    A[Human Architect: requirements and standards] --> B[DEV: AI implementation and product tests]
    B --> C[DEV Quality Gate: exact committed revision]
    C --> D{Risk-based independent review required?}
    D -->|Yes| E[Independent AI or human review]
    E -->|Accepted| F[GitHub: canonical main history]
    D -->|No| F
    E -->|Findings| B
    F --> G{Product version changed?}
    G -->|No| H[Keep commit and history]
    G -->|Yes| I[Validate release metadata and provenance]
    I --> J[Native build and artifact smoke test]
    J --> K[Verified GHCR artifacts and GitHub Release]
    K --> L[TEST: applicable field acceptance]
    L --> M[HOME and CORE: separately authorized deployment]
    L -->|Regression| B
```

| Responsibility | DEV | GitHub | TEST / deployment targets |
| --- | --- | --- | --- |
| Requirements, architecture and standards | Human architect | Canonical documentation | Field feedback |
| Implementation and regression tests | AI developer | Source history | — |
| Unit, integration and UI tests | Primary execution | No routine duplication | Relevant real-environment checks |
| Product and shared contracts | Primary execution | Minimal release integrity checks | Integration acceptance |
| Independent review | Risk-based | PR when needed | — |
| Product version, tag and provenance | Preflight | Authoritative verification | Installed version |
| HAOS image build and smoke test | Optional development checks | Native AMD64/ARM64 delivery as declared | Installation and operation |
| Linux Agent delivery | Local tests and installer validation | Verified versioned release | Installation and service acceptance |
| Production deployment | Not automatic | Publish, not deploy | Explicit product acceptance and authorization |

DEV is the quality environment. GitHub remains the canonical repository, preserves every committed revision and acts as the Release Factory. TEST, HOME and CORE are not substitutes for source control or code validation.

## 3. Target development workflow

1. Start from current main in an isolated clean DEV checkout; inspect existing active work and avoid parallel conflicting implementations.
2. Implement the authorized change and keep tests with the affected product. Preserve public behavior unless the task explicitly authorizes a change.
3. Run one local entry point for affected-product tests and required shared-contract checks; use a full suite when shared changes or uncertainty require it.
4. Commit and verify the exact commit in a clean checkout, including its base, tree and required checks. A failed, missing or unavailable required check blocks integration. A developer's assertion of PASS alone is insufficient.
5. Obtain independent review for high-risk changes where required. Resolve findings and revalidate the final revision.
6. In the target state, trusted owner development may use a normal fast-forward push to main after the gate. If main advances, reconcile and revalidate the resulting revision. No force push or history rewrite.
7. GitHub retains the commit. Only a canonical product version change constitutes ordinary release intent. An unchanged product version does not trigger a runtime build or release. Independently distributed Views and Packages retain their compatibility and versioning contracts.
8. GitHub verifies release identity and source, builds each required architecture once, smoke-tests the verified artifact, and publishes only a complete release.
9. Perform applicable real-environment acceptance separately. A successful release does not authorize deployment to HOME or CORE.

The exact-commit quality evidence must be mechanically verifiable and bound to the repository, tested commit/tree, relevant base, required checks and outcome. It must not rely solely on an agent's self-report or a freely editable PASS record. The implementation must enforce the gate at the trusted integration boundary, reject stale/mismatched evidence, and prevent an implementation agent from silently changing the gate or its criteria. A local hook alone is not an enforced security boundary. The smallest adequate mechanism is to be selected and demonstrated during implementation; no attestation service, custom daemon or paid infrastructure is approved by this document.

## 4. Risk-based validation and independent AI review

Review means a separate evaluation context, not necessarily a different AI model. The reviewer receives the original requirements, applicable standards, final diff and test evidence, and independently examines behavior, security, compatibility and unnecessary complexity. The implementation agent does not approve its own high-risk change.

| Change | Required target validation |
| --- | --- |
| Documentation only | Relevant documentation checks; no runtime build |
| Presentation-only UI | Affected DEV tests and relevant visual acceptance |
| Product logic | Affected DEV regression tests |
| Shared libraries and contracts | Affected consumers and compatibility tests |
| MQTT/API identity, protocol or persistence migrations | Independent review and targeted contract/migration tests |
| Telemetry, consent, credentials, permissions or security | Independent review and targeted security/contract tests |
| PVE/UPS control and other safety-sensitive operations | Independent review and strengthened field acceptance |
| Quality gate, test criteria, release workflow or repository protection | Independent review and explicit owner authorization for weakened guarantees or policy changes |
| Unknown or shared impact | Conservative broader validation |

Routine low-risk changes do not require a second agent, PR or manual approval solely for process compliance. External or untrusted contributions retain isolated PR validation, review and controlled integration. Never expose privileged release credentials to untrusted code.

## 5. Release Factory invariants

- GitHub remains the authoritative source of code, full commit history, tags and releases. Preserve exact SHA provenance and meaningful history.
- Independent product versions; no unrelated version bumps and no hardcoded current-release allowlists.
- Release on version change. Preserve explicitly authorized recovery of pending releases without inventing new versions.
- Native architecture builds only where applicable; build once per release architecture, verify smoke tests and OCI digests before stable publication. Preserve immutable tags, verified retry/reconciliation and exact release-source identity.
- No paid CI. Prefer built-in platform controls; keep permissions minimal and separate untrusted validation from privileged publication.
- No force push, main deletion or published tag replacement. No weakening of product safety, telemetry consent, privacy or compatibility contracts.
- No automatic HOME/CORE deployment. Libraries remain independently versioned and consumers pin immutable release commits.
- Keep tests with their owner. Maintain one authoritative implementation of each contract; retire duplicated checks after equivalent coverage is demonstrated.

## 6. Migration and acceptance

This is an approved direction, not a claim that the target workflow is already operational.

| Stage | Acceptance condition |
| --- | --- |
| 1. DEV entry point | Select affected products conservatively; run existing product and shared checks with explicit failures and reproducible dependencies |
| 2. Exact-revision gate | Test committed source; demonstrate valid, failed, stale, changed and missing evidence cases, including concurrent main updates and attempted bypass |
| 3. Shadow acceptance | Compare DEV and current GitHub results on real changes; investigate discrepancies and confirm independent compatibility/security coverage |
| 4. Release Factory | Demonstrate exact-source native builds, smoke tests, publication, no-version-change skip and safe failure recovery without weakening immutable artifact checks |
| 5. Controlled cutover | Explicitly update governance, release policy and branch protection only after gates pass; retain controlled external PR path and rollback procedure |
| 6. Cleanup | Remove superseded duplicate jobs, validators and orchestration only after replacement acceptance; measure release latency and useful defect detection |

During transition the current PR, CI PASS, merge, release and protection requirements continue to apply. Do not bypass them. Implementation must preserve a reversible migration and existing history. Document remaining blockers and evidence for each stage; do not publish a product version solely to test infrastructure.

### 6.1 DEV shadow entry point

The initial local runner is `scripts/dev_check.py`. It is an implementation of the shadow phase, **not** the enforced authorization gate. It does not push, merge, publish, sign evidence or alter the current GitHub protections.

Run from a clean, committed development checkout using a DEV Python 3.13+ environment:

```bash
python scripts/dev_check.py --report /tmp/dh-dev-check-<unique-id>.json
```

By default the runner fetches current main and tags, requires main to be an ancestor of the candidate, derives the required product scope using the existing `scripts/ci_scope.py`, and tests a temporary detached worktree at the exact candidate SHA. It rechecks source identity and current main before reporting success. An explicit `--base` permits historical shadow comparison, not integration authorization. The runner returns nonzero for failed, unavailable or incomplete checks. JSON includes repository, base, head, tree, required checks, individual outcomes and elapsed times. A local report is editable evidence; it is not a trusted attestation.

Environment prerequisites on an isolated DEV test host:

- Python 3.13+ with a virtual environment outside the checkout; install `scripts/dev-requirements.txt` and the Stats project's dev dependencies from the candidate requirements using pip. Existing product requirements are reused rather than copied.
- Node.js 22+, Go compatible with the Network App's go.mod, a local Mosquitto binary, PostgreSQL 17 server/client binaries, systemd-analyze and bubblewrap.
- Network access for pinned upstream source checks and dependency provisioning.

Example dependency setup in an already provisioned DEV Python environment:

```bash
python -m pip install -r scripts/dev-requirements.txt './digitalhouses-stats[dev]'
```

Do not install or start product services for validation. The Stats suite initializes a fresh private PostgreSQL cluster using a temporary Unix socket with no TCP listener, an isolated journal path, and no inherited database credentials; it stops that cluster after testing. System Globals uses its existing isolated loopback broker test. Native systemd validation uses temporary install paths in a mount namespace, not the host's service directories. A missing prerequisite is BLOCKED, not PASS. The runner is for trusted code on DEV; temporary worktrees and sanitized environment are not a sandbox for untrusted contributions.

Full local coverage, exact-revision evidence enforcement, independent review and cutover remain separate acceptance gates. Until they pass, all existing GitHub checks remain mandatory.

## 7. Success criteria

- Exact verified source reaches main, without untested changes or silent gate bypass.
- No routine duplication of DEV product tests on GitHub for trusted development.
- Unchanged products are not rebuilt or released.
- Release integrity, independent high-risk review and external contribution safety are preserved.
- Less elapsed time and less maintenance, measured on actual changes rather than assumed from fewer jobs.
