# RoadLog — FMCSA Hours-of-Service Trip Planner

Full-stack assessment project: enter a trip (current location, pickup,
drop-off, and hours already used from the 70 h cycle) and get back a fully
planned, FMCSA-compliant trip — the route on a map with every required stop,
and the driver's daily log sheets drawn and filled out for each day.

- **Unambiguous locations**: typeahead suggestions to pick the exact place
  ("Springfield, MO" vs "Springfield, MA"), or drop a pin directly on the
  map — either way the exact coordinates travel with the request.
- **Real fuel stations**: each 1,000-mile fueling deadline is snapped to an
  actual gas station along the route (OpenStreetMap data), reachable before
  the deadline and within ~2.5 mi of the route. The next deadline then
  chains off the *actual* fueling mile — if the station sits at mile 987,
  the next stop is due by mile 1,987. When no station can be verified, the
  stop falls back to the theoretical mile and is labeled as unverified.

![RoadLog screenshot](docs/screenshot.png)

## Stack

- **Backend**: Django + Django REST Framework (stateless), OpenRouteService
  for geocoding/autocomplete/truck routing, Overpass (OpenStreetMap) for
  real fuel-station lookup.
- **HOS engine**: a pure-Python planner (`backend/hos/`) with no Django or
  network dependencies — the core of the project.
- **Frontend**: React + TypeScript + Vite + Tailwind, Leaflet for the map,
  and the ELD log sheets drawn as SVG.

```
frontend (React/TS)            backend (Django)                external
┌──────────────────┐  POST     ┌──────────────────────┐
│ TripForm         │ ────────▶ │ /api/trips/          │  geocode ×3
│ RouteMap         │           │  trips/services/     │ ───────────▶ ORS
│ LogSheet (SVG)   │ ◀──────── │  hos.plan_trip()     │  route  ×2
└──────────────────┘  JSON     └──────────────────────┘
                                       map tiles ──▶ OpenStreetMap (no key)
```

## How the planner works

The planner reduces the trip to a timeline problem: drive toward the next
waypoint (pickup → fuel every 1,000 mi → drop-off) until the **first** of
five limits hits, insert the corresponding stop, repeat:

| Limit                          | Stop inserted    | Resets                    |
|--------------------------------|------------------|---------------------------|
| 70 h/8 day cycle exhausted     | 34 h restart     | everything                |
| 11 h driving or 14 h window    | 10 h rest        | daily clocks              |
| 8 h driving since last pause   | 30 min break     | break clock               |
| waypoint reached               | 1 h service / 30 min fuel | break clock      |

The output is a single list of duty-status segments; the map stops and the
daily log sheets are both projections of that same timeline, so they can
never disagree. Full spec: [docs/planner-logic.md](docs/planner-logic.md).

### Documented decisions

- **The 70 h cycle only prohibits *driving*** (FMCSA guide p. 10): on-duty
  work like the final drop-off legally executes above 70 h, so no restart is
  wasted on it. The same driving-only logic applies to the 14 h window.
- **No rolling 8-day recovery**: the input is a single `cycle_used` number
  with no per-day history, so recovered hours cannot be computed. The
  conservative reading (recover only via 34 h restart) never produces an
  illegal plan.
- **Restart placement via one-step lookahead**: when a restart is
  unavoidable, the planner simulates both branches (restart now vs. later)
  and picks the earlier finish — avoiding a 10 h rest paid right before a
  34 h restart.
- **Fixed-offset timezone model**: aware start datetimes are normalized to
  the offset in effect at departure, so every duration is physically exact;
  DST transitions mid-trip are not modeled.

## How correctness was verified

The planner's accuracy is the heart of the assessment, so it is tested in
layers (`backend/tests/`):

1. **An independent auditor** (`hos/validate.py`) re-implements the FMCSA
   rules a second way — walking the output like an ELD inspector — and also
   re-derives the daily logs and stops from the segments, requiring
   equality. A bug must exist in two different implementations to slip by.
2. **20 mutation tests** prove the auditor isn't vacuous: hand-crafted
   illegal plans (missing break, driving past the window, a restart 0.3 s
   short, tampered logs...) must each be rejected *for the correct rule*.
3. **Hand-computed scenarios** pin exact expected duty sequences, including
   the regulatory edge cases (driving until exactly 11.0/14.0/70.0 h is
   legal; exactly 8.0 h without a break is legal).
4. **An edge grid plus randomized fuzz** (10,000+ trips in extended runs)
   validates every plan against the auditor.

## Running locally

Backend (Python 3.12):

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env            # add your ORS_API_KEY (free at openrouteservice.org)
.venv/bin/python manage.py runserver
```

Frontend (Node 20+):

```bash
cd frontend
npm install
npm run dev                     # Vite proxies /api to localhost:8000
```

Tests:

```bash
cd backend && .venv/bin/pytest  # 134 tests
```

## Deployment

- **Backend** — Render free tier via [render.yaml](render.yaml). Set
  `ORS_API_KEY` and `CORS_ORIGINS` in the dashboard. Note: the free
  instance sleeps after 15 min idle; the first request may take ~40 s.
- **Frontend** — Vercel, root directory `frontend/`, with `VITE_API_URL`
  pointing at the Render service.

## Assumptions (from the assessment brief)

Property-carrying driver, 70 hrs/8 days, no adverse driving conditions;
fueling at least once every 1,000 miles (30 min, on duty); 1 hour on duty
for pickup and drop-off; the driver starts the trip fresh after 10+ hours
off duty.
