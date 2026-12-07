"""Conservative product CI selection for the monorepo."""
import json
import os
import re
import subprocess

PRODUCT_JOBS = {
    "digitalhouses_actions_app": "aqara-switch-app",
    "digitalhouses_aqara_switch_app": "aqara-switch-app",
    "digitalhouses_zigbee_monitor_app": "zigbee-monitor-app",
    "digitalhouses_speedtest_app": "speedtest-app",
    "digitalhouses_network_app": "network-app",
    "digitalhouses_internet_app": "internet-app",
    "digitalhouses_presence_app": "presence-app",
    "digitalhouses_recorder_app": "recorder-app",
    "digitalhouses_backblaze_app": "backblaze-app",
    "digitalhouses_plex_agent": "plex-agent",
    "digitalhouses_pbs_agent": "pbs-agent",
    "digitalhouses_pve_agent": "pve-agent",
    "digitalhouses_sync_app": "sync-app",
    "digitalhouses_system_globals_app": "system-globals-app",
    "digitalhouses_notify_app": "notify-app",
    "digitalhouses-stats": "stats-server",
}
ALL_JOBS = frozenset(PRODUCT_JOBS.values())
IMAGE_JOBS = frozenset(job for job in ALL_JOBS if job.endswith("-app")) - {"speedtest-app"}
SHARED_PATHS = {
    "digitalhouses-stats/digitalhouses_stats/product_registry.json",
}
# Actual PBS parity tests read these exact sibling files, not all sibling code.
PBS_PARITY_INPUTS = {
    "digitalhouses_pve_agent/app/cli.py",
    "digitalhouses_pve_agent/dashboards/ru/10_pve_proxmox.yaml",
    "digitalhouses_backblaze_app/dashboards/ru/backblaze.yaml",
}


def is_documentation(path):
    """Known explanatory documents only; unknown/runtime paths fail closed."""
    if path in {"README.md", "AGENTS.md"}:
        return True
    if path.startswith("docs/") and path.endswith(".md"):
        return True
    root, sep, relative = path.partition("/")
    if not sep or root not in PRODUCT_JOBS:
        return False
    return (relative in {"README.md", "AGENTS.md"} or
            (relative.startswith("docs/") and relative.endswith(".md")) or
            relative == "hardware/beelink/README.md" or
            (relative.startswith("docs/screenshots/") and relative.lower().endswith((".png", ".webp"))) or
            (relative.startswith("images/") and relative.lower().endswith((".png", ".webp", ".md"))))


def validator_job(path):
    prefix = "scripts/validators/products/"
    if path.startswith(prefix) and path.endswith(".py"):
        return PRODUCT_JOBS.get("digitalhouses_" + path[len(prefix):-3])
    return None


def version_only_paths(base, head, paths):
    """A config/Dockerfile edit is metadata-only only for a sole version line."""
    patterns = {
        "config.yaml": r"""version:\s*['"]?[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?['"]?\s*(?:#.*)?""",
        "Dockerfile": r"""ARG BUILD_VERSION=['"]?[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?['"]?\s*""",
    }
    result = set()
    for path in paths:
        root, _, relative = path.partition("/")
        if root not in PRODUCT_JOBS or relative not in patterns:
            continue
        diff = subprocess.check_output(
            ["git", "diff", "--no-ext-diff", "--no-renames", "--unified=0", base, head, "--", path],
            text=True,
        ).splitlines()
        if any(line.startswith(("new file mode ", "deleted file mode ", "old mode ", "new mode ", "Binary files ")) for line in diff):
            continue
        edits = [line for line in diff if line.startswith(("+", "-"))
                 and not line.startswith(("+++ ", "--- "))]
        if (len(edits) == 2 and edits[0].startswith("-") and edits[1].startswith("+")
                and all(re.fullmatch(patterns[relative], line[1:]) for line in edits)):
            result.add(path)
    return result


# Audited test-input boundaries, not a claim that installation can never
# affect the running protocol. The monorepo Stats suite consumes its own
# HeartbeatPayload fixtures and registry; Sync uses synthetic MQTT/HA/Git
# fixtures and pinned historical views. Neither executes these PVE installer
# inputs, imports their modules, nor reads the configuration they produce.
# PVE's own suite checks installer/config/consent, actual producer payloads,
# identity, release source, migration and rollback. End-to-end installation
# acceptance remains a separate mandatory PVE responsibility as applicable.
# Keep actual producer/consumer contract files and unknown inputs conservative.
PVE_LOCAL_EDIT_INPUTS = {
    "digitalhouses_pve_agent/install.sh",
    "digitalhouses_pve_agent/app/install_config.py",
    "digitalhouses_pve_agent/bin/digitalhouses-pve-agent-update-runner",
    "digitalhouses_pve_agent/README.ru.md",
}

# PVE UPS configuration, discovery and Views are HA/MQTT contracts.
# The Stats consumer uses HTTP heartbeat payloads, release metadata and
# the registry; it neither subscribes to these MQTT topics nor loads these
# modules or Views. Keep Sync selected for the audited UPS inputs. Any
# change to telemetry, main, config, topics, dependency pins, registry,
# other/unknown inputs still takes the existing conservative route.
PVE_SYNC_INPUTS = {
    "digitalhouses_pve_agent/app/discovery_ups_setup.py",
    "digitalhouses_pve_agent/app/mqtt_bridge.py",
    "digitalhouses_pve_agent/app/ups_nut_settings.py",
    "digitalhouses_pve_agent/app/ups_policy_preflight.py",
    "digitalhouses_pve_agent/app/ups_setup.py",
    "digitalhouses_pve_agent/app/ups_setup_apply.py",
    "digitalhouses_pve_agent/app/ups_setup_runtime.py",
    "digitalhouses_pve_agent/dashboards/en/11_pve_ups.yaml",
    "digitalhouses_pve_agent/dashboards/ru/11_pve_ups.yaml",
}


def product_local_paths(base, head, paths):
    """Prove local scope using the committed diff, never caller assumptions.

    Only regular-file edits to audited local or Sync inputs and
    explicit additions or edits of PVE Python test modules qualify. Deletions, type/mode changes and
    unaudited runtime files retain conservative external-consumer scope.
    """
    candidates = {p for p in paths if p in PVE_LOCAL_EDIT_INPUTS or p in PVE_SYNC_INPUTS or
                  re.fullmatch(r"digitalhouses_pve_agent/tests/test_[^/]+[.]py", p)}
    if not candidates:
        return set()
    data = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--no-renames", "--raw", "-z",
         base, head, "--", *sorted(candidates)])
    fields = data.split(b"\0")
    if not fields or fields[-1] != b"" or len(fields[:-1]) % 2:
        return set()
    result = set()
    for header, raw_path in zip(fields[0:-1:2], fields[1:-1:2]):
        path = os.fsdecode(raw_path)
        if path not in candidates:
            return set()
        match = re.fullmatch(rb":(\d{6}) (\d{6}) [0-9a-f]+ [0-9a-f]+ ([A-Z])", header)
        if not match:
            return set()
        old, new, status = match.groups()
        if status == b"M" and old == new and new in {b"100644", b"100755"}:
            result.add(path)
        elif (status == b"A" and old == b"000000" and new == b"100644" and
              (path == "digitalhouses_pve_agent/app/ups_nut_settings.py" or
               re.fullmatch(r"digitalhouses_pve_agent/tests/test_[^/]+[.]py", path))):
            result.add(path)
    return result


def select_jobs(paths, version_metadata=(), local_changes=()):
    """Unknown/shared paths or empty diffs must run every job."""
    paths = list(paths)
    if not paths:
        return ALL_JOBS
    version_metadata = set(version_metadata)
    local_changes = set(local_changes)
    selected = set()
    contract_changes = set()
    for path in paths:
        if is_documentation(path):
            continue
        validator = validator_job(path)
        if validator:
            selected.add(validator)
            continue
        root, sep, relative = path.partition("/")
        if not sep or root not in PRODUCT_JOBS or path in SHARED_PATHS:
            return ALL_JOBS
        job = PRODUCT_JOBS[root]
        selected.add(job)
        # Metadata-only changes still test the owning product.
        if path in version_metadata or relative == "CHANGELOG.md" or (
                relative == "VERSION" and job.endswith("-agent")):
            continue
        # Verified local installer/test changes and existing isolated UI paths
        # need only the owning gate. Other paths retain conservative scope.
        if path in local_changes:
            if path in PVE_SYNC_INPUTS:
                selected.add("sync-app")
            continue
        if not (job == "network-app" and (
                path == "digitalhouses_network_app/cmd/dh-network/ui/index.html"
                or (path.startswith("digitalhouses_network_app/tests/ui_")
                    and path.endswith(".test.cjs")))):
            contract_changes.add(job)
    if contract_changes - {"stats-server"}:
        selected.update(("sync-app", "stats-server"))
    if PBS_PARITY_INPUTS.intersection(paths):
        selected.add("pbs-agent")
    # Actions and System Globals share the day/night protocol.
    if contract_changes.intersection(("aqara-switch-app", "system-globals-app")):
        selected.update(("aqara-switch-app", "system-globals-app"))
    return frozenset(selected)


def select_image_jobs(paths):
    """Preview images are needed for changed product trees, not consumers.

    Shared/unknown changes and missing diffs retain full preview coverage.
    Keep product-local paths conservative, without duplicating Docker COPY rules.
    """
    paths = list(paths)
    if not paths:
        return IMAGE_JOBS
    selected = set()
    for path in paths:
        if is_documentation(path) or validator_job(path):
            continue
        root, sep, _ = path.partition("/")
        if not sep or root not in PRODUCT_JOBS or path in SHARED_PATHS:
            return IMAGE_JOBS
        job = PRODUCT_JOBS[root]
        if job in IMAGE_JOBS:
            selected.add(job)
    return frozenset(selected)


def changed_paths(base, head):
    subprocess.run(["git", "merge-base", "--is-ancestor", base, head], check=True)
    data = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"]
    )
    return [os.fsdecode(path) for path in data.split(b"\0") if path]


def main():
    try:
        base, head = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
        paths = changed_paths(base, head)
        jobs = select_jobs(paths, version_only_paths(base, head, paths),
                           product_local_paths(base, head, paths))
        image_jobs = select_image_jobs(paths)
    except (KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Cannot establish exact diff; full validation: {exc}")
        jobs = ALL_JOBS
        image_jobs = IMAGE_JOBS
    encoded = json.dumps(sorted(jobs), separators=(",", ":"))
    images_encoded = json.dumps(sorted(image_jobs), separators=(",", ":"))
    print(f"Selected CI jobs: {encoded}")
    print(f"Selected preview image jobs: {images_encoded}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"jobs={encoded}\n")
        out.write(f"image_jobs={images_encoded}\n")


if __name__ == "__main__":
    main()
