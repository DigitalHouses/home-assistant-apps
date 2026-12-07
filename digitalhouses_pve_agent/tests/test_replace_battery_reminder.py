from __future__ import annotations

from app.ups_health import ups_problem_observations
from app.ups_nut import parse_upsc_output


def test_replace_battery_is_critical() -> None:
    snapshot = parse_upsc_output("ups.status: OL RB\n")
    observations = {
        item.problem_id: item
        for item in ups_problem_observations(snapshot, nut_available=True)
    }

    assert observations["replace_battery"].active is True
    assert observations["replace_battery"].severity == "critical"
