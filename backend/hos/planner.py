"""HOS (Hours of Service) trip planner.

Pure Python module with no Django or external API dependencies.
Implements the FMCSA rules for property-carrying drivers (70 hrs / 8 days)
as specified in docs/planner-logic.md:

- Max 11 h of driving per duty day            -> 10 h rest (sleeper berth)
- 14 h window from the start of the duty day  -> 10 h rest (only blocks DRIVING)
- 30 min break after 8 h of accumulated driving without a 30+ min pause
- 70 h on-duty cycle: only prohibits DRIVING past the limit (on-duty work
  without driving, e.g. the final drop-off, is legal above 70 h;
  FMCSA guide p. 10)                          -> 34 h restart (off duty)
- Fueling every 1000 mi (30 min on-duty; being >= 30 min it also resets the
  break clock)
- Pickup and drop-off: 1 h on-duty each

Declared assumptions:
- The driver starts the trip fresh (having just completed 10 h off duty).
- Constant speed = total distance / total duration from the routing API.
- The input carries no per-day cycle history => no rolling 8-day recovery is
  computed; if the cycle cannot cover the remaining driving, a 34-hour
  restart is inserted (conservative: never produces an illegal plan).
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, replace
from datetime import datetime, time as dtime, timedelta, timezone

# --- Duty statuses -----------------------------------------------------------
DRIVING = "driving"
ON_DUTY = "on_duty"      # working without driving: pickup, drop-off, fueling
OFF_DUTY = "off_duty"    # 30 min breaks and the 34 h restart
SLEEPER = "sleeper"      # daily 10 h rest
OFF_STATUSES = frozenset({OFF_DUTY, SLEEPER})

# --- FMCSA constants (hours / miles) ------------------------------------------
MAX_DRIVE_DAY = 11.0
WINDOW = 14.0
BREAK_TRIGGER = 8.0
BREAK_DUR = 0.5
REST_DUR = 10.0
CYCLE_MAX = 70.0
RESTART_DUR = 34.0
FUEL_EVERY = 1000.0
FUEL_DUR = 0.5
SERVICE_DUR = 1.0        # pickup / drop-off

# --- Input bounds (physical sanity; keeps pathological inputs out) ------------
MAX_TOTAL_MILES = 30_000.0
MIN_SPEED_MPH = 5.0
MAX_SPEED_MPH = 100.0

# Tolerance in hours (0.18 s): float residues below this are absorbed.
# Must be LARGER than the minimum segment duration the validator accepts
# (1e-5 h) so the planner can never emit rejectable micro-segments.
_EPS = 5e-5
_MAX_ITER = 200_000


@dataclass(frozen=True)
class Segment:
    """One continuous stretch of the trip timeline in a single duty status."""

    status: str          # driving | on_duty | off_duty | sleeper
    kind: str            # drive | pickup | dropoff | fuel | break | rest | restart | off
    label: str
    start: datetime
    end: datetime
    start_mile: float
    end_mile: float

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600.0

    def mile_at(self, t: datetime) -> float:
        """Linearly interpolated mile at instant t (within the segment)."""
        total = (self.end - self.start).total_seconds()
        if total <= 0:
            return self.start_mile
        frac = (t - self.start).total_seconds() / total
        return self.start_mile + (self.end_mile - self.start_mile) * frac

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "kind": self.kind,
            "label": self.label,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "start_mile": round(float(self.start_mile), 2),
            "end_mile": round(float(self.end_mile), 2),
            "hours": round(self.hours, 4),
        }


@dataclass(frozen=True)
class DailyLog:
    """One calendar day (00:00 -> 24:00) ready to be drawn as a log sheet."""

    date: object                 # datetime.date
    entries: tuple               # Segments clipped to the day, contiguous, sum 24 h
    totals: dict                 # hours per status; sum to 24.00
    miles_driven: float
    recap: dict                  # 70 h / 8 day recap: today's on-duty, running total, remaining

    def to_dict(self) -> dict:
        # Round with largest-remainder so the four totals still add up to
        # exactly 24.0000 after rounding.
        keys = (DRIVING, ON_DUTY, OFF_DUTY, SLEEPER)
        rounded = _round_preserving_sum([self.totals[k] for k in keys], 4, 24.0)
        return {
            "date": self.date.isoformat(),
            "entries": [e.to_dict() for e in self.entries],
            "totals": dict(zip(keys, rounded)),
            "miles_driven": round(float(self.miles_driven), 1),
            "recap": {k: round(float(v), 2) for k, v in self.recap.items()},
        }


@dataclass(frozen=True)
class TripPlan:
    segments: tuple
    stops: tuple                 # dicts: non-driving stops for the map
    daily_logs: tuple
    total_miles: float
    speed_mph: float
    start: datetime
    end: datetime

    @property
    def total_drive_hours(self) -> float:
        return sum(s.hours for s in self.segments if s.status == DRIVING)

    @property
    def total_duration_hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600.0

    def to_dict(self) -> dict:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "total_miles": round(float(self.total_miles), 1),
            "total_drive_hours": round(self.total_drive_hours, 4),
            "total_duration_hours": round(self.total_duration_hours, 4),
            "speed_mph": round(float(self.speed_mph), 2),
            "segments": [s.to_dict() for s in self.segments],
            "stops": list(self.stops),
            "daily_logs": [d.to_dict() for d in self.daily_logs],
        }


@dataclass(frozen=True)
class _Waypoint:
    mile: float
    kind: str        # pickup | fuel | dropoff
    duration: float


_STOP_LABELS = {
    "pickup": "Pickup - loading (1 h on duty)",
    "dropoff": "Drop-off - unloading (1 h on duty)",
    "fuel": "Fueling (30 min on duty)",
}


class _Planner:
    def __init__(self, total_miles, total_hours, pickup_mile, cycle_used, start,
                 fuel_miles=None):
        self.speed = total_miles / total_hours
        self.total_miles = total_miles
        self.t = start
        self.mile = 0.0
        self.drive_today = 0.0
        self.drive_since_break = 0.0
        self.window_start = None          # None = duty day not started (resting)
        self.cycle_left = CYCLE_MAX - cycle_used   # may go negative: on-duty
        # stops execute even with no cycle left (only DRIVING requires it)
        self.segments = []
        self._iters = 0
        self.wp_idx = 0
        self._simulating = False

        wps = [_Waypoint(pickup_mile, "pickup", SERVICE_DUR)]
        if fuel_miles is None:
            # default: a fuel stop exactly every 1000 mi
            m = FUEL_EVERY
            while m < total_miles - 1e-6:  # no fuel stop at the destination mile
                wps.append(_Waypoint(m, "fuel", FUEL_DUR))
                m += FUEL_EVERY
        else:
            # explicit miles (e.g. resolved to real fuel stations)
            for m in fuel_miles:
                wps.append(_Waypoint(float(m), "fuel", FUEL_DUR))
        wps.append(_Waypoint(total_miles, "dropoff", SERVICE_DUR))
        # at the same mile, the pickup goes first
        wps.sort(key=lambda w: (w.mile, 0 if w.kind == "pickup" else 1))
        self.waypoints = wps
        # pending on-duty hours that consume cycle BEFORE the last driving
        # (pickup + fuels; the final drop-off needs no cycle to execute)
        self.pending_precycle_hours = sum(
            w.duration for w in wps if w.kind != "dropoff"
        )

    # -- main loop --------------------------------------------------------------

    def run(self):
        self._run_from_current()
        return self.segments

    def _run_from_current(self):
        while self.wp_idx < len(self.waypoints):
            wp = self.waypoints[self.wp_idx]
            self._drive_to(wp.mile)
            self._stop_at(wp)
            self.wp_idx += 1

    def _drive_to(self, target_mile):
        while True:
            self._tick()
            hours_to_wp = (target_mile - self.mile) / self.speed
            if hours_to_wp <= _EPS:
                # snap the residue into the previous segment so miles stay
                # contiguous even after JSON rounding (deviation is at most
                # _EPS * speed = 0.005 mi)
                if self.segments and self.mile != target_mile:
                    self.segments[-1] = replace(self.segments[-1],
                                                end_mile=target_mile)
                self.mile = target_mile
                return
            if self.window_start is None:
                self.window_start = self.t     # the duty day starts here
            drive_left = MAX_DRIVE_DAY - self.drive_today
            window_left = WINDOW - self._hours_since_window_start()
            break_left = BREAK_TRIGGER - self.drive_since_break

            step = min(drive_left, window_left, break_left, self.cycle_left, hours_to_wp)
            if step > _EPS:
                self._add(DRIVING, "drive", "Driving", step, miles=step * self.speed)
                self.drive_today += step
                self.drive_since_break += step
                self.cycle_left -= step
                continue

            # a limit was hit (ties: the longest stop wins)
            if self.cycle_left <= _EPS:
                self._restart()
            elif drive_left <= _EPS or window_left <= _EPS:
                self._rest()
            elif min(drive_left, window_left) <= BREAK_DUR + _EPS:
                # useless break: no driving would be possible after it
                self._rest()
            elif self._prefer_restart_over("_break"):
                # the unavoidable restart absorbs the break (and resets its clock)
                self._restart()
            else:
                self._break()

    def _stop_at(self, wp):
        # On-duty work is legal even with the 70 h cycle exhausted (the rule
        # only prohibits DRIVING past the limit); if driving remains after
        # the stop, _drive_to will insert the restart before driving again.
        if self.window_start is None:
            self.window_start = self.t    # on-duty work also opens the window
        self._add(ON_DUTY, wp.kind, _STOP_LABELS[wp.kind], wp.duration)
        self.cycle_left -= wp.duration
        self.drive_since_break = 0.0      # 30+ min without driving resets the break clock
        if wp.kind != "dropoff":
            self.pending_precycle_hours -= wp.duration

    # -- limit-triggered stops ---------------------------------------------------

    def _rest(self):
        # Rest -> restart promotion: if the restart is unavoidable, taking it
        # now usually saves the 10 h rest the restart would have absorbed.
        if self._prefer_restart_over("_do_rest"):
            self._restart()
            return
        self._do_rest()

    def _do_rest(self):
        self._add(SLEEPER, "rest", "10-hour rest (daily reset)", REST_DUR)
        self._reset_day()

    def _prefer_restart_over(self, alternative):
        """Decide between restarting now or taking `alternative`
        (_do_rest / _break) when the cycle cannot cover the rest of the trip.

        If the cycle still covers all remaining driving, a restart is never
        worth it. Otherwise simulate both branches to the end of the trip
        and pick the earlier finish; this avoids paying a 10 h rest right
        before an unavoidable 34 h restart.
        """
        driving_need = (
            (self.total_miles - self.mile) / self.speed + self.pending_precycle_hours
        )
        if self.cycle_left >= driving_need - _EPS:
            return False   # the current cycle is enough: no restart needed
        if self._simulating:
            # rollout: closed-form heuristic, no nested lookahead
            burnable = max(self.cycle_left, 0.0)
            return (math.ceil((driving_need - 1e-9) / CYCLE_MAX)
                    == math.ceil((driving_need - burnable - 1e-9) / CYCLE_MAX))
        return self._end_if("_restart") < self._end_if(alternative)

    def _end_if(self, action):
        """Trip end time if `action` runs now and the rest of the trip is
        planned greedily (simulation over a copy of the state)."""
        sim = copy.copy(self)
        sim.segments = []          # the simulation must not share the output
        sim._simulating = True
        sim._iters = 0
        getattr(sim, action)()
        sim._run_from_current()
        return sim.t

    def _restart(self):
        self._add(OFF_DUTY, "restart", "34-hour restart (70 h cycle reset)", RESTART_DUR)
        self.cycle_left = CYCLE_MAX
        self._reset_day()

    def _break(self):
        self._add(OFF_DUTY, "break", "30-minute break (8 h driving)", BREAK_DUR)
        self.drive_since_break = 0.0

    # -- helpers ------------------------------------------------------------------

    def _reset_day(self):
        self.drive_today = 0.0
        self.drive_since_break = 0.0
        self.window_start = None

    def _hours_since_window_start(self):
        return (self.t - self.window_start).total_seconds() / 3600.0

    def _add(self, status, kind, label, hours, miles=0.0):
        end = self.t + timedelta(hours=hours)
        self.segments.append(
            Segment(status, kind, label, self.t, end, self.mile, self.mile + miles)
        )
        self.t = end
        self.mile += miles

    def _tick(self):
        self._iters += 1
        if self._iters > _MAX_ITER:
            raise RuntimeError("planner did not converge (internal error)")


def plan_trip(
    leg1_miles: float,
    leg1_hours: float,
    leg2_miles: float,
    leg2_hours: float,
    cycle_used_hours: float,
    start: datetime,
    fuel_miles: list | None = None,
) -> TripPlan:
    """Plan the full trip.

    leg1 = current -> pickup, leg2 = pickup -> dropoff (miles and hours from
    the routing API). cycle_used_hours = on-duty hours already consumed from
    the 70 h cycle. start = trip start datetime (naive or timezone-aware).
    fuel_miles: explicit fuel-stop miles (e.g. resolved to real gas
    stations); None keeps the default every-1000-mi placement. The list must
    leave no stretch longer than 1000 mi (including start -> first stop and
    last stop -> destination).
    """
    for name, v in (("leg1_miles", leg1_miles), ("leg1_hours", leg1_hours),
                    ("leg2_miles", leg2_miles), ("leg2_hours", leg2_hours),
                    ("cycle_used_hours", cycle_used_hours)):
        if (isinstance(v, bool) or not isinstance(v, (int, float))
                or not math.isfinite(v)):
            raise ValueError(f"{name} must be a finite number, got {v!r}")
    if leg1_miles < 0 or leg2_miles <= 0:
        raise ValueError("leg miles must be positive (leg1 may be 0)")
    if leg1_hours < 0 or leg2_hours <= 0:
        raise ValueError("leg hours must be positive (leg1 may be 0)")
    if (leg1_miles > 0) != (leg1_hours > 0):
        raise ValueError("leg1 miles and hours must both be 0 or both be > 0")
    if not 0 <= cycle_used_hours <= CYCLE_MAX:
        raise ValueError(f"cycle_used_hours must be in [0, {CYCLE_MAX}]")
    if not isinstance(start, datetime):
        raise ValueError("start must be a datetime instance")
    if not 1900 <= start.year <= 8999:
        raise ValueError("start year out of supported range [1900, 8999]")
    if start.tzinfo is not None:
        # Normalize to the UTC offset in effect at departure. Durations stay
        # physically exact; DST transitions mid-trip are not modeled (a 10 h
        # rest is always 10 real hours).
        start = start.astimezone(timezone(start.utcoffset()))

    total_miles = leg1_miles + leg2_miles
    total_hours = leg1_hours + leg2_hours
    if total_miles > MAX_TOTAL_MILES:
        raise ValueError(f"trip too long ({total_miles:.0f} mi > {MAX_TOTAL_MILES:.0f})")
    speed = total_miles / total_hours
    if not MIN_SPEED_MPH <= speed <= MAX_SPEED_MPH:
        raise ValueError(
            f"implied average speed {speed:.1f} mph outside "
            f"[{MIN_SPEED_MPH}, {MAX_SPEED_MPH}] (check route inputs)"
        )

    if fuel_miles is not None:
        prev = 0.0
        for i, m in enumerate(fuel_miles):
            if (isinstance(m, bool) or not isinstance(m, (int, float))
                    or not math.isfinite(m)):
                raise ValueError(f"fuel_miles[{i}] must be a finite number, got {m!r}")
            if not 0 < m < total_miles:
                raise ValueError(f"fuel_miles[{i}]={m} outside (0, {total_miles})")
            if m <= prev:
                raise ValueError("fuel_miles must be strictly increasing")
            if m - prev > FUEL_EVERY + 1e-9:
                raise ValueError(
                    f"fuel gap of {m - prev:.1f} mi before mile {m} exceeds {FUEL_EVERY}"
                )
            prev = m
        if total_miles - prev > FUEL_EVERY + 1e-9:
            raise ValueError(
                f"fuel gap of {total_miles - prev:.1f} mi from the last stop "
                f"to the destination exceeds {FUEL_EVERY}"
            )

    planner = _Planner(total_miles, total_hours, leg1_miles, cycle_used_hours, start,
                       fuel_miles=fuel_miles)
    segments = tuple(planner.run())
    return TripPlan(
        segments=segments,
        stops=tuple(_build_stops(segments, total_miles)),
        daily_logs=tuple(_build_daily_logs(segments, cycle_used_hours)),
        total_miles=total_miles,
        speed_mph=planner.speed,
        start=start,
        end=segments[-1].end,
    )


# --- post-processing ------------------------------------------------------------

def _build_stops(segments, total_miles):
    stops = []
    for seg in segments:
        if seg.status == DRIVING:
            continue
        stops.append(
            {
                "kind": seg.kind,
                "label": seg.label,
                "status": seg.status,
                "mile": round(float(seg.start_mile), 2),
                "route_fraction": round(float(seg.start_mile) / total_miles, 6),
                "start": seg.start.isoformat(),
                "end": seg.end.isoformat(),
                "duration_hours": round(seg.hours, 4),
            }
        )
    return stops


def _build_daily_logs(segments, cycle_used):
    """Projection onto calendar days, in one O(segments + days) pass."""
    trip_start = segments[0].start
    trip_end = segments[-1].end
    total_mile = segments[-1].end_mile
    tz = trip_start.tzinfo   # supports both naive and timezone-aware

    day_start = datetime.combine(trip_start.date(), dtime.min, tzinfo=tz)
    day_end = day_start + timedelta(days=1)
    days = []                # [(date, [entries])]
    entries = []
    if trip_start > day_start:   # before the trip starts: off duty
        entries.append(Segment(OFF_DUTY, "off", "Off duty",
                               day_start, trip_start, 0.0, 0.0))

    def flush():
        nonlocal day_start, day_end, entries
        days.append((day_start.date(), entries))
        day_start, day_end = day_end, day_end + timedelta(days=1)
        entries = []

    for seg in segments:
        s = seg.start
        while seg.end > day_end:          # the segment crosses midnight(s)
            if day_end > s:
                entries.append(Segment(seg.status, seg.kind, seg.label,
                                       s, day_end, seg.mile_at(s), seg.mile_at(day_end)))
            flush()
            s = day_start
        if seg.end > s:
            entries.append(Segment(seg.status, seg.kind, seg.label,
                                   s, seg.end, seg.mile_at(s), seg.mile_at(seg.end)))
    if entries:                            # last partial day: pad off duty to 24:00
        if trip_end < day_end:
            entries.append(Segment(OFF_DUTY, "off", "Off duty",
                                   trip_end, day_end, total_mile, total_mile))
        flush()

    # 70 h / 8 day cycle recap (the spec's conservative model): running total
    # at the close of each day; an off-run that completes 34 h resets it.
    logs = []
    acc = cycle_used
    off_run = 0.0
    for date, day_entries in days:
        totals = {DRIVING: 0.0, ON_DUTY: 0.0, OFF_DUTY: 0.0, SLEEPER: 0.0}
        miles = 0.0
        for e in day_entries:
            totals[e.status] += e.hours
            if e.status == DRIVING:
                miles += e.end_mile - e.start_mile
            if e.kind == "off":
                continue   # presentation padding: does not count toward the recap
            if e.status in OFF_STATUSES:
                off_run += e.hours
                if off_run >= RESTART_DUR - 1e-9:
                    acc = 0.0
            else:
                off_run = 0.0
                acc += e.hours
        logs.append(
            DailyLog(
                date=date,
                entries=tuple(day_entries),
                totals=totals,
                miles_driven=miles,
                recap={
                    "on_duty_hours_today": totals[DRIVING] + totals[ON_DUTY],
                    "cycle_used_total": acc,
                    "cycle_remaining": max(0.0, CYCLE_MAX - acc),
                },
            )
        )
    return logs


def _round_preserving_sum(values, decimals, target):
    """Round each value to `decimals` places so that the rounded values add
    up to exactly `target` (largest-remainder method)."""
    scale = 10 ** decimals
    floors = [math.floor(v * scale + 1e-9) for v in values]
    deficit = int(round(target * scale)) - sum(floors)
    order = sorted(range(len(values)),
                   key=lambda i: values[i] * scale - floors[i], reverse=True)
    out = list(floors)
    step = 1 if deficit >= 0 else -1
    for k in range(abs(deficit)):
        out[order[k % len(values)]] += step
    return [u / scale for u in out]
