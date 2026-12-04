# home-assistant-apps — developer instructions

## Shared DigitalHouses engineering standard

Authorized DigitalHouses developers (human and AI): before managed changes, read the current [Unified Development Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/DEVELOPMENT_STANDARD.md) in Ansible-DEV/main and follow it together with applicable repository-local technical rules. Retrieve with authorized GitHub access, for example `gh api -H 'Accept: application/vnd.github.raw+json' repos/DigitalHouses/Ansible-DEV/contents/docs/standards/DEVELOPMENT_STANDARD.md?ref=main`. Do not rely on stale copies. Resolve conflicts explicitly; do not silently override the shared standard. If authorized access is missing, report the blocker before DigitalHouses-managed changes or release. Public outside contributions remain subject to public instructions and maintainer review.

Use the smallest sufficient change, native tools/APIs, product-local checks, immutable releases and actual verification. Do not expand scope, add infrastructure or change running customer systems without authorization. Record tests, evidence and blockers. Never publish from Draft or fabricate a passing check. Do not expose credentials or private source.

Read `docs/standards/DIGITALHOUSES_APP_STANDARD.md`, `docs/standards/RELEASE_POLICY.md` and applicable product standards. Local DH LOCAL CI and image-before-catalog publication are mandatory.
