"""Recorder-facing CPU self-monitoring via the existing adaptive publisher.

Raw cgroup samples, sustained-overload detection and local status remain
independent of MQTT. Only the presentation cadence changes.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from math import isfinite
from numbers import Real

from .presentation import AdaptiveGroup, ProfileWindows, PublicationProfile
from .presentation_policy import agent_cpu_profile_selector


class AgentCpuPresentation:
    def __init__(self, *, windows: ProfileWindows | None = None,
                 source_interval_seconds: float = 10.0) -> None:
        self.windows = windows or ProfileWindows()
        self.source_interval_seconds = source_interval_seconds
        self.selector = agent_cpu_profile_selector()
        self._group = self._new_group()
        self._valid: bool | None = None
        self._refresh_pending = False

    def _new_group(self) -> AdaptiveGroup:
        return AdaptiveGroup(
            windows=self.windows, initial_profile=self.selector.profile,
            source_interval_seconds=self.source_interval_seconds,
        )

    @property
    def profile(self) -> PublicationProfile:
        return self.selector.profile

    def request_refresh(self) -> None:
        """Coalesce reconnect/failure into the next scheduled valid observation."""
        self._refresh_pending = True

    def observe(self, snapshot: Mapping[str, object], *, now: float,
                connected: bool, publish: Callable[[dict[str, object]], bool]) -> bool:
        value = snapshot.get("usage_percent")
        valid = (isinstance(value, Real) and not isinstance(value, bool)
                 and isfinite(float(value)) and value >= 0)
        usage = float(value) if valid else None
        overloaded = snapshot.get("overloaded") if valid else None
        # Never carry averages across an unavailable interval.
        if self._valid is not None and self._valid != valid:
            self._group = self._new_group()
        self._valid = valid
        if valid:
            self.selector.observe(now=now, metrics={"usage": usage},
                                  flags={"overloaded": overloaded is True})
        discrete = {key: item for key, item in snapshot.items() if key != "usage_percent"}
        discrete["overloaded"] = overloaded
        decision = self._group.observe(
            now=now, continuous={"usage_percent": usage}, discrete=discrete,
            requested_profile=self.selector.profile,
            force=connected and self._refresh_pending,
        )
        if not connected:
            self.request_refresh()
            return False
        if not decision.publish:
            return False
        payload = dict(decision.values)
        payload["usage_percent"] = decision.values.get("usage_percent") if valid else None
        # Retain the existing topic and field names. No queue of stale samples.
        success = publish(payload)
        self._refresh_pending = not success
        return success
