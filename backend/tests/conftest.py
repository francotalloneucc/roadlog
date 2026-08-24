"""Shared fixtures and helpers for the backend test suite."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hos.planner import Segment, TripPlan, _build_daily_logs, _build_stops  # noqa: E402
from hos.validate import validate_plan  # noqa: E402
from hos.planner import plan_trip  # noqa: E402

START = datetime(2026, 8, 24, 8, 0)  # Monday 08:00
SPEED = 60.0


def plan(leg1_mi, leg2_mi, speed, cycle_used, start=START):
    """Plan a trip and run it through the independent validator."""
    p = plan_trip(leg1_mi, leg1_mi / speed if leg1_mi else 0.0,
                  leg2_mi, leg2_mi / speed, cycle_used, start)
    validate_plan(
        p,
        cycle_used=cycle_used,
        pickup_mile=leg1_mi,
        total_miles=leg1_mi + leg2_mi,
        speed=speed,
        start=start,
    )
    return p


def seq(p):
    """[(kind, hours), ...] for comparison against expected sequences."""
    return [(s.kind, round(s.hours, 4)) for s in p.segments]


def assert_seq(p, expected):
    got = seq(p)
    assert len(got) == len(expected), f"length mismatch:\n{got}\nvs\n{expected}"
    for i, ((gk, gh), (ek, eh)) in enumerate(zip(got, expected)):
        assert gk == ek, f"seg {i}: kind {gk} != {ek}\n{got}"
        assert abs(gh - eh) < 1e-3, f"seg {i} ({gk}): {gh} != {eh}\n{got}"


def build_from_specs(specs, total_miles, cycle_used=0.0):
    """Rebuild a contiguous TripPlan from (status, kind, label, hours, miles).

    Used by the mutation tests to hand-craft deliberately broken plans.
    """
    t, mile, segs = START, 0.0, []
    for status, kind, label, hours, miles in specs:
        end = t + timedelta(hours=hours)
        segs.append(Segment(status, kind, label, t, end, mile, mile + miles))
        t, mile = end, mile + miles
    segs = tuple(segs)
    return TripPlan(
        segments=segs,
        stops=tuple(_build_stops(segs, total_miles)),
        daily_logs=tuple(_build_daily_logs(segs, cycle_used)),
        total_miles=total_miles,
        speed_mph=SPEED,
        start=START,
        end=segs[-1].end,
    )


def to_specs(p):
    return [(s.status, s.kind, s.label, s.hours, s.end_mile - s.start_mile)
            for s in p.segments]


@pytest.fixture(scope="session")
def base_plan():
    """A canonical 1200 mi trip touching every stop kind except restart."""
    return plan_trip(120, 2.0, 1080, 18.0, 0, START)
