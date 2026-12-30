from __future__ import annotations

from .state_store import StateStore, StateStoreError


DISCHARGE_THRESHOLDS = (90, 80, 70, 60, 50, 40, 30, 20, 10)
_SCHEMA_VERSION = 1
_CHARGER_STATUSES = {
    "charging",
    "discharging",
    "floating",
    "resting",
    "idle",
    "unknown",
}
_FULL_CHARGE_THRESHOLD = 99


class UpsBatteryEventTracker:
    def __init__(self, state_store: StateStore) -> None:
        self.state_store = state_store
        self.session_active = False
        self.session_started_at: str | None = None
        self.last_observed_charge_percent: float | int | None = None
        self.emitted_thresholds: set[int] = set()

        self.charge_cycle_pending_since: str | None = None
        self.charge_cycle_below_full = False
        self.last_charger_status: str | None = None
        self.last_cycle_charge_percent: float | int | None = None
        self._load()

    @staticmethod
    def _valid_charge(value: object) -> bool:
        return value is None or (
            not isinstance(value, bool) and isinstance(value, (int, float))
        )

    def _load(self) -> None:
        state = self.state_store.load()
        if not state:
            return
        if state.get("schema_version") != _SCHEMA_VERSION:
            raise StateStoreError("unsupported UPS battery event state schema")

        session_active = state.get("session_active")
        session_started_at = state.get("session_started_at")
        last_charge = state.get("last_observed_charge_percent")
        emitted = state.get("emitted_thresholds")

        if not isinstance(session_active, bool):
            raise StateStoreError("invalid UPS battery event state")
        if session_started_at is not None and not isinstance(session_started_at, str):
            raise StateStoreError("invalid UPS battery event state")
        if not self._valid_charge(last_charge):
            raise StateStoreError("invalid UPS battery event state")
        if not isinstance(emitted, list) or any(
            isinstance(value, bool) or not isinstance(value, int) for value in emitted
        ):
            raise StateStoreError("invalid UPS battery event state")
        if any(value not in DISCHARGE_THRESHOLDS for value in emitted):
            raise StateStoreError("invalid UPS battery event state")

        last_charger_status = state.get("last_charger_status")
        last_cycle_charge = state.get("last_cycle_charge_percent")
        if last_charger_status is not None and last_charger_status not in _CHARGER_STATUSES:
            raise StateStoreError("invalid UPS battery event state")
        if not self._valid_charge(last_cycle_charge):
            raise StateStoreError("invalid UPS battery event state")

        # Legacy charger-flag cycles are not evidence of a discharge.
        # An existing discharge session is; retain it on upgrade. Keep the
        # checkpoint schema additive so older agents can still read milestones.
        if "charge_cycle_pending_since" in state:
            pending_since = state["charge_cycle_pending_since"]
            below_full = state.get("charge_cycle_below_full", False)
        else:
            pending_since = session_started_at if session_active else None
            below_full = (
                pending_since is not None
                and last_charge is not None
                and 0 <= last_charge <= _FULL_CHARGE_THRESHOLD
            )
        if pending_since is not None and not isinstance(pending_since, str):
            raise StateStoreError("invalid UPS battery event state")
        if not isinstance(below_full, bool):
            raise StateStoreError("invalid UPS battery event state")

        self.session_active = session_active
        self.session_started_at = session_started_at
        self.last_observed_charge_percent = last_charge
        self.emitted_thresholds = set(emitted)

        self.charge_cycle_pending_since = pending_since
        self.charge_cycle_below_full = below_full
        self.last_charger_status = last_charger_status
        self.last_cycle_charge_percent = (
            last_cycle_charge
            if last_cycle_charge is not None and 0 <= last_cycle_charge <= 100
            else None
        )

    def _persist(self) -> None:
        self.state_store.save(
            {
                "schema_version": _SCHEMA_VERSION,
                "session_active": self.session_active,
                "session_started_at": self.session_started_at,
                "last_observed_charge_percent": self.last_observed_charge_percent,
                "emitted_thresholds": [
                    threshold
                    for threshold in DISCHARGE_THRESHOLDS
                    if threshold in self.emitted_thresholds
                ],
                "charge_cycle_pending_since": self.charge_cycle_pending_since,
                "charge_cycle_below_full": self.charge_cycle_below_full,
                "last_charger_status": self.last_charger_status,
                "last_cycle_charge_percent": self.last_cycle_charge_percent,
            }
        )

    def _reset_session(self) -> None:
        self.session_active = False
        self.session_started_at = None
        self.last_observed_charge_percent = None
        self.emitted_thresholds.clear()

    def observe_discharge(
        self,
        *,
        on_battery: bool,
        charge_percent: float | None,
        observed_at: str,
    ) -> tuple[tuple[str, dict[str, object]], ...]:
        if not self._valid_charge(charge_percent):
            raise TypeError("charge_percent must be numeric or None")

        if not on_battery:
            if (
                self.session_active
                or self.session_started_at is not None
                or self.last_observed_charge_percent is not None
                or self.emitted_thresholds
            ):
                self._reset_session()
                self._persist()
            return ()

        if not self.session_active:
            self.session_active = True
            self.session_started_at = observed_at
            self.last_observed_charge_percent = charge_percent
            self.emitted_thresholds.clear()
            self._persist()
            return ()

        previous = self.last_observed_charge_percent
        if charge_percent is None:
            return ()

        if previous is None:
            self.last_observed_charge_percent = charge_percent
            self._persist()
            return ()

        self.last_observed_charge_percent = charge_percent

        crossed = [
            threshold
            for threshold in DISCHARGE_THRESHOLDS
            if threshold not in self.emitted_thresholds
            and previous > threshold >= charge_percent
        ]

        if crossed:
            self.emitted_thresholds.update(crossed)

        self._persist()

        if not crossed:
            return ()

        payload: dict[str, object] = {
            "schema_version": 2,
            "event_type": "battery_discharge_level_crossed",
            "observed_at": observed_at,
            "previous_charge_percent": previous,
            "current_charge_percent": charge_percent,
            "crossed_thresholds": crossed,
        }
        session_key = self.session_started_at or "unknown"
        key = (
            f"battery_discharge:{session_key}:"
            + ",".join(str(threshold) for threshold in crossed)
        )
        return ((key, payload),)

    def observe_charge_cycle(
        self,
        *,
        charger_status: str,
        charge_percent: float | None,
        line_power: bool,
        raw_status_tokens: tuple[str, ...],
        observed_at: str,
    ) -> tuple[tuple[str, dict[str, object]], ...]:
        if charger_status not in _CHARGER_STATUSES:
            raise ValueError(f"unsupported charger status: {charger_status}")
        if not self._valid_charge(charge_percent):
            raise TypeError("charge_percent must be numeric or None")

        raw_tokens = {token.upper() for token in raw_status_tokens}
        on_battery = "OB" in raw_tokens and not line_power
        online = line_power and "OB" not in raw_tokens
        previous_status = self.last_charger_status
        previous_charge = self.last_cycle_charge_percent
        previous_pending = self.charge_cycle_pending_since
        previous_below_full = self.charge_cycle_below_full
        charge = (
            charge_percent
            if charge_percent is not None and 0 <= charge_percent <= 100
            else None
        )

        # Only observed battery operation can arm a new recharge cycle.
        # Charger status is diagnostic context, not completion evidence.
        if on_battery and self.charge_cycle_pending_since is None:
            self.charge_cycle_pending_since = observed_at
            self.charge_cycle_below_full = False

        event: tuple[tuple[str, dict[str, object]], ...] = ()
        if self.charge_cycle_pending_since is not None and charge is not None:
            if (on_battery or online) and charge <= _FULL_CHARGE_THRESHOLD:
                self.charge_cycle_below_full = True
            elif online and charge > _FULL_CHARGE_THRESHOLD:
                if self.charge_cycle_below_full:
                    payload: dict[str, object] = {
                        "schema_version": 2,
                        "event_type": "battery_fully_charged",
                        "observed_at": observed_at,
                        "previous_charge_percent": previous_charge,
                        "current_charge_percent": charge,
                        "previous_charger_status": previous_status,
                        "current_charger_status": charger_status,
                        "detection_source": "charge_percent",
                    }
                    event = ((
                        f"battery_fully_charged:{self.charge_cycle_pending_since}",
                        payload,
                    ),)
                # A brief outage with no observed charge below the threshold
                # did not establish a recharge. Close it without notification.
                self.charge_cycle_pending_since = None
                self.charge_cycle_below_full = False

        self.last_charger_status = charger_status
        self.last_cycle_charge_percent = charge
        if (
            previous_pending != self.charge_cycle_pending_since
            or previous_below_full != self.charge_cycle_below_full
            or previous_status != charger_status
            or previous_charge != charge
        ):
            self._persist()
        return event
