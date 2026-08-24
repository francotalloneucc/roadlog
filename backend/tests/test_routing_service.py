"""ORS client tests — all HTTP mocked with `responses`, no network."""
import pytest
import responses

from trips.services import routing

ORS = "https://api.openrouteservice.org"


@pytest.fixture(autouse=True)
def ors_key(settings):
    settings.ORS_API_KEY = "test-key"
    settings.ORS_BASE_URL = ORS


def geocode_payload(lat, lng, label):
    return {"features": [{
        "geometry": {"coordinates": [lng, lat]},
        "properties": {"label": label},
    }]}


def directions_payload(meters, seconds, coords):
    return {"features": [{
        "properties": {"summary": {"distance": meters, "duration": seconds}},
        "geometry": {"coordinates": coords},  # [[lng, lat], ...]
    }]}


@responses.activate
def test_geocode_success():
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_payload(41.88, -87.63, "Chicago, IL, USA"))
    loc = routing.geocode("Chicago, IL")
    assert loc.label == "Chicago, IL, USA"
    assert abs(loc.lat - 41.88) < 1e-9
    assert abs(loc.lng - -87.63) < 1e-9
    assert responses.calls[0].request.headers["Authorization"] == "test-key"


@responses.activate
def test_geocode_retries_without_country_filter():
    responses.get(f"{ORS}/geocode/search", json={"features": []})
    responses.get(f"{ORS}/geocode/search",
                  json=geocode_payload(19.43, -99.13, "Mexico City"))
    loc = routing.geocode("Mexico City")
    assert loc.label == "Mexico City"
    assert len(responses.calls) == 2


@responses.activate
def test_geocode_not_found():
    responses.get(f"{ORS}/geocode/search", json={"features": []})
    responses.get(f"{ORS}/geocode/search", json={"features": []})
    with pytest.raises(routing.LocationNotFound):
        routing.geocode("xyzzy nowhere")


@responses.activate
def test_autocomplete_returns_matches():
    responses.get(f"{ORS}/geocode/autocomplete", json={"features": [
        {"geometry": {"coordinates": [-87.63, 41.88]},
         "properties": {"label": "Chicago, IL, USA"}},
        {"geometry": {"coordinates": [-105.27, 40.01]},
         "properties": {"label": "Chicago Creek, CO, USA"}},
    ]})
    matches = routing.autocomplete("chic")
    assert [m.label for m in matches] == ["Chicago, IL, USA", "Chicago Creek, CO, USA"]
    assert abs(matches[0].lat - 41.88) < 1e-9


@responses.activate
def test_autocomplete_empty_retries_without_country_then_returns_empty():
    responses.get(f"{ORS}/geocode/autocomplete", json={"features": []})
    responses.get(f"{ORS}/geocode/autocomplete", json={"features": []})
    assert routing.autocomplete("zzzz") == []
    assert len(responses.calls) == 2


@responses.activate
def test_reverse_geocode_label():
    responses.get(f"{ORS}/geocode/reverse", json={"features": [
        {"geometry": {"coordinates": [-87.63, 41.88]},
         "properties": {"label": "W Adams St, Chicago, IL"}},
    ]})
    loc = routing.reverse_geocode(41.88, -87.63)
    assert loc.label == "W Adams St, Chicago, IL"
    assert loc.lat == 41.88 and loc.lng == -87.63  # pin point, not snapped


@responses.activate
def test_reverse_geocode_empty_falls_back_to_coords():
    responses.get(f"{ORS}/geocode/reverse", json={"features": []})
    loc = routing.reverse_geocode(44.1234567, -100.9876543)
    assert loc.label == "44.1235, -100.9877"


@responses.activate
def test_directions_success_converts_units():
    responses.post(
        f"{ORS}/v2/directions/driving-hgv/geojson",
        json=directions_payload(160934.4, 7200, [[-87.6, 41.9], [-86.2, 41.7]]),
    )
    leg = routing.directions(
        routing.GeocodedLocation(41.9, -87.6, "A"),
        routing.GeocodedLocation(41.7, -86.2, "B"),
    )
    assert abs(leg.distance_miles - 100.0) < 1e-6
    assert abs(leg.duration_hours - 2.0) < 1e-9
    assert leg.geometry == [[41.9, -87.6], [41.7, -86.2]]  # lat/lng order


@responses.activate
def test_directions_falls_back_to_car_profile():
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson",
                   json={"error": "profile not available"}, status=404)
    responses.post(
        f"{ORS}/v2/directions/driving-car/geojson",
        json=directions_payload(80467.2, 3600, [[-87.6, 41.9], [-86.9, 41.8]]),
    )
    leg = routing.directions(
        routing.GeocodedLocation(41.9, -87.6, "A"),
        routing.GeocodedLocation(41.8, -86.9, "B"),
    )
    assert abs(leg.distance_miles - 50.0) < 1e-6


@responses.activate
def test_directions_requests_unlimited_snapping():
    # map pins can fall far from a road: radiuses -1 = snap without limit
    responses.post(
        f"{ORS}/v2/directions/driving-hgv/geojson",
        json=directions_payload(160934.4, 7200, [[-87.6, 41.9], [-86.2, 41.7]]),
    )
    routing.directions(
        routing.GeocodedLocation(41.9, -87.6, "A"),
        routing.GeocodedLocation(41.7, -86.2, "B"),
    )
    import json as _json
    body = _json.loads(responses.calls[0].request.body)
    assert body["radiuses"] == [-1, -1]


@responses.activate
def test_unroutable_point_raises_typed_error():
    err = {"error": {"code": 2010,
                     "message": "Could not find routable point within a radius"}}
    responses.post(f"{ORS}/v2/directions/driving-hgv/geojson", json=err, status=404)
    responses.post(f"{ORS}/v2/directions/driving-car/geojson", json=err, status=404)
    with pytest.raises(routing.UnroutablePoint):
        routing.directions(
            routing.GeocodedLocation(38.99, -97.03, "pin"),
            routing.GeocodedLocation(37.0, -83.58, "pin"),
        )


@responses.activate
def test_bad_api_key():
    responses.get(f"{ORS}/geocode/search", json={"error": "forbidden"}, status=403)
    with pytest.raises(routing.RoutingUnavailable):
        routing.geocode("Chicago")


def test_missing_api_key(settings):
    settings.ORS_API_KEY = ""
    with pytest.raises(routing.RoutingUnavailable):
        routing.geocode("Chicago")


@responses.activate
def test_network_error():
    responses.get(f"{ORS}/geocode/search",
                  body=responses.ConnectionError("boom"))
    with pytest.raises(routing.RoutingUnavailable):
        routing.geocode("Chicago")
