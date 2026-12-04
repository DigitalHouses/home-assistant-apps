#!/usr/bin/env bash
# Thin product adapter; lifecycle lives in Ansible-DEV, not in this repository.
set -Eeuo pipefail
: "${DH_ANSIBLE_DEV_CHECKOUT:?Set DH_ANSIBLE_DEV_CHECKOUT to the canonical Ansible-DEV checkout}"
tool="$DH_ANSIBLE_DEV_CHECKOUT/scripts/release/ha-app-release.sh"
test -f "$tool"
case "${1:-}" in
  --release|--resume) mode=$1; shift; exec bash "$tool" "$mode" digitalhouses_notify_app "$@" ;;
  *) exec bash "$tool" digitalhouses_notify_app "$@" ;;
esac
