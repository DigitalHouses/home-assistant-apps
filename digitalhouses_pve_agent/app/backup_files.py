"""Read the common PVE 8/9 pool and legacy backup configuration subset.

No command execution. Unknown formats fall back to the existing PVE API.
Only guest membership and job fields consumed by BackupReader are returned.
"""
from __future__ import annotations

import hashlib
import re
import shlex

_POOL = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+){0,2}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_CRON = re.compile(r"(\d+)\s+(\d+)\s+\*\s+\*\s+(\S+)\s+root\s+(?:/\S+/)?(#)?vzdump(?:\s+(.*))?")
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY = {**{d: i for i, d in enumerate(_DAYS)}, **{str(i + 1): i for i in range(7)}, "0": 6}


def valid_pool_name(name: str) -> bool:
    return bool(_POOL.fullmatch(name) and all(p not in {".", ".."} for p in name.split("/")))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _vmids(value: str) -> list[int]:
    if not value:
        return []
    tokens = re.split(r"[,;\s]+", value.strip())
    _require(all(re.fullmatch(r"[0-9]+", t) and 100 <= int(t) <= 999999999 for t in tokens),
             "unsupported VMID list")
    return [int(t) for t in tokens]


def parse_pool_members(raw: str) -> dict[str, set[int]]:
    """PVE pool membership is direct, NOT recursive, including nested pools."""
    pools: dict[str, set[int]] = {}
    explicit = set()
    seen = set()
    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line.startswith("pool:"):
            continue
        fields = [f.strip() for f in line.split(":")]
        # PVE 8: pool:id:comment:vmids:stores:
        # PVE 9 adds an optional network list before the trailing colon.
        _require(len(fields) in (6, 7) and fields[-1] == "", "unsupported pool record")
        _, pool, _, members, *_ = fields
        _require(valid_pool_name(pool) and pool not in explicit, "invalid or duplicate pool")
        explicit.add(pool)
        ids = set(_vmids(members))
        _require(not (seen & ids), "duplicate guest across pools")
        seen.update(ids)
        pools.setdefault(pool, set()).update(ids)
        parts = pool.split("/")
        for length in range(1, len(parts)):
            pools.setdefault("/".join(parts[:length]), set())
    return pools


def _schedule(hour: str, minute: str, raw: str) -> str:
    _require(0 <= int(hour) <= 23 and 0 <= int(minute) <= 59, "unsupported cron time")
    selected = set()
    if raw == "*":
        selected.update(range(7))
    else:
        for value in raw.lower().split(","):
            if value in _DAY:
                selected.add(_DAY[value])
            else:
                a, sep, b = value.partition("-")
                _require(sep and a in _DAYS and b in _DAYS and _DAY[a] <= _DAY[b],
                         "unsupported cron day selection")
                selected.update(range(_DAY[a], _DAY[b] + 1))
    _require(bool(selected), "empty cron day selection")
    time = f"{int(hour):02d}:{int(minute):02d}"
    return time if len(selected) == 7 else ",".join(_DAYS[i] for i in sorted(selected)) + " " + time


# Conservative subset of the PVE VZDump CLI option schema; validate even
# ignored options so a malformed job cannot appear as configured coverage.
_BOOL = {"all", "quiet", "remove", "stdexcludes"}
_ENUM = {"mode": {"snapshot", "suspend", "stop"},
         "compress": {"0", "1", "gzip", "lzo", "zstd"},
         "mailnotification": {"always", "failure"}}
_INT = {"bwlimit": (0, None), "ionice": (0, 8), "maxfiles": (1, None),
        "lockwait": (0, None), "stopwait": (0, None)}
_FIELDS = {"all", "exclude", "node", "storage", "pool"}


def _cron_options(raw: str) -> dict:
    # Perl shellwords and POSIX shlex overlap for simple tokens/quotes.
    # Decline shell expansions, escape syntax and advanced options.
    _require(not any(c in raw for c in ("\\", "$", "`", "|", "&", ";", "<", ">", "%", "#")),
             "unsupported legacy quoting")
    args = shlex.split(raw)
    options = {}
    pos = []
    index = 0
    while index < len(args):
        token = args[index]
        index += 1
        if not token.startswith("--"):
            _require(re.fullmatch(r"[0-9]+", token) and not options, "unsupported positional VMID")
            pos.extend(_vmids(token))
            continue
        key, sep, value = token[2:].partition("=")
        _require(key not in options, "duplicate legacy option")
        if not sep:
            _require(index < len(args) and not args[index].startswith("--"), "missing legacy option value")
            value = args[index]
            index += 1
        if key in _BOOL:
            _require(value in {"0", "1"}, "unsupported legacy boolean")
            value = int(value)
        elif key in _ENUM:
            _require(value in _ENUM[key], "unsupported legacy enum")
        elif key in _INT:
            low, high = _INT[key]
            _require(value.isdecimal() and int(value) >= low and (high is None or int(value) <= high),
                     "unsupported legacy integer")
        elif key in {"node", "storage"}:
            _require(_ID.fullmatch(value), "unsupported legacy identifier")
        elif key == "pool":
            _require(valid_pool_name(value), "unsupported legacy pool")
        elif key == "exclude":
            ids = _vmids(value)
            _require(bool(ids), "empty exclusion list")
            value = ",".join(str(v) for v in ids)
        else:
            raise ValueError("unsupported legacy option")
        options[key] = value
    all_mode = bool(options.get("all", 0))
    _require(sum((bool(pos), bool(options.get("pool")), all_mode)) == 1,
             "unsupported legacy guest selection")
    _require(not options.get("exclude") or all_mode, "unsupported legacy exclusions")
    result = {k: v for k, v in options.items() if k in _FIELDS}
    if pos:
        result["vmid"] = ",".join(str(v) for v in pos)
    return result


def parse_legacy_jobs(raw: bytes) -> list[dict]:
    # PVE hashes the exact whole-file bytes, including comments and newlines.
    digest = hashlib.sha1(raw).hexdigest()
    jobs = []
    for line in raw.decode("utf-8").split("\n"):
        if not line.strip() or line.startswith("#") or re.fullmatch(r"PATH\s*=.*", line):
            continue
        match = _CRON.fullmatch(line)
        _require(match is not None, "unsupported legacy cron record")
        minute, hour, dow, disabled, args = match.groups()
        job = _cron_options(args or "")
        jobs.append({**job, "id": f"{digest}:{len(jobs) + 1}",
                     "schedule": _schedule(hour, minute, dow), "enabled": 0 if disabled else 1})
    return jobs
