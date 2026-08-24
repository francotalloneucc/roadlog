"""Stop placement on the route polyline."""
from trips.services.geometry import (
    cumulative_miles,
    locate_stops,
    point_at_fraction,
)

# A straight north-going polyline: 1 degree of latitude ~ 69.09 mi,
# with unevenly spaced vertices to exercise the interpolation.
LINE = [[40.0, -100.0], [40.2, -100.0], [41.0, -100.0], [42.0, -100.0]]


def test_cumulative_is_monotonic():
    acc = cumulative_miles(LINE)
    assert acc[0] == 0.0
    assert all(b > a for a, b in zip(acc, acc[1:]))


def test_endpoints():
    acc = cumulative_miles(LINE)
    assert point_at_fraction(LINE, acc, 0.0) == [40.0, -100.0]
    assert point_at_fraction(LINE, acc, 1.0) == [42.0, -100.0]


def test_halfway_lands_mid_route():
    acc = cumulative_miles(LINE)
    lat, lng = point_at_fraction(LINE, acc, 0.5)
    assert abs(lat - 41.0) < 0.01     # midpoint of a 2-degree line
    assert lng == -100.0


def test_fraction_clamped():
    acc = cumulative_miles(LINE)
    assert point_at_fraction(LINE, acc, -0.5) == [40.0, -100.0]
    assert point_at_fraction(LINE, acc, 1.5) == [42.0, -100.0]


def test_locate_stops_preserves_fields_and_adds_coords():
    stops = [{"kind": "fuel", "route_fraction": 0.25},
             {"kind": "dropoff", "route_fraction": 1.0}]
    located = locate_stops(stops, LINE)
    assert located[0]["kind"] == "fuel"
    assert len(located[0]["coords"]) == 2
    assert located[1]["coords"] == [42.0, -100.0]
    # fractions must map monotonically onto the line
    assert located[0]["coords"][0] < located[1]["coords"][0]


def test_degenerate_polyline():
    line = [[40.0, -100.0], [40.0, -100.0]]
    acc = cumulative_miles(line)
    assert point_at_fraction(line, acc, 0.7) == [40.0, -100.0]
