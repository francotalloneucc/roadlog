"""Mutation tests: the validator must reject deliberately broken plans.

These guarantee the independent auditor is not vacuous — every green fuzz
run only proves something if hand-crafted illegal plans are rejected, and
rejected FOR THE RIGHT RULE.
"""
from dataclasses import replace
from datetime import timedelta

import pytest

from conftest import SPEED, START, build_from_specs, plan, to_specs
from hos.planner import DRIVING, OFF_DUTY, ON_DUTY, TripPlan, plan_trip
from hos.validate import PlanViolation, validate_plan


@pytest.fixture(scope="module")
def base():
    """1200 mi plan whose segment indices the mutations rely on:
    0 drive2, 1 pickup, 2 drive8, 3 break, 4 drive1, 5 rest10,
    6 drive5.67, 7 fuel, 8 drive3.33, 9 dropoff
    """
    return plan_trip(120, 2.0, 1080, 18.0, 0, START)


@pytest.fixture(scope="module")
def specs(base):
    return to_specs(base)


def assert_rejected(mutant_or_specs, snippet, total_miles=1200, cycle_used=0.0):
    p = (mutant_or_specs if isinstance(mutant_or_specs, TripPlan)
         else build_from_specs(mutant_or_specs, total_miles))
    with pytest.raises(PlanViolation) as ctx:
        validate_plan(p, cycle_used=cycle_used, pickup_mile=120,
                      total_miles=total_miles, speed=SPEED, start=START)
    assert snippet in str(ctx.value), \
        f"rejected by a different rule: {ctx.value}"


def test_missing_break_rejected(specs):
    m = specs[:3] + specs[4:]      # 8 h + 1 h of driving back-to-back
    assert_rejected(m, "without a break")


def test_over_11h_driving_rejected(specs):
    m = [specs[0], specs[1],
         (DRIVING, "drive", "Driving", 6.0, 360.0),
         (OFF_DUTY, "break", "b", 0.5, 0.0),
         (DRIVING, "drive", "Driving", 6.0, 360.0),   # 2+6+6 = 14 h, no rest
         (ON_DUTY, "dropoff", "d", 1.0, 0.0)]
    assert_rejected(m, "exceeds 11 h", total_miles=840)


def test_missing_fuel_rejected(specs):
    m = specs[:7] + specs[8:]
    assert_rejected(m, "without fueling")


def test_duplicate_pickup_rejected(specs):
    m = specs[:2] + [specs[1]] + specs[2:]
    assert_rejected(m, "exactly 1 pickup")


def test_driving_outside_window_rejected(specs):
    # extra fuel stops push the final drive outside the 14 h window
    extra = [(ON_DUTY, "fuel", "f", 0.5, 0.0)] * 6   # 3 h extra on duty
    m = specs[:2] + extra + specs[2:]
    assert_rejected(m, "14 h window")


def test_teleport_rejected(specs):
    st, k, lb, h, _ = specs[3]
    m = list(specs)
    m[3] = (st, k, lb, h, 50.0)
    assert_rejected(m, "moved the truck", total_miles=1250)


def test_driving_past_cycle_rejected(base):
    # The same legal plan audited as if the driver already had 69 h used:
    # the first drive ends at 71 h -> illegal (driving).
    assert_rejected(base, "70 h cycle", cycle_used=69.0)


def test_on_duty_over_cycle_is_legal():
    # Control: a plan whose ONLY excess over 70 h is non-driving on-duty
    # work must be accepted (FMCSA guide p. 10).
    plan(0, 60, 60, 68)     # pickup+drive reach 70, dropoff lands at 71


def test_short_restart_does_not_reset_cycle():
    # A restart 0.29 s short passes the duration check (tolerance) but must
    # NOT reset the cycle: driving afterwards with cu=70 is illegal.
    m = [(OFF_DUTY, "restart", "r", 33.99992, 0.0),
         (DRIVING, "drive", "Driving", 2.0, 120.0),
         (ON_DUTY, "pickup", "p", 1.0, 0.0),
         (DRIVING, "drive", "Driving", 2.0, 120.0),
         (ON_DUTY, "dropoff", "d", 1.0, 0.0)]
    assert_rejected(m, "70 h cycle", total_miles=240, cycle_used=70.0)
    # control: with the full 34 h the same plan is legal
    m[0] = (OFF_DUTY, "restart", "r", 34.0, 0.0)
    p = build_from_specs(m, 240, cycle_used=70.0)
    validate_plan(p, cycle_used=70.0, pickup_mile=120, total_miles=240,
                  speed=SPEED, start=START)


def test_fuel_with_wrong_status_rejected(specs):
    m = list(specs)
    st, k, lb, h, mi = m[7]
    m[7] = (OFF_DUTY, k, lb, h, mi)
    assert_rejected(m, "kind fuel with status")


def test_fuel_too_short_rejected(specs):
    m = list(specs)
    st, k, lb, h, mi = m[7]
    m[7] = (st, k, lb, 0.01, mi)
    assert_rejected(m, "fuel lasts")


def test_unknown_kind_rejected(specs):
    m = list(specs)
    st, k, lb, h, mi = m[3]
    m[3] = (st, "banana", lb, h, mi)
    assert_rejected(m, "unknown kind")


def test_tampered_log_entries_rejected(base):
    # Logs with swapped statuses (totals untouched): the validator must
    # notice the entries are not the projection of the segments.
    logs = list(base.daily_logs)
    entries = list(logs[0].entries)
    i = next(i for i, e in enumerate(entries) if e.status == DRIVING)
    j = next(i for i, e in enumerate(entries) if e.status == ON_DUTY)
    entries[i] = replace(entries[i], status=ON_DUTY)
    entries[j] = replace(entries[j], status=DRIVING)
    logs[0] = replace(logs[0], entries=tuple(entries))
    assert_rejected(replace(base, daily_logs=tuple(logs)),
                    "does not match the segments")


def test_tampered_log_date_rejected(base):
    logs = list(base.daily_logs)
    logs[0] = replace(logs[0], date=logs[0].date + timedelta(days=365))
    assert_rejected(replace(base, daily_logs=tuple(logs)), "dated")


def test_tampered_log_miles_rejected(base):
    logs = list(base.daily_logs)
    logs[0] = replace(logs[0], miles_driven=99999.0)
    assert_rejected(replace(base, daily_logs=tuple(logs)), "miles_driven")


def test_tampered_totals_rejected(base):
    logs = list(base.daily_logs)
    t = dict(logs[0].totals)
    t[DRIVING] += 3.0
    t[OFF_DUTY] -= 3.0
    logs[0] = replace(logs[0], totals=t)
    assert_rejected(replace(base, daily_logs=tuple(logs)), "totals")


def test_tampered_stops_rejected(base):
    stops = [dict(s) for s in base.stops]
    stops[0]["mile"] = 777.0
    assert_rejected(replace(base, stops=tuple(stops)), "wrong mile")


def test_fiction_labels_rejected(base):
    # Fictional labels in logs and stops: the UI renders that text.
    logs = list(base.daily_logs)
    entries = list(logs[0].entries)
    entries[1] = replace(entries[1], label="Watching TV")
    logs[0] = replace(logs[0], entries=tuple(entries))
    assert_rejected(replace(base, daily_logs=tuple(logs)), "kind/label")
    stops = [dict(s) for s in base.stops]
    stops[0]["label"] = "Beach party"
    assert_rejected(replace(base, stops=tuple(stops)), "wrong label")


def test_mile_drift_budget_rejected(base):
    # Per-joint mile jumps individually within tolerance (0.009 mi) that
    # accumulate past the global budget: teleportation detected.
    from hos.planner import _build_daily_logs, _build_stops
    segs = [replace(s, start_mile=s.start_mile + i * 0.009,
                    end_mile=s.end_mile + i * 0.009)
            for i, s in enumerate(base.segments)]
    total = segs[-1].end_mile
    p = TripPlan(
        segments=tuple(segs),
        stops=tuple(_build_stops(segs, total)),
        daily_logs=tuple(_build_daily_logs(segs, 0.0)),
        total_miles=total, speed_mph=SPEED, start=START, end=segs[-1].end,
    )
    assert_rejected(p, "drift", total_miles=total)


def test_tampered_plan_end_rejected(base):
    assert_rejected(replace(base, end=base.start), "TripPlan.end")
