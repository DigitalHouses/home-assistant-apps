"""Stable, product-scoped published release selection."""
import json
import re
from urllib.request import Request, urlopen

_STABLE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_PRODUCT = re.compile(r"digitalhouses_[a-z0-9_]+_app")


def stable_version(value):
    match = _STABLE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("Invalid stable version")
    return tuple(map(int, match.groups()))


def is_newer(current, latest):
    """Unknown or invalid version is unknown, not 'up to date'."""
    try:
        return stable_version(latest) > stable_version(current)
    except ValueError:
        return None


def latest_release(product_id, repository="DigitalHouses/home-assistant-apps",
                   *, opener=urlopen, timeout=5, max_pages=10):
    """Return highest published stable version; fail on incomplete search."""
    if not isinstance(product_id, str) or not _PRODUCT.fullmatch(product_id):
        raise ValueError("Invalid App product ID")
    if not isinstance(repository, str) or not _REPO.fullmatch(repository):
        raise ValueError("Invalid repository")
    if type(max_pages) is not int or not 1 <= max_pages <= 10:
        raise ValueError("Invalid pagination limit")
    prefix = product_id + "-v"
    best = None
    for page in range(1, max_pages + 1):
        request = Request(
            f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": product_id},
        )
        with opener(request, timeout=timeout) as response:
            items = json.load(response)
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("Invalid release response")
        for item in items:
            if (not isinstance(item, dict) or item.get("draft") is not False
                    or item.get("prerelease") is not False
                    or not item.get("published_at")):
                continue
            tag = item.get("tag_name")
            if not isinstance(tag, str) or not tag.startswith(prefix):
                continue
            value = tag[len(prefix):]
            try:
                candidate = stable_version(value)
            except ValueError:
                continue
            if best is None or candidate > best[0]:
                best = candidate, value
        if len(items) < 100:
            if best is None:
                raise ValueError("Published stable release not found")
            return best[1]
    raise ValueError("Release pagination limit exceeded")


def version_status(installed, latest=None, *, supervisor_update_available=None):
    """Release comparison and native installability remain separate facts."""
    def valid(value):
        try:
            stable_version(value)
            return value
        except ValueError:
            return None
    if supervisor_update_available is not None and type(supervisor_update_available) is not bool:
        raise ValueError("Invalid Supervisor availability")
    return {"installed_version": valid(installed), "latest_version": valid(latest),
            "update_available": is_newer(installed, latest),
            "install_available": supervisor_update_available}
