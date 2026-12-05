# DH Notify

Experimental fresh install for Home Assistant OS. See the [setup, event contract and known limitations](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#dh-notify).

Экспериментальная установка с нуля для Home Assistant OS. См. [настройку и ограничения](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#русский).

## Local gate and release

The [canonical Ansible-DEV Release Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md) applies. The shared OCI publisher owns registration, receipts, verification and Resume; Notify owns its functional gate and architecture smoke assertions.

`bash digitalhouses_notify_app/tests/gate.sh` prepares isolated BuildKit dependencies and runs Python and browser tests. Default two workers; Chromium runs independently of the Python lane. Dependency layers precede source COPY. The gate must report DH_PRODUCT_GATE_PASS only after all required checks pass.

Use a committed accepted Ansible-DEV checkout, set DH_ANSIBLE_DEV_CHECKOUT to that checkout, then run `bash digitalhouses_notify_app/release.sh PR_NUMBER` for rehearsal, `--release PR_NUMBER` for publication, or `--resume PR_NUMBER` for the same prepared receipt. See [shared release contract](https://github.com/DigitalHouses/Ansible-DEV/blob/main/scripts/release/README.md). Do not run a copied product-specific release engine. HAOS acceptance is separate.

## Offline delivery marker

A batch whose delivery waited during an observed Internet sensor OFF state is prefixed with 🛜🚫 when sent after recovery. Unknown or unconfigured connectivity does not prove an outage; ordinary retries and non-internet recipients do not receive the marker. Actual multi-message batches include one localized Consolidated message heading, after the outage emoji if applicable. The last UI language saved on the app is used for newly formed batches (HA language/English fallback until selected); already frozen retries are unchanged. If the heading and multiple messages cannot fit, send separate batches. The original event and rendered history are unchanged. Already frozen retry batches retain their exact payload; tiny configured length limits may omit the marker rather than lose message content. Schema v3 adds one delivery flag transactionally when upgrading from v1/v2. Older releases cannot open v3 for delivery; take a cold app backup before downgrading and restore the matching backup if rollback is needed.

## Recipient rate limit

Use the per-recipient Limit messages per minute checkbox to enable a numeric limit of 1–3600; uncheck to disable new cooldowns (stored as 0). Default is 60. Existing values remain unchanged. Checking restores the last positive value in the current editing session, or 60 if none is available. Attempts (including retries and fragments) are paced independently by recipient; one consolidated batch is one attempt. The already reserved cooldown survives restart and configuration edits; new settings apply to the next reservation. Existing retry backoff and internet gates remain. The viewer indicates an active persisted cooldown on pending deliveries, not proof that other dependencies are available. No database schema change. Older versions may reject the new settings field; restore matching config backup for downgrade.

## History

Parameters → History: positive limit checkboxes reveal fields for maximum records 1–100,000 (default 10,000) and retention days 1–365 (default 90). Zero disables the corresponding user limit; at least one must be enabled. The system retains a ceiling of 100,000 records subject to protection of pending messages. Count original messages, not deliveries. Oldest terminal records are pruned in batches on startup, daily by age and after new events or delivery completion when over count. Pending and uncertain messages are protected, so the total can temporarily exceed the limit. Age is measured from the last terminal delivery; history depth shown is age of oldest accepted record. Statistics are sampled on entry or explicit refresh, database size includes main file and WAL; reclaimable space estimates unused SQLite pages. VACUUM is manual, requires enabled Manager, confirmed request, sufficient free disk and no in-flight delivery; may pause queue work and does not delete retained records. Toast and result report before/after bytes; busy WAL may delay physical shrink. No automatic VACUUM or new schema. Old configuration gains defaults; downgrade may require previous settings backup. Journal 2.4.0 displays natural line breaks with explicit truncation notice above its 8192-character per-field preview limit; Details retains full content within existing API budgets.
