"""Fuel-station resolution — Overpass mocked, no network."""
import pytest
import responses

from trips.services.fuel_stations import find_stations_along, resolve_fuel_stops
from trips.services.geometry import cumulative_miles

OVERPASS = "https://overpass-api.de/api/interpreter"
FALLBACK = "https://overpass.private.coffee/api/interpreter"


@pytest.fixture(autouse=True)
def overpass_settings(settings):
    settings.OVERPASS_URLS = [OVERPASS, FALLBACK]
    settings.OVERPASS_TIMEOUT_SECONDS = 5
    settings.FUEL_SEARCH_WINDOW_MILES = 25
    settings.FUEL_MAX_DETOUR_METERS = 4000


def straight_route(total_miles, points=800):
    """North-going polyline calibrated so cumulative miles ≈ total_miles."""
    lat0 = 35.0
    deg = total_miles / 69.09  # ~69.09 mi per degree of latitude
    line = [[lat0 + deg * i / (points - 1), -100.0] for i in range(points)]
    cum = cumulative_miles(line)
    scale = total_miles / cum[-1]
    return line, [m * scale for m in cum]


def station_at(line, cum, mile, name, off_lng=0.0):
    """Overpass element for a station at ~`mile` along the route."""
    idx = min(range(len(cum)), key=lambda i: abs(cum[i] - mile))
    return {
        "type": "node",
        "lat": line[idx][0],
        "lon": line[idx][1] + off_lng,
        "tags": {"name": name},
    }


def overpass_json(elements):
    return {"elements": elements}


@responses.activate
def test_picks_latest_reachable_station():
    line, cum = straight_route(1200)
    responses.post(OVERPASS, json=overpass_json([
        station_at(line, cum, 981, "Early Stop"),
        station_at(line, cum, 993, "Closest To Deadline"),
        station_at(line, cum, 1005, "Past Deadline"),  # unreachable: > 1000
    ]))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert len(resolved) == 1
    assert resolved[0]["station"]["name"] == "Closest To Deadline"
    assert resolved[0]["mile"] <= 1000 + 1e-6
    assert abs(resolved[0]["mile"] - 993) < 3


@responses.activate
def test_deadlines_chain_from_actual_station_mile():
    # station near 980 -> next deadline is 1980, NOT 2000
    line, cum = straight_route(2100)
    responses.post(OVERPASS, json=overpass_json([
        station_at(line, cum, 980, "First"),
    ]))
    responses.post(OVERPASS, json=overpass_json([
        station_at(line, cum, 1975, "Second"),
    ]))
    resolved = resolve_fuel_stops(line, cum, 2100)
    assert [r["station"]["name"] for r in resolved] == ["First", "Second"]
    m1, m2 = resolved[0]["mile"], resolved[1]["mile"]
    assert m2 - m1 <= 1000 + 1e-6
    # and the second window ended at m1+1000, so the station is within it
    assert m2 <= m1 + 1000 + 1e-6


@responses.activate
def test_no_station_falls_back_to_deadline():
    line, cum = straight_route(1200)
    responses.post(OVERPASS, json=overpass_json([]))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert resolved == [{"mile": 1000.0, "station": None}]


@responses.activate
def test_overpass_down_falls_back_silently(monkeypatch):
    monkeypatch.setattr("trips.services.fuel_stations.time.sleep", lambda s: None)
    line, cum = straight_route(1200)
    # both mirrors fail on both retry rounds
    for _ in range(2):
        responses.post(OVERPASS, status=504)
        responses.post(FALLBACK, body=responses.ConnectionError("down"))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert resolved == [{"mile": 1000.0, "station": None}]
    assert len(responses.calls) == 4


@responses.activate
def test_second_round_rescues_transient_rate_limit(monkeypatch):
    slept = []
    monkeypatch.setattr("trips.services.fuel_stations.time.sleep", slept.append)
    line, cum = straight_route(1200)
    # round 1: both mirrors rate-limited; round 2: primary recovers
    responses.post(OVERPASS, status=429)
    responses.post(FALLBACK, status=429)
    responses.post(OVERPASS, json=overpass_json([
        station_at(line, cum, 990, "Second Chance Fuel"),
    ]))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert resolved[0]["station"]["name"] == "Second Chance Fuel"
    assert slept == [1.5]


@responses.activate
def test_mirror_used_when_primary_fails():
    line, cum = straight_route(1200)
    responses.post(OVERPASS, status=429)
    responses.post(FALLBACK, json=overpass_json([
        station_at(line, cum, 990, "Mirror Station"),
    ]))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert resolved[0]["station"]["name"] == "Mirror Station"


@responses.activate
def test_way_elements_use_center_and_brand_fallback():
    line, cum = straight_route(1200)
    idx = min(range(len(cum)), key=lambda i: abs(cum[i] - 995))
    responses.post(OVERPASS, json=overpass_json([
        {"type": "way",
         "center": {"lat": line[idx][0], "lon": line[idx][1]},
         "tags": {"brand": "Pilot"}},
    ]))
    stations = find_stations_along(line, cum, 975, 1000)
    assert stations[0]["name"] == "Pilot"
    assert abs(stations[0]["mile"] - 995) < 3


@responses.activate
def test_osm_detail_tags_extracted():
    line, cum = straight_route(1200)
    st = station_at(line, cum, 990, "Love's Travel Stop")
    st["tags"].update({
        "brand": "Love's",
        "opening_hours": "24/7",
        "fuel:diesel": "yes",
    })
    bare = station_at(line, cum, 985, "No Extras")
    responses.post(OVERPASS, json=overpass_json([st, bare]))
    stations = {s["name"]: s for s in find_stations_along(line, cum, 940, 1000)}
    rich = stations["Love's Travel Stop"]
    assert rich["brand"] == "Love's"
    assert rich["opening_hours"] == "24/7"
    assert rich["diesel"] is True
    plain = stations["No Extras"]
    assert plain["brand"] is None
    assert plain["opening_hours"] is None
    assert plain["diesel"] is None


@responses.activate
def test_named_station_preferred_within_cluster():
    # several stations at the same exit: the unnamed node is nearest the
    # deadline by a hair, but the named truck stop should win the cluster
    line, cum = straight_route(1200)
    unnamed = station_at(line, cum, 993.4, "ignored")
    unnamed["tags"] = {}  # no name, no brand -> generic "Fuel station"
    responses.post(OVERPASS, json=overpass_json([
        unnamed,
        station_at(line, cum, 992.8, "Love's Travel Stop"),
        station_at(line, cum, 950, "Too Early"),
    ]))
    resolved = resolve_fuel_stops(line, cum, 1200)
    assert resolved[0]["station"]["name"] == "Love's Travel Stop"


@responses.activate
def test_short_trip_needs_no_stations():
    line, cum = straight_route(900)
    resolved = resolve_fuel_stops(line, cum, 900)
    assert resolved == []
    assert len(responses.calls) == 0  # no Overpass traffic at all
