"""User-facing diagnostic categories projected from existing PBS/Storage observations.

No I/O, polling, timers, event generation or reclassification of SMART counters.
"""
from __future__ import annotations

CATEGORIES = {
    "backup": "Резервное копирование",
    "sync": "Синхронизация",
    "maintenance": "Обслуживание PBS",
    "capacity": "Свободное место",
    "datastore": "Хранилище",
    "disk": "Физические диски",
    "zfs": "ZFS",
    "monitoring": "Мониторинг",
}


def project(native: dict, sample: dict, config) -> dict:
    """ON = confirmed incident; OFF = known clear; UNKNOWN = insufficient evidence.

    Monitoring reports missing required observations; the affected categories
    are unavailable rather than pretending that no problem exists.
    """
    items = {key: {} for key in CATEGORIES}
    unknown = set()
    diagnostics = sample.get("storage_diagnostics") or {}
    zfs = sample.get("zfs") or {}
    disks = sample.get("disks") or []
    stores = sample.get("datastores") or []
    native_errors = native.get("errors") or []
    native_ok = bool(native.get("pbs_version"))

    def add(category, key, code, facts, severity="DEGRADED"):
        items[category][key] = {
            "key": key, "type": code, "severity": severity, "facts": facts,
        }

    def gap(key, source, reason, *affected):
        unknown.update(affected)
        add("monitoring", key, "collection_unavailable",
            {"source": source, "reason": reason}, "DEGRADED")

    if not native_ok:
        gap("pbs_api", "PBS API", "; ".join(map(str, native_errors)) or "UNAVAILABLE",
            "backup", "sync", "maintenance")
    else:
        for error in native_errors:
            error = str(error)
            affected = ()
            if error.startswith(("backup tasks:", "snapshots ", "backup inventory")):
                affected = ("backup",)
            elif error.startswith(("sync_jobs", "Pull Sync")):
                affected = ("sync",)
            elif error.startswith(("verify_jobs", "prune_jobs", "GC ")):
                affected = ("maintenance",)
            elif error.startswith("datastore config:"):
                affected = ("backup", "sync", "maintenance", "datastore", "capacity")
            gap("native:" + error, "PBS API", error, *affected)
        if native.get("backup_groups_status") != "COMPLETE":
            unknown.add("backup")
            if not native_errors:
                gap("backup_inventory", "Инвентаризация копий",
                    native.get("backup_groups_status") or "UNKNOWN", "backup")
        if native.get("task_history_status") != "AVAILABLE":
            unknown.add("backup")
            if not any(str(e).startswith("backup tasks:") for e in native_errors):
                gap("backup_tasks", "История задач PBS",
                    native.get("task_history_status") or "UNKNOWN", "backup")
        for row in native.get("backups") or []:
            if row.get("status") == "UNAVAILABLE":
                unknown.add("backup")

    # Existing native incidents and authoritative library active events.
    # Job failures are represented by current job rows below, not duplicated.
    for p in sample.get("problems") or []:
        code = p.get("type") or "unknown"
        facts = p.get("facts") or {}
        key = p.get("key") or code
        severity = p.get("severity") or "DEGRADED"
        if code in ("backup_overdue", "backup_failed"):
            add("backup", key, code, facts, severity)
        elif code == "sync_overdue" and facts.get("reason_code") == "overdue":
            add("sync", key, code, facts, severity)
        elif code == "disk_space_low":
            add("capacity", key, code, facts, severity)
        elif p.get("library"):
            object_id = str(facts.get("object_id") or "")
            if code == "disk_health" or object_id.startswith("disk:"):
                category = "disk"
            elif object_id.startswith(("zpool:", "zfs-vdev:", "zfs:")):
                category = "zfs"
            elif object_id.startswith(("fs:", "lv:", "lvm:")):
                category = "datastore"
            else:
                # Preserve unclassified authoritative storage incidents, not raw counters.
                category = "monitoring"
            details = dict(facts)
            disk = next((row for row in disks if row.get("diagnostic_id") == object_id), None)
            if disk is not None:
                details.update({k: disk[k] for k in ("device_path", "model") if disk.get(k)})
            add(category, key, code, details, severity)

    for row in sample.get("maintenance_jobs") or []:
        kind, status = row.get("type"), row.get("status")
        category = ("sync" if kind in ("Push Sync", "Pull Sync", "S3 Sync")
                    else "maintenance" if kind in ("Verify", "Prune", "GC") else None)
        if not category:
            continue
        key = f"{kind}:{row.get('id')}"
        if status == "FAILED":
            add(category, key, "job_failed", {
                "job_type": kind, "job_id": row.get("id"), "result": status,
                "last_run_at": row.get("last_run_at"), "schedule": row.get("schedule"),
            })
        elif status in ("UNKNOWN", "UNAVAILABLE"):
            unknown.add(category)
            if not any(str(row.get("id")) in str(e) for e in native_errors):
                gap("job:" + key, key, status, category)

    expected = set(config.datastores)
    observed = {row.get("name") for row in stores}
    if expected - observed:
        unknown.update(("datastore", "capacity"))
        gap("datastore_inventory", "PBS datastore",
            "Missing observations: " + ", ".join(sorted(expected - observed)),
            "datastore", "capacity")
    for store in stores:
        name = store.get("name")
        if store.get("health") == "UNAVAILABLE":
            add("datastore", "datastore:" + str(name), "datastore_unavailable",
                {"datastore": name, "status": "UNAVAILABLE",
                 "reason": store.get("error")}, "CRITICAL")
            unknown.add("capacity")
        elif store.get("health") == "UNKNOWN":
            gap("datastore:" + str(name), "Datastore " + str(name),
                "UNKNOWN", "datastore", "capacity")

    if diagnostics.get("status") != "ok":
        gap("storage_snapshot", "Storage Snapshot",
            diagnostics.get("reason") or diagnostics.get("status") or "UNKNOWN",
            "disk", "zfs")
    if sample.get("disk_scan_status") not in ("AVAILABLE", "NOT_APPLICABLE"):
        gap("smart_scan", "SMART",
            (diagnostics.get("capability_details") or {}).get("smart") or "UNKNOWN",
            "disk")
    for disk in disks:
        if disk.get("health") == "UNKNOWN" or disk.get("stale"):
            gap("disk:" + str(disk.get("id")), disk.get("model") or disk.get("device_path"),
                disk.get("health_reasons") or "UNKNOWN", "disk")
    if zfs.get("status") not in ("HEALTHY", "DEGRADED", "NOT_APPLICABLE"):
        gap("zfs_scan", "ZFS",
            (diagnostics.get("capability_details") or {}).get("zfs") or "UNKNOWN",
            "zfs")
    for pool in zfs.get("pools") or []:
        name = pool.get("pool")
        # Library/Storage already decides pool problems; no threshold logic here.
        # A running scrub alone is not a problem.
        if pool.get("problem") and not any(
                str(p["facts"].get("object_id", "")).startswith(("zpool:", "zfs-vdev:"))
                and (p["facts"].get("facts") or {}).get("pool") == name
                for p in items["zfs"].values()):
            add("zfs", "pool:" + str(name), "zfs_pool_problem", {
                "pool": name, "health": pool.get("health"),
                "counter_warnings": pool.get("counter_warnings") or [],
                "data_error_state": pool.get("data_error_state"),
                "data_error_count": pool.get("data_error_count"),
                "scan_details": pool.get("scan_details"),
            }, "DEGRADED")

    result = {}
    for category, entries in items.items():
        problems = list(entries.values())
        state = "ON" if problems else "UNKNOWN" if category in unknown else "OFF"
        result[category] = {"state": state, "problems": problems}
    states = {row["state"] for row in result.values()}
    result["aggregate"] = {
        "state": "ON" if "ON" in states else "UNKNOWN" if "UNKNOWN" in states else "OFF",
        "problems": [],
    }
    return result
