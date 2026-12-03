# DigitalHouses Release Policy

**Active transition — 2026-12-04:** The mandatory main-branch check is now `DH LOCAL CI`, recorded by the authorized local DEV release process. The legacy cloud Validate and Integrate workflows are disabled; their historical implementation below is retained for reference and is superseded wherever it conflicts with this notice. Existing pull-request, deletion and force-push protections remain active; no administrative merge bypass. Trusted repository writers can post the local status through the native GitHub API.

- Each product owns its local checks; only actual affected products and pinned dependencies are validated. Documentation-only changes require a locally verified documentation diff.
- A ready, owner-controlled release PR is tested against the exact candidate tree; a HA release builds, tests and publishes its verified versioned AMD64/ARM64 image **before** merging the catalog version. Emulated ARM64 build/runtime smoke is allowed for the pilot; native target-device acceptance remains a separate product criterion. The image revision identifies the tested PR source, and the release record identifies the tested tree, merged commit and registry digest. The merged product tree must match the tested product tree. The canonical release tag still identifies the merged commit. Existing published tags/images are immutable.
- The locally invoked operation posts PASS only for actual successful checks, merges without bypass and creates the canonical GitHub Release. One active release per product. A failed release must not expose a new catalog version without a verified image.
- System Globals is the first HA pilot with a local release entrypoint. Other products must adapt and verify their own local gate/release entrypoint before their next release. No automatic cloud publication or false status to unblock them. Draft product PRs and incomplete field acceptance are not release approvals.
- Measure the actual HA update availability separately from the local build/publication cycle. The production release and HA end-to-end acceptance are pending for the pilot.


Status: active for releases created after adoption of this policy.

This policy applies to products in the `DigitalHouses/home-assistant-apps` repository.

`DigitalHouses/digitalhouses-website` is a separate private repository and is explicitly out of scope.

This repository is a monorepo. Each DigitalHouses product has an independent version, release lifecycle, and delivery model.

## 1. Product identity and release identifiers

Product naming is governed by [DigitalHouses Product Naming Standard](PRODUCT_NAMING_STANDARD.md).

The machine-readable source of product identity and release metadata is:

`digitalhouses-stats/digitalhouses_stats/product_registry.json`

Every App/Agent uses one canonical product identifier:

```text
digitalhouses_<function>_<app|agent>
```

The registry `id` is also the release identifier and, for telemetry-enabled products, the telemetry `product` identifier.

| Product | Canonical identifier |
| --- | --- |
| DigitalHouses PVE Agent | `digitalhouses_pve_agent` |
| DigitalHouses Plex Agent | `digitalhouses_plex_agent` |
| DigitalHouses Recorder App | `digitalhouses_recorder_app` |
| DigitalHouses Speedtest App | `digitalhouses_speedtest_app` |
| DigitalHouses Backblaze App | `digitalhouses_backblaze_app` |
| DigitalHouses Internet App | `digitalhouses_internet_app` |

`scripts/release_contract.py` derives its release-managed product set from that registry. Products may exist in the registry before they become release-managed; such entries use `release: null`.

Repository-level contracts must not create separate release, telemetry, image or documentation identities for the same product.

Compatibility-sensitive legacy runtime identities may remain temporarily while a product is migrated. Such compatibility exceptions do not change the canonical product identifier and must not be copied into new products.

A runtime identity change that affects installed systems — including App slug, Linux service/path, MQTT identifiers or Home Assistant entity IDs — requires an explicit product migration with tests and release notes. Historical tags remain immutable.

Product-specific telemetry implementation must follow [DigitalHouses Telemetry Implementation Guide](TELEMETRY_IMPLEMENTATION_GUIDE.md).

### 1.1 Deprecated and superseded products

A product may be marked `lifecycle: deprecated` in the registry when another canonical product fully supersedes it.

For a deprecated product:

- existing installations and historical release provenance remain valid;
- Home Assistant Apps use `stage: deprecated`;
- new installations are directed to the declared `superseded_by` product;
- feature development and cosmetic identity migrations stop;
- compatibility or security fixes may still receive a normal newer release when required;
- historical tags, runtime identities and entity identities are not rewritten;
- the successor uses its own canonical product identity and does not inherit the deprecated product identifier.

Deprecation is not deletion. Removing a previously released product or making existing installations unusable requires a separate explicit retirement decision.

## 2. Version source of truth

Each product owns its own Semantic Version.

Stable production releases use:

```text
MAJOR.MINOR.PATCH
```

When appropriate, Semantic Versioning prerelease identifiers may be used, for example:

```text
1.0.0-alpha.1
1.0.0-beta.1
1.0.0-rc.1
```

A prerelease version is published as a GitHub prerelease.

Version source of truth depends on product type:

- Linux agents use their product `VERSION` file.
- Home Assistant Apps use the version declared by the App package contract, including `config.yaml`, with all required duplicated version fields kept consistent by repository validation.
- The repository itself does not have a single global application version.

The product version, matching `CHANGELOG.md` section, release tag, and GitHub Release metadata must describe the same release.

## 3. Tag format

New release tags use:

```text
<release_identifier>-v<version>
```

Examples:

```text
digitalhouses_pve_agent-v0.6.0
digitalhouses_plex_agent-v0.3.0
digitalhouses_recorder_app-v0.2.0
digitalhouses_speedtest_app-v1.3.0
digitalhouses_internet_app-v0.1.0
```

A release tag must point to the commit on `main` that contains the released product version and corresponding changelog entry.

Tags are immutable release provenance. Never move, rewrite, or reuse an existing release tag.

If a released version is defective, publish a newer version. Do not replace the source behind an existing release tag.

## 4. GitHub Releases

Every new public product release after adoption of this policy must have a GitHub Release associated with its release tag.

Release titles use:

```text
DigitalHouses <Product> v<version>
```

Release notes are taken from the matching product changelog section and should summarize:

- user-visible changes;
- compatibility or migration requirements;
- important fixes;
- installation or update notes when they differ from the normal product instructions.

The product changelog remains the detailed chronological product history.

GitHub Releases are the public release boundary and provenance record.

## 5. Release flow

Normal release flow is automatic:

```text
development branch
    ↓
implementation + tests
    ↓
version/changelog update
    ↓
pull request
    ↓
required repository CI
    ↓
release-readiness validation
    ↓
automatic merge to main
    ↓
automatic canonical tag + GitHub Release
    ↓
product-specific production delivery
```

Before requesting a release, complete and document the product-specific open PR review required by [Repository Governance, section 6.1](REPOSITORY_GOVERNANCE.md#61-product-pull-request-lifecycle-mandatory). Resolve stale or overlapping work, preserve deferred work in Issues, and explicitly justify any remaining active PR. This is a developer responsibility, not a new manual approval step. A release must not be created merely to clean up PRs.

The developer expresses release intent by changing the product version source and matching changelog in the pull request. No repository-owner button press or manual release approval is part of the normal mechanical path.

If a pull request does not change a product version, it does not create a release for that product.

Do not create a public release tag from an unmerged feature, fix, design, TDD, or temporary branch.

A successful merge or GREEN CI result is not by itself a production release. A production release boundary exists only after the canonical release tag and GitHub Release have been published successfully.

## 6. Exact source identity

A product version, release tag, and exact Git commit are related but distinct identities.

The canonical relationship is:

```text
Product version
    ↕
Release tag
    ↓
Exact commit SHA
```

The release tag is the primary human-readable release identifier.

The full commit SHA is the exact technical source identity used for audit, diagnostics, and verification.

Where supported, installed products should expose or retain:

```text
Release version: <product version>
Source: <release tag/ref>
Build commit: <full commit SHA>
```

The SHA is verification metadata, not a normal operator-facing deployment argument. For Linux Agents, the permanent bootstrap automatically selects the canonical stable release tag as specified below.

## 7. Production delivery contract

Release identity and delivery mechanism are separate concepts.

### 7.1 Linux Agents

Production deployment of a Linux Agent must use the canonical release tag as the internal source ref. Normal installation, update and reinstall instructions must use a permanent version-independent bootstrap command that automatically selects the highest semantic version among published stable releases of the specific product. Exclude draft/prerelease releases, unrelated products and tags without releases; handle pagination and fail closed when resolution or verification fails. Never require the operator to enter a version, tag or commit for normal production use. A maintained bootstrap may be fetched from a permanent URL (including a maintained branch); only the resolver/launcher is mutable, never the installed production source. Forward installer options and protected stdin unchanged. Explicit refs are reserved for recovery, development and reproducible tests. See the [Linux Agent Management Standard](DH_LINUX_AGENT_MANAGEMENT_STANDARD.md).

Normal production deployment must not use:

- `main` as the installed agent source;
- a development branch as the installed agent source;
- a temporary branch;
- an arbitrary commit SHA as the operator-facing deployment ref.

The installer or deployment mechanism must resolve the release tag to the exact commit SHA and retain enough metadata to report, at minimum:

```text
Version: <product version>
Source: <release tag>
Commit: <full commit SHA>
```

The resolved SHA is verification metadata. The release tag remains the canonical internal production deployment ref, selected automatically by the bootstrap. All Linux Agent installation/update entry points must share the protected transaction and durable retry/rate-limit contract defined in the [Linux Agent Management Standard](DH_LINUX_AGENT_MANAGEMENT_STANDARD.md#01-unified-update-transaction-mandatory). Never publish a lower version to reset a large patch number: increment the minor version and reset patch to zero, preserving semantic ordering and immutable historical tags.

### 7.2 Home Assistant Apps

The release pipeline derives a native runner matrix from the validated App architecture list. AMD64 uses `ubuntu-latest`; AArch64 uses `ubuntu-24.04-arm`. Builds run in parallel with separate product/architecture registry caches. QEMU is not used. Each build records its pushed digest; the publication job verifies the architecture tags against these digests and creates the final manifest from digest references only after every required build succeeds. Agent-only releases skip the image build matrix. Standard public-repository runners are used; paid runners are not required.

The production delivery contract for a Home Assistant App is an immutable container artifact built from the exact released source.

The required provenance chain is:

```text
App version
    ↕
Release tag
    ↓
Exact main commit SHA
    ↓
GHCR image version tag
    ↓
GHCR image digest
```

The following identities must describe the same release:

- App package version;
- GitHub Release version;
- canonical release tag;
- exact Git commit SHA;
- GHCR version tag;
- GHCR image digest.

Production Home Assistant Apps must be installable through the DigitalHouses App repository and must use published registry images instead of relying on locally built production images.

The image repository is generated directly from the canonical registry ID:

```text
ghcr.io/digitalhouses/<canonical_product_id>
```

For example:

```text
ghcr.io/digitalhouses/digitalhouses_recorder_app:0.1.9
```

No dashed image alias or second product identifier is maintained. The registry ID remains the only semantic machine identity.

Production deployment must not use `latest` or another floating image tag.

Once a versioned image has been published, that version must not be overwritten with different image content or reused for another commit. New code requires a new product version.

The human-readable version tag is required for operations. The digest is the exact immutable artifact identity used for provenance and verification.

Released images should remain available for disaster recovery of valid historical Home Assistant backups. Routine cleanup must not make a previously valid released backup unrecoverable.

Home Assistant App delivery and backup behavior must also satisfy [DigitalHouses Immutable Delivery, Compact Backup and Telemetry Standard](IMMUTABLE_DELIVERY_AND_TELEMETRY_STANDARD.md).

## 8. Historical tags and adoption baselines

Existing historical tags are retained unchanged. They are not renamed, moved, or recreated under the new convention.

At the time this policy was adopted, historical PVE tags existed under the earlier `dh_pve_app-...` convention and no GitHub Releases had been published.

The adoption baselines are:

| Product | Baseline |
| --- | ---: |
| DigitalHouses PVE Agent | `0.5.6` |
| DigitalHouses Plex Agent | `0.2.2` |
| DigitalHouses Recorder App | `0.1.8` |
| DigitalHouses Speedtest App | `1.2.1` |
| DigitalHouses Backblaze App | `0.0.0` |
| DigitalHouses Internet App | `0.0.0` |

The first tag under the new convention for each product must be newer than its baseline.

Do not fabricate retroactive releases merely to make old history look uniform. Historical provenance remains valid in its original form.

## 9. Independent product releases

A change to one product does not require version bumps or releases for unrelated products.

A single repository commit may contain multiple product release changes only when intentionally coordinated. In that case, each released product receives its own tag and GitHub Release.

A shared commit does not create a shared product version.

## 10. Supported release mechanism

New releases are published automatically by the repository integration workflow after a pull request has passed repository-wide contract validation, all affected product checks, and release-readiness checks.

### 10.1 Dependency-aware validation

The CI scope is determined from the exact tested Git revision and its base. Repository contract and release readiness checks remain mandatory for PRs. Existing product check names are preserved; unrelated product jobs may be skipped when the complete diff is confined to explicitly mapped product directories and known documentation paths. Changes limited to root README.md, docs/README.md, product-root README.md and product images/*.png skip product jobs; repository contract and release readiness still run. Runtime assets and standards are not documentation-only paths. Changes to shared files, the product registry, CI tooling, unknown paths, or an unverifiable/empty diff trigger the full suite. Product changes also validate DH Sync and Stats consumer contracts, except explicitly isolated Network App Ingress HTML and UI tests, product-only validators, and release metadata (CHANGELOG.md, agent VERSION, or a sole version-line edit in config.yaml or Dockerfile). These paths still run the owning product checks; all ambiguous changes retain consumer checks. Actions and System Globals are validated together. Renames include both old and new paths. No release provenance, exact revision, or artifact checks are relaxed.

### 10.2 Release candidate validation

Release-readiness compares the pull request base and head revisions and identifies products whose canonical version source changed:

- Linux Agent: product `VERSION`;
- Home Assistant App: product `config.yaml` version.

A version source change is release intent. Before merge, the repository validates:

- the requested Semantic Version;
- that the version is newer than the policy-adoption baseline;
- that the product source version exactly matches the candidate version;
- that any `Unreleased` changelog section is empty;
- that a non-empty changelog section exists for the candidate version;
- that the new-format tag does not already exist;
- that the candidate version is newer than every existing new-format tag for that product.

The automatic integration workflow merges only the exact PR head SHA against the exact base SHA that passed CI. If either revision changed, the stale validation result is not sufficient for automatic merge.

After merge, the workflow:

1. checks out the exact merge commit on `main`;
2. determines the release candidates introduced by that merge;
3. re-validates all candidates before publication;
4. creates each canonical tag and GitHub Release from the verified release source (the exact merge commit for a new version, or its verified earlier introduction commit for a pending App release);
5. verifies that every published tag resolves back to that release source.

For products that already have canonical release history, the integration workflow may also reconcile a newer current source version that predates adoption of automatic release. This is limited to products with an existing canonical `<release_identifier>-v*` tag so enabling automation cannot unexpectedly create a first release for an unadopted product.

For Home Assistant Apps, the release mechanism must additionally build and publish the versioned GHCR artifact from the exact release source, resolve its digest, and verify the complete version/tag/commit/image relationship. A PR introducing a version runs product tests before merge and defers its duplicate preview Docker build to the native release matrix. Each native architecture image is smoke-tested by its verified digest before the stable manifest and GitHub Release are published. Non-release changes retain preview image checks for changed product directories. Unchanged products selected solely as compatibility consumers run their tests without rebuilding images. Shared or unknown changes and unavailable diffs retain full preview coverage. Product-local paths remain conservative; no separate Docker COPY allowlist is maintained. The successful release record must retain the image name and digest.

The implementation may order publication steps transactionally to avoid partial releases, but it must not represent a release as complete until every artifact and provenance check required for that product type has passed.

Normal release publication is automatic. An explicit `Validate repository` dispatch on `main` may reconcile pending releases after full validation. Manual creation of new-format release tags is reserved for explicit recovery work.

### 10.3 CI provenance, revalidation and recovery

A successful `Validate repository` run records its originating PR number, exact PR
head, tested base of `main`, and Actions run/attempt in a short-lived Actions
artifact. The privileged integration workflow verifies that artifact against
the completed workflow run, the GitHub commit-to-PR association, the PR owner,
repository, branch, and exact refs before considering a merge. It does **not**
rely on `workflow_run.pull_requests`, which GitHub may return empty.

If `main` advances during PR validation, integration **does not** update the PR
branch with `GITHUB_TOKEN` (which can lead to an approval-required Actions run).
Instead it dispatches `Validate repository` against the exact new base via
`workflow_dispatch`, a supported GitHub Actions token exception. The validation-scope job resolves the synthetic `refs/pull/<number>/merge`
revision exactly once, and the dispatched run checks that its first parent is
the expected `main` SHA and its second parent is the expected PR head. It
exports the resolved immutable merge commit SHA to every dependent validation
job; each job checks out that exact SHA, not a moving PR merge ref.
Release readiness checks the pinned tested merge tree and its actual first parent. PR API base metadata is not treated as authoritative: the actual merge parents, current main ref and exact PR head establish provenance. A stale synthetic merge ref is refreshed with bounded retries; unverifiable refs fail closed. Integration refuses a stale base, an
unexpected head, a draft PR, or an unresolved branch policy/check failure. No
checks or branch protections are bypassed.

A human-merged PR triggers a normal `main` push validation. Its successful
`workflow_run` reconciles any new release candidates from the exact validated
`main` commit; this covers a manual merge without relying on the PR integration
job. If a newer `main` commit supersedes that run, it cannot publish from a
stale validation. GitHub-token-initiated PR merges are handled by their
privileged integration run because ordinary `push` workflows are suppressed by
GitHub's event-recursion rules.

Partial Docker builds can be retried without overwriting already published
architecture tags: an existing tag is reusable only with matching immutable
source/version OCI annotations. The final manifest is created only after all
architecture digests have been checked; existing final manifests are reusable
only when their source, version, ordered source architecture-index digest
annotation, flattened native image-manifest child digests resolved from those
architecture indexes, and platforms all match. OCI index digests and their
child image-manifest digests are distinct and must not be compared directly. Any
unverifiable or mismatched immutable artifact is a hard failure, never a
reason to replace its tag.

Privileged workflow runs use native GitHub Actions concurrency with `queue: max`
(up to 100 pending runs) to serialize merge and release publication without
canceling pending runs. AMD64 and ARM64 builds remain parallel within each
workflow run. The platform queue limit of 100 still applies.

The automatic path uses standard public-repository runners and the repository
`GITHUB_TOKEN` for validation, merge, dispatch, GHCR publication and verification.
The final GitHub Release creation step alone uses the repository secret
`DH_RELEASE_TOKEN`, a fine-grained credential restricted to this repository
with Contents and Workflows read/write permissions. This allows canonical tags
at validated historical main commits even when workflow files have changed.
Keep the credential out of logs and PR validation; rotate it before expiry.
No paid runner, branch bypass or weakened required check is permitted.

For a pending App release, resolve the version-introduction commit on the
first-parent main history and require an identical product tree. Reuse only
verified source/version/platform OCI indexes whose digest is confirmed by
GHCR. The canonical release tag and notes must identify that same source,
not a later unrelated merge. Explicit main-branch validation may reconcile
pending releases after an infrastructure failure.

## 11. Policy enforcement

This document is the normative repository release policy.

Repository tooling, including release validation and GitHub Actions workflows, implements this policy and must not contradict it.

In particular:

```text
RELEASE_POLICY.md
        ↓
release validation
        ↓
GitHub Actions release workflow
        ↓
product-specific delivery
```

If release tooling and this policy disagree, treat the mismatch as a repository defect to be corrected. Do not bypass the policy merely because the current tooling permits an inconsistent action.

A change that intentionally modifies the release contract must update this policy and the corresponding validation/workflow behavior together.

Where practical, repository settings or GitHub rulesets should technically protect canonical release tags from accidental rewrite or deletion. Process-level tag immutability remains mandatory even when platform enforcement is not yet configured.

## 12. Release completion record

A product release is considered operationally complete when its release record can identify at least:

```text
Product:
Version:
Release tag:
Commit SHA:
GitHub Release:
CI:
```

For Linux Agents, production deployment instructions should use the release tag.

For Home Assistant Apps, the release completion record must additionally identify:

```text
Image:
Image digest:
```

The image digest is required exact-artifact provenance and must remain associated with the release record.
