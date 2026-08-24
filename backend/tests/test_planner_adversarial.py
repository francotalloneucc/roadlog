"""Regression and property-based tests for the tricky corners:
float-residue micro-segments, timezone/DST handling, non-finite inputs,
cycle monotonicity, exact FMCSA boundaries and performance, plus an
edge-case grid and randomized fuzz. Everything runs through the
independent validator in hos.validate.
"""
import json
import random
import time
from datetime import datetime, timedelta, timezone

import pytest

from conftest import START, plan, seq
from hos.planner import DRIVING, ON_DUTY, plan_trip


# --- exact FMCSA boundaries ----------------------------------------------------

def test_exactly_8h_driving_no_break():
    # Exactly 8.0 h of driving after the pickup and the trip ends: the rule
    # requires a break after MORE than 8 h; the planner must not over-restrict.
    p = plan(60, 480, 60, 0)
    assert [s.kind for s in p.segments] == ["drive", "pickup", "drive", "dropoff"]


def test_driving_stops_exactly_at_cycle_70():
    # cu=61: pickup (62) + 8 h driving -> exactly 70.000; the driving segment
    # ends precisely at the limit and only then comes the restart.
    p = plan(0, 720, 60, 61)
    kinds = [s.kind for s in p.segments]
    i = kinds.index("restart")
    assert kinds[:i] == ["pickup", "drive"]
    acc = 61.0 + sum(s.hours for s in p.segments[:i]
                     if s.status in (DRIVING, ON_DUTY))
    assert abs(acc - 70.0) < 1e-6


def test_tie_cycle_and_break_restart_wins():
    # Cycle and break limits hit at the same instant: the restart wins (the
    # longest stop absorbs the shorter ones); no redundant break.
    p = plan(0, 900, 100, 61)
    kinds = [s.kind for s in p.segments]
    assert kinds[2] == "restart"
    assert "break" not in kinds


# --- float-residue micro-segments --------------------------------------------------

def test_micro_residue_pickup_near_fuel_mile():
    # Pickup 0.0003 mi from the mile-1000 fuel stop: the residue must be
    # absorbed, never emitted as a millisecond driving segment.
    p = plan(999.9997, 500, 60, 0)
    assert all(s.hours > 1e-3 for s in p.segments), seq(p)


def test_micro_residue_cycle_dust():
    # cycle_left = 4e-6 h: no microsecond drive before the restart.
    p = plan(120, 500, 60, 69.999996)
    assert p.segments[0].kind == "restart"
    assert all(s.hours > 1e-3 for s in p.segments), seq(p)


def test_micro_residue_daily_limit_near_waypoint():
    # 11 h daily limit landing 2e-6 h before the fuel waypoint.
    v = 1000.0 / (11.0 + 2e-6)
    p = plan(0, 1500, v, 0)
    assert all(s.hours > 1e-3 for s in p.segments), seq(p)


def test_micro_residue_half_mile_split():
    p = plan(500, 500.0001, 50, 0)
    assert all(s.hours > 1e-3 for s in p.segments), seq(p)


@pytest.mark.parametrize("u", [4, 5, 6, 7, 8, 9])
@pytest.mark.parametrize("v", [5.5, 47.3, 60, 90.9, 99.5])
def test_dust_sweep(u, v):
    # Cycle with float dust (70 - 10^-u) at assorted speeds: no invalid plans.
    plan(0, 1500, v, 70 - 10 ** -u)
    plan(123.4, 998, v, 70 - 10 ** -u)


# --- timezone handling ------------------------------------------------------------

def test_tz_aware_start():
    for tz in (timezone.utc, timezone(timedelta(hours=-3))):
        start = datetime(2026, 8, 24, 8, 0, tzinfo=tz)
        p = plan(120, 1080, 60, 10, start=start)
        assert p.daily_logs[0].entries[0].start.tzinfo is not None
        json.dumps(p.to_dict())


def test_dst_physical_durations():
    # Aware starts are normalized to a fixed offset: durations are physical
    # and the JSON ISO timestamps stay consistent even across the DST
    # spring-forward transition.
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("America/New_York")
    except Exception:
        pytest.skip("tzdata not available")
    p = plan(100, 700, 50, 0, start=datetime(2026, 3, 7, 9, 0, tzinfo=tz))
    for sd in p.to_dict()["segments"]:
        delta = (datetime.fromisoformat(sd["end"])
                 - datetime.fromisoformat(sd["start"])).total_seconds() / 3600
        assert abs(delta - sd["hours"]) < 1e-4
    for s in p.segments:
        if s.kind == "rest":
            assert abs((s.end - s.start).total_seconds() - 36000.0) < 1


# --- input hardening ---------------------------------------------------------------

@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan")])
def test_nonfinite_inputs_rejected(bad):
    with pytest.raises(ValueError):
        plan_trip(bad, 1, 100, 2, 0, START)
    with pytest.raises(ValueError):
        plan_trip(0, 0, bad, 2, 0, START)
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, bad, 0, START)
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, 2, bad, START)


def test_bounds_rejected():
    with pytest.raises(ValueError):
        plan_trip(0, 0, 40000, 800, 0, START)          # > 30000 mi
    with pytest.raises(ValueError):
        plan_trip(0, 0, 10, 5, 0, START)               # 2 mph
    with pytest.raises(ValueError):
        plan_trip(0, 0, 1000, 2, 0, START)             # 500 mph
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, 2, 0, datetime(9999, 12, 25))
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, 2, 0, "2026-08-24")       # not a datetime
    with pytest.raises(ValueError):
        plan_trip(0, 0, 100, 2, True, START)           # bool is not a number


# --- plan-quality properties --------------------------------------------------------

def test_cycle_monotonicity_anchor_points():
    # More cycle used should never finish the trip EARLIER (known tricky
    # cases included as anchors).
    trips = [(250, 2750, 50), (60, 3000, 60), (500, 1500, 50)]
    cycles = [0, 10, 40, 56, 57.5, 65, 70]
    for l1, l2, v in trips:
        prev_end = None
        for cu in cycles:
            end = plan(l1, l2, v, cu).end
            if prev_end is not None:
                assert end >= prev_end, \
                    f"trip {(l1, l2, v)}: cu={cu} finishes before a lower cu"
            prev_end = end


def test_monotonicity_dense_bounded():
    # Fine sweep: the greedy+lookahead restart placement can leave small
    # asymmetries from discrete break/day alignment, but bounded (<= 1.25 h).
    # The large wastes (10 h) must be gone.
    best, worst = None, 0.0
    for i in range(141):
        p = plan(0, 1500, 50, i * 0.5)
        if best is not None and p.end < best:
            worst = max(worst, (best - p.end).total_seconds() / 3600)
        best = p.end if best is None else max(best, p.end)
    assert worst <= 1.25


def test_recap_ignores_pretrip_pad():
    # The presentation off-duty pad (before the trip starts) must not count
    # toward the recap's 34 h reset: a day that ends inside a still-running
    # restart cannot show a recovered cycle.
    p = plan(100, 200, 50, 70.0, start=datetime(2025, 6, 2, 23, 0))
    by_date = {d.date.isoformat(): d.recap for d in p.daily_logs}
    assert by_date["2025-06-03"]["cycle_remaining"] == 0.0


# --- JSON output invariants -----------------------------------------------------------

def test_json_totals_sum_exactly_24():
    # Largest-remainder rounding: the JSON daily totals sum to exactly 24.0
    # (naive per-field rounding drifts to 23.9999/24.0001 on ~2% of days).
    rng = random.Random(7)
    for _ in range(150):
        p = plan(rng.uniform(0, 500), rng.uniform(50, 3000),
                 rng.uniform(40, 70), rng.uniform(0, 70))
        for d in p.to_dict()["daily_logs"]:
            assert round(sum(d["totals"].values()), 4) == 24.0


def test_json_miles_contiguous_after_rounding():
    # The waypoint snap rewrites the previous segment's end_mile: segments
    # stay contiguous in the 2-decimal rounded JSON as well.
    sp = 99.9993625
    p = plan_trip(799.99979, 799.99979 / sp, 1000, 1000 / sp, 0, START)
    segs = p.to_dict()["segments"]
    for a, b in zip(segs, segs[1:]):
        assert a["end_mile"] == b["start_mile"]


def test_perf_canary():
    # Guards _build_daily_logs against quadratic regressions: a 15000 mi
    # trip must plan well under a second.
    t0 = time.monotonic()
    plan(500, 14500, 60, 0)
    assert time.monotonic() - t0 < 1.0


# --- explicit fuel miles (real-station resolution) ---------------------------------------

def plan_with_fuels(leg1_mi, leg2_mi, speed, cycle_used, fuel_miles):
    from hos.validate import validate_plan
    p = plan_trip(leg1_mi, leg1_mi / speed if leg1_mi else 0.0,
                  leg2_mi, leg2_mi / speed, cycle_used, START,
                  fuel_miles=fuel_miles)
    validate_plan(p, cycle_used=cycle_used, pickup_mile=leg1_mi,
                  total_miles=leg1_mi + leg2_mi, speed=speed, start=START)
    return p


def test_explicit_fuel_miles_land_on_stations():
    # stations resolved slightly before each 1000 mi deadline
    p = plan_with_fuels(100, 2000, 60, 0, [987.0, 1975.0])
    fuel_miles = [s.start_mile for s in p.segments if s.kind == "fuel"]
    assert len(fuel_miles) == 2
    assert abs(fuel_miles[0] - 987.0) < 0.01
    assert abs(fuel_miles[1] - 1975.0) < 0.01


def test_empty_fuel_list_valid_for_short_trip():
    p = plan_with_fuels(0, 900, 60, 0, [])
    assert not any(s.kind == "fuel" for s in p.segments)


@pytest.mark.parametrize("bad_fuels,msg", [
    ([1100.0], "fuel gap"),                 # start -> first stop > 1000
    ([500.0, 1600.0], "fuel gap"),          # gap between stops > 1000
    ([500.0], "fuel gap"),                  # last stop -> destination > 1000
    ([800.0, 700.0], "strictly increasing"),
    ([700.0, 700.0], "strictly increasing"),
    ([0.0, 900.0], "outside"),
    ([900.0, 2100.0], "outside"),           # at/after destination
    ([float("nan")], "finite"),
    ([True], "finite"),
])
def test_invalid_fuel_miles_rejected(bad_fuels, msg):
    with pytest.raises(ValueError, match=msg):
        plan_trip(0, 0, 2100, 35, 0, START, fuel_miles=bad_fuels)


def test_fuzz_station_offsets():
    # deadlines pulled up to 25 mi earlier at random, chained like the
    # station resolver does: always legal, always validated
    rng = random.Random(42)
    for _ in range(300):
        total = rng.uniform(1100, 4500)
        speed = rng.uniform(45, 65)
        cycle = rng.uniform(0, 70)
        fuels, last = [], 0.0
        while total - last > 1000:
            deadline = last + 1000
            last = deadline - rng.uniform(0, 25)
            fuels.append(last)
        plan_with_fuels(0, total, speed, cycle, fuels)


# --- edge grid + fuzz -------------------------------------------------------------------

@pytest.mark.parametrize("leg1", [0, 120, 999])
@pytest.mark.parametrize("cycle", [0, 1, 34.5, 55, 60, 68, 69.5, 70])
def test_edge_grid(leg1, cycle):
    for leg2 in [5, 100, 450, 999.5, 1000, 1000.5, 1999, 2500, 3500]:
        for speed in (45, 60):
            plan(leg1, leg2, speed, cycle)


def test_fuzz_random_trips():
    rng = random.Random(20260821)
    for i in range(1500):
        speed = rng.uniform(40, 70)
        leg1 = rng.choice([0.0, rng.uniform(1, 600)])
        leg2 = rng.uniform(5, 4000)
        cycle = rng.choice([0.0, 70.0, rng.uniform(0, 70),
                            round(rng.uniform(0, 70) * 4) / 4])
        start = datetime(2026, rng.randint(1, 12), rng.randint(1, 28),
                         rng.randint(0, 23), rng.choice([0, 7, 15, 30, 45]))
        try:
            plan(leg1, leg2, speed, cycle, start=start)
        except AssertionError as exc:
            pytest.fail(
                f"case #{i}: leg1={leg1:.2f}mi leg2={leg2:.2f}mi "
                f"speed={speed:.2f} cycle={cycle:.2f} start={start}: {exc}"
            )
