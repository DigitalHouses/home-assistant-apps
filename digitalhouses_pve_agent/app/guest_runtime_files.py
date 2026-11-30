"""Passive local guest runtime reader; not a shutdown authority.

PVE QEMU derives running state from its pidfile and process identity.
PVE LXC derives it from the abstract local command socket table.
Incomplete or changing observations explicitly decline to native CLI.
"""
from __future__ import annotations

import re
from pathlib import Path

_PID_FILE = re.compile(r"([0-9]+)\.pid")
_LXC_SOCKET = re.compile(r"@/var/lib/lxc/([0-9]+)/command")
_UNIX_ROW = re.compile(r"[0-9a-fA-F]+:\s+(?:[0-9a-fA-F]+\s+){5}[0-9]+(?:\s+(.*))?")


def _qemu_identity(path: Path, proc_root: Path, vmid: str) -> tuple[int, int]:
    text = path.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise ValueError("invalid QEMU pidfile")
    pid = int(text)
    process = proc_root / text
    stat = (process / "stat").read_text(encoding="ascii")
    # Field 2 (comm) may contain spaces or parentheses.
    prefix, separator, tail = stat.rpartition(") ")
    if not separator or not prefix.startswith(text + " ("):
        raise ValueError("invalid QEMU process stat")
    fields = tail.split()
    if len(fields) < 20 or fields[0] in {"Z", "X", "x"}:
        raise ValueError("unavailable QEMU process")
    start = int(fields[19])
    if start <= 0:
        raise ValueError("invalid QEMU process start")
    raw = (process / "cmdline").read_bytes()
    args = raw.rstrip(b"\0").split(b"\0")
    binary = args[0].rsplit(b"/", 1)[-1]
    if binary != b"kvm" and not re.fullmatch(rb"qemu-[^/]+", binary):
        raise ValueError("QEMU PID belongs to another process")
    # Standard PVE QEMU invocation has both -id and -pidfile.
    for name, values in (
        (b"-id", {vmid.encode("ascii")}),
        (b"-pidfile", {f"/run/qemu-server/{vmid}.pid".encode(),
                        f"/var/run/qemu-server/{vmid}.pid".encode()}),
    ):
        indices = [i for i, arg in enumerate(args) if arg == name]
        if len(indices) != 1 or indices[0] + 1 >= len(args) or args[indices[0] + 1] not in values:
            raise ValueError("QEMU process identity mismatch")
    if path.read_text(encoding="ascii").strip() != text:
        raise ValueError("QEMU pidfile changed")
    return pid, start


def _sample(qemu_runtime: Path, proc_root: Path, vm_ids: set[str],
            ct_ids: set[str]) -> tuple[dict[str, tuple[int, int]], set[int]]:
    # A missing runtime directory is not proof that every VM is stopped.
    running_vm = {}
    for path in qemu_runtime.iterdir():
        match = _PID_FILE.fullmatch(path.name)
        if match:
            vmid = match.group(1)
            if vmid not in vm_ids:
                raise ValueError("QEMU runtime membership changed")
            running_vm[vmid] = _qemu_identity(path, proc_root, vmid)

    lines = (proc_root / "net/unix").read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].split() != ["Num", "RefCount", "Protocol", "Flags",
                                         "Type", "St", "Inode", "Path"]:
        raise ValueError("unavailable UNIX socket table")
    running_ct = set()
    for line in lines[1:]:
        match = _UNIX_ROW.fullmatch(line)
        if not match:
            raise ValueError("invalid UNIX socket record")
        path = match.group(1) or ""
        socket = _LXC_SOCKET.fullmatch(path)
        if socket:
            vmid = socket.group(1)
            if vmid not in ct_ids:
                raise ValueError("LXC runtime membership changed")
            running_ct.add(int(vmid))
    return running_vm, running_ct


def read_runtime_running_ids(*, qemu_runtime: Path, proc_root: Path,
                             vm_ids: set[str], ct_ids: set[str]) -> tuple[set[int], set[int]]:
    """Compare two consecutive observations, including process start identity."""
    first = _sample(qemu_runtime, proc_root, vm_ids, ct_ids)
    second = _sample(qemu_runtime, proc_root, vm_ids, ct_ids)
    if first != second:
        raise ValueError("guest runtime changed during read")
    return {int(vmid) for vmid in first[0]}, first[1]
