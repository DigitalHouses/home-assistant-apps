from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from .presentation_pve import PresentationSubsystem, PvePresentationRouter
from .operation_status import operation_payload
from .runtime_settings import RuntimeSettings
from .scheduler import Scheduler
from .state_store import StateStore


@dataclass(frozen=True)
class CollectorSample:
    data: object


@dataclass
class SubsystemState:
    available: bool
    data: object | None
    last_success: str | None
    error: str | None


class RuntimeBridge(Protocol):
    refresh_requested: Any
    reconnect_requested: Any
    setting_updates: Any

    def publish_discovery(self) -> bool: ...
    def publish_state_group(self, group: str, payload: dict[str, object]) -> bool: ...
    def publish_setting_value(self, key: str, value: float) -> bool: ...


class DhPveRuntime:
    """Orchestrate collectors and MQTT without coupling collectors to transport."""

    def __init__(
        self,
        *,
        collectors: Mapping[str, Callable[[], CollectorSample]],
        bridge: RuntimeBridge,
        settings: RuntimeSettings,
        state_store: StateStore,
        scheduler: Scheduler,
        now_iso: Callable[[], str],
        now_monotonic: Callable[[], float] = time.monotonic,
        manual_refresh_collectors: tuple[str, ...] | None = None,
        presentation_router: PvePresentationRouter | None = None,
        static_collectors: tuple[str, ...] = (),
        slow_tasks: tuple[str, ...] = (),
        version_probe: Callable[[], str | None] | None = None,
        app_version: str = "unknown",
        agent_started_at: str = "unknown",
        ups_configured: bool = False,
    ) -> None:
        self.collectors = dict(collectors)
        self.bridge = bridge
        self.settings = settings
        self.state_store = state_store
        self.scheduler = scheduler
        self.now_iso = now_iso
        self.now_monotonic = now_monotonic
        self.manual_refresh_collectors = (
            tuple(self.collectors)
            if manual_refresh_collectors is None
            else tuple(manual_refresh_collectors)
        )
        self.presentation_router = presentation_router or PvePresentationRouter()
        self.static_collectors = tuple(static_collectors)
        self.slow_tasks = frozenset(slow_tasks)
        self.version_probe = version_probe
        self.app_version = app_version
        self.agent_started_at = agent_started_at
        self.ups_configured = bool(ups_configured)
        self.collection_observer = None
        self.card_operation_observer = None
        self._pve_version_fingerprint: str | None = None
        self._subsystems: dict[str, SubsystemState] = {}
        self._published_groups: dict[str, dict[str, object]] = {}
        self._pending_groups: dict[str, dict[str, object]] = {}
        self.last_refresh: str | None = None
        self._load_persisted_runtime_state()

    def _load_persisted_runtime_state(self) -> None:
        persisted = self.state_store.load()
        last_refresh = persisted.get("last_refresh")
        if isinstance(last_refresh, str) and last_refresh:
            self.last_refresh = last_refresh
        values = persisted.get("runtime_settings")
        apply = getattr(self.settings, "apply", None)
        if isinstance(values, dict) and callable(apply):
            for key, value in values.items():
                try:
                    apply(str(key), str(value))
                except (ValueError, TypeError):
                    continue

    def _persist_runtime_state(self) -> None:
        self.state_store.save(
            {
                "last_refresh": self.last_refresh,
                "runtime_settings": self.settings.as_dict(),
            }
        )

    @staticmethod
    def _jsonable(value: object) -> object:
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return DhPveRuntime._jsonable(dataclasses.asdict(value))
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, Mapping):
            return {str(k): DhPveRuntime._jsonable(v) for k, v in value.items()}
        if isinstance(value, (tuple, list, set)):
            return [DhPveRuntime._jsonable(item) for item in value]
        return value

    def _collect_one(self, name: str, collected_at: str) -> None:
        previous = self._subsystems.get(name)
        try:
            sample = self.collectors[name]()
            if not isinstance(sample, CollectorSample):
                raise TypeError("collector must return CollectorSample")
            self._subsystems[name] = SubsystemState(
                available=True,
                data=sample.data,
                last_success=collected_at,
                error=None,
            )
        except Exception as exc:
            self._subsystems[name] = SubsystemState(
                available=False,
                data=previous.data if previous is not None else None,
                last_success=previous.last_success if previous is not None else None,
                error=f"{type(exc).__name__}: {exc}",
            )

    def _presentation_subsystems(self) -> dict[str, PresentationSubsystem]:
        return {
            name: PresentationSubsystem(
                available=state.available,
                data=self._jsonable(state.data),
                last_success=state.last_success,
                error=state.error,
            )
            for name, state in self._subsystems.items()
        }

    def _publish_diagnostics(
        self,
        *,
        collected_at: str,
        last_refresh: str | None,
        group: str,
        reason: str,
        profile: str,
        group_count: int,
    ) -> bool:
        publisher = getattr(self.bridge, "publish_state_group")
        payload: dict[str, object] = {
            "collected_at": collected_at,
            "app_version": self.app_version,
            "agent_started_at": self.agent_started_at,
            "ups_configured": self.ups_configured,
            "last_refresh": last_refresh,
            "app_profile": self.presentation_router.profile_summary(),
            "last_publication": {
                "timestamp": collected_at,
                "group": group,
                "reason": reason,
                "profile": profile,
                "group_count": group_count,
            },
        }
        if not publisher("diagnostics", payload):
            self._pending_groups["diagnostics"] = payload
            return False
        self._published_groups["diagnostics"] = payload
        self._pending_groups.pop("diagnostics", None)
        return True

    def set_ups_configured(self, configured: bool) -> bool:
        configured = bool(configured)
        if configured == self.ups_configured:
            return True
        self.ups_configured = configured
        collected_at = self.now_iso()
        profile = str(self.presentation_router.profile_summary().get("state") or "normal")
        return self._publish_diagnostics(
            collected_at=collected_at,
            last_refresh=self.last_refresh,
            group="diagnostics",
            reason="ups_configuration_changed",
            profile=profile,
            group_count=1,
        )

    def _retry_pending_groups(self) -> tuple[bool, tuple[str, ...]]:
        if not self._pending_groups:
            return True, ()
        publisher = getattr(self.bridge, "publish_state_group")
        failed: dict[str, dict[str, object]] = {}
        retried: list[str] = []
        for group, payload in tuple(self._pending_groups.items()):
            if publisher(group, payload):
                self._published_groups[group] = payload
                if group != "diagnostics":
                    retried.append(group)
            else:
                failed[group] = payload
        self._pending_groups = failed
        return not failed, tuple(retried)

    def _run_group_publication(
        self,
        *,
        selected: tuple[str, ...],
        collected_at: str,
        candidate_refresh: str | None,
        force: bool,
        manual_refresh: bool,
    ) -> bool:
        pending_ok, retried_groups = self._retry_pending_groups()
        publications = self.presentation_router.route(
            self._presentation_subsystems(),
            selected=selected,
            now=self.now_monotonic(),
            collected_at=collected_at,
            last_refresh=candidate_refresh,
            force=force,
            manual=manual_refresh,
        )
        if not publications:
            if not pending_ok or not retried_groups:
                return False
            profile = str(
                self.presentation_router.profile_summary().get("state") or "normal"
            )
            return self._publish_diagnostics(
                collected_at=collected_at,
                last_refresh=candidate_refresh,
                group=retried_groups[-1],
                reason="retry",
                profile=profile,
                group_count=len(retried_groups),
            )

        publisher = getattr(self.bridge, "publish_state_group")
        successful = []
        failed = False
        for publication in publications:
            if publisher(publication.group, publication.payload):
                self._published_groups[publication.group] = publication.payload
                self._pending_groups.pop(publication.group, None)
                successful.append(publication)
            else:
                self._pending_groups[publication.group] = publication.payload
                failed = True

        if failed or not pending_ok or not successful:
            return False

        last = successful[-1]
        diagnostics_reason = "manual_refresh" if manual_refresh else last.reason
        if not self._publish_diagnostics(
            collected_at=collected_at,
            last_refresh=candidate_refresh,
            group=last.group,
            reason=diagnostics_reason,
            profile=last.profile.value,
            group_count=len(retried_groups) + len(successful),
        ):
            return False

        if manual_refresh and candidate_refresh != self.last_refresh:
            self.last_refresh = candidate_refresh
            self._persist_runtime_state()
        return True

    def _observe_collected(self, selected: tuple[str, ...], collected_at: str) -> None:
        """Handle local decisions before publication of collected data."""

    def run_collection(
        self,
        names: tuple[str, ...] | list[str] | None = None,
        *,
        force: bool = False,
        manual_refresh: bool = False,
    ) -> bool:
        selected = tuple(self.collectors) if names is None else tuple(names)
        collected_at = self.now_iso()
        for name in selected:
            if name not in self.collectors:
                continue
            self._collect_one(name, collected_at)

        self._observe_collected(selected, collected_at)

        candidate_refresh = self.last_refresh
        if manual_refresh and all(
            self._subsystems.get(name) is not None
            and self._subsystems[name].available
            for name in selected
        ):
            candidate_refresh = collected_at

        if callable(self.collection_observer) and any(
            self._subsystems.get(name) is not None
            and self._subsystems[name].available
            for name in selected if name in self.collectors
        ):
            self.collection_observer(collected_at)

        return self._run_group_publication(
            selected=selected,
            collected_at=collected_at,
            candidate_refresh=candidate_refresh,
            force=force,
            manual_refresh=manual_refresh,
        )

    def _read_version_fingerprint(self) -> str | None:
        if self.version_probe is None:
            return None
        try:
            value = self.version_probe()
        except Exception:
            return None
        if not isinstance(value, str) or not value:
            return None
        return value

    def _prime_version_fingerprint(self) -> None:
        value = self._read_version_fingerprint()
        if value is not None:
            self._pve_version_fingerprint = value

    def _version_change_candidate(self) -> str | None:
        value = self._read_version_fingerprint()
        if value is None:
            return None
        if self._pve_version_fingerprint is None:
            self._pve_version_fingerprint = value
            return None
        if value == self._pve_version_fingerprint:
            return None
        return value

    def _static_collectors_available(self) -> bool:
        return all(
            self._subsystems.get(name) is not None
            and self._subsystems[name].available
            for name in self.static_collectors
            if name in self.collectors
        )

    def _commit_manual_refresh(self, completed_at: str) -> bool:
        profile = str(
            self.presentation_router.profile_summary().get("state") or "normal"
        )
        payload: dict[str, object] = {
            "collected_at": completed_at,
            "app_version": self.app_version,
            "agent_started_at": self.agent_started_at,
            "ups_configured": self.ups_configured,
            "last_refresh": completed_at,
            "app_profile": self.presentation_router.profile_summary(),
            "last_publication": {
                "timestamp": completed_at,
                "group": "diagnostics",
                "reason": "manual_refresh",
                "profile": profile,
                "group_count": len(self.manual_refresh_collectors),
            },
        }
        publisher = getattr(self.bridge, "publish_state_group")
        if not publisher("diagnostics", payload):
            return False
        self._published_groups["diagnostics"] = payload
        self._pending_groups.pop("diagnostics", None)

        self.last_refresh = completed_at
        self._persist_runtime_state()
        return True

    def manual_refresh(self) -> bool:
        started_at = self.now_iso()
        started_monotonic = self.now_monotonic()
        observer = self.card_operation_observer
        if callable(observer):
            observer("refresh", "start", None)
        in_progress = getattr(self.bridge, "refresh_in_progress", None)
        publisher = getattr(self.bridge, "publish_refresh_operation", None)
        if in_progress is not None:
            in_progress.set()
        if callable(publisher):
            publisher(operation_payload("updating", started_at=started_at))

        try:
            published = self.run_collection(
                names=self.manual_refresh_collectors,
                force=True,
                manual_refresh=False,
            )
            failed = [
                name
                for name in self.manual_refresh_collectors
                if name in self.collectors
                and (
                    self._subsystems.get(name) is None
                    or not self._subsystems[name].available
                )
            ]
            finished_at = self.now_iso()
            commit_ok = False
            if published and not failed:
                commit_ok = self._commit_manual_refresh(finished_at)
            success = published and not failed and commit_ok

            duration = self.now_monotonic() - started_monotonic
            if callable(publisher):
                publisher(
                    operation_payload(
                        "idle" if success else "error",
                        started_at=started_at,
                        finished_at=finished_at,
                        duration_seconds=duration,
                        error=(
                            None
                            if success
                            else (
                                "collector failure: " + ", ".join(failed)
                                if failed
                                else "publication failed"
                            )
                        ),
                    )
                )
            if callable(observer):
                observer("refresh", "end", None if success else (
                    "collector failure: " + ", ".join(failed) if failed
                    else "publication failed"
                ))
            if self._static_collectors_available():
                self._prime_version_fingerprint()
            return success
        except Exception as exc:
            if callable(observer):
                observer("refresh", "end", f"{type(exc).__name__}: {exc}")
            if callable(publisher):
                publisher(
                    operation_payload(
                        "error",
                        started_at=started_at,
                        finished_at=self.now_iso(),
                        duration_seconds=self.now_monotonic() - started_monotonic,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
            raise
        finally:
            if in_progress is not None:
                in_progress.clear()

    def publish_settings(self) -> bool:
        ok = True
        for key, value in self.settings.as_dict().items():
            ok = self.bridge.publish_setting_value(key, value) and ok
        return ok

    def tick(self, now_monotonic: float) -> bool:
        due = self.scheduler.due(now_monotonic)
        if not due:
            return False

        selected = list(due)
        version_candidate = None
        if self.slow_tasks.intersection(due):
            version_candidate = self._version_change_candidate()
            if version_candidate is not None:
                selected = list(dict.fromkeys((*self.static_collectors, *selected)))

        published = self.run_collection(tuple(selected))
        if version_candidate is not None and self._static_collectors_available():
            self._pve_version_fingerprint = version_candidate

        for name in due:
            self.scheduler.mark_run(name, now=now_monotonic)
        return published
