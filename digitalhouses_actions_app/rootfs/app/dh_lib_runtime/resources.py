"""Small, process-local cgroup resource history for HAOS Apps."""
from collections import deque
from pathlib import Path, PurePosixPath
from threading import Lock
import time


_SAMPLE_INTERVAL = 10.0
_WINDOW = 3600.0
_MAX_SAMPLES = 360


def _unescape_mount(value):
    return value.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def _mounts():
    try:
        lines = Path("/proc/self/mountinfo").read_text().splitlines()
    except OSError:
        return ()
    result = []
    for line in lines:
        before, separator, after = line.partition(" - ")
        if not separator:
            continue
        left, right = before.split(), after.split()
        if len(left) < 6 or len(right) < 3:
            continue
        result.append((
            _unescape_mount(left[3]),
            _unescape_mount(left[4]),
            right[0],
            set((left[5] + "," + right[2]).split(",")),
        ))
    return tuple(result)


def _memberships():
    try:
        lines = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None, {}
    unified = None
    controllers = {}
    for line in lines:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy, names, path = parts
        if hierarchy == "0" and not names:
            unified = path
        else:
            for name in names.split(","):
                controllers[name] = path
    return unified, controllers


def _relative_path(root, path):
    try:
        return PurePosixPath(path).relative_to(PurePosixPath(root))
    except ValueError:
        return None


def _cgroup_dir(controller=None):
    unified, controllers = _memberships()
    mounts = _mounts()
    if controller is None:
        if unified is None:
            return None
        for root, mountpoint, filesystem, _ in mounts:
            if filesystem != "cgroup2":
                continue
            relative = _relative_path(root, unified)
            if relative is not None:
                return Path(mountpoint).joinpath(*relative.parts)
        return None

    path = controllers.get(controller)
    if path is None:
        return None
    for root, mountpoint, filesystem, options in mounts:
        if filesystem != "cgroup" or controller not in options:
            continue
        relative = _relative_path(root, path)
        if relative is not None:
            return Path(mountpoint).joinpath(*relative.parts)
    return None


def _cpu_seconds():
    directory = _cgroup_dir()
    if directory is not None:
        try:
            for line in (directory / "cpu.stat").read_text().splitlines():
                key, _, value = line.partition(" ")
                if key == "usage_usec":
                    return int(value) / 1_000_000
        except (OSError, ValueError):
            pass

    directory = _cgroup_dir("cpuacct")
    if directory is not None:
        try:
            return int((directory / "cpuacct.usage").read_text()) / 1_000_000_000
        except (OSError, ValueError):
            pass
    return None


def _memory_bytes():
    directory = _cgroup_dir()
    if directory is not None:
        try:
            value = int((directory / "memory.current").read_text())
            return value if value >= 0 else None
        except (OSError, ValueError):
            pass

    directory = _cgroup_dir("memory")
    if directory is not None:
        try:
            value = int((directory / "memory.usage_in_bytes").read_text())
            return value if value >= 0 else None
        except (OSError, ValueError):
            pass
    return None


class ResourceMonitor:
    """Read container CPU/RAM on demand; the App calls sample() in its loop.

    CPU is expressed per logical CPU (100% = one fully occupied core).
    No thread, timer, subprocess, persistence or external dependency is used.
    """

    def __init__(self):
        self._lock = Lock()
        self._last_sample = None
        self._cpu_previous = None
        self._cpu_previous_at = None
        self._cpu_current = None
        self._memory_current = None
        self._cpu_history = deque(maxlen=_MAX_SAMPLES)
        self._memory_history = deque(maxlen=_MAX_SAMPLES)

    def _prune(self, now):
        cutoff = now - _WINDOW
        while self._cpu_history and self._cpu_history[0][0] < cutoff:
            self._cpu_history.popleft()
        while self._memory_history and self._memory_history[0][0] < cutoff:
            self._memory_history.popleft()

    def sample(self):
        """Collect at most once per 10 seconds from the caller's existing loop."""
        with self._lock:
            now = time.monotonic()
            if self._last_sample is not None and now - self._last_sample < _SAMPLE_INTERVAL:
                return False
            self._last_sample = now
            timestamp = time.time()

            cpu = _cpu_seconds()
            if cpu is None:
                self._cpu_previous = None
                self._cpu_previous_at = None
                self._cpu_current = None
            elif self._cpu_previous is not None:
                elapsed = now - self._cpu_previous_at
                delta = cpu - self._cpu_previous
                if elapsed > 0 and delta >= 0:
                    value = delta / elapsed * 100
                    self._cpu_current = value
                    self._cpu_history.append((now, timestamp, value, elapsed))
                else:
                    self._cpu_current = None
                self._cpu_previous = cpu
                self._cpu_previous_at = now
            else:
                self._cpu_previous = cpu
                self._cpu_previous_at = now
                self._cpu_current = None

            memory = _memory_bytes()
            self._memory_current = memory
            if memory is not None:
                self._memory_history.append((now, timestamp, memory))

            self._prune(now)
            return True

    def snapshot(self):
        """Return a JSON-ready copy; this method performs no system reads."""
        with self._lock:
            now = time.monotonic()
            self._prune(now)
            timestamp = time.time()

            cpu_points = list(self._cpu_history)
            memory_points = list(self._memory_history)
            cpu_duration = sum(point[3] for point in cpu_points)
            cpu_average = (
                sum(point[2] * point[3] for point in cpu_points) / cpu_duration
                if cpu_duration else None
            )
            memory_average = (
                sum(point[2] for point in memory_points) / len(memory_points)
                if memory_points else None
            )

            return {
                "timestamp": timestamp,
                "window_seconds": int(_WINDOW),
                "sample_interval_seconds": int(_SAMPLE_INTERVAL),
                "sampled": self._last_sample is not None,
                "cpu": {
                    "available": self._cpu_current is not None,
                    "collecting": self._cpu_previous is not None and self._cpu_current is None,
                    "current_percent": round(self._cpu_current, 1) if self._cpu_current is not None else None,
                    "average_percent": round(cpu_average, 1) if cpu_average is not None else None,
                    "peak_percent": round(max((point[2] for point in cpu_points), default=0), 1) if cpu_points else None,
                    "history": [
                        {"timestamp": point[1], "value": round(point[2], 1)}
                        for point in cpu_points
                    ],
                },
                "memory": {
                    "available": self._memory_current is not None,
                    "collecting": self._last_sample is None,
                    "current_bytes": self._memory_current,
                    "average_bytes": round(memory_average) if memory_average is not None else None,
                    "peak_bytes": max((point[2] for point in memory_points), default=0) if memory_points else None,
                    "history": [
                        {"timestamp": point[1], "value": point[2]}
                        for point in memory_points
                    ],
                },
            }