"""Independent validator for HOS plans.

Re-implements the FMCSA rules differently from the planner (it walks the
output the way an ELD auditor would) so planner bugs can be caught without
sharing its logic. Beyond the pure HOS rules, it verifies that the
projections (daily logs, stops) are faithful derivations of the segments:
it re-derives them on its own and requires equality. Any violation raises
PlanViolation with details.

Note on scope: this validator checks the PLANNER'S OUTPUT CONTRACT, which is
stricter than raw legality — e.g. it requires stops to have their exact
durations (a 34 h restart, not 34.5 h), so some legal-but-different plans
would be rejected on purpose.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta

from .planner import (
    BREAK_DUR,
    BREAK_TRIGGER,
    CYCLE_MAX,
    DRIVING,
    FUEL_DUR,
    FUEL_EVERY,
    MAX_DRIVE_DAY,
    OFF_DUTY,
    OFF_STATUSES,
    ON_DUTY,
    REST_DUR,
    RESTART_DUR,
    SERVICE_DUR,
    SLEEPER,
    WINDOW,
)

_H_TOL = 1e-4        # tolerance in hours for limits (0.36 s)
_MIN_SEG_H = 1e-5    # minimum admissible segment duration
_MI_TOL = 0.01       # per-joint mile tolerance (16 m; covers planner snaps)
_DRIVE_SUM_TOL = 5e-3  # global tolerance: driven hours vs distance/speed

# kind -> (required status, exact duration or None)
_KIND_RULES = {
    "drive": (DRIVING, None),
    "pickup": (ON_DUTY, SERVICE_DUR),
    "dropoff": (ON_DUTY, SERVICE_DUR),
    "fuel": (ON_DUTY, FUEL_DUR),
    "break": (OFF_DUTY, BREAK_DUR),
    "rest": (SLEEPER, REST_DUR),
    "restart": (OFF_DUTY, RESTART_DUR),
}


class PlanViolation(AssertionError):
    pass


def _check(cond, msg):
    if not cond:
        raise PlanViolation(msg)


def validate_plan(plan, *, cycle_used, pickup_mile, total_miles, speed, start):
    segs = plan.segments
    _check(len(segs) > 0, "empty plan")
    _check(segs[0].start == start, "plan does not begin at the start datetime")

    _check_structure(segs, speed, total_miles)
    _check_waypoints(segs, pickup_mile, total_miles)
    _check_fuel_gaps(segs, total_miles)
    _check_hos_rules(segs, cycle_used)
    _check_daily_logs(plan, cycle_used)
    _check_stops(plan, total_miles)
    _check_derived_fields(plan, total_miles, speed, start)


# --- structure -------------------------------------------------------------------

def _check_structure(segs, speed, total_miles):
    prev = None
    drift = 0.0   # GLOBAL mile-discrepancy budget: the per-joint tolerance
    # must not be allowed to accumulate without a ceiling
    for i, s in enumerate(segs):
        _check(s.hours > _MIN_SEG_H, f"seg {i}: non-positive duration ({s.hours})")
        rule = _KIND_RULES.get(s.kind)
        _check(rule is not None, f"seg {i}: unknown kind {s.kind!r}")
        req_status, req_dur = rule
        _check(
            s.status == req_status,
            f"seg {i}: kind {s.kind} with status {s.status} (expected {req_status})",
        )
        if req_dur is not None:
            _check(
                abs(s.hours - req_dur) < _H_TOL,
                f"seg {i}: {s.kind} lasts {s.hours:.6f} h, not {req_dur}",
            )
        if prev is not None:
            _check(s.start == prev.end, f"seg {i}: temporal gap/overlap")
            jump = abs(s.start_mile - prev.end_mile)
            _check(
                jump < _MI_TOL,
                f"seg {i}: mile jump ({prev.end_mile} -> {s.start_mile})",
            )
            drift += jump
        if s.status == DRIVING:
            dev = abs((s.end_mile - s.start_mile) - s.hours * speed)
            _check(
                dev < _MI_TOL,
                f"seg {i}: driven miles inconsistent with speed",
            )
            drift += dev
        else:
            _check(
                abs(s.end_mile - s.start_mile) < _MI_TOL,
                f"seg {i}: a non-driving segment moved the truck",
            )
        prev = s
    budget = max(0.05, 1e-5 * total_miles)
    _check(
        drift < budget,
        f"accumulated mile drift {drift:.4f} mi (budget {budget:.4f})",
    )
    _check(
        abs(segs[-1].end_mile - total_miles) < _MI_TOL,
        f"plan does not reach the destination ({segs[-1].end_mile} of {total_miles} mi)",
    )
    total_drive = sum(s.hours for s in segs if s.status == DRIVING)
    _check(
        abs(total_drive - total_miles / speed) < _DRIVE_SUM_TOL,
        "total driving hours != distance/speed",
    )


def _check_waypoints(segs, pickup_mile, total_miles):
    picks = [s for s in segs if s.kind == "pickup"]
    drops = [s for s in segs if s.kind == "dropoff"]
    _check(len(picks) == 1, f"there must be exactly 1 pickup (found {len(picks)})")
    _check(len(drops) == 1, f"there must be exactly 1 dropoff (found {len(drops)})")
    p, d = picks[0], drops[0]
    _check(abs(p.start_mile - pickup_mile) < _MI_TOL, "pickup at the wrong mile")
    _check(abs(d.start_mile - total_miles) < _MI_TOL, "dropoff at the wrong mile")
    _check(segs[-1].kind == "dropoff", "plan does not end with the dropoff")
    _check(p.end <= d.start, "pickup after the dropoff")


def _check_fuel_gaps(segs, total_miles):
    fuel_miles = sorted(s.start_mile for s in segs if s.kind == "fuel")
    points = [0.0] + fuel_miles + [total_miles]
    for a, b in zip(points, points[1:]):
        _check(
            b - a <= FUEL_EVERY + _MI_TOL,
            f"stretch without fueling of {b - a:.1f} mi (> {FUEL_EVERY})",
        )


# --- HOS rules --------------------------------------------------------------------

def _check_hos_rules(segs, cycle_used):
    drive_since_rest = 0.0     # 11 h limit
    window_elapsed = None      # 14 h window (None = duty day not started)
    drive_since_break = 0.0    # 30 min break after 8 h of driving
    cycle = cycle_used         # 70 h cycle (conservative model, no recovery)
    off_run = 0.0              # consecutive off-duty/sleeper time
    nondrive_run = 1e9         # consecutive time without driving (any status)

    for i, s in enumerate(segs):
        h = s.hours
        if s.status in OFF_STATUSES:
            off_run += h
            nondrive_run += h
            if window_elapsed is not None:
                window_elapsed += h
            continue

        # an off-run just closed: apply the applicable resets.
        # Thresholds with no downward tolerance (1e-9, not _H_TOL): a restart
        # 0.3 s short does NOT reset the cycle (this closes the dead window
        # where a segment passed the duration check AND triggered the reset)
        if off_run >= RESTART_DUR - 1e-9:
            cycle = 0.0
        if off_run >= REST_DUR - 1e-9:
            drive_since_rest = 0.0
            window_elapsed = None
        off_run = 0.0

        if window_elapsed is None:
            window_elapsed = 0.0   # the duty day starts with this segment

        if s.status == DRIVING:
            if nondrive_run >= BREAK_DUR - _H_TOL:
                drive_since_break = 0.0
            nondrive_run = 0.0
            drive_since_rest += h
            drive_since_break += h
            window_elapsed += h
            cycle += h
            _check(
                drive_since_rest <= MAX_DRIVE_DAY + _H_TOL,
                f"seg {i}: exceeds 11 h of driving ({drive_since_rest:.4f})",
            )
            _check(
                window_elapsed <= WINDOW + _H_TOL,
                f"seg {i}: driving outside the 14 h window ({window_elapsed:.4f})",
            )
            _check(
                drive_since_break <= BREAK_TRIGGER + _H_TOL,
                f"seg {i}: more than 8 h of driving without a break ({drive_since_break:.4f})",
            )
            # The 70 h cycle prohibits DRIVING past the limit: every driving
            # segment must END within the 70 h.
            _check(
                cycle <= CYCLE_MAX + _H_TOL,
                f"seg {i}: driving with the 70 h cycle exceeded ({cycle:.4f})",
            )
        else:  # ON_DUTY: legal even above 70 h (not driving)
            nondrive_run += h
            window_elapsed += h
            cycle += h


# --- projections: re-derived independently, equality required ----------------------

def _project_days(segs):
    """Independent projection of the segments onto calendar days.

    The auditor's own implementation (per-day clipping, not single-pass like
    the planner) so the two cannot share bugs.
    """
    trip_start, trip_end = segs[0].start, segs[-1].end
    total_mile = segs[-1].end_mile
    tz = trip_start.tzinfo
    days = []
    day_start = datetime.combine(trip_start.date(), dtime.min, tzinfo=tz)
    while day_start < trip_end:
        day_end = day_start + timedelta(days=1)
        entries = []
        if trip_start > day_start:
            entries.append((OFF_DUTY, "off", "Off duty",
                            day_start, trip_start, 0.0, 0.0))
        for seg in segs:
            s, e = max(seg.start, day_start), min(seg.end, day_end)
            if (e - s).total_seconds() > 0:
                entries.append((seg.status, seg.kind, seg.label,
                                s, e, seg.mile_at(s), seg.mile_at(e)))
        if trip_end < day_end:
            entries.append((OFF_DUTY, "off", "Off duty",
                            max(trip_end, day_start), day_end,
                            total_mile, total_mile))
        days.append((day_start.date(), entries))
        day_start = day_end
    return days


def _check_daily_logs(plan, cycle_used):
    logs = plan.daily_logs
    segs = plan.segments
    _check(len(logs) > 0, "no daily logs")
    expected = _project_days(segs)
    _check(
        len(logs) == len(expected),
        f"wrong number of logs ({len(logs)} vs {len(expected)})",
    )
    acc = cycle_used
    off_run = 0.0
    for log, (exp_date, exp_entries) in zip(logs, expected):
        _check(log.date == exp_date, f"log dated {log.date}, expected {exp_date}")
        _check(
            len(log.entries) == len(exp_entries),
            f"log {log.date}: {len(log.entries)} entries, expected {len(exp_entries)}",
        )
        exp_totals = {DRIVING: 0.0, ON_DUTY: 0.0, OFF_DUTY: 0.0, SLEEPER: 0.0}
        exp_miles = 0.0
        for e, (xst, xkind, xlabel, xs, xe, xm0, xm1) in zip(log.entries, exp_entries):
            _check(
                e.status == xst and e.start == xs and e.end == xe,
                f"log {log.date}: entry {e.status} {e.start}..{e.end} "
                f"does not match the segments ({xst} {xs}..{xe})",
            )
            _check(
                e.kind == xkind and e.label == xlabel,
                f"log {log.date}: entry kind/label does not match the source "
                f"segment ({e.kind!r}/{e.label!r} vs {xkind!r}/{xlabel!r})",
            )
            _check(
                abs(e.start_mile - xm0) < _MI_TOL and abs(e.end_mile - xm1) < _MI_TOL,
                f"log {log.date}: entry miles do not match",
            )
            exp_totals[xst] += (xe - xs).total_seconds() / 3600.0
            if xst == DRIVING:
                exp_miles += xm1 - xm0
            # independent recap (presentation padding does not count)
            if xkind == "off":
                continue
            if xst in OFF_STATUSES:
                off_run += (xe - xs).total_seconds() / 3600.0
                if off_run >= RESTART_DUR - 1e-9:
                    acc = 0.0
            else:
                off_run = 0.0
                acc += (xe - xs).total_seconds() / 3600.0
        _check(
            set(log.totals) == {DRIVING, ON_DUTY, OFF_DUTY, SLEEPER},
            f"log {log.date}: totals with unexpected keys {set(log.totals)}",
        )
        _check(
            set(log.recap) == {"on_duty_hours_today", "cycle_used_total",
                               "cycle_remaining"},
            f"log {log.date}: recap with unexpected keys {set(log.recap)}",
        )
        for st, v in exp_totals.items():
            _check(
                abs(log.totals[st] - v) < _H_TOL,
                f"log {log.date}: totals[{st}]={log.totals[st]:.4f}, expected {v:.4f}",
            )
        _check(
            abs(sum(log.totals.values()) - 24.0) < _H_TOL,
            f"log {log.date}: totals add up to {sum(log.totals.values()):.4f}, not 24",
        )
        _check(
            abs(log.miles_driven - exp_miles) < _MI_TOL,
            f"log {log.date}: miles_driven={log.miles_driven}, expected {exp_miles:.2f}",
        )
        _check(
            abs(log.recap["cycle_used_total"] - acc) < _H_TOL,
            f"log {log.date}: recap cycle_used_total={log.recap['cycle_used_total']:.4f},"
            f" expected {acc:.4f}",
        )
        _check(
            abs(log.recap["on_duty_hours_today"]
                - (exp_totals[DRIVING] + exp_totals[ON_DUTY])) < _H_TOL,
            f"log {log.date}: recap on_duty_hours_today inconsistent",
        )
        _check(
            abs(log.recap["cycle_remaining"] - max(0.0, CYCLE_MAX - acc)) < _H_TOL,
            f"log {log.date}: recap cycle_remaining inconsistent",
        )


def _check_stops(plan, total_miles):
    non_driving = [s for s in plan.segments if s.status != DRIVING]
    _check(
        len(plan.stops) == len(non_driving),
        "stops do not match the non-driving segments",
    )
    stop_keys = {"kind", "label", "status", "mile", "route_fraction",
                 "start", "end", "duration_hours"}
    for i, (stop, seg) in enumerate(zip(plan.stops, non_driving)):
        _check(set(stop) == stop_keys,
               f"stop {i}: unexpected keys {set(stop) ^ stop_keys}")
        _check(stop["kind"] == seg.kind, f"stop {i}: wrong kind")
        _check(stop["label"] == seg.label, f"stop {i}: wrong label")
        _check(stop["status"] == seg.status, f"stop {i}: wrong status")
        _check(abs(stop["mile"] - seg.start_mile) < _MI_TOL, f"stop {i}: wrong mile")
        _check(
            abs(stop["route_fraction"] - seg.start_mile / total_miles) < 1e-5,
            f"stop {i}: wrong route_fraction",
        )
        _check(
            stop["start"] == seg.start.isoformat() and stop["end"] == seg.end.isoformat(),
            f"stop {i}: timestamps do not match the segment",
        )
        _check(
            abs(stop["duration_hours"] - seg.hours) < _H_TOL,
            f"stop {i}: wrong duration",
        )


def _check_derived_fields(plan, total_miles, speed, start):
    segs = plan.segments
    _check(plan.start == start, "TripPlan.start mismatch")
    _check(plan.end == segs[-1].end, "TripPlan.end does not match the last segment")
    _check(
        abs(plan.total_miles - total_miles) < _MI_TOL,
        "TripPlan.total_miles mismatch",
    )
    _check(abs(plan.speed_mph - speed) < 1e-6, "TripPlan.speed_mph mismatch")
