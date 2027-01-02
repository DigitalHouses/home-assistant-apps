"""Shared HAOS App runtime contracts; no independent worker or transport."""
from .operations import Operations
from .management import AppManagement, AppLifecycle
from .versions import stable_version, is_newer, latest_release, version_status
from .resources import ResourceMonitor

VERSION = "1.3.0"
__all__ = ["VERSION", "Operations", "AppManagement", "AppLifecycle", "ResourceMonitor", "stable_version", "is_newer",
           "latest_release", "version_status"]
