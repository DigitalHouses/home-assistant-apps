"""Shared HAOS App runtime contracts; no independent worker or transport."""
from .operations import Operations
from .management import AppManagement
from .versions import stable_version, is_newer, latest_release, version_status

VERSION = "1.1.0"
__all__ = ["VERSION", "Operations", "AppManagement", "stable_version", "is_newer",
           "latest_release", "version_status"]
