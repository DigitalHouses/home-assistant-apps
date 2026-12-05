"""Opt-in, read-only external history viewer. The product owns auth and data."""
from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Protocol
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from . import ROOT

PAGE_LIMIT = 50
PAGE_BYTES = 512 * 1024
DETAIL_BYTES = 4 * 1024 * 1024
EXPORT_BYTES = 8 * 1024 * 1024
MAX_QUERY = 16384
IDENTITY = re.compile(r"[A-Za-z0-9_.:~-]{1,128}\Z")
KEY = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")


class ViewerUnavailable(Exception):
    """The existing source cannot safely be read; never create or recover it."""


class ViewerTooLarge(Exception):
    """The adapter cannot return a complete result within the requested budget."""


@dataclass(frozen=True)
class PageQuery:
    lang: str
    timezone: str
    timezone_fallback: bool
    search: str
    filters: tuple[tuple[str, str], ...]
    cursor: str | None
    limit: int
    refresh_ids: tuple[str, ...]


class ViewerAdapter(Protocol):
    def describe(self, lang: str) -> dict:
        """Localized title, fields and filters; no private message data."""

    def page(self, query: PageQuery, *, max_bytes: int) -> dict:
        """Bounded candidates/records, cursor continuation, optional rebase."""

    def detail(self, record_id: str, query: PageQuery, *, max_bytes: int) -> dict | None:
        """Complete original content, or None if pruned."""

    def export(self, query: PageQuery, *, max_bytes: int) -> str:
        """Complete filtered UTF-8 text or raise ViewerTooLarge; no writes."""


@dataclass(frozen=True)
class ViewerResponse:
    status: int
    body: bytes
    content_type: str
    filename: str | None = None

    @property
    def headers(self):
        return {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer"}


ASSETS = {
    "/messages": ("messages.html", "text/html; charset=utf-8"),
    "/dh-lib-journal-viewer.js": ("dh-lib-journal-viewer.js", "text/javascript; charset=utf-8"),
    "/dh-lib-journal.css": ("dh-lib-journal.css", "text/css; charset=utf-8"),
}
API = {"/api/messages", "/api/messages/detail", "/api/messages/export"}


def _json(data, budget=PAGE_BYTES, status=200):
    body = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(body) > budget:
        raise ViewerTooLarge()
    return ViewerResponse(status, body, "application/json; charset=utf-8")


def _string(value, limit, *, nonempty=False):
    if not isinstance(value, str) or len(value) > limit or (nonempty and not value):
        raise ValueError("Invalid viewer parameter")
    return value


def _identity(value):
    if not isinstance(value, str) or not IDENTITY.fullmatch(value):
        raise ValueError("Invalid viewer identity")
    return value


def _one(params, name, default=None):
    values = params.get(name)
    if values is None:
        return default
    if len(values) != 1:
        raise ValueError("Repeated viewer parameter")
    return values[0]


def _describe(adapter, lang):
    config = adapter.describe(lang)
    _string(config["title"], 128, nonempty=True)
    for key in ("fields", "filters"):
        items = config.get(key, [])
        if not isinstance(items, list) or len(items) > 16:
            raise ValueError("Invalid viewer configuration")
        seen = set()
        for item in items:
            name = item["key"]
            if not isinstance(name, str) or not KEY.fullmatch(name) or name in seen:
                raise ValueError("Invalid viewer configuration")
            seen.add(name)
            _string(item["label"], 128, nonempty=True)
            if key == "filters":
                options = item["options"]
                if not isinstance(options, list) or len(options) > 256:
                    raise ValueError("Invalid viewer filter")
                values = set()
                for option in options:
                    value = _string(option["value"], 256, nonempty=True)
                    if value in values:
                        raise ValueError("Duplicate viewer filter")
                    values.add(value)
                    _string(option["label"], 256)
    layout = config.get("layout", "standard")
    if layout not in ("standard", "compact"):
        raise ValueError("Invalid viewer layout")
    wrap = config.get("wrap_messages", False)
    if type(wrap) is not bool or (wrap and layout != "compact"):
        raise ValueError("Invalid viewer wrapping")
    columns = config.get("status_columns", False)
    structured = config.get("structured_details", False)
    if type(columns) is not bool or type(structured) is not bool or ((columns or structured) and not wrap):
        raise ValueError("Invalid viewer presentation")
    summary_field = config.get("summary_field")
    if summary_field is not None and (layout != "compact" or summary_field not in {f["key"] for f in config.get("fields", [])}):
        raise ValueError("Invalid viewer summary field")
    return {"title": config["title"], **({"layout":layout, "summary_field":summary_field} if layout=="compact" else {}), **({"wrap_messages": True} if wrap else {}), **({"status_columns": True} if columns else {}), **({"structured_details": True} if structured else {}), "fields": [
        {"key": f["key"], "label": f["label"]} for f in config.get("fields", [])
    ], "filters": [
        {"key": f["key"], "label": f["label"], "options": [
            {"value": o["value"], "label": o["label"]} for o in f["options"]
        ]} for f in config.get("filters", [])
    ]}


def _fields(row, config, limit):
    values = row.get("fields", {})
    if not isinstance(values, dict):
        raise ValueError("Invalid viewer fields")
    return {f["key"]: _string(values[f["key"]], limit) for f in config["fields"] if f["key"] in values}


TONES = ("success", "warning", "error", "info", "neutral")
STATUS_ICONS = ("sent", "queued", "problem", "sending", "cancelled", "unknown")


def _detail_rows(detail):
    rows = detail.get("detail_rows", [])
    if not isinstance(rows, list) or len(rows) > 128:
        raise ValueError("Invalid detail rows")
    result = []
    for row in rows:
        tone = row.get("tone", "neutral")
        if tone not in TONES:
            raise ValueError("Invalid detail tone")
        result.append({"label": _string(row["label"], 256, nonempty=True),
                       "value": _string(row["value"], 8192), "tone": tone})
    return result


def _page(data, query, config):
    rows = data["rows"]
    candidates = data["candidate_ids"]
    if not isinstance(rows, list) or not isinstance(candidates, list):
        raise ValueError("Invalid viewer page")
    if len(rows) > query.limit or len(candidates) > query.limit:
        raise ViewerTooLarge()
    ids = [_identity(i) for i in candidates]
    row_ids = [_identity(r["id"]) for r in rows]
    if len(set(ids)) != len(ids) or len(set(row_ids)) != len(row_ids) or not set(row_ids) <= set(ids):
        raise ValueError("Invalid viewer identities")
    projected = []
    for row in rows:
        item = {"id": row["id"]}
        for key in ("timestamp", "title", "preview", "revision"):
            item[key] = _string(row[key], 8192, nonempty=key == "revision")
        if config.get("wrap_messages"):
            truncated = row.get("preview_truncated")
            if type(truncated) is not bool:
                raise ValueError("Missing or invalid preview completeness")
            item["preview_truncated"] = truncated
        if config.get("status_columns"):
            # Adapter supplies an HA-timezone-localized timestamp, never browser time.
            stamp = item["timestamp"]
            if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", stamp):
                raise ValueError("Invalid compact timestamp")
            datetime.strptime(stamp, "%d/%m/%y %H:%M:%S")
            state = row.get("status")
            if state not in STATUS_ICONS:
                raise ValueError("Invalid compact status")
            item["status"] = state
        item["fields"] = _fields(row, config, 8192)
        projected.append(item)
    cursor = data.get("next_cursor")
    if cursor is not None:
        _string(cursor, 1024, nonempty=True)
    if type(data.get("has_more")) is not bool or data["has_more"] != (cursor is not None):
        raise ValueError("Invalid viewer continuation")
    if type(data.get("rebase", False)) is not bool:
        raise ValueError("Invalid viewer rebase")
    if query.refresh_ids and not data.get("rebase") and not set(ids) <= set(query.refresh_ids):
        raise ValueError("Unexpected refresh identity")
    if not data.get("rebase") and not query.refresh_ids and cursor is not None and cursor == query.cursor:
        raise ValueError("Non-advancing viewer cursor")
    latest = _string(data["latest_revision"], 256, nonempty=True)
    return {"rows": projected, "candidate_ids": ids, "next_cursor": cursor,
            "has_more": data["has_more"], "rebase": data.get("rebase", False),
            "latest_revision": latest}


def get(adapter: ViewerAdapter, url: str, tz: str | None, *, method="GET"):
    """Mount only in the product's authorized Ingress. None = unrelated route.

    Apply response.status, body, content_type, filename and ALL headers as-is.
    Never log URLs/parameters, response bodies or adapter exceptions.
    """
    parsed = urlsplit(url)
    if parsed.path not in ASSETS and parsed.path not in API:
        return None
    if method != "GET":
        return _json({"error": "method_not_allowed"}, status=405)
    if parsed.path in ASSETS:
        name, mime = ASSETS[parsed.path]
        return ViewerResponse(200, (ROOT / "web" / name).read_bytes(), mime)
    try:
        if len(parsed.query) > MAX_QUERY:
            raise ValueError("Query too long")
        params = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=80)
        lang = _one(params, "lang", "en")
        if lang not in ("ru", "en"):
            raise ValueError("Invalid language")
        try:
            zone = ZoneInfo(tz)
            fallback = False
        except (TypeError, ValueError, KeyError):
            zone = ZoneInfo("UTC")
            fallback = True
        config = _describe(adapter, lang)
        allowed = {f["key"]: {o["value"] for o in f["options"]} for f in config.get("filters", [])}
        permitted = {"lang", "q", "cursor", "limit", "refresh_id", "id"} | {"f." + k for k in allowed}
        if set(params) - permitted:
            raise ValueError("Unknown viewer parameter")
        filters = []
        for key, options in allowed.items():
            value = _one(params, "f." + key, "")
            if value:
                if value not in options:
                    raise ValueError("Invalid filter")
                filters.append((key, value))
        search = _string(_one(params, "q", ""), 512)
        cursor = _one(params, "cursor") or None
        if cursor is not None:
            _string(cursor, 1024, nonempty=True)
        limit = int(_one(params, "limit", str(PAGE_LIMIT)))
        if not 1 <= limit <= PAGE_LIMIT:
            raise ValueError("Invalid limit")
        ids = tuple(_identity(i) for i in params.get("refresh_id", ()))
        if len(ids) > limit or len(set(ids)) != len(ids) or (ids and cursor is None):
            raise ValueError("Invalid refresh identities")
        record_id = _one(params, "id")
        if parsed.path == "/api/messages/detail":
            _identity(record_id)
            if cursor or ids or "limit" in params or search or filters:
                raise ValueError("Invalid detail query")
        elif record_id is not None:
            raise ValueError("Unexpected record id")
        if parsed.path == "/api/messages/export" and (cursor or ids or "limit" in params):
            raise ValueError("Export scope must be the filtered history")
        query = PageQuery(lang, zone.key, fallback, search, tuple(filters), cursor, limit, ids)
        if parsed.path == "/api/messages/detail":
            detail = adapter.detail(record_id, query, max_bytes=DETAIL_BYTES)
            if detail is None:
                return _json({"error": "not_found"}, status=404)
            if detail["id"] != record_id or not isinstance(detail["text"], str):
                raise ValueError("Invalid detail")
            return _json({"id": record_id, "title": _string(detail["title"], 262144),
                          "text": _string(detail["text"], 262144),
                          "fields": _fields(detail, config, 262144),
                          **({"detail_rows": _detail_rows(detail)} if config.get("structured_details") else {})}, DETAIL_BYTES)
        if parsed.path == "/api/messages/export":
            content = adapter.export(query, max_bytes=EXPORT_BYTES).encode("utf-8")
            if len(content) > EXPORT_BYTES:
                raise ViewerTooLarge()
            return ViewerResponse(200, content, "text/plain; charset=utf-8", "messages.txt")
        data = _page(adapter.page(query, max_bytes=PAGE_BYTES), query, config)
        return _json({**data, "config": config, "timezone": zone.key, "timezone_fallback": fallback})
    except ViewerUnavailable:
        return _json({"error": "unavailable"}, status=503)
    except ViewerTooLarge:
        return _json({"error": "too_large"}, status=413)
    except (ValueError, OverflowError):
        return _json({"error": "invalid"}, status=400)
    except Exception:
        # No private data or exception details leave the adapter.
        return _json({"error": "unavailable"}, status=503)
