from __future__ import annotations

import json

import pytest

from app.backup_history import BackupReader
from app.backup_native import NativeBackupApi, decode_upid

A = "UPID:pve:00000001:00000002:6B0CA060:vzdump::root@pam:"
B = "UPID:pve:00000002:000000002:6B0B4EE3:vzdump::root@pam!token:"
C = "UPID:pve:00000003:00000004:6B09FD63:vzdump:101:root@pam:"
D = "UPID:pve:00000004:00000005:6B08ABE2:vzdump::root@pam:"


@pytest.fixture
def sources(tmp_path):
    pve = tmp_path / "pve"
    tasks = tmp_path / "tasks"
    pve.mkdir()
    tasks.mkdir()
    (pve / ".vmlist").write_text(json.dumps({"version": 3, "ids": {
        "101": {"type": "qemu", "node": "pve", "version": 2},
        "102": {"type": "lxc", "node": "pve", "version": 1},
        "103": {"type": "qemu", "node": "other", "version": 1},
    }}))
    for directory, filename, content in [
        ("qemu-server", "101.conf", "name: alpha\n[old]\nname: old\n"),
        ("lxc", "102.conf", "hostname: beta\n"),
    ]:
        path = pve / "nodes" / "pve" / directory
        path.mkdir(parents=True)
        (path / filename).write_text(content)
    (pve / "jobs.cfg").write_text(
        "vzdump: nightly\n\tschedule 03:00\n\tstorage pbs\n\tall 1\n\texclude 102\n"
        "\tcomment Daily backup\n\nreplication: ignored\n\tschedule */15\n")
    (pve / "vzdump.cron").write_text('# comment\nPATH="/usr/sbin:/usr/bin"\n')
    (tasks / "active").write_text(f"{A} 0\n{B} 1 6B0B4EFE OK\n{C} 0 6B09FD80 job errors\n")
    (tasks / "index").write_text(f"{B} 6B0B4EFE OK\n")
    (tasks / "index.1").write_text(f"{D} 6B08ABFF OK\n{B} 6B0B4EFE OK\n")
    for upid in (A, B, C, D):
        path = tasks / upid.split(":")[4][-1]
        path.mkdir(exist_ok=True)
        (path / upid).write_text(
            "INFO: Job 'nightly' triggered by schedule '03:00'.\n"
            "INFO: Starting Backup of VM 101 (qemu)\n"
            + ("ERROR: Backup of VM 101 failed - example error\n" if upid == C else
               "" if upid == A else "INFO: Finished Backup of VM 101 (00:00:12)\n"))
    return pve, tasks


def no_fallback(argv):
    raise AssertionError(f"unexpected API call: {argv[2]}")


def test_native_history_and_coverage_without_subprocess(sources):
    pve, tasks = sources
    api = NativeBackupApi("pve", no_fallback, pve_root=pve, task_root=tasks)
    reader = BackupReader("pve", api)
    result = reader.read(10)
    assert result["coverage"] == "available"
    assert result["jobs_coverage"] == "available"
    assert [r["upid"] for r in result["runs"]] == [A, B, C, D]
    assert [r["status"] for r in result["runs"]] == ["running", "success", "failed", "success"]
    assert result["runs"][2]["error"] == "job errors"
    assert result["runs"][1]["label"] == "Daily backup"
    assert [(g["id"], g["status"]) for g in result["job_inventory"]["guests"]] == [(101, "covered"), (102, "excluded")]
    assert result["job_inventory"]["guests"][0]["name"] == "alpha"
    assert decode_upid(B)["pstart"] == 2
    assert len(api.log(B, 1)) == 1
    # A live rename must not depend on a version bump.
    (pve / "nodes/pve/qemu-server/101.conf").write_text("name: renamed\n")
    assert reader.read(10)["job_inventory"]["guests"][0]["name"] == "renamed"
    # An active run becoming archived is observed as terminal, not duplicated.
    (tasks / "active").write_text(f"{A} 1 6B0CA12C OK\n")
    (tasks / "index").write_text(f"{B} 6B0B4EFE OK\n{A} 6B0CA12C OK\n")
    (tasks / "0" / A).write_text("INFO: Starting Backup of VM 101 (qemu)\nINFO: Finished Backup of VM 101 (00:00:12)\n")
    next_result = reader.read(10)
    assert next_result["runs"][0]["status"] == "success"
    assert sum(r["upid"] == A for r in next_result["runs"]) == 1


def test_fallback_is_source_specific_and_not_false_empty(sources):
    pve, tasks = sources
    calls = []
    def fallback(argv):
        calls.append(argv[2])
        return [{"id": "legacy"}]
    api = NativeBackupApi("pve", fallback, pve_root=pve, task_root=tasks)
    (pve / "vzdump.cron").write_text("0 3 * * * root vzdump 101 --future-option 1\n")
    assert api(["pvesh", "get", "/cluster/backup"]) == [{"id": "legacy"}]
    assert len(api.tasks(100)) == 4
    (pve / ".vmlist").write_text("{}")
    assert api(["pvesh", "get", "/cluster/resources", "--type", "vm"]) == [{"id": "legacy"}]
    (tasks / "index").write_text("invalid task record\n")
    assert api(["pvesh", "get", "/nodes/pve/tasks", "--limit", "100"]) == [{"id": "legacy"}]
    assert calls == ["/cluster/backup", "/cluster/resources", "/nodes/pve/tasks"]


def test_fresh_host_empty_archive_and_missing_cache(sources):
    pve, tasks = sources
    api = NativeBackupApi("pve", no_fallback, pve_root=pve, task_root=tasks)
    for n in ("active", "index", "index.1"):
        (tasks / n).unlink()
    (pve / "jobs.cfg").unlink()
    (pve / ".vmlist").write_text('{"version":1,"ids":{}}')
    assert api.tasks(100) == []
    assert api.jobs() == []
    assert api.inventory() == []
    (pve / ".vmlist").unlink()
    with pytest.raises(FileNotFoundError):
        api.jobs()


def test_duplicate_and_invalid_upid(sources):
    pve, tasks = sources
    api = NativeBackupApi("pve", no_fallback, pve_root=pve, task_root=tasks)
    # A stale active line must not hide a newer terminal archive entry.
    with (tasks / "index").open("a") as stream:
        stream.write(f"{A} 6B0CA12C OK\n")
    rows = api.tasks(100)
    assert len(rows) == 4
    assert rows[0]["status"] == "OK"
    with pytest.raises(ValueError):
        api.log("../index", 5000)
    with pytest.raises(ValueError):
        api.log(A.replace("pve:", "other:", 1), 5000)


def test_jobs_cache_invalidates_and_unsupported_pool_keeps_api(sources):
    pve, tasks = sources
    calls = []
    def fallback(argv):
        calls.append(argv[2])
        return {"members": [{"type": "qemu", "vmid": 101}]}
    api = NativeBackupApi("pve", fallback, pve_root=pve, task_root=tasks)
    assert api.jobs()[0]["id"] == "nightly"
    (pve / "jobs.cfg").write_text("vzdump: new\n\tpool production\n")
    result = BackupReader("pve", api).read(10)
    assert result["job_inventory"]["jobs"][0]["id"] == "new"
    assert result["job_inventory"]["jobs"][0]["members"] == [101]
    assert calls == ["/pools/production"]


def test_file_pool_membership_direct_nested_and_empty(sources):
    pve, tasks = sources
    (pve / "user.cfg").write_text(
        "pool:production::101,103,999:pbs:\n"
        "pool:production/child::102:::\n"
        "pool:empty::::\n"
        "pool:implicit/child::::\n")
    api = NativeBackupApi("pve", no_fallback, pve_root=pve, task_root=tasks)
    assert [m["vmid"] for m in api.pool("production")["members"]] == [101, 103]
    assert api.pool("empty")["members"] == []
    assert api.pool("implicit")["members"] == []
    (pve / "jobs.cfg").write_text(
        "vzdump: parent\n\tpool production\n\n"
        "vzdump: child\n\tpool production/child\n")
    result = BackupReader("pve", api).read(10)
    assert result["job_inventory"]["status"] == "available"
    assert {j["id"]: j["members"] for j in result["job_inventory"]["jobs"]} == {
        "parent": [101], "child": [102]}
    (pve / "user.cfg").write_text("pool:production::102::\n")
    assert [m["vmid"] for m in api.pool("production")["members"]] == [102]


def test_unknown_nested_pool_uses_api_and_not_empty_membership(sources):
    pve, tasks = sources
    (pve / "jobs.cfg").write_text("vzdump: new\n\tpool production/child\n")
    calls = []
    def fallback(argv):
        calls.append(argv[2:5])
        return [{"members": [{"type": "lxc", "vmid": 102}]}]
    api = NativeBackupApi("pve", fallback, pve_root=pve, task_root=tasks)
    result = BackupReader("pve", api).read(10)
    assert result["job_inventory"]["jobs"][0]["members"] == [102]
    assert calls == [["/pools", "--poolid", "production/child"]]


def test_legacy_cron_exact_ids_schedule_disabled_and_invalidation(sources):
    from hashlib import sha1
    pve, tasks = sources
    raw = (b"# cluster wide vzdump cron schedule\nPATH=\"/usr/sbin:/usr/bin\"\n"
           b"5 3 * * * root vzdump 101 --storage pbs --mode snapshot --quiet 1\n"
           b"15 4 * * 0,2,5 root #vzdump --all 1 --exclude 103,104 --compress zstd\n"
           b"0 6 * * mon-fri root /usr/sbin/vzdump --pool production --storage pbs\n")
    (pve / "vzdump.cron").write_bytes(raw)
    (pve / "user.cfg").write_text("pool:production::102::\n")
    api = NativeBackupApi("pve", no_fallback, pve_root=pve, task_root=tasks)
    jobs = api.jobs()
    assert [j["id"] for j in jobs] == [f"{sha1(raw).hexdigest()}:{i}" for i in (1, 2, 3)] + ["nightly"]
    assert [j["schedule"] for j in jobs[:3]] == ["03:05", "tue,fri,sun 04:15", "mon,tue,wed,thu,fri 06:00"]
    assert [j["enabled"] for j in jobs[:3]] == [1, 0, 1]
    result = BackupReader("pve", api).read(10)
    assert result["job_inventory"]["jobs"][0]["members"] == [101]
    assert result["job_inventory"]["jobs"][1]["status"] == "disabled"
    assert result["job_inventory"]["jobs"][2]["members"] == [102]
    changed = raw + b"# comment changed\n"
    (pve / "vzdump.cron").write_bytes(changed)
    assert api.jobs()[0]["id"] == f"{sha1(changed).hexdigest()}:1"


@pytest.mark.parametrize("raw", [
    b"0 3 * * 1-5 root vzdump 101\n",
    b"0 3 * * * root vzdump 101 --future-option 1\n",
    b"0 3 * * * root vzdump --all 1 --pool a\n",
    b"0 3 * * * root vzdump --all 1 --mode bad\n",
    b"0 3 * * * root vzdump 101 --storage pbs --storage other\n",
    b"0 3 * * * root vzdump 101; echo test\n",
    b"60 3 * * * root vzdump 101\n",
    b"0 3 * * * root vzdump 101 --exclude 102\n",
])
def test_legacy_unsupported_declines(raw):
    from app.backup_files import parse_legacy_jobs
    with pytest.raises(ValueError):
        parse_legacy_jobs(raw)


@pytest.mark.parametrize("raw", [
    "pool:a::101::\npool:b::101::\n",
    "pool:a::101::\npool:a::102::\n",
    "pool:a::wrong::\n",
    "pool:a/b/c/d::101::\n",
    "pool:../a::101::\n",
    "pool:bad::101\n",
])
def test_invalid_pool_records_decline(raw):
    from app.backup_files import parse_pool_members
    with pytest.raises(ValueError):
        parse_pool_members(raw)
