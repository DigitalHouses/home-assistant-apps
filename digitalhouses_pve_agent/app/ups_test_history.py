from __future__ import annotations

from collections.abc import Mapping, Sequence

from .ups_nut import UpsSnapshot


_HISTORY_LIMIT = 10


def normalize_test_result(value: str | None) -> str:
    if not value:
        return "Unknown"
    text = value.strip().casefold()
    if not text:
        return "Unknown"
    if any(word in text for word in ("no test", "not running", "not in progress", "no self-test")):
        return "Unknown"
    if "progress" in text or "running" in text:
        return "Running"
    if text == "ok":
        return "Passed"
    if text == "invalidtest":
        return "Failed"
    if "abort" in text or "stop" in text or "cancel" in text:
        return "Stopped"
    if any(word in text for word in ("fail", "error", "not pass", "unsuccess", "not successful")):
        return "Failed"
    if "warning" in text:
        return "Warning"
    if "pass" in text or "success" in text:
        return "Passed"
    return "Unknown"


def append_test_history(
    history: Sequence[Mapping[str, object]],
    record: Mapping[str, object],
) -> list[dict[str, object]]:
    result = [dict(item) for item in history]
    result.append(dict(record))
    if len(result) > _HISTORY_LIMIT:
        result = result[-_HISTORY_LIMIT:]
    return result


def test_active(snapshot: UpsSnapshot) -> bool:
    """Device evidence only; a previous Passed is not proof of a new test."""
    return "CAL" in snapshot.status_tokens or normalize_test_result(snapshot.test_result) == "Running"


def test_observation(snapshot: UpsSnapshot) -> dict[str, object]:
    return {
        "result": snapshot.test_result,
        "date": snapshot.raw.get("ups.test.date") or None,
        "active": test_active(snapshot),
    }


def new_test_result(previous: Mapping[str, object], current: Mapping[str, object]) -> bool:
    """A new terminal result needs a changed value or an changed device date.
    Neither a first sample nor identical repeated values establish a new test.
    """
    raw = current.get("result")
    if not isinstance(raw, str) or normalize_test_result(raw) not in {"Passed", "Failed", "Stopped", "Warning"}:
        return False
    if current.get("active"):
        return False
    before = previous.get("result")
    before_date, date = previous.get("date"), current.get("date")
    return bool(
        (isinstance(before, str) and before != raw)
        or (before_date and date and before_date != date)
    )
