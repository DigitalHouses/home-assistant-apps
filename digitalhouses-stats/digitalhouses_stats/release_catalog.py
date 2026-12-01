"""Local seed + hourly, best-effort public GitHub release catalog.
No telemetry identifiers are sent to GitHub. No new service or DB schema.
"""
from __future__ import annotations
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
import time
from urllib.request import Request, urlopen

from .products import ALLOWED_PRODUCTS

_TAG = re.compile(r"(.+)-v(\d+\.\d+\.\d+)")
_seed = json.loads(Path(__file__).with_name("release_seed.json").read_text())
_releases = _seed["releases"].copy()
_checked_at = _seed["checked_at"]
_next = 0.0
_status = "seed"
_lock = threading.Lock()
_refreshing = False


def parse_release(raw):
    match = _TAG.fullmatch(raw.get("tag_name",""))
    if not match or raw.get("draft") or raw.get("prerelease") or not raw.get("published_at"):
        return None
    product, version = match.groups()
    if product not in ALLOWED_PRODUCTS:
        return None
    try:
        date = datetime.fromisoformat(raw["published_at"].replace("Z","+00:00"))
        if date.tzinfo is None:
            return None
    except (ValueError, TypeError):
        return None
    return product, {"version":version,"published_at":date.isoformat()}


def _refresh(releases, checked_at):
    global _releases, _checked_at, _next, _status, _refreshing
    status, delay = "cached", 600
    try:
        previous = datetime.fromisoformat(checked_at.replace("Z","+00:00"))
        started = datetime.now(timezone.utc)
        complete = False
        for page in range(1,3):
            req = Request("https://api.github.com/repos/DigitalHouses/home-assistant-apps/releases?per_page=100&page="+str(page),
                          headers={"Accept":"application/vnd.github+json","User-Agent":"DH-Stats"})
            with urlopen(req,timeout=3) as response:
                batch=json.load(response)
            if not isinstance(batch,list):
                raise ValueError("invalid release listing")
            for item in batch:
                parsed=parse_release(item)
                if parsed:
                    product, release=parsed
                    old=releases.get(product)
                    if old is None or tuple(map(int,release["version"].split("."))) > tuple(map(int,old["version"].split("."))):
                        releases[product]=release
            dates=[datetime.fromisoformat(x["published_at"].replace("Z","+00:00")) for x in batch if x.get("published_at")]
            if len(batch)<100 or (dates and max(dates)<previous):
                complete=True
                break
        if complete:
            checked_at=started.isoformat()
        status, delay = ("fresh" if complete else "partial"), 3600
    except Exception:
        # Never strand the single-flight state on network or malformed upstream data.
        pass
    finally:
        with _lock:
            _releases, _checked_at, _status = releases, checked_at, status
            _next=time.monotonic()+delay
            _refreshing=False


def get_releases():
    global _refreshing, _next, _status
    with _lock:
        if not _refreshing and time.monotonic() >= _next:
            _refreshing=True
            try:
                threading.Thread(target=_refresh, args=(_releases.copy(), _checked_at),
                                 name="dh-release-catalog", daemon=True).start()
            except RuntimeError:
                _refreshing=False
                _status="cached"
                _next=time.monotonic()+600
        return _releases.copy(), {"status":"refreshing" if _refreshing else _status,
                                  "checked_at":_checked_at,"source":"GitHub stable releases"}
