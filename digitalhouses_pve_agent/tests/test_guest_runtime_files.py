from pathlib import Path

import pytest

from app import guest_runtime_files as runtime


HEADER = "Num RefCount Protocol Flags Type St Inode Path\n"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def process(root, vmid="101", pid="1234", state="S", binary="/usr/bin/kvm"):
    run = root / "run"
    proc = root / "proc"
    write(run / f"{vmid}.pid", pid + "\n")
    fields = [state] + ["0"] * 18 + ["987"] + ["0"] * 10
    write(proc / pid / "stat", pid + " (qemu name (test)) " + " ".join(fields))
    (proc / pid / "cmdline").write_bytes(
        b"\0".join(x.encode() for x in
                   [binary, "-id", vmid, "-pidfile", f"/var/run/qemu-server/{vmid}.pid"]) + b"\0")
    return run, proc


def read(run, proc):
    return runtime.read_runtime_running_ids(qemu_runtime=run, proc_root=proc,
                                            vm_ids={"101", "102"}, ct_ids={"201", "202"})


def test_running_vm_and_lxc_and_stopped_guests(tmp_path):
    run, proc = process(tmp_path, state="T")
    write(proc / "net/unix", HEADER +
          "000: 0002 0000 00010000 0001 01 123 @/var/lib/lxc/201/command\n"
          "001: 0002 0000 00000000 0001 03 456 @/var/lib/lxc/201/command\n"
          "002: 0002 0000 00000000 0001 03 789 /tmp/other socket\n"
          "003: 0002 0000 00000000 0001 03 999\n")
    assert read(run, proc) == ({101}, {201})
    (run / "101.pid").unlink()
    write(proc / "net/unix", HEADER)
    assert read(run, proc) == (set(), set())


@pytest.mark.parametrize("kind", ["zombie", "reused", "wrong-id", "wrong-pidfile", "missing-proc", "bad-pid",
                                  "foreign-vm", "foreign-ct", "malformed-sockets", "missing-sockets",
                                  "missing-runtime"])
def test_uncertain_state_declines(tmp_path, kind):
    run, proc = process(tmp_path, state="Z" if kind == "zombie" else "S",
                        binary="/usr/bin/python3" if kind == "reused" else "/usr/bin/kvm")
    write(proc / "net/unix", HEADER)
    cmdline = proc / "1234/cmdline"
    if kind == "wrong-id":
        cmdline.write_bytes(cmdline.read_bytes().replace(b"-id\x00101", b"-id\x00102"))
    elif kind == "wrong-pidfile":
        cmdline.write_bytes(cmdline.read_bytes().replace(b"/101.pid", b"/102.pid"))
    elif kind == "missing-proc":
        cmdline.unlink()
    elif kind == "bad-pid":
        write(run / "101.pid", "not a pid")
    elif kind == "foreign-vm":
        write(run / "999.pid", "555")
    elif kind == "foreign-ct":
        write(proc / "net/unix", HEADER + "000: 0002 0000 00000000 0001 03 123 @/var/lib/lxc/999/command\n")
    elif kind == "malformed-sockets":
        write(proc / "net/unix", HEADER + "truncated\n")
    elif kind == "missing-sockets":
        (proc / "net/unix").unlink()
    elif kind == "missing-runtime":
        run = tmp_path / "missing"
    with pytest.raises((OSError, ValueError)):
        read(run, proc)


def test_process_replacement_during_read_declines(monkeypatch, tmp_path):
    samples = iter([({"101": (1234, 987)}, {201}), ({"101": (1234, 988)}, {201})])
    monkeypatch.setattr(runtime, "_sample", lambda *args: next(samples))
    with pytest.raises(ValueError, match="changed"):
        read(tmp_path, tmp_path)
