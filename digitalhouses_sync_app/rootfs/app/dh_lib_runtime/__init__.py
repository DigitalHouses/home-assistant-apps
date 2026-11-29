"""Shared HAOS App runtime contracts; no independent worker or transport."""
from .operations import Operations
from .versions import stable_version, is_newer, latest_release, version_status

VERSION = "1.0.0"
__all__ = ["VERSION", "Operations", "stable_version", "is_newer",
           "latest_release", "version_status"]
