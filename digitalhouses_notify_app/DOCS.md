# DH Notify

Experimental fresh install for Home Assistant OS. See the [setup, event contract and known limitations](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#dh-notify).

Экспериментальная установка с нуля для Home Assistant OS. См. [настройку и ограничения](https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_notify_app#русский).

## Local gate and release

The [canonical Ansible-DEV Release Standard](https://github.com/DigitalHouses/Ansible-DEV/blob/main/docs/standards/RELEASE_STANDARD.md) applies. The shared OCI publisher owns registration, receipts, verification and Resume; Notify owns its functional gate and architecture smoke assertions.

`bash digitalhouses_notify_app/tests/gate.sh` prepares isolated BuildKit dependencies and runs Python and browser tests. Default two workers; Chromium runs independently of the Python lane. Dependency layers precede source COPY. The gate must report DH_PRODUCT_GATE_PASS only after all required checks pass.

Use a committed accepted Ansible-DEV checkout, set DH_ANSIBLE_DEV_CHECKOUT to that checkout, then run `bash digitalhouses_notify_app/release.sh PR_NUMBER` for rehearsal, `--release PR_NUMBER` for publication, or `--resume PR_NUMBER` for the same prepared receipt. See [shared release contract](https://github.com/DigitalHouses/Ansible-DEV/blob/main/scripts/release/README.md). Do not run a copied product-specific release engine. HAOS acceptance is separate.
