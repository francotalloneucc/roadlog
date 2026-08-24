# HOS Trip Planner — Logic Specification

Pure planner (no Django) that takes the route and the used cycle hours and
returns the trip timeline as duty-status segments. The map (stops) and the
daily logs are projections of that single output.

## Constants (property-carrying, 70 hrs / 8 days)

| Constant        | Value  | Note                                         |
|-----------------|--------|----------------------------------------------|
| MAX_DRIVE_DAY   | 11 h   | driving per duty day                         |
| WINDOW          | 14 h   | window from duty-day start (wall clock, never pauses; only blocks DRIVING) |
| BREAK_TRIGGER   | 8 h    | accumulated driving without a 30+ min pause  |
| BREAK_DUR       | 0.5 h  | off duty                                     |
| REST_DUR        | 10 h   | daily rest, sleeper berth                    |
| CYCLE_MAX       | 70 h   | on-duty (driving + work) in 8 days; only prohibits DRIVING past the limit |
| RESTART_DUR     | 34 h   | off duty; resets the full cycle              |
| FUEL_EVERY      | 1000 mi|                                               |
| FUEL_DUR        | 0.5 h  | on duty; being >= 30 min it resets the break clock |
| SERVICE_DUR     | 1 h    | pickup and drop-off, on duty                 |

**Cycle rule (FMCSA guide p. 10):** past 70 on-duty hours the driver may not
DRIVE, but may keep doing on-duty work. Hence the final drop-off (and any
on-duty stop) executes even if the cycle ends above 70; the 34 h restart is
inserted only when DRIVING remains with no cycle left. The same
"driving-only" logic applies to the 14 h window.

## Declared assumptions

1. The driver starts the duty day fresh (having just completed 10 h off
   duty): daily clocks at zero; only the cycle comes pre-spent (`cycle_used`).
2. Constant speed = total distance / total duration from the routing API
   (maps time <-> position in miles along the route).
3. The input carries no per-day cycle history => no rolling 8-day recovery
   is computed. If the cycle cannot cover the remaining driving => 34-hour
   restart (conservative reading: never produces an illegal plan).
4. The trip starts "now" (or an optional user-provided datetime; naive or
   timezone-aware).

## Input validation

All numeric inputs finite; leg2 > 0; leg1 >= 0 (miles and hours consistent);
`cycle_used` in [0, 70]; total <= 30,000 mi; implied speed in [5, 100] mph;
`start` is a `datetime` with year in [1900, 8999]. Violations => immediate
`ValueError` (never hangs, OOM, or cryptic downstream errors).

## State

```
t                  current datetime
miles_pos          miles covered along the total route
drive_today        driving hours in the current duty day
window_start       duty-day start datetime (None while resting)
drive_since_break  driving accumulated since the last 30+ min non-driving pause
cycle_left         70 - cycle_used; decremented by EVERY on-duty hour and may
                   go NEGATIVE (on-duty stops don't require it; only DRIVING
                   requires cycle_left > 0)
segments           output: (status, kind, start, end, miles)
                   status in {driving, on_duty, off_duty, sleeper}
```

Internal tolerance `_EPS = 5e-5 h` (0.18 s): float residues below it are
absorbed (micro-segments are never emitted). Must stay above the minimum
segment duration the validator accepts (1e-5 h).

## Waypoints

Total route = leg (current -> pickup) + leg (pickup -> dropoff).
Waypoints ordered by mile: pickup (1 h), fuel at miles 1000, 2000, ...
(0.5 h), drop-off (1 h). No fuel stop is generated at the destination mile;
at equal miles the pickup goes first.

## Main loop

Repeat until the route is complete and the drop-off done:

```
hours_until_limit = min(
    MAX_DRIVE_DAY - drive_today,          # 11 h limit
    (window_start + WINDOW) - t,          # 14 h window  (blocks DRIVING only)
    BREAK_TRIGGER - drive_since_break,    # 30 min break
    cycle_left,                           # 70 h cycle   (blocks DRIVING only)
    hours_to_next_waypoint,
)
```

Drive for that long (a `driving` segment). Depending on which limit was the
minimum, insert (ties: the longest stop wins — it absorbs the shorter ones):

| Limit hit          | Action               | Resets                            |
|--------------------|----------------------|-----------------------------------|
| cycle <= 0         | Restart 34 h (off)   | cycle, 11 h, 14 h, break          |
| 11 h or window     | Rest 10 h (sleeper)  | 11 h, 14 h, break (NOT the cycle) |
| break 8 h          | Break 30 min (off)   | break clock only                  |
| fuel waypoint      | Fuel 30 min (on)     | break; consumes cycle             |
| service waypoint   | Pickup/Drop-off 1 h (on) | break; consumes cycle         |

## Edge cases

1. **On-duty stops with the cycle exhausted**: they execute anyway (the 70 h
   rule doesn't prohibit working); if driving remains afterwards, the restart
   is inserted before driving again. The final drop-off may end the trip
   above 70 h with no restart.
2. **The 14 h window doesn't block work, only driving**: an on-duty stop may
   run with the window expired; but if route remains afterwards and
   `window remaining <= 0` => 10 h rest before driving again.
3. **Useless end-of-day break**: when the break limit hits, if
   `min(11 h remaining, window remaining) <= BREAK_DUR` => insert the 10 h
   rest directly (it also resets the break clock).
4. **Break reset**: any consecutive run of 30+ min without driving (in any
   status combination: break, fuel, pickup, drop-off, rest, restart) resets
   `drive_since_break` (post-2020 FMCSA rule; guide p. 10 — p. 6 retains the
   pre-2020 phrasing).
5. **Restart placement with lookahead**: when the restart is unavoidable
   (`cycle_left < remaining driving + cycle-consuming stops before the last
   driving`), the rest-vs-restart and break-vs-restart decisions are made by
   simulating both branches to the end of the trip (greedy rollout) and
   picking the earlier finish. This removes the large wastes (a 10 h rest
   paid right before the restart). Known, accepted limitation: asymmetries
   up to ~1 h can persist from discrete break/day alignment (more cycle used
   finishing marginally earlier); strict monotonicity would require global
   optimization (DP), out of scope — legality is never affected.
6. **Timezone-aware**: aware `start` values are normalized to the UTC offset
   in effect at trip start (fixed offset). Durations are physical and the
   JSON ISO timestamps mutually consistent; DST transitions during the trip
   are not modeled (a 10 h rest is always 10 real hours — documented
   decision).
7. **Recap without pads**: the presentation off-duty padding (before trip
   start and after trip end) does not count toward the recap's 34 h reset.

## Post-processing

- **Stops (map)**: every non-driving segment => mile + route_fraction along
  the route geometry => coords + type + ETA + duration.
- **Daily logs**: partition of the segments at midnights in a single
  O(segments + days) pass, timezone-aware. Per day: contiguous entries
  00:00 -> 24:00 (off-duty pads before trip start and after trip end),
  per-status totals (sum to 24.00), miles driven, and the **70/8 recap**:
  today's on-duty hours, running cycle total at day close (conservative
  model; an off-run completing 34 h resets it) and remaining hours.
- **JSON (`to_dict`)**: daily totals are rounded with *largest remainder* so
  they still sum to exactly 24.0000 after rounding. Draw the grid from the
  ISO timestamps (exact), not from the rounded hour fields.

## Implementation and verification

- `backend/hos/planner.py` — pure planner, `plan_trip(...)` -> `TripPlan`.
- `backend/hos/validate.py` — independent auditor: re-implements the FMCSA
  rules by walking the output like an ELD auditor, re-derives the
  projections (daily logs, stops, recap, derived fields) and requires
  equality; checks kind->status consistency and exact stop durations.
- `backend/tests/` — full pytest suite: hand-computed scenarios, regression
  tests for every bug found during development (float-residue
  micro-segments, tz/DST handling, non-finite inputs, bounded monotonicity,
  exact 8 h/11 h/14 h/70 h boundaries, recap accounting, performance), an
  edge-case grid, randomized fuzz, and **20 mutation tests** (deliberately
  illegal plans the validator must reject for the correct rule — including
  a restart 0.3 s short, tampered labels, and accumulated mile drift).
- Extended fuzz of 10,000 random trips against the validator: all legal
  with faithful projections.
- Every rule was cross-checked against the official FMCSA guide (pp. 5-12),
  which drove two notable corrections: the 70 h cycle only prohibits
  driving (p. 10), and the 30-minute break follows the post-2020 cumulative
  interpretation (p. 10). The validator itself is covered by the mutation
  suite so its checks are known to be non-vacuous.
