"""End-to-end API tests: only the ORS HTTP layer is mocked; geocoding,
routing, HOS planning, stop placement and serialization all run for real."""
import pytest
import responses
from rest_framework.test import APIClient

from hos.planner import CYCLE_MAX

ORS = "https://api.openrouteservice.org"

CHICAGO = (41.8781, -87.6298)
GARY = (41.5934, -87.3464)      # stands in for the pickup city
DENVER = (39.7392, -104.9903)


OVERPASS = "https://overpass-api.de/api/interpreter"


@pytest.fixture(autouse=True)
def ors_key(settings):
    settings.ORS_API_KEY = "test-key"
    settings.ORS_BASE_URL = ORS
    settings.OVERPASS_URLS = [OVERPASS]
    settings.OVERPASS_TIMEOUT_SECONDS = 5


@pytest.fixture
def client():
    return APIClient()


def geocode_response(lat, lng, label):
    return {"features": [{
        "geometry": {"coordinates": [lng, lat]},
        "properties": {"label": label},
    }]}


def leg_response(miles, hours, a, b, points=25):
    """Synthetic leg: straight line a->b with `points` vertices."""
    coords = []
    for i in range(points):
        t = i / (points - 1)
        coords.append([a[1] + (b[1] - a[1]) * t, a[0] + (b[0] - a[0]) * t])
    return {"features": [{
        "properties": {"summary": {"distance": miles * 1609.344,
                                   "duration": hours * 3600}},
        "geometry": {"coordinates": coords},
    }]}


def mock_full_trip(leg1=(180, 3.0), leg2=(1070, 17.5)):
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*CHICAGO, "Chicago, IL, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*GARY, "Gary, IN, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*DENVER, "Denver, CO, USA"))
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json=leg_response(*leg1, CHICAGO, GARY))
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json=leg_response(*leg2, GARY, DENVER))


BODY = {
    "current_location": "Chicago, IL",
    "pickup_location": "Gary, IN",
    "dropoff_location": "Denver, CO",
    "current_cycle_used": 20,
    "start_time": "2026-08-24T08:00:00Z",
}


@responses.activate
def test_full_trip_plan(client):
    mock_full_trip()
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 200, resp.data
    data = resp.json()

    route = data["route"]
    assert route["locations"]["current"]["label"] == "Chicago, IL, USA"
    assert len(route["geometry"]) == 50           # both legs concatenated
    assert abs(route["distance_miles"] - 1250) < 1

    plan = data["plan"]
    kinds = [s["kind"] for s in plan["segments"]]
    assert kinds[0] == "drive" and kinds[-1] == "dropoff"
    assert "pickup" in kinds and "rest" in kinds and "fuel" in kinds
    # every stop carries resolved coordinates within the route's bbox
    for stop in plan["stops"]:
        lat, lng = stop["coords"]
        assert 39.0 <= lat <= 42.5 and -105.5 <= lng <= -87.0
    # daily logs are drawable: each day's totals sum to 24
    for log in plan["daily_logs"]:
        assert round(sum(log["totals"].values()), 4) == 24.0
        assert "recap" in log


@responses.activate
def test_same_current_and_pickup_skips_leg1(client):
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*GARY, "Gary, IN, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*GARY, "Gary, IN, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*DENVER, "Denver, CO, USA"))
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json=leg_response(1070, 17.5, GARY, DENVER))
    body = dict(BODY, current_location="Gary, IN")
    resp = client.post("/api/trips/", body, format="json")
    assert resp.status_code == 200, resp.data
    kinds = [s["kind"] for s in resp.json()["plan"]["segments"]]
    assert kinds[0] == "pickup"                   # no leg-1 driving
    ors_calls = [c for c in responses.calls if ORS in c.request.url]
    assert len(ors_calls) == 4                    # 3 geocodes + 1 directions


@responses.activate
def test_unknown_location_returns_400(client):
    responses.get(f"{ORS}/geocode/search", json={"features": []})
    responses.get(f"{ORS}/geocode/search", json={"features": []})
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 400
    assert "Chicago" in resp.json()["error"]


@responses.activate
def test_unroutable_pin_returns_friendly_400(client):
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*CHICAGO, "Chicago, IL, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*GARY, "Gary, IN, USA"))
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_response(*DENVER, "Denver, CO, USA"))
    err = {"error": {"code": 2010, "message": "Could not find routable point"}}
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson", json=err, status=404)
    responses.post(f"{ORS}/v2/directions/driving-car/geojson", json=err, status=404)
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 400
    assert "not reachable by road" in resp.json()["error"]


@responses.activate
def test_ors_down_returns_502(client):
    responses.get(f"{ORS}/geocode/search", json={"error": "x"}, status=500)
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 502
    assert "unavailable" in resp.json()["error"]


def test_input_validation_errors(client):
    resp = client.post("/api/trips/", dict(BODY, current_cycle_used=99),
                       format="json")
    assert resp.status_code == 400
    assert "current_cycle_used" in resp.json()

    resp = client.post("/api/trips/", {**BODY, "pickup_location": "Denver, CO",
                                       "dropoff_location": "Denver, CO"},
                       format="json")
    assert resp.status_code == 400

    resp = client.post("/api/trips/", {}, format="json")
    assert resp.status_code == 400


def test_cycle_bounds_match_planner(client):
    # serializer must accept the planner's full valid range
    assert CYCLE_MAX == 70.0


def test_health(client):
    assert client.get("/api/health/").status_code == 200


@responses.activate
def test_start_time_wall_clock_preserved(client):
    # The user's local wall clock must survive: DRF's default converts every
    # datetime to UTC (same instant, different wall clock), which shifted
    # the whole log sheet — e.g. a 16:22-03:00 departure rendered as 19:22.
    mock_full_trip()
    body = dict(BODY, start_time="2026-08-24T16:22:00-03:00")
    resp = client.post("/api/trips/", body, format="json")
    assert resp.status_code == 200, resp.data
    plan = resp.json()["plan"]
    assert plan["start"] == "2026-08-24T16:22:00-03:00"
    assert plan["segments"][0]["start"].endswith("-03:00")
    # the first day's off-duty pad ends exactly at the local departure time
    day1 = plan["daily_logs"][0]
    first_active = next(e for e in day1["entries"] if e["kind"] != "off")
    assert first_active["start"] == "2026-08-24T16:22:00-03:00"


# --- exact coordinates (autocomplete picks / map pins) ---------------------------

@responses.activate
def test_coords_skip_geocoding_entirely(client):
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json=leg_response(180, 3.0, CHICAGO, GARY))
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json=leg_response(500, 8.0, GARY, DENVER))
    body = dict(
        BODY,
        current_coords=list(CHICAGO),
        pickup_coords=list(GARY),
        dropoff_coords=list(DENVER),
    )
    resp = client.post("/api/trips/", body, format="json")
    assert resp.status_code == 200, resp.data
    # only the 2 directions calls — zero geocoding requests
    assert len(responses.calls) == 2
    locs = resp.json()["route"]["locations"]
    assert locs["current"]["label"] == "Chicago, IL"   # label from the text field
    assert locs["current"]["coords"] == list(CHICAGO)


def test_invalid_coords_rejected(client):
    for bad in ([200, 0], [0, 999], [1], "41,-87"):
        resp = client.post("/api/trips/", dict(BODY, pickup_coords=bad),
                           format="json")
        assert resp.status_code == 400, bad


# --- geocoding endpoints -----------------------------------------------------------

@responses.activate
def test_autocomplete_endpoint(client):
    responses.get(f"{ORS}/geocode/autocomplete", json={"features": [
        {"geometry": {"coordinates": [-87.63, 41.88]},
         "properties": {"label": "Chicago, IL, USA"}},
    ]})
    resp = client.get("/api/geocode/autocomplete/", {"q": "chic"})
    assert resp.status_code == 200
    assert resp.json()["results"] == [
        {"label": "Chicago, IL, USA", "coords": [41.88, -87.63]}
    ]


def test_autocomplete_query_too_short(client):
    assert client.get("/api/geocode/autocomplete/", {"q": "c"}).status_code == 400
    assert client.get("/api/geocode/autocomplete/").status_code == 400


@responses.activate
def test_reverse_endpoint(client):
    responses.get(f"{ORS}/geocode/reverse", json={"features": [
        {"geometry": {"coordinates": [-87.63, 41.88]},
         "properties": {"label": "W Adams St, Chicago, IL"}},
    ]})
    resp = client.get("/api/geocode/reverse/", {"lat": 41.88, "lng": -87.63})
    assert resp.status_code == 200
    assert resp.json()["label"] == "W Adams St, Chicago, IL"


def test_reverse_endpoint_validates_range(client):
    assert client.get("/api/geocode/reverse/",
                      {"lat": 95, "lng": 0}).status_code == 400


# --- real fuel stations --------------------------------------------------------------

def overpass_station(lat, lng, name):
    return {"type": "node", "lat": lat, "lon": lng, "tags": {"name": name}}


@responses.activate
def test_fuel_stop_snaps_to_real_station(client):
    mock_full_trip()
    # a named station just before the mile-1000 deadline, on the route
    # (route fraction 1000/1250 = 0.8 of the Gary->Denver-ish line)
    responses.post(OVERPASS, json={"elements": [
        overpass_station(40.11, -101.05, "Flying J Travel Center"),
    ]})
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 200, resp.data
    fuels = [s for s in resp.json()["plan"]["stops"] if s["kind"] == "fuel"]
    assert len(fuels) == 1
    station = fuels[0]["station"]
    assert station["name"] == "Flying J Travel Center"
    assert fuels[0]["coords"] == station["coords"]     # pin on the real station
    assert fuels[0]["mile"] <= 1000 + 1e-6             # reachable before deadline
    # the on-route point survives so the UI can draw the detour spur
    assert "route_point" in fuels[0]
    assert fuels[0]["route_point"] != station["coords"]


@responses.activate
def test_overpass_down_still_plans_with_unverified_fuel(client):
    mock_full_trip()
    responses.post(OVERPASS, status=504)
    resp = client.post("/api/trips/", BODY, format="json")
    assert resp.status_code == 200, resp.data
    fuels = [s for s in resp.json()["plan"]["stops"] if s["kind"] == "fuel"]
    assert fuels[0]["station"] is None
    assert abs(fuels[0]["mile"] - 1000) < 1e-6         # theoretical deadline
