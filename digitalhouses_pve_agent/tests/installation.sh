#!/usr/bin/env bash
# Run on a clean test PVE host with the prepared product's installer and its arguments.
# Installation acceptance is based on the installed agent's public STATUS only.
set -u

if (( $# == 0 )); then
    echo 'FAIL: supply the prepared installer and its arguments'
    exit 1
fi

bash "$@"

deadline=$((SECONDS + 300))
while :; do
    if status=$(dh-pve-agent status 2>&1) &&
        grep -Eq '^[[:space:]]*Service:[[:space:]]+active/running' <<<"$status" &&
        grep -Eq '^[[:space:]]*State:[[:space:]]+CONNECTED[[:space:]]*$' <<<"$status" &&
        grep -Eq '^[[:space:]]*Data:[[:space:]]+LIVE' <<<"$status" &&
        ! grep -Eiq 'unavailable|unknown|disconnected|not[ _-]+connected|not accepted|blocked|^[[:space:]]*Error:|^[[:space:]]*Publish:[[:space:]]+(pending|failed|timeout)' <<<"$status"; then
        printf '%s\nPASS: Installation\n' "$status"
        exit 0
    fi

    if (( SECONDS >= deadline )); then
        printf '%s\nFAIL: Installation\n' "$status"
        exit 1
    fi
    sleep 5
done
