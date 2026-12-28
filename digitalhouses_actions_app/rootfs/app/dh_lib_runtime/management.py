"""App-owned, on-demand HAOS management. No worker, MQTT, or self-install."""
from datetime import datetime, timezone
from threading import Lock, RLock
import re

from .versions import latest_release, stable_version, version_status, is_newer

_SLUG = re.compile(r"[a-z0-9_-]{1,160}")
_PRODUCT = re.compile(r"digitalhouses_[a-z0-9_]+_app")


def _stable(value):
    try:
        stable_version(value)
        return value
    except ValueError:
        return None


class AppLifecycle:
    """Preferred self-restart controller. No version checks or update discovery."""

    def __init__(self, product_id, installed_version, supervisor):
        if not isinstance(product_id, str) or not _PRODUCT.fullmatch(product_id):
            raise ValueError("Invalid App product ID")
        stable_version(installed_version)
        self.product_id = product_id
        self.installed = installed_version
        self.supervisor = supervisor
        self._work = Lock()
        self._state_lock = RLock()
        self._state = dict(installed_version=installed_version,
                           operation="idle", restart_error=None)

    def snapshot(self):
        with self._state_lock:
            return dict(self._state)

    def _set(self, **values):
        with self._state_lock:
            self._state.update(values)

    def _begin(self, operation):
        if not self._work.acquire(blocking=False):
            return False
        with self._state_lock:
            if self._state["operation"] in ("restart_requested", "restart_unconfirmed"):
                self._work.release()
                return False
            self._state["operation"] = operation
            return True

    def restart(self, *, confirmed=False):
        """Request a self restart exactly once. Never claim completion.

        An App may disconnect before Supervisor returns. Treat any ambiguous
        error as unconfirmed and block retries until authoritative recovery or
        a new process. The caller must authenticate and authorize the request.
        """
        if confirmed is not True:
            raise ValueError("Explicit restart confirmation required")
        if not self._begin("restarting"):
            return self.snapshot()
        try:
            self._set(restart_error=None)
            try:
                if self.supervisor.restart_self() is not True:
                    raise RuntimeError("Unconfirmed restart")
            except Exception:
                self._set(operation="restart_unconfirmed", restart_error="restart_unconfirmed")
            else:
                self._set(operation="restart_requested")
            return self.snapshot()
        finally:
            self._work.release()

    def clear_restart_request(self, *, confirmed_failed=False):
        """App may clear only after authoritative evidence the restart failed.

        Never call automatically on a disconnected HTTP response or timeout.
        """
        if confirmed_failed is not True:
            raise ValueError("Authoritative restart failure required")
        with self._state_lock:
            if self._state["operation"] not in ("restart_requested", "restart_unconfirmed"):
                return False
            self._state.update(operation="idle", restart_error=None)
            return True


class AppManagement(AppLifecycle):
    """Legacy version-check API; new consumers must use AppLifecycle."""

    def __init__(self, product_id, installed_version, supervisor, *,
                 release_fn=None, now=lambda: datetime.now(timezone.utc).isoformat()):
        super().__init__(product_id, installed_version, supervisor)
        self.release_fn = release_fn if release_fn is not None else lambda: latest_release(product_id)
        self._now = now
        self._state.update(
            **version_status(installed_version),
            supervisor_installed_version=None, supervisor_latest_version=None,
            app_slug=None, checked_at=None, supervisor_error=None,
            release_error=None, check_state="unchecked",
        )

    def check(self):
        """Return fresh separate GitHub/native facts, even when one fails.

        None means unknown, not up-to-date. Native install availability is
        accepted only when Supervisor's running version agrees with this App
        and its stable latest version is newer. No forced store reload.
        """
        if not self._begin("checking"):
            return self.snapshot()
        try:
            native = dict(supervisor_installed_version=None,
                          supervisor_latest_version=None, app_slug=None,
                          install_available=None, supervisor_error=None)
            try:
                info = self.supervisor.app_management_info()
                slug = info["slug"]
                if (not isinstance(slug, str) or not _SLUG.fullmatch(slug)
                        or not (slug == self.product_id or slug.endswith("_" + self.product_id))):
                    raise ValueError("Unexpected App identity")
                native["app_slug"] = slug
                current = native["supervisor_installed_version"] = _stable(info["version"])
                latest = native["supervisor_latest_version"] = _stable(info["version_latest"])
                available = info["update_available"]
                newer = is_newer(current, latest)
                if (current != self.installed or newer is None
                        or type(available) is not bool or available != newer):
                    native["supervisor_error"] = "supervisor_state_inconsistent"
                else:
                    native["install_available"] = available
            except Exception:
                native["supervisor_error"] = "supervisor_check_failed"
            published, release_error = None, None
            try:
                published = self.release_fn()
                stable_version(published)
            except Exception:
                published, release_error = None, "release_check_failed"
            state = version_status(self.installed, published)
            state.pop("install_available")
            failures = int(native["supervisor_error"] is not None) + int(release_error is not None)
            self._set(**state, **native, release_error=release_error,
                      checked_at=self._now(), check_state=("ok", "partial", "error")[failures],
                      operation="idle")
            return self.snapshot()
        finally:
            # Always release a local operation on unexpected caller errors.
            with self._state_lock:
                if self._state["operation"] == "checking":
                    self._state["operation"] = "idle"
            self._work.release()
