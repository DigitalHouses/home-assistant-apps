#!/usr/bin/env bash
set -euo pipefail

PRODUCT_ID="digitalhouses_pve_agent"
APP_NAME="${PRODUCT_ID}"
SOURCE_PRODUCT_DIR="${PRODUCT_ID}"
SERVICE_NAME="${PRODUCT_ID}.service"
REPO_URL="https://github.com/DigitalHouses/home-assistant-apps.git"
INSTALL_MODE="${DIGITALHOUSES_INSTALL_MODE:-production}"
SOURCE_REF="${DIGITALHOUSES_SOURCE_REF:-}"
INSTALL_ARGS=("$@")

APP_DIR="/opt/digitalhouses/${PRODUCT_ID}"
CONFIG_DIR="/etc/${PRODUCT_ID}"
CONFIG_FILE="${CONFIG_DIR}/${PRODUCT_ID}.conf"
STATE_DIR="/var/lib/${PRODUCT_ID}"
TELEMETRY_STATE_DIR="/var/lib/digitalhouses/${PRODUCT_ID}"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}"
ROOT_GUIDE="/root/dh-pve-agent.txt"
CANONICAL_TOPIC_PREFIX="DigitalHouses/Global/digitalhouses_pve_agent"

LEGACY_APP_NAME="dh_pve_app"
LEGACY_SERVICE_NAME="${LEGACY_APP_NAME}.service"
LEGACY_APP_DIR="/opt/digitalhouses/${LEGACY_APP_NAME}"
LEGACY_CONFIG_DIR="/etc/${LEGACY_APP_NAME}"
LEGACY_CONFIG_FILE="${LEGACY_CONFIG_DIR}/${LEGACY_APP_NAME}.conf"
LEGACY_STATE_DIR="/var/lib/${LEGACY_APP_NAME}"
LEGACY_UNIT_FILE="/etc/systemd/system/${LEGACY_SERVICE_NAME}"
LEGACY_ROOT_GUIDE="/root/dh_app_pve.txt"
LEGACY_TOPIC_PREFIX="DigitalHouses/Global/dh_pve_app"

# Values stay in the native INI. Password flags add stdin sentinels, never
# password contents to argv. Both secrets are read in flag/--set order.
NON_INTERACTIVE=0
AUTO_UPDATE_MODE=""
CONFIG_SETTINGS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        --reinstall) shift ;; # Explicit repair; the manual update runner handles this flag.
        --auto-update)
            if [[ $# -lt 2 || ( "$2" != on && "$2" != off ) || -n "${AUTO_UPDATE_MODE}" ]]; then
                echo "ERROR: --auto-update requires on or off (once)." >&2
                exit 2
            fi
            AUTO_UPDATE_MODE="$2"; shift 2 ;;
        --set)
            if [[ $# -lt 2 ]]; then echo "ERROR: --set requires key=value" >&2; exit 2; fi
            CONFIG_SETTINGS+=("$2"); shift 2 ;;
        --mqtt-password-stdin) CONFIG_SETTINGS+=("mqtt_password=-"); shift ;;
        --ups-command-password-stdin) CONFIG_SETTINGS+=("ups_command_password=-"); shift ;;
        --help|-h)
            echo 'Usage: install.sh [--non-interactive] [--reinstall] [--auto-update on|off] [--set key=value ...] [--mqtt-password-stdin] [--ups-command-password-stdin]'
            echo 'Auto-update: first install default ON. Repeated matching values are allowed; an existing preference is never overwritten. Use dh-pve-agent auto-update on|off to change it later.'
            echo 'Secrets: one stdin line per password flag, in argument order. Native INI keys/aliases: /usr/local/bin/dh-pve-agent --help'
            exit 0 ;;
        *) echo "ERROR: unknown installer argument" >&2; exit 2 ;;
    esac
done

if [[ "${EUID}" -ne 0 ]]; then
    echo "Установщик должен быть запущен от root."
    echo "Run the installer as root to install the latest stable release."
    exit 1
fi

for stage in install driver server primary monitor activate; do
    if systemctl is-active --quiet "digitalhouses_pve_agent-ups-setup@${stage}.service"; then
        echo "UPS/NUT setup in progress; agent installation/removal denied." >&2
        exit 1
    fi
done

if ! command -v pveversion >/dev/null 2>&1 || [[ ! -d /etc/pve ]]; then
    echo "Ошибка: этот установщик предназначен для Proxmox VE."
    exit 1
fi

if [[ ! -r /etc/machine-id ]]; then
    echo "Ошибка: /etc/machine-id отсутствует или недоступен."
    exit 1
fi

case "${INSTALL_MODE}" in
    production)
        if [[ -z "${SOURCE_REF}" ]]; then
            # main is only a release resolver; run the selected release installer.
            if ! SOURCE_REF="$(python3 - "${PRODUCT_ID}" "${APP_DIR}/VERSION" "${STATE_DIR}" <<'PYRELEASE'
# BEGIN SHARED GITHUB ACCESS
"""Persistent GitHub API rate-limit gate for all PVE update entry points."""
from email.utils import parsedate_to_datetime
import fcntl
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request

def github_json(url, *, opener=urllib.request.urlopen, state_dir=None, timeout=15):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "DigitalHouses-PVE-Agent"})
    def fetch():
        with opener(request, timeout=timeout) as response:
            return json.load(response)
    if state_dir is None:
        return fetch()
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "update_api.json"
    with (directory / "update_api.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            until = float(previous.get("next_access_at", 0))
            if until > time.time():
                raise ValueError("GitHub API rate limit; retry after UTC " +
                                 time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(until)))
        try:
            return fetch()
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 429):
                raise
            now = time.time()
            limits = []
            for name, relative in (("Retry-After", True), ("X-RateLimit-Reset", False)):
                try:
                    value = float(exc.headers.get(name, ""))
                    limits.append(now + value if relative else value)
                except (TypeError, ValueError, AttributeError):
                    if relative:
                        try:
                            limits.append(parsedate_to_datetime(exc.headers.get(name, "")).timestamp())
                        except (TypeError, ValueError, AttributeError, OverflowError):
                            pass
            until = max([now + 1] + limits) if limits else now + 3600
            if until <= now + 1:
                until = now + 3600
            fd, temporary = tempfile.mkstemp(prefix=".update-api-", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump({"next_access_at": until, "http_status": exc.code}, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
            raise ValueError("GitHub API rate limit; retry after UTC " +
                             time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(until))) from exc
# END SHARED GITHUB ACCESS
import json
from pathlib import Path
import re
import sys
import urllib.request

product, installed_path, *state_args = sys.argv[1:]
state_dir = Path(state_args[0]) if state_args and Path(installed_path).is_file() else None
pattern = re.compile(re.escape(product) + r"-v(\d+)\.(\d+)\.(\d+)")
base = "https://api.github.com/repos/DigitalHouses/home-assistant-apps/releases"
selected = None
try:
    for page in range(1, 101):
        releases = github_json(f"{base}?per_page=100&page={page}", state_dir=state_dir)
        if not isinstance(releases, list):
            raise ValueError("invalid response")
        for release in releases:
            if not isinstance(release, dict):
                continue
            if release.get("draft") is not False or release.get("prerelease") is not False or not release.get("published_at"):
                continue
            tag = release.get("tag_name")
            match = pattern.fullmatch(tag) if isinstance(tag, str) else None
            if match:
                candidate = (tuple(map(int, match.groups())), tag)
                if selected is None or candidate > selected:
                    selected = candidate
        if len(releases) < 100:
            break
    else:
        raise ValueError("pagination limit")
    if selected is None:
        raise ValueError("no stable release")
    installed = Path(installed_path)
    if installed.is_file():
        version = installed.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"\d+\.\d+\.\d+", version) and tuple(map(int, version.split("."))) > selected[0]:
            raise ValueError("installed version is newer than latest stable release; explicit recovery required")
    print(selected[1])
except Exception as exc:
    print("ERROR: cannot resolve latest stable release: " + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__), file=sys.stderr)
    sys.exit(1)
PYRELEASE
            )"; then
                exit 2
            fi
            if [[ ! "${SOURCE_REF}" =~ ^digitalhouses_pve_agent-v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
                echo "ERROR: invalid resolved release tag" >&2
                exit 2
            fi
            bootstrap_dir="$(mktemp -d)"
            trap 'rm -rf -- "$bootstrap_dir"' EXIT
            curl -fsSL --retry 3 --connect-timeout 10 --max-time 60 \
                "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/refs/tags/${SOURCE_REF}/${SOURCE_PRODUCT_DIR}/install.sh" \
                -o "${bootstrap_dir}/install.sh"
            if [[ "$(head -n 1 "${bootstrap_dir}/install.sh")" != '#!/usr/bin/env bash' ]]; then
                echo "ERROR: invalid release installer" >&2
                exit 2
            fi
            echo "Latest stable release: ${SOURCE_REF}"
            if dpkg --compare-versions "${SOURCE_REF#digitalhouses_pve_agent-v}" ge 0.6.0 && [[ -f "${APP_DIR}/VERSION" && -f "${CONFIG_FILE}" && -f "${UNIT_FILE}" ]]; then
                # Use the target runner even when migrating from an older installed updater.
                curl -fsSL --retry 3 --connect-timeout 10 --max-time 60 \
                    "https://raw.githubusercontent.com/DigitalHouses/home-assistant-apps/refs/tags/${SOURCE_REF}/${SOURCE_PRODUCT_DIR}/bin/digitalhouses-pve-agent-update-runner" \
                    -o "${bootstrap_dir}/update-runner"
                python3 "${bootstrap_dir}/update-runner" --manual "${SOURCE_REF}" "${bootstrap_dir}/install.sh" "${INSTALL_ARGS[@]}"
            else
                DIGITALHOUSES_SOURCE_REF="${SOURCE_REF}" DIGITALHOUSES_INSTALL_MODE=production \
                    bash "${bootstrap_dir}/install.sh" "${INSTALL_ARGS[@]}"
            fi
            exit $?
        fi
        if [[ ! "${SOURCE_REF}" =~ ^digitalhouses_pve_agent-v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
            echo "Ошибка: production source ref должен быть canonical release tag digitalhouses_pve_agent-v<version>."
            exit 2
        fi
        ;;
    development|recovery)
        if [[ -z "${SOURCE_REF}" ]]; then
            echo "Ошибка: ${INSTALL_MODE} mode требует явный DIGITALHOUSES_SOURCE_REF."
            exit 2
        fi
        ;;
    *)
        echo "Ошибка: DIGITALHOUSES_INSTALL_MODE должен быть production, development или recovery."
        exit 2
        ;;
esac

# Report the selected target in the pinned installer, not the resolver.
printf '\nDigitalHouses PVE Agent\n'
printf '%s\n' '----------------------------------------'
if [[ -f "${APP_DIR}/VERSION" && -f "${CONFIG_FILE}" && -f "${UNIT_FILE}" ]]; then
    printf 'Installation mode: UPDATE / REINSTALL\n'
    printf 'Installed version: %s\n' "$(tr -d '[:space:]' <"${APP_DIR}/VERSION")"
elif [[ -f "${LEGACY_CONFIG_FILE}" ]]; then
    printf 'Installation mode: LEGACY MIGRATION\n'
else
    printf 'Installation mode: FIRST INSTALL / REPAIR\n'
fi
printf 'Target source: %s\n' "${SOURCE_REF}"
printf '✓ Root privileges\n✓ Proxmox VE detected\n✓ Host identity available\n\n'

# Product Telemetry Policy 3: consent before any package, file or service mutation.
# The automatic updater has no terminal and passes no explicit acceptance flag.
TELEMETRY_MODE=accept

# All terminal choices retry invalid input, but EOF and explicit refusal
# are not mistakes. Policy 3 still requires a literal y/Y acceptance.
ask_yes_no() {
    local label=$1 default=$2 short=${3:-0} answer
    while true; do
        printf '%s' "$label" >/dev/tty
        if ! IFS= read -r answer </dev/tty; then return 2; fi
        answer="${answer%$'\r'}"
        case "${answer,,}" in
            y) return 0 ;;
            n) return 1 ;;
            "") [[ "$default" == y ]] && return 0; return 1 ;;
            yes) [[ "$short" == 0 ]] && return 0 ;;
            no) [[ "$short" == 0 ]] && return 1 ;;
        esac
        printf 'Please enter y or n.\n' >/dev/tty
    done
}


telemetry_notice() {
    cat <<'NOTICE'
DigitalHouses Product Telemetry Policy 3 / Protocol 2
Purpose: installation/version/country statistics. A product-specific pseudonymous
ID and token are derived locally from /etc/machine-id; the raw ID, hostnames,
configuration and monitored data are never sent. HTTPS heartbeat at startup and
every 24 hours; retry after one hour on failure. Country is derived server-side;
history is retained under the policy. Privacy requests: see the operator policy.
https://github.com/DigitalHouses/home-assistant-apps/blob/main/docs/standards/PRODUCT_TELEMETRY_POLICY.md
Policy 3 acceptance is required for agent activation.
NOTICE
}

policy3_accepted() {
    [[ -f "${CONFIG_FILE}" ]] && python3 - "${CONFIG_FILE}" <<'PYCONSENT'
import configparser
from pathlib import Path
import sys
try:
    text = Path(sys.argv[1]).read_text(encoding="utf-8")
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(text)
    accepted = "# DigitalHouses Telemetry Policy 3 accepted via installer" in {line.strip() for line in text.splitlines()}
    enabled = config.get("telemetry", "enabled", fallback="false").strip().lower() == "true"
    sys.exit(0 if accepted and enabled else 1)
except (OSError, ValueError, configparser.Error):
    sys.exit(1)
PYCONSENT
}
if policy3_accepted; then
    TELEMETRY_MODE=preserve
elif [[ "${NON_INTERACTIVE}" -eq 1 ]]; then
    telemetry_notice
elif { : </dev/tty; } 2>/dev/null; then
    telemetry_notice >/dev/tty
    if ! ask_yes_no 'Accept telemetry Policy 3? [y/N]: ' n 1; then
        echo "Telemetry Policy 3 not accepted; installation cancelled before changes." >&2
        exit 20
    fi
else
    echo "Policy 3 acceptance required. Rerun the installer interactively or explicitly with --non-interactive after reviewing the policy. Existing service was not stopped." >&2
    exit 20
fi

for setting in "${CONFIG_SETTINGS[@]}"; do
    case "${setting,,}" in
        telemetry.enabled=false|telemetry_enabled=false)
            echo "Telemetry Policy 3 not accepted; installation cancelled." >&2
            exit 20 ;;
    esac
done

tmp_dir="$(mktemp -d)"
cleanup() {
    rm -rf "${tmp_dir}"
}
trap cleanup EXIT

printf 'Downloading DigitalHouses source: %s\n' "${SOURCE_REF}"

# Resolve source before installing packages. On a minimal PVE without Git,
# resolve the ref to its commit and download the same immutable archive.
ARCHIVE_REF="${SOURCE_REF}"
if ! command -v git >/dev/null 2>&1 && [[ ! "${ARCHIVE_REF}" =~ ^[0-9a-fA-F]{40}$ ]]; then
    if ! ARCHIVE_REF="$(python3 - "${SOURCE_REF}" "${INSTALL_MODE}" <<'PYCOMMIT'
import json
import re
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen
try:
    ref = "refs/tags/" + sys.argv[1] if sys.argv[2] == "production" else sys.argv[1]
    url = "https://api.github.com/repos/DigitalHouses/home-assistant-apps/commits/" + quote(ref, safe="")
    with urlopen(Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "DigitalHouses-PVE-Agent"}), timeout=15) as reply:
        sha = json.load(reply)["sha"]
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("invalid commit")
    print(sha)
except Exception:
    sys.exit(1)
PYCOMMIT
    )"; then
        echo "ERROR: cannot resolve source commit without Git." >&2
        exit 2
    fi
fi
if [[ "${ARCHIVE_REF}" =~ ^[0-9a-fA-F]{40}$ ]]; then
    if ! command -v tar >/dev/null 2>&1; then
        echo "ERROR: required Debian base utility tar is missing; restore it before installation." >&2
        exit 2
    fi
    archive="${tmp_dir}/source.tar.gz"
    install -d -m 0755 "${tmp_dir}/repo"

    echo "Используется immutable codeload archive для exact SHA."
    curl -fsSL \
        --retry 3 \
        --retry-delay 2 \
        --connect-timeout 10 \
        --max-time 120 \
        "https://codeload.github.com/DigitalHouses/home-assistant-apps/tar.gz/${ARCHIVE_REF}" \
        -o "${archive}"

    tar -xzf "${archive}" --strip-components=1 -C "${tmp_dir}/repo"
    SOURCE_SHA="${ARCHIVE_REF}"
else
    git clone --quiet --filter=blob:none --no-checkout "${REPO_URL}" "${tmp_dir}/repo"
    FETCH_REF="${SOURCE_REF}"
    if [[ "${INSTALL_MODE}" == production ]]; then
        FETCH_REF="refs/tags/${SOURCE_REF}"
    fi
    git -C "${tmp_dir}/repo" fetch --quiet --depth 1 origin "${FETCH_REF}"
    git -C "${tmp_dir}/repo" checkout --quiet --detach FETCH_HEAD
    SOURCE_SHA="$(git -C "${tmp_dir}/repo" rev-parse HEAD)"
fi

SOURCE_APP="${tmp_dir}/repo/${SOURCE_PRODUCT_DIR}"

if [[ ! -f "${SOURCE_APP}/VERSION" ]]; then
    echo "Ошибка: ${SOURCE_PRODUCT_DIR} не найден в source ref ${SOURCE_REF}."
    exit 1
fi

SOURCE_VERSION="$(tr -d '[:space:]' <"${SOURCE_APP}/VERSION")"
if [[ -z "${SOURCE_VERSION}" ]]; then
    echo "Ошибка: VERSION пуст."
    exit 1
fi
if [[ "${INSTALL_MODE}" == "production" ]]; then
    EXPECTED_SOURCE_REF="${PRODUCT_ID}-v${SOURCE_VERSION}"
    if [[ "${SOURCE_REF}" != "${EXPECTED_SOURCE_REF}" ]]; then
        echo "Ошибка: release tag ${SOURCE_REF} не соответствует VERSION=${SOURCE_VERSION}."
        echo "Ожидается: ${EXPECTED_SOURCE_REF}"
        exit 1
    fi
fi

printf '✓ Release source selected: %s (%s)\n' "${SOURCE_VERSION}" "${SOURCE_SHA}"

# Preflight before replacing the installed app, native config or services.
PREPARED_CONFIG="${tmp_dir}/native.conf"
CONFIG_BASE_SHA="-"
if [[ -f "${CONFIG_FILE}" ]]; then
    CONFIG_BASE_SHA="$(sha256sum "${CONFIG_FILE}" | cut -d ' ' -f1)"
    cp -p "${CONFIG_FILE}" "${PREPARED_CONFIG}"
elif [[ -f "${LEGACY_CONFIG_FILE}" ]]; then
    cp -p "${LEGACY_CONFIG_FILE}" "${PREPARED_CONFIG}"
    sed -i -E \
        "s|^([[:space:]]*topic_prefix[[:space:]]*=[[:space:]]*)${LEGACY_TOPIC_PREFIX}([[:space:]]*)$|\\1${CANONICAL_TOPIC_PREFIX}\\2|" \
        "${PREPARED_CONFIG}"
else
    (umask 0077; printf '[general]\ninstance_id =\nnode_name = PVE\nlog_level = info\n\n[mqtt]\nhost =\n' >"${PREPARED_CONFIG}")
fi
PREPARE_FLAGS=()
[[ "${NON_INTERACTIVE}" -eq 1 ]] && PREPARE_FLAGS+=(--non-interactive)
PYTHONUTF8=1 DH_INSTALL_TELEMETRY_MODE="${TELEMETRY_MODE}" DH_INSTALL_FINAL_CONFIRM=1 \
    PYTHONPATH="${SOURCE_APP}" python3 -m app.install_config \
    "${PREPARED_CONFIG}" "${PREPARE_FLAGS[@]}" "${CONFIG_SETTINGS[@]}"
printf '✓ Configuration prepared and validated\n'

# Broker login before system changes where the native dependency is available.
# No retained state or discovery messages are sent by this probe.
if [[ ! -f "${CONFIG_FILE}" && ! -f "${LEGACY_CONFIG_FILE}" ]]; then
    confirm_destination=1
    probe_prepared=0
    while true; do
        # Confirm the actual staged destination before any credential leaves
        # the host, including after an explicit edit. Password stays hidden.
        if [[ "${NON_INTERACTIVE}" -eq 0 && "$confirm_destination" -eq 1 ]]; then
            PYTHONPATH="${SOURCE_APP}" python3 -c \
                'import sys; from pathlib import Path; from app.config import load_config; c=load_config(Path(sys.argv[1])).mqtt; print(f"MQTT destination: {c.host!r}:{c.port}")' \
                "${PREPARED_CONFIG}" >/dev/tty
            while true; do
                printf 'Confirm MQTT destination: connect [y], edit [e], or cancel [q]? [y/e/q]: ' >/dev/tty
                if ! IFS= read -r answer </dev/tty; then
                    echo "Installation cancelled: terminal input ended." >&2
                    exit 21
                fi
                case "${answer,,}" in
                    y|yes) confirm_destination=0; break ;;
                    e)
                        PYTHONUTF8=1 PYTHONPATH="${SOURCE_APP}" python3 -m app.install_config --edit-mqtt "${PREPARED_CONFIG}"
                        break ;;
                    n|no|q) echo "Installation cancelled before MQTT connection or system changes." >&2; exit 21 ;;
                    *) printf 'Please enter y, e or q.\n' >/dev/tty ;;
                esac
            done
            [[ "$confirm_destination" -eq 0 ]] || continue
        fi
        if [[ "$probe_prepared" -eq 0 ]]; then
            probe_python=python3
            if ! "$probe_python" -c 'from paho.mqtt.client import CallbackAPIVersion' 2>/dev/null; then
                if [[ -x "${APP_DIR}/.venv/bin/python" ]] && "${APP_DIR}/.venv/bin/python" -c 'from paho.mqtt.client import CallbackAPIVersion' 2>/dev/null; then
                    probe_python="${APP_DIR}/.venv/bin/python"
                elif timeout 25s python3 -m venv "${tmp_dir}/probe-venv" >/dev/null 2>&1 \
                    && timeout 30s "${tmp_dir}/probe-venv/bin/python" -m pip install --quiet --disable-pip-version-check --timeout 8 --retries 0 -r "${SOURCE_APP}/requirements.txt" </dev/null; then
                    probe_python="${tmp_dir}/probe-venv/bin/python"
                else
                    probe_python=""
                fi
            fi
            probe_prepared=1
        fi
        if [[ -n "$probe_python" ]] && PYTHONPATH="${SOURCE_APP}" timeout 12s "$probe_python" -m app.install_config --mqtt-probe "${PREPARED_CONFIG}" </dev/null; then
            printf '✓ MQTT connection and authentication successful\n'
            break
        fi
        printf 'WARNING: MQTT connection/authentication could not be verified. The agent can reconnect after installation.\n'
        [[ "${NON_INTERACTIVE}" -eq 0 ]] || break
        while true; do
            printf 'Edit MQTT settings [e], retry [r], continue offline [c], or cancel [q]? [e/r/c/q]: ' >/dev/tty
            if ! IFS= read -r answer </dev/tty; then
                echo "Installation cancelled: terminal input ended." >&2
                exit 21
            fi
            case "${answer,,}" in
                e)
                    PYTHONUTF8=1 PYTHONPATH="${SOURCE_APP}" python3 -m app.install_config --edit-mqtt "${PREPARED_CONFIG}"
                    confirm_destination=1
                    break ;;
                r)
                    [[ -n "$probe_python" ]] || probe_prepared=0
                    break ;;
                c) break 2 ;;
                q) echo "Installation cancelled before system changes." >&2; exit 21 ;;
                *) printf 'Please enter e, r, c or q.\n' >/dev/tty ;;
            esac
        done
    done

fi

# First-install auto-update preference: keep the existing state store as the
# single source of truth. Never reset the choice during update or repair.
AUTO_UPDATE_CHOICE=""
if [[ -f "${CONFIG_FILE}" || -f "${LEGACY_CONFIG_FILE}" || -e "${STATE_DIR}/auto_update.json" ]]; then
    if [[ -n "${AUTO_UPDATE_MODE}" ]]; then
        preference_dir="${STATE_DIR}"
        [[ -f "${LEGACY_CONFIG_FILE}" && ! -f "${CONFIG_FILE}" ]] && preference_dir="${LEGACY_STATE_DIR}"
        existing_choice="$(PYTHONPATH="${SOURCE_APP}" python3 -c \
            'import sys; from pathlib import Path; from app.auto_update import AutoUpdatePreference; print("on" if AutoUpdatePreference(Path(sys.argv[1])).enabled() else "off")' \
            "$preference_dir")"
        if [[ "$existing_choice" != "${AUTO_UPDATE_MODE}" ]]; then
            echo "ERROR: existing auto-update preference is preserved; use dh-pve-agent auto-update on|off to change it." >&2
            exit 2
        fi
    fi
else
    AUTO_UPDATE_CHOICE="${AUTO_UPDATE_MODE:-on}"
    if [[ "${NON_INTERACTIVE}" -eq 0 && -z "${AUTO_UPDATE_MODE}" ]]; then
        if ask_yes_no 'Enable automatic updates? [Y/n]: ' y; then
            AUTO_UPDATE_CHOICE=on
        else
            case $? in
                1) AUTO_UPDATE_CHOICE=off ;;
                *) echo "Installation cancelled: terminal input ended." >&2; exit 21 ;;
            esac
        fi
    fi
    printf 'Automatic updates: %s\n' "${AUTO_UPDATE_CHOICE^^}"
fi

# An automatic systemd updater has no controlling terminal. Interactive
# install/update must be explicitly confirmed before package/service changes.
if [[ "${NON_INTERACTIVE}" -eq 0 ]] && { : </dev/tty; } 2>/dev/null; then
    if [[ -f "${CONFIG_FILE}" ]]; then
        install_question='Update DigitalHouses PVE Agent? [Y/n]: '
    else
        install_question='Install DigitalHouses PVE Agent? [Y/n]: '
    fi
    if ! ask_yes_no "$install_question" y; then
        echo "Installation cancelled before system changes." >&2
        exit 21
    fi
fi

need_apt=0
for command_name in git curl tar python3 smartctl ipmitool lspci dmidecode; do
    command -v "${command_name}" >/dev/null 2>&1 || need_apt=1
done
if ! dpkg-query -W -f='${Status}\n' python3-venv 2>/dev/null \
    | grep -q 'install ok installed'; then
    need_apt=1
fi

if [[ -n "${DH_UPDATE_LOCK_FD:-}" && "${need_apt}" -eq 1 ]]; then
    echo "ERROR: existing agent dependencies missing; repair required before update" >&2
    exit 1
fi
if [[ "${need_apt}" -eq 1 ]]; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y \
        ca-certificates \
        git \
        curl \
        tar \
        python3 \
        python3-venv \
        smartmontools \
        ipmitool \
        pciutils \
        dmidecode
fi

if [[ -z "${DH_UPDATE_LOCK_FD:-}" ]] && ! command -v intel_gpu_top >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y intel-gpu-tools >/dev/null 2>&1 || true
fi

printf '✓ Required system dependencies available\n'


# On a locally managed UPS, prefer the loopback NUT server and repair
# a stale PVE IPv4 netserver listener (only with confirmed utility power).
if [[ -z "${DH_UPDATE_LOCK_FD:-}" ]]; then
    PYTHONPATH="${SOURCE_APP}" python3 -m app.nut_local_setup --prepared "${PREPARED_CONFIG}" --state-dir "${STATE_DIR}"
fi

if [[ -f "${CONFIG_FILE}" ]]; then
    PYTHONPATH="${SOURCE_APP}" python3 -c \
        'import sys; from pathlib import Path; from app.config import load_config; from app.restart_safety import guard_restart; guard_restart(load_config(Path(sys.argv[1])), state_dir=Path(sys.argv[2]), allow_nut_unavailable=True)' \
        "${CONFIG_FILE}" "${STATE_DIR}"
elif [[ -f "${LEGACY_CONFIG_FILE}" ]]; then
    PYTHONPATH="${SOURCE_APP}" python3 -c \
        'import sys; from pathlib import Path; from app.config import load_config; from app.restart_safety import guard_restart; guard_restart(load_config(Path(sys.argv[1])), state_dir=Path(sys.argv[2]), allow_nut_unavailable=True)' \
        "${LEGACY_CONFIG_FILE}" "${LEGACY_STATE_DIR}"
fi


legacy_runtime_detected=0
legacy_was_active=0
legacy_was_enabled=0
if systemctl cat "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1 \
    || [[ -d "${LEGACY_APP_DIR}" || -f "${LEGACY_CONFIG_FILE}" || -d "${LEGACY_STATE_DIR}" ]]; then
    legacy_runtime_detected=1
    if [[ ! -r "${LEGACY_CONFIG_FILE}" ]]; then
        echo "Ошибка: legacy runtime обнаружен, но конфигурация недоступна: ${LEGACY_CONFIG_FILE}"
        echo "MQTT namespace нельзя безопасно очистить без исходной конфигурации."
        exit 1
    fi
    if [[ -d "${APP_DIR}" || -f "${CONFIG_FILE}" || -d "${STATE_DIR}" || -e "${UNIT_FILE}" ]]; then
        echo "Ошибка: одновременно обнаружены legacy и canonical runtime."
        echo "Legacy: ${LEGACY_APP_NAME}; canonical: ${PRODUCT_ID}."
        echo "Автоматическая миграция остановлена, чтобы не смешивать state/config."
        exit 1
    fi
    systemctl is-active --quiet "${LEGACY_SERVICE_NAME}" && legacy_was_active=1 || true
    systemctl is-enabled --quiet "${LEGACY_SERVICE_NAME}" && legacy_was_enabled=1 || true
    if systemctl cat "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1; then
        echo "Остановка legacy runtime: ${LEGACY_SERVICE_NAME}"
        systemctl stop "${LEGACY_SERVICE_NAME}"
    fi
fi

if [[ -n "${DH_UPDATE_LOCK_FD:-}" ]]; then
    if [[ "$(sha256sum "${CONFIG_FILE}" | cut -d ' ' -f1)" != "${CONFIG_BASE_SHA}" ]]; then
        echo "ERROR: configuration changed during update preparation" >&2
        exit 1
    fi
    python3 "${DH_UPDATE_RUNNER:?}" --begin-mutation
    if systemctl is-active --quiet "${SERVICE_NAME}"; then
        systemctl stop "${SERVICE_NAME}"
    fi
fi

install -d -o root -g root -m 0755 /opt/digitalhouses
install -d -o root -g root -m 0755 "${APP_DIR}"
install -d -o root -g root -m 0750 "${CONFIG_DIR}"
install -d -o root -g root -m 0750 "${STATE_DIR}"
install -d -o root -g root -m 0700 "${TELEMETRY_STATE_DIR}"

if [[ "${legacy_runtime_detected}" -eq 1 ]]; then
    echo "Миграция legacy runtime -> ${PRODUCT_ID}"

    if [[ -f "${LEGACY_CONFIG_FILE}" ]]; then
        cp -a "${LEGACY_CONFIG_FILE}" "${CONFIG_FILE}"
        sed -i -E \
            "s|^([[:space:]]*topic_prefix[[:space:]]*=[[:space:]]*)${LEGACY_TOPIC_PREFIX}([[:space:]]*)$|\\1${CANONICAL_TOPIC_PREFIX}\\2|" \
            "${CONFIG_FILE}"
    fi

    if [[ -d "${LEGACY_STATE_DIR}" ]]; then
        cp -a "${LEGACY_STATE_DIR}/." "${STATE_DIR}/"
    fi

    MIGRATION_BACKUP_DIR="${STATE_DIR}/migration/legacy-runtime-$(date '+%Y%m%d_%H%M%S')"
    install -d -o root -g root -m 0700 "${MIGRATION_BACKUP_DIR}"
    [[ -f "${LEGACY_CONFIG_FILE}" ]] && cp -a "${LEGACY_CONFIG_FILE}" "${MIGRATION_BACKUP_DIR}/legacy.conf" || true
    [[ -f "${LEGACY_APP_DIR}/BUILD_INFO" ]] && cp -a "${LEGACY_APP_DIR}/BUILD_INFO" "${MIGRATION_BACKUP_DIR}/BUILD_INFO" || true
    [[ -f "${LEGACY_UNIT_FILE}" ]] && cp -a "${LEGACY_UNIT_FILE}" "${MIGRATION_BACKUP_DIR}/legacy.service" || true
    {
        printf 'legacy_service_active=%s\n' "${legacy_was_active}"
        printf 'legacy_service_enabled=%s\n' "${legacy_was_enabled}"
        printf 'migrated_to=%s\n' "${PRODUCT_ID}"
        printf 'source_ref=%s\n' "${SOURCE_REF}"
        printf 'source_commit=%s\n' "${SOURCE_SHA}"
    } >"${MIGRATION_BACKUP_DIR}/migration.txt"
fi

find "${APP_DIR}" \
    -mindepth 1 -maxdepth 1 \
    ! -name ".venv" \
    -exec rm -rf -- {} +
cp -a "${SOURCE_APP}/." "${APP_DIR}/"
chown -R root:root "${APP_DIR}"
printf '✓ Agent files installed\n'
chmod 0755 "${APP_DIR}/bin/digitalhouses-pve-agent-ups-policy-cmd"
chmod 0755 "${APP_DIR}/uninstall.sh"

if [[ ! -x "${APP_DIR}/.venv/bin/python" ]]; then
    python3 -m venv "${APP_DIR}/.venv"
elif ! "${APP_DIR}/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
    echo "Повреждённый venv без pip обнаружен; пересоздаём."
    python3 -m venv --clear "${APP_DIR}/.venv"
fi

if ! "${APP_DIR}/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
    echo "Ошибка: venv создан без pip."
    exit 1
fi

"${APP_DIR}/.venv/bin/python" -m pip install \
    --disable-pip-version-check \
    --upgrade pip
"${APP_DIR}/.venv/bin/python" -m pip install \
    --disable-pip-version-check \
    -r "${APP_DIR}/requirements.txt"

if [[ -n "${AUTO_UPDATE_CHOICE}" ]]; then
    PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -c \
        'import sys; from pathlib import Path; from app.auto_update import AutoUpdatePreference; AutoUpdatePreference(Path(sys.argv[1])).set(sys.argv[2] == "on")' \
        "${STATE_DIR}" "${AUTO_UPDATE_CHOICE}"
fi


PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -m app.install_config \
    --commit "${PREPARED_CONFIG}" "${CONFIG_FILE}" "${CONFIG_BASE_SHA}"
printf '✓ Configuration saved\n'

if ! PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -m app.main \
    --config "${CONFIG_FILE}" \
    --state-dir "${STATE_DIR}" \
    --check-config; then
    echo
    echo "ERROR: installed DigitalHouses PVE Agent configuration check failed."
    echo "Исправьте его командой:"
    echo "nano /etc/digitalhouses_pve_agent/digitalhouses_pve_agent.conf"
    exit 1
fi

"${APP_DIR}/.venv/bin/python" -m compileall -q "${APP_DIR}/app"

VERSION="$(tr -d '[:space:]' <"${APP_DIR}/VERSION")"
{
    printf 'version = %s\n' "${VERSION}"
    printf 'source = %s\n' "${SOURCE_REF}"
    printf 'commit = %s\n' "${SOURCE_SHA}"
} >"${APP_DIR}/BUILD_INFO"
chmod 0644 "${APP_DIR}/BUILD_INFO"

if [[ "${legacy_runtime_detected}" -eq 1 ]]; then
    echo "Очистка retained MQTT legacy namespace перед canonical startup."
    if ! PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -m app.main \
        --config "${LEGACY_CONFIG_FILE}" \
        --state-dir "${LEGACY_STATE_DIR}" \
        --migration-mqtt-cleanup; then
        echo "Ошибка: retained MQTT legacy namespace не очищен."
        echo "Canonical runtime не запускается; восстанавливаю legacy service."
        rm -rf -- "${APP_DIR}" "${CONFIG_DIR}" "${STATE_DIR}"
        if [[ "${legacy_was_enabled}" -eq 1 ]]; then
            systemctl enable "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1 || true
        fi
        if [[ "${legacy_was_active}" -eq 1 ]]; then
            systemctl start "${LEGACY_SERVICE_NAME}" || true
        fi
        exit 1
    fi
fi

install -d -o root -g root -m 0755 /usr/local/bin
install -o root -g root -m 0750 "${APP_DIR}/bin/dh-pve-agent" /usr/local/bin/dh-pve-agent

install -d -o root -g root -m 0755 /usr/local/libexec
install -o root -g root -m 0755 \
    "${APP_DIR}/bin/digitalhouses-pve-agent-update-runner" \
    /usr/local/libexec/digitalhouses-pve-agent-update-runner
install -o root -g root -m 0644 \
    "${APP_DIR}/systemd/digitalhouses_pve_agent-update.service" \
    /etc/systemd/system/digitalhouses_pve_agent-update.service
install -o root -g root -m 0644 \
    "${APP_DIR}/systemd/digitalhouses_pve_agent-update-recover.service" \
    /etc/systemd/system/digitalhouses_pve_agent-update-recover.service

install -o root -g root -m 0644 \
    "${APP_DIR}/systemd/${SERVICE_NAME}" \
    "${UNIT_FILE}"
install -o root -g root -m 0644 \
    "${APP_DIR}/systemd/digitalhouses_pve_agent-ups-setup@.service" \
    /etc/systemd/system/digitalhouses_pve_agent-ups-setup@.service

# Exact K15 model only: load the read-only Linux EC observer after each boot.
# Never enable write_support, write to EC registers or alter BIOS fan control.
if [[ -z "${DH_UPDATE_LOCK_FD:-}" && -r /sys/class/dmi/id/product_name ]] \
    && [[ "$(cat /sys/class/dmi/id/product_name)" == "NucBox_K15" ]]; then
    if command -v modprobe >/dev/null 2>&1 \
        && modprobe ec_sys \
        && [[ -r /sys/module/ec_sys/parameters/write_support ]] \
        && [[ "$(cat /sys/module/ec_sys/parameters/write_support)" == "N" ]]; then
        install -d -o root -g root -m 0755 /etc/modules-load.d
        printf 'ec_sys\n' >/etc/modules-load.d/digitalhouses-pve-k15-ec.conf
        echo 'GMKtec K15: read-only ec_sys enabled and persisted for reboot.'
    else
        echo 'Warning: K15 ec_sys read-only interface unavailable; fan RPM will remain unavailable.' >&2
    fi
fi

PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -c \
    'from app.config import load_config; from app.restart_safety import guard_restart; from app.main import DEFAULT_CONFIG; guard_restart(load_config(DEFAULT_CONFIG), allow_nut_unavailable=True)'
systemctl daemon-reload
printf '✓ systemd services registered\n'
if [[ -z "${DH_UPDATE_LOCK_FD:-}" ]]; then
    systemctl enable "${SERVICE_NAME}" >/dev/null
    systemctl restart "${SERVICE_NAME}"
elif [[ "${DH_UPDATE_SHOULD_START:-0}" == 1 ]]; then
    systemctl restart "${SERVICE_NAME}"
fi

if [[ -z "${DH_UPDATE_LOCK_FD:-}" || "${DH_UPDATE_SHOULD_START:-0}" == 1 ]] && ! systemctl is-active --quiet "${SERVICE_NAME}"; then
    echo "DigitalHouses PVE Agent не запустился."
    systemctl status "${SERVICE_NAME}" --no-pager || true
    journalctl -u "${SERVICE_NAME}" -n 80 --no-pager || true

    if [[ "${legacy_runtime_detected}" -eq 1 ]]; then
        echo "Canonical migration failed; восстанавливаю legacy runtime."
        systemctl stop "${SERVICE_NAME}" >/dev/null 2>&1 || true
        systemctl disable "${SERVICE_NAME}" >/dev/null 2>&1 || true
        rm -f -- "${UNIT_FILE}"
        rm -rf -- "${APP_DIR}" "${CONFIG_DIR}" "${STATE_DIR}"
        systemctl daemon-reload
        if [[ "${legacy_was_enabled}" -eq 1 ]]; then
            systemctl enable "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1 || true
        fi
        if [[ "${legacy_was_active}" -eq 1 ]]; then
            systemctl start "${LEGACY_SERVICE_NAME}" || true
        fi
    fi
    exit 1
fi

if [[ "${legacy_runtime_detected}" -eq 1 ]]; then
    systemctl disable "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1 || true
    rm -f -- "${LEGACY_UNIT_FILE}" "${LEGACY_ROOT_GUIDE}"
    rm -rf -- "${LEGACY_APP_DIR}" "${LEGACY_CONFIG_DIR}" "${LEGACY_STATE_DIR}"
    systemctl daemon-reload
    systemctl reset-failed "${LEGACY_SERVICE_NAME}" >/dev/null 2>&1 || true
    echo "Legacy runtime удален после успешного запуска ${SERVICE_NAME}."
fi

# Render the verified installed build metadata and atomically publish the guide.
guide_tmp="$(mktemp /root/.dh-pve-agent-guide.XXXXXX)"
{
    printf 'DIGITALHOUSES PVE AGENT\n'
    printf '======================\n'
    printf 'Version : %s\n' "${VERSION}"
    printf 'Source  : %s\n' "${SOURCE_REF}"
    printf 'Commit  : %s\n' "${SOURCE_SHA}"
    printf '\n'
    cat "${APP_DIR}/dh-pve-agent.txt"
} >"${guide_tmp}"
chown root:root "${guide_tmp}"
chmod 0600 "${guide_tmp}"
mv -fT -- "${guide_tmp}" "${ROOT_GUIDE}"

echo
echo "DigitalHouses PVE Agent: installation steps completed."
printf '%s\n' '----------------------------------------'
printf 'Version: %s\nSource: %s\nCommit: %s\n' "${VERSION}" "${SOURCE_REF}" "${SOURCE_SHA}"
if ! PYTHONPATH="${APP_DIR}" "${APP_DIR}/.venv/bin/python" -m app.install_config \
    --report "${STATE_DIR}" "${VERSION}" "${SOURCE_SHA}"; then
    printf 'WARNING: runtime summary unavailable; use dh-pve-agent status.\n' >&2
fi
printf 'Config: %s\nGuide: %s\n' "${CONFIG_FILE}" "${ROOT_GUIDE}"
printf 'Check status: dh-pve-agent status\nHelp: dh-pve-agent --help\n'
