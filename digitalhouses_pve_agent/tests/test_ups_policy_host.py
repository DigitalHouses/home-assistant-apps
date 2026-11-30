from pathlib import Path
from types import SimpleNamespace
import subprocess

from app.config import UpsConfig
from app.ups_policy_host import read_policy_safety_facts


def _ups_config():
    return UpsConfig(
        enabled=True,
        name="ups",
        host="127.0.0.1",
        port=3493,
        poll_interval_seconds=5.0,
        command_timeout_seconds=3.0,
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _topology(tmp_path: Path) -> tuple[Path, Path, Path]:
    qemu = tmp_path / "qemu-server"
    lxc = tmp_path / "lxc"
    datacenter = tmp_path / "datacenter.cfg"

    _write(qemu / "110.conf", "onboot: 1\nstartup: order=30,down=60\n")
    _write(qemu / "501.conf", "onboot: 1\nstartup: order=50,down=30\n")
    _write(qemu / "700.conf", "onboot: 1\nstartup: order=1,down=100\n")
    _write(qemu / "777.conf", "agent: 1\n")
    _write(qemu / "900.conf", "memory: 4096\n")

    _write(lxc / "101.conf", "onboot: 1\nstartup: order=20,down=60\n")
    _write(lxc / "149.conf", "onboot: 1\nstartup: order=20,down=60\n")
    _write(lxc / "200.conf", "onboot: 1\nstartup: order=50,down=30\n")
    _write(lxc / "333.conf", "onboot: 1\nstartup: order=50,down=30\n")
    _write(lxc / "1011.conf", "onboot: 1\nstartup: order=40,up=10,down=30\n")
    _write(lxc / "10001.conf", "onboot: 1\nstartup: order=40,down=30\n")
    _write(lxc / "10004.conf", "onboot: 1\nstartup: order=40,down=30\n")
    _write(lxc / "150.conf", "hostname: nut-web\n")

    datacenter.write_text("keyboard: en-us\n", encoding="utf-8")
    return qemu, lxc, datacenter


def _shutdown_policy():
    return SimpleNamespace(hostsync_seconds=120, finaldelay_seconds=5)


def _runner(*, running_extra: tuple[int, ...] = (), nproc: int = 4):
    def run(command, **kwargs):
        if command == ["qm", "list"]:
            rows = [
                "VMID NAME STATUS MEM(MB) BOOTDISK(GB) PID",
                "110 haos-asyl-mura running 2048 32.00 1",
                "501 plex-vm running 2048 32.00 2",
                "700 TrueNAS running 4096 32.00 3",
                "777 digitalhouses.vip stopped 1024 32.00 0",
                "900 VM-WIN-11 " + ("running" if 900 in running_extra else "stopped") + " 4096 64.00 0",
            ]
            stdout = "\n".join(rows) + "\n"
        elif command == ["pct", "list"]:
            stdout = (
                "VMID Status Lock Name\n"
                "101 running postgresql\n"
                "149 running DHClimatePG\n"
                "150 stopped nut-web\n"
                "200 running uptimekuma\n"
                "333 running NetAlertX\n"
                "1011 running digitalhouses.vip\n"
                "10001 running wordpress\n"
                "10004 running docs\n"
            )
        elif command == ["nproc"]:
            stdout = f"{nproc}\n"
        elif command == [
            "upsc",
            "ups@127.0.0.1:3493",
            "ups.delay.shutdown",
        ]:
            stdout = "60\n"
        else:
            raise AssertionError(f"unexpected command: {command!r}")
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")

    return run


def test_read_policy_safety_facts_matches_current_pve_shutdown_topology(tmp_path):
    qemu, lxc, datacenter = _topology(tmp_path)

    facts = read_policy_safety_facts(
        _ups_config(),
        qemu_dir=qemu,
        lxc_dir=lxc,
        datacenter_path=datacenter,
        runner=_runner(),
        shutdown_policy_reader=_shutdown_policy,
    )

    assert facts.guest_shutdown_budget_seconds == 280
    assert facts.hostsync_seconds == 120
    assert facts.finaldelay_seconds == 5
    assert facts.ups_poweroff_delay_seconds == 60
    assert facts.host_shutdown_reserve_seconds == 60
    assert facts.safety_margin_seconds == 60


def test_stopped_non_autostart_guests_do_not_inflate_policy_budget(tmp_path):
    qemu, lxc, datacenter = _topology(tmp_path)
    _write(qemu / "99134.conf", "startup: order=99,down=600\n")

    facts = read_policy_safety_facts(
        _ups_config(),
        qemu_dir=qemu,
        lxc_dir=lxc,
        datacenter_path=datacenter,
        runner=_runner(),
        shutdown_policy_reader=_shutdown_policy,
    )

    assert facts.guest_shutdown_budget_seconds == 280


def test_running_non_autostart_guest_is_included_with_pve_defaults(tmp_path):
    qemu, lxc, datacenter = _topology(tmp_path)

    facts = read_policy_safety_facts(
        _ups_config(),
        qemu_dir=qemu,
        lxc_dir=lxc,
        datacenter_path=datacenter,
        runner=_runner(running_extra=(900,)),
        shutdown_policy_reader=_shutdown_policy,
    )

    assert facts.guest_shutdown_budget_seconds == 460


def test_datacenter_max_workers_changes_parallel_group_budget(tmp_path):
    qemu, lxc, datacenter = _topology(tmp_path)
    datacenter.write_text("keyboard: en-us\nmax_workers: 2\n", encoding="utf-8")

    facts = read_policy_safety_facts(
        _ups_config(),
        qemu_dir=qemu,
        lxc_dir=lxc,
        datacenter_path=datacenter,
        runner=_runner(nproc=4),
        shutdown_policy_reader=_shutdown_policy,
    )

    assert facts.guest_shutdown_budget_seconds == 340


def test_template_guests_are_excluded_even_if_onboot_is_present(tmp_path):
    qemu, lxc, datacenter = _topology(tmp_path)
    _write(qemu / "999.conf", "template: 1\nonboot: 1\nstartup: order=99,down=600\n")

    facts = read_policy_safety_facts(
        _ups_config(),
        qemu_dir=qemu,
        lxc_dir=lxc,
        datacenter_path=datacenter,
        runner=_runner(),
        shutdown_policy_reader=_shutdown_policy,
    )

    assert facts.guest_shutdown_budget_seconds == 280


def test_passive_policy_uses_complete_fresh_cache_and_live_fallback(tmp_path):
    import json
    from app.ups_policy_host import read_passive_policy_facts
    qemu, lxc, datacenter = _topology(tmp_path)
    runner = _runner()
    calls = []
    def tracked(command, **kwargs):
        calls.append(command[0])
        return runner(command, **kwargs)
    ids = {}
    live_ids = {"110", "501", "700", "101", "149", "200", "333", "1011", "10001", "10004"}
    now = 1796000000
    for directory, kind in ((qemu, "qemu"), (lxc, "lxc")):
        for file in directory.glob("*.conf"):
            ids[file.stem] = {"node": "pve", "type": kind, "version": 1}
    (tmp_path / ".vmlist").write_text(json.dumps({"version": 1, "ids": ids}))
    for node_key, vm_key in (("pve2-node", "pve2.3-vm"),
                             ("pve-node-9.0", "pve-vm-9.0")):
        lines = [f"{node_key}/pve:100:pve:{now}:0:4:0:0:1000:200:0:0:100:10:0:0"]
        for vmid in ids:
            status = "running" if vmid in live_ids else "stopped"
            lines.append(f"{vm_key}/{vmid}:100:guest:{status}:0:{now}:1:0:100:10:10:0:0:0:0:0")
        rrd = tmp_path / ".rrd"
        rrd.write_text("\n".join(lines))
        kwargs = dict(pve_root=tmp_path, node_name="pve", now_epoch=lambda: now,
                      qemu_runtime=tmp_path / "missing-runtime", proc_root=tmp_path / "proc",
                      qemu_dir=qemu, lxc_dir=lxc, datacenter_path=datacenter,
                      runner=tracked, shutdown_policy_reader=_shutdown_policy)
        calls.clear()
        cached = read_passive_policy_facts(_ups_config(), **kwargs)
        assert cached.guest_shutdown_budget_seconds == 280
        assert calls == ["nproc", "upsc"]
        for broken in ("\n".join(lines[:-1]), "\n".join(lines).replace(str(now), str(now - 31)),
                       "\n".join(lines).replace(str(now), str(now + 1))):
            rrd.write_text(broken)
            calls.clear()
            assert read_passive_policy_facts(_ups_config(), **kwargs) == cached
            assert calls == ["qm", "pct", "nproc", "upsc"]
    # The critical/default reader still uses direct live commands.
    calls.clear()
    assert read_policy_safety_facts(_ups_config(), qemu_dir=qemu, lxc_dir=lxc,
        datacenter_path=datacenter, runner=tracked, shutdown_policy_reader=_shutdown_policy) == cached
    assert calls == ["qm", "pct", "nproc", "upsc"]


def test_passive_runtime_fallback_keeps_same_budget_and_critical_cli(tmp_path):
    import json
    from app.ups_policy_host import read_passive_policy_facts
    qemu, lxc, datacenter = _topology(tmp_path)
    live = {"110", "501", "700", "101", "149", "200", "333", "1011", "10001", "10004"}
    ids = {}
    runtime = tmp_path / "run"
    proc = tmp_path / "proc"
    runtime.mkdir()
    sockets = ["Num RefCount Protocol Flags Type St Inode Path"]
    for directory, kind in ((qemu, "qemu"), (lxc, "lxc")):
        for file in directory.glob("*.conf"):
            vmid = file.stem
            ids[vmid] = {"node": "pve", "type": kind, "version": 1}
            if vmid not in live:
                continue
            if kind == "qemu":
                pid = str(int(vmid) + 100000)
                _write(runtime / f"{vmid}.pid", pid + "\n")
                fields = ["S"] + ["0"] * 18 + ["12345"] + ["0"] * 5
                _write(proc / pid / "stat", f"{pid} (kvm) " + " ".join(fields))
                (proc / pid / "cmdline").write_bytes(
                    f"/usr/bin/kvm\0-id\0{vmid}\0-pidfile\0/var/run/qemu-server/{vmid}.pid\0".encode())
            else:
                sockets.append(f"000: 0002 0000 00010000 0001 01 {vmid} @/var/lib/lxc/{vmid}/command")
    _write(proc / "net/unix", "\n".join(sockets))
    _write(tmp_path / ".vmlist", json.dumps({"version": 1, "ids": ids}))
    calls = []
    runner = _runner()
    def tracked(command, **kwargs):
        calls.append(command[0])
        return runner(command, **kwargs)
    shared = dict(qemu_dir=qemu, lxc_dir=lxc, datacenter_path=datacenter,
                  runner=tracked, shutdown_policy_reader=_shutdown_policy)
    passive = dict(pve_root=tmp_path, node_name="pve", qemu_runtime=runtime, proc_root=proc, **shared)
    expected = read_policy_safety_facts(_ups_config(), **shared)
    assert calls == ["qm", "pct", "nproc", "upsc"]
    calls.clear()
    assert read_passive_policy_facts(_ups_config(), **passive) == expected
    assert calls == ["nproc", "upsc"]
    (proc / "net/unix").unlink()
    calls.clear()
    assert read_passive_policy_facts(_ups_config(), **passive) == expected
    assert calls == ["qm", "pct", "nproc", "upsc"]
