"""Validation of the Home Assistant timezone."""
from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def validate_timezone(value: str) -> str | None:
    if not isinstance(value, str) or len(value) > 80:
        return None
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError, OSError):
        return None
    return value
