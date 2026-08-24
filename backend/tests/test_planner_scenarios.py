"""Hand-computed scenarios: each test pins the exact expected duty sequence."""
from datetime import datetime

import pytest

from conftest import START, assert_seq, plan, seq
from hos.planner import DRIVING, OFF_DUTY, ON_DUTY, plan_trip


def test_short_trip_no_stops():
    p = plan(60, 240, 60, 0)
    assert_seq(p, [("drive", 1), ("pickup", 1), ("drive", 4), ("dropoff", 1)])
    assert len(p.daily_logs) == 1


def test_pickup_resets_break_clock():
    # The pickup (>= 30 min without driving) resets the break clock: the
    # following 8 h of driving need no intermediate break.
    p = plan(180, 480, 60, 20)
    assert_seq(p, [("drive", 3), ("pickup", 1), ("drive", 8), ("dropoff", 1)])


def test_break_then_daily_rest():
    p = plan(30, 900, 60, 0)
    assert_seq(p, [
        ("drive", 0.5), ("pickup", 1), ("drive", 8), ("break", 0.5),
        ("drive", 2.5), ("rest", 10), ("drive", 4.5), ("dropoff", 1),
    ])
    assert len(p.daily_logs) == 2


def test_fuel_stop_and_fuel_resets_break():
    p = plan(120, 1080, 60, 0)
    assert_seq(p, [
        ("drive", 2), ("pickup", 1), ("drive", 8), ("break", 0.5),
        ("drive", 1), ("rest", 10), ("drive", 5.6667), ("fuel", 0.5),
        ("drive", 3.3333), ("dropoff", 1),
    ])
    fuel = [s for s in p.segments if s.kind == "fuel"][0]
    assert abs(fuel.start_mile - 1000.0) < 0.01
    rest_idx = next(i for i, s in enumerate(p.segments) if s.kind == "rest")
    assert not any(s.kind == "break" for s in p.segments[rest_idx + 1:])


def test_cycle_fully_used_restarts_before_driving():
    p = plan(60, 240, 60, 70)
    assert p.segments[0].kind == "restart"
    assert abs(p.segments[0].hours - 34.0) < 1e-4


def test_cycle_exhausts_after_pickup():
    # 2 h available: 1 h driving + 1 h pickup exhaust them; driving remains,
    # so the restart goes right after the pickup.
    p = plan(60, 1080, 60, 68)
    assert [s.kind for s in p.segments[:3]] == ["drive", "pickup", "restart"]


def test_on_duty_stop_allowed_over_cycle():
    # The 70 h rule only prohibits DRIVING: the pickup executes even though
    # the cycle goes negative; the restart comes after, before driving again.
    p = plan(30, 300, 60, 69.5)
    assert_seq(p, [
        ("drive", 0.5), ("pickup", 1), ("restart", 34),
        ("drive", 5), ("dropoff", 1),
    ])


def test_dropoff_over_cycle_no_restart():
    # FMCSA guide p. 10: pickup 1 h + drive 1 h reach exactly 70 h; the
    # drop-off (on duty, not driving) is legal above the limit. The trip
    # must take 3 h, with no restart.
    p = plan(0, 60, 60, 68)
    assert_seq(p, [("pickup", 1), ("drive", 1), ("dropoff", 1)])
    assert abs(p.total_duration_hours - 3.0) < 1e-4


def test_finish_over_cycle_after_rest():
    # The cycle covers exactly the remaining driving: normal rest (no restart
    # promotion) and the drop-off lands above 70 h, legally.
    p = plan(0, 690, 60, 57.5)
    assert_seq(p, [
        ("pickup", 1), ("drive", 8), ("break", 0.5), ("drive", 3),
        ("rest", 10), ("drive", 0.5), ("dropoff", 1),
    ])


def test_rest_promoted_to_restart():
    # The restart is unavoidable (cycle < remaining driving) and the
    # lookahead brings it forward to the break trigger: restart directly
    # instead of break + 2 h driving + restart (0.5 h faster).
    p = plan(60, 3000, 60, 57.8)
    assert seq(p)[:4] == [("drive", 1), ("pickup", 1), ("drive", 8), ("restart", 34)]
    assert not any(s.kind in ("rest", "break") for s in p.segments[:4])


def test_no_useless_break_at_end_of_day():
    p = plan(180, 3000, 60, 0)
    kinds = [s.kind for s in p.segments]
    assert kinds[:4] == ["drive", "pickup", "drive", "rest"]
    assert abs(p.segments[2].hours - 8.0) < 1e-4


def test_long_trip_two_fuels():
    p = plan(100, 2400, 62.5, 10)
    fuels = [s for s in p.segments if s.kind == "fuel"]
    assert len(fuels) == 2
    assert abs(fuels[0].start_mile - 1000.0) < 0.01
    assert abs(fuels[1].start_mile - 2000.0) < 0.01
    assert len(p.daily_logs) >= 3


def test_zero_leg1_pickup_first():
    p = plan(0, 600, 60, 5)
    assert p.segments[0].kind == "pickup"


def test_pickup_and_fuel_same_mile():
    # leg1 = exactly 1000: pickup and fuel at the same mile, pickup first.
    p = plan(1000, 500, 60, 0)
    kinds = [s.kind for s in p.segments]
    assert kinds.index("pickup") < kinds.index("fuel")
    fuel = p.segments[kinds.index("fuel")]
    assert abs(fuel.start_mile - 1000.0) < 0.01


def test_trip_crossing_midnight_splits_logs():
    p = plan(60, 240, 60, 0, start=datetime(2026, 8, 24, 23, 0))
    assert len(p.daily_logs) == 2
    d1, d2 = p.daily_logs
    assert abs(d1.totals[OFF_DUTY] - 23.0) < 1e-3
    assert abs(d1.totals[DRIVING] - 1.0) < 1e-3
    assert abs(d2.totals[ON_DUTY] - 2.0) < 1e-3
    assert abs(d2.totals[DRIVING] - 4.0) < 1e-3
    assert abs(d2.totals[OFF_DUTY] - 18.0) < 1e-3


def test_trip_ending_exactly_at_midnight():
    # 7 h trip starting 17:00 -> ends at 00:00 sharp: a single log, no
    # phantom extra day.
    p = plan(60, 240, 60, 0, start=datetime(2026, 8, 24, 17, 0))
    assert len(p.daily_logs) == 1
    assert p.end == datetime(2026, 8, 25, 0, 0)


def test_recap_cycle_accounting():
    # Multi-day trip with a restart: the recap accumulates on-duty hours and
    # resets once the 34 h complete. (Fine-grained consistency is enforced
    # by the validator on every planned trip.)
    p = plan(60, 3000, 60, 57.8)
    assert all(d.recap["cycle_used_total"] <= 71.0 + 1e-6 for d in p.daily_logs)
    restart_done = p.segments[3].end.date()   # day the 34 h complete
    after = [d for d in p.daily_logs if d.date >= restart_done]
    assert after, "the trip must continue after the restart"
    assert after[0].recap["cycle_used_total"] < 20.0


def test_deterministic():
    a = plan(120, 1080, 60, 33.25)
    b = plan(120, 1080, 60, 33.25)
    assert seq(a) == seq(b)
    assert a.to_dict() == b.to_dict()


def test_input_validation():
    with pytest.raises(ValueError):
        plan_trip(-1, 1, 100, 2, 0, START)
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, 2, 71, START)
    with pytest.raises(ValueError):
        plan_trip(0, 0, 0, 0, 10, START)
    with pytest.raises(ValueError):
        plan_trip(100, 0, 100, 2, 10, START)  # leg1 miles without hours
