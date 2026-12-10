"""Read the agent's own systemd cgroup, including its child processes."""
from pathlib import Path
import time


class Performance:
    def __init__(self):
        self.group = None
        self.previous = None
        self.next_due = 0
        self.values = {}
        try:
            for line in Path("/proc/self/cgroup").read_text().splitlines():
                if line.startswith("0::"):
                    self.group = Path("/sys/fs/cgroup") / line[3:].lstrip("/")
                    break
        except OSError:
            pass

    def sample(self):
        now = time.monotonic()
        if now < self.next_due:
            return self.values
        self.next_due = now + 60
        cpu = memory = None
        if self.group is not None:
            try:
                usage = int(dict(line.split() for line in
                                 (self.group / "cpu.stat").read_text().splitlines())["usage_usec"])
                if self.previous is not None:
                    stamp, before = self.previous
                    if usage >= before and now > stamp:
                        cpu = round((usage - before) / (now - stamp) / 10000, 3)
                self.previous = now, usage
            except (OSError, ValueError, KeyError):
                self.previous = None
            try:
                memory = round(int((self.group / "memory.current").read_text()) / 1048576, 2)
            except (OSError, ValueError):
                pass
        self.values = {"cpu_percent": cpu, "memory_mib": memory}
        return self.values
