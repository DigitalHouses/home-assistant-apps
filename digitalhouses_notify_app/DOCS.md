# DH Notify

Experimental fresh install for Home Assistant OS. See the [setup, event contract and known limitations](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#dh-notify).

Экспериментальная установка с нуля для Home Assistant OS. См. [настройку и ограничения](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#русский).

## Local gate and release

The [canonical Ansible-DEV Release Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md) applies. The shared OCI publisher owns registration, receipts, verification and Resume; Notify owns its functional gate and architecture smoke assertions.

`bash digitalhouses_notify_app/tests/gate.sh` prepares isolated BuildKit dependencies and runs Python and browser tests. Default two workers; Chromium runs independently of the Python lane. Dependency layers precede source COPY. The gate must report DH_PRODUCT_GATE_PASS only after all required checks pass.

Use a committed accepted Ansible-DEV checkout, set DH_ANSIBLE_DEV_CHECKOUT to that checkout, then run `bash digitalhouses_notify_app/release.sh PR_NUMBER` for rehearsal, `--release PR_NUMBER` for publication, or `--resume PR_NUMBER` for the same prepared receipt. See [shared release contract](https://github.com/DigitalHouses/Ansible-DEV/blob/main/scripts/release/README.md). Do not run a copied product-specific release engine. HAOS acceptance is separate.

## Offline delivery marker

A batch whose delivery waited during an observed Internet sensor OFF state is prefixed with 🛜🚫 when sent after recovery. Unknown or unconfigured connectivity does not prove an outage; ordinary retries and non-internet recipients do not receive the marker. The original event and rendered history are unchanged. Already frozen retry batches retain their exact payload; tiny configured length limits may omit the marker rather than lose message content. Schema v3 adds one delivery flag transactionally when upgrading from v1/v2. Older releases cannot open v3 for delivery; take a cold app backup before downgrading and restore the matching backup if rollback is needed.

## Recipient rate limit

Messages per minute: integer 0–3600, default 60 for existing and new recipients; 0 disables new cooldowns. Attempts (including retries and fragments) are paced independently by recipient; one consolidated batch is one attempt. The already reserved cooldown survives restart and configuration edits; new settings apply to the next reservation. Existing retry backoff and internet gates remain. The viewer indicates an active persisted cooldown on pending deliveries, not proof that other dependencies are available. No database schema change. Older versions may reject the new settings field; restore matching config backup for downgrade.
