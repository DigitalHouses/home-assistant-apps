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
