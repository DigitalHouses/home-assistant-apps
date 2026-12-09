from __future__ import annotations

import queue
from collections.abc import Mapping

from .problems import PveProblemEngine, ProblemState, ProblemTransition
from .storage_diagnostics import PENDING_DISK_EVENTS_KEY
from .machine_event_outbox import flush_checkpoint_events
from .pve_problem_events import (
    PveProblemEventDebouncer,
    pve_problem_context,
    semantic_pve_problem_event,
)
from .runtime_dynamic import DynamicDiscoveryRuntime


class _RuntimeProblemEngine(PveProblemEngine):
    """Small runtime-facing view over the pure problem engine state."""

    def states(self) -> tuple[ProblemState, ...]:
        return tuple(self._states[key] for key in sorted(self._states))

    def project_smart(self, disks):
        """Project Storage's existing SMART condition into legacy binary sensors.
        No independent diagnostic transition or notification is generated.
        """
        changed = set()
        for disk_id, disk in disks.items():
            active = disk.get("smart_problem")
            if not isinstance(active, bool):
                continue
            key = f"disk_{disk_id}_smart"
            state = ProblemState(key, "disk", "critical", disk_id,
                                 disk.get("model") or disk_id, "smart_passed",
                                 active, not active, None, None)
            if self._states.get(key) != state:
                self._states[key] = state
                changed.add(key)
        for key, state in list(self._states.items()):
            if state.metric == "smart_passed" and state.object_id not in disks:
                del self._states[key]
                changed.add(key)
        return changed

    def threshold_key(self, problem_id: str) -> str | None:
        binding = self._numeric.get(problem_id)
        return binding.threshold_key if binding is not None else None


class ProblemAwareRuntime(DynamicDiscoveryRuntime):
    """Dynamic Discovery runtime with coherent retained problem publication.

    Problem evaluation never changes collection cadence. A diagnostic Event is
    emitted only after the complete related retained-state bundle succeeds.
    """

    def __init__(self, *args, **kwargs) -> None:
        problem_event_debounce_seconds = float(
            kwargs.pop("problem_event_debounce_seconds", 0.0)
        )
        disk_event_store = kwargs.pop("disk_event_store", None)
        self.storage_diagnostics_reader = kwargs.pop("storage_diagnostics_reader", None)
        self.storage_update = kwargs.pop("storage_update", None)
        super().__init__(*args, **kwargs)
        self.disk_event_store = disk_event_store
        self._next_disk_event_retry = 0.0
        # Only the serialized Storage update produces these events.
        # Read pending state once on startup, then only after collection or
        # while delivery is incomplete; no 5-second JSON reads when empty.
        self._disk_events_pending = True
        self.problem_engine = _RuntimeProblemEngine()
        self.problem_event_debouncer = PveProblemEventDebouncer(
            delay_seconds=problem_event_debounce_seconds
        )
        self._published_problem_ids: set[str] = set()
        self._pending_problem_transitions: list[ProblemTransition] = []
        self._problem_snapshot_dirty = False

    @staticmethod
    def _metric_payload(state: ProblemState) -> dict[str, object]:
        return {
            "metric": state.metric,
            "value": state.value,
            "average": state.average,
        }

    def _presentation_payload(self) -> dict[str, object]:
        aggregate = self.problem_engine.aggregate()
        return {
            "severity": aggregate.severity,
            "active": list(aggregate.active),
        }

    def _publish_problem_core(self, state: ProblemState) -> bool:
        if not self.bridge.publish_problem_metric(
            state.problem_id,
            self._metric_payload(state),
        ):
            return False

        threshold_key = self.problem_engine.threshold_key(state.problem_id)
        if threshold_key is not None:
            threshold = state.threshold
            if threshold is None:
                try:
                    threshold = self.settings.get(threshold_key)
                except ValueError:
                    return False
            if not self.bridge.publish_setting_value(threshold_key, threshold):
                return False

        if not self.bridge.publish_problem_state(state.problem_id, state.active):
            return False
        return True

    def _publish_aggregate_bundle(self) -> bool:
        aggregate = self.problem_engine.aggregate()
        if not self.bridge.publish_problem_aggregate(aggregate.count):
            return False
        if not self.bridge.publish_problem_presentation(self._presentation_payload()):
            return False
        return True

    def _publish_transition(self, transition: ProblemTransition) -> bool:
        state = transition.current
        if not self._publish_problem_core(state):
            return False
        if not self._publish_aggregate_bundle():
            return False

        self._published_problem_ids.add(state.problem_id)
        self._problem_snapshot_dirty = False

        if transition.event_type == "problem_updated":
            # Retained problem/metric state already carries the changed values.
            # Do not emit an immediate generic transient Event: the public PVE
            # Event contract is semantic start/recovery after debounce.
            return True

        self.problem_event_debouncer.observe(
            transition,
            now=self.now_monotonic(),
        )
        return True

    def _flush_pending_transitions(self) -> bool:
        while self._pending_problem_transitions:
            transition = self._pending_problem_transitions[0]
            if not self._publish_transition(transition):
                return False
            self._pending_problem_transitions.pop(0)
        return True

    def _current_problem_states(self) -> dict[str, ProblemState]:
        return {
            state.problem_id: state
            for state in self.problem_engine.states()
        }

    def _flush_due_problem_events(self, now: float | None = None) -> bool:
        current_states = self._current_problem_states()
        due = self.problem_event_debouncer.due(
            now=self.now_monotonic() if now is None else float(now),
            current_states=current_states,
        )
        if not due:
            return True

        inputs = self._problem_inputs(tuple(self._subsystems))
        aggregate = self.problem_engine.aggregate()
        for transition in due:
            payload = semantic_pve_problem_event(
                transition,
                observed_at=self.now_iso(),
                context=pve_problem_context(transition.current, inputs),
                active_problem_count=aggregate.count,
                duration_seconds=(
                    self.problem_event_debouncer.duration_seconds("cpu_throttling")
                    if transition.current.problem_id == "cpu_throttling"
                    and transition.event_type == "problem_recovered"
                    else None
                ),
            )
            if not self.bridge.publish_diagnostic_event(payload):
                return False
            self.problem_event_debouncer.acknowledge(transition)
        return True

    def _sync_current_problem_states(self) -> bool:
        pending_ids = {
            transition.current.problem_id
            for transition in self._pending_problem_transitions
        }
        unpublished = [
            state
            for state in self.problem_engine.states()
            if state.problem_id not in self._published_problem_ids
            and state.problem_id not in pending_ids
        ]

        published_any = False
        for state in unpublished:
            if not self._publish_problem_core(state):
                return False
            self._published_problem_ids.add(state.problem_id)
            published_any = True

        if published_any:
            self._problem_snapshot_dirty = True

        if self._problem_snapshot_dirty:
            if not self._publish_aggregate_bundle():
                return False
            self._problem_snapshot_dirty = False
        return True

    def _problem_inputs(self, selected: tuple[str, ...]) -> dict[str, object]:
        result: dict[str, object] = {}
        for name in selected:
            state = self._subsystems.get(name)
            if state is None or not state.available or state.data is None:
                continue
            result[name] = self._jsonable(state.data)
        return result

    def _flush_disk_events(self) -> bool:
        """At-least-once delivery from the disk checkpoint/outbox transaction.

        Never remove a queued event before QoS1 publish reports success. A
        process crash after publication but before saving may replay an event;
        its persistent event_id allows notification handlers to deduplicate.
        """
        store = self.disk_event_store
        if store is None or not self._disk_events_pending:
            return True
        try:
            done = flush_checkpoint_events(
                store, PENDING_DISK_EVENTS_KEY, self.bridge.publish_diagnostic_event
            )
            self._disk_events_pending = not done
            return done
        except Exception:
            return False

    def _publish_storage_diagnostics(self, *, force=False) -> bool:
        # Keep the large hourly report out of the fast-loop inventory and
        # reuse existing retained group/retry cache. Reconnect is cache-only.
        if not callable(self.storage_diagnostics_reader):
            return True
        data = self.storage_diagnostics_reader()
        group = "subsystem/storage_diagnostics"
        payload = {"subsystems": {"storage_diagnostics": {
            "data": data, "available": data.get("status") != "UNKNOWN",
        }}}
        if not force and group not in self._pending_groups and self._published_groups.get(group) == payload:
            return True
        if self.bridge.publish_state_group(group, payload):
            self._published_groups[group] = payload
            self._pending_groups.pop(group, None)
            return True
        self._pending_groups[group] = payload
        return False

    def republish_after_reconnect(self) -> bool:
        # DynamicDiscoveryRuntime republishes regular subsystems only.
        had_samples = bool(self._subsystems)
        ok = super().republish_after_reconnect()
        if had_samples:
            return self._publish_storage_diagnostics(force=True) and ok
        return ok

    def observe_agent_cpu(self, usage_percent: float, overloaded: bool, *, online: bool) -> None:
        """Track agent overload even while MQTT is disconnected."""
        transition = self.problem_engine.observe_agent_cpu(usage_percent, overloaded)
        if not online:
            # A reconnect should publish the current state, not replay
            # historical start/recovery events from a disconnected period.
            self._pending_problem_transitions = [
                item for item in self._pending_problem_transitions
                if item.current.problem_id != "agent_cpu_overload"
            ]
            self._published_problem_ids.discard("agent_cpu_overload")
            self._problem_snapshot_dirty = True
        elif transition is not None:
            self._pending_problem_transitions.append(transition)

    def run_collection(
        self,
        names: tuple[str, ...] | list[str] | None = None,
        *,
        force: bool = False,
        manual_refresh: bool = False,
    ) -> bool:
        # An Event for an earlier transition must never be overtaken by a new
        # observation. Retry its retained bundle first.
        pending_ok = self._flush_pending_transitions()
        if pending_ok:
            pending_ok = self._flush_due_problem_events()

        selected = tuple(self.collectors) if names is None else tuple(names)
        storage_work = bool({"smart", "disk_temperature", "storage"}.intersection(selected))
        diagnostics_changed = False
        if storage_work and callable(self.storage_update):
            smart = "smart" in selected
            temperature = "disk_temperature" in selected
            zfs = "storage" in selected
            manual = self.bridge.refresh_in_progress.is_set()
            if manual:
                # The button requests only operational data. A coincident full
                # SMART cycle is left to Scheduler so due sources coalesce.
                due = set(self.scheduler.due(self.now_monotonic()))
                temperature = temperature and "disk_temperature" in due and "smart" not in due
                zfs = zfs and "storage" in due and "smart" not in due
            changed, diagnostics_changed, queued = self.storage_update(
                smart=smart, temperature=temperature, zfs=zfs)
            if queued:
                self._disk_events_pending = True
            if changed and not smart:
                selected = (*selected, "smart")  # cached projection only
            if manual:
                for name, done in (("disk_temperature", temperature), ("storage", zfs)):
                    if done:
                        self.scheduler.mark_run(name, now=self.now_monotonic())
        state_ok = super().run_collection(
            selected,
            force=force,
            manual_refresh=manual_refresh,
        )

        storage_ok = True
        if storage_work and (diagnostics_changed or "smart" in selected or "storage" in selected):
            storage_ok = self._publish_storage_diagnostics()
        if "smart" in selected:
            state = self._subsystems.get("smart")
            if state is not None and state.available and isinstance(state.data, Mapping):
                changed = self.problem_engine.project_smart(state.data)
                self._published_problem_ids.difference_update(changed)
                self._problem_snapshot_dirty |= bool(changed)

        if not pending_ok:
            # Sampling is independent; defer semantic transitions until the
            # earlier event bundle is delivered, preserving its ordering.
            return False
        self.last_problem_sample_at = self.now_iso()
        inputs = self._problem_inputs(selected)
        transitions = self.problem_engine.observe(
            self.now_monotonic(),
            inputs,
            self.settings.as_dict(),
        )
        self._pending_problem_transitions.extend(transitions)

        transitions_ok = self._flush_pending_transitions()
        events_ok = self._flush_due_problem_events()
        snapshot_ok = self._sync_current_problem_states()
        disk_events_ok = (
            self._flush_disk_events()
            if storage_work and state_ok and transitions_ok and snapshot_ok
            else True
        )
        return state_ok and transitions_ok and events_ok and snapshot_ok and disk_events_ok and storage_ok


    def tick(self, now_monotonic: float) -> bool:
        if now_monotonic >= self._next_disk_event_retry:
            self._next_disk_event_retry = now_monotonic + 5.0
            self._flush_disk_events()
        self._flush_pending_transitions()
        self._flush_due_problem_events(now_monotonic)
        published = super().tick(now_monotonic)
        if not self._flush_due_problem_events(now_monotonic):
            return False
        return published

    def _republish_problem_snapshot(self) -> bool:
        self._published_problem_ids.clear()
        self._problem_snapshot_dirty = True
        return self._sync_current_problem_states()

    def process_events(self) -> bool:
        if not self._flush_due_problem_events():
            return False
        handled = False

        if self.bridge.reconnect_requested.is_set():
            self.bridge.reconnect_requested.clear()
            self.republish_after_reconnect()
            self._flush_pending_transitions()
            self._republish_problem_snapshot()
            handled = True

        if self.bridge.refresh_requested.is_set():
            self.bridge.refresh_requested.clear()
            self.manual_refresh()
            handled = True

        while True:
            try:
                update = self.bridge.setting_updates.get_nowait()
            except queue.Empty:
                break

            transitions = self.problem_engine.reevaluate_threshold(
                update.key,
                update.value,
            )
            if transitions:
                self._pending_problem_transitions.extend(transitions)
                self._flush_pending_transitions()
                self._flush_due_problem_events()
            else:
                self.bridge.publish_setting_value(update.key, update.value)

            # Validation/application already happened in MqttEvents. Persist the
            # accepted app-owned threshold without touching Scheduler intervals.
            self._persist_runtime_state()
            handled = True

        return handled

