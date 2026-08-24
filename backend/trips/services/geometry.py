"""Geometry helpers: place planner stops onto the route polyline."""
from __future__ import annotations

import math


def _haversine_miles(a, b):
    lat1, lng1 = math.radians(a[0]), math.radians(a[1])
    lat2, lng2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlng = lat2 - lat1, lng2 - lng1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * 3958.7613 * math.asin(math.sqrt(h))


def cumulative_miles(polyline):
    """Cumulative haversine distance at each vertex of [[lat, lng], ...]."""
    acc = [0.0]
    for a, b in zip(polyline, polyline[1:]):
        acc.append(acc[-1] + _haversine_miles(a, b))
    return acc


def point_at_fraction(polyline, cumulative, fraction):
    """[lat, lng] at `fraction` (0..1) of the polyline's total length."""
    total = cumulative[-1]
    if total <= 0:
        return list(polyline[0])
    target = min(max(fraction, 0.0), 1.0) * total
    # binary search for the first vertex at/after the target distance
    lo, hi = 0, len(cumulative) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cumulative[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    if lo == 0:
        return list(polyline[0])
    d0, d1 = cumulative[lo - 1], cumulative[lo]
    if d1 <= d0:
        return list(polyline[lo])
    t = (target - d0) / (d1 - d0)
    a, b = polyline[lo - 1], polyline[lo]
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]


def nearest_vertex_mile(polyline, cumulative, point):
    """(mile along the route, distance in miles from the route) for `point`,
    using the nearest polyline vertex — accurate enough given the dense
    (~thousands of points) route geometries ORS returns."""
    best_i, best_d = 0, float("inf")
    for i, vertex in enumerate(polyline):
        d = _haversine_miles(vertex, point)
        if d < best_d:
            best_i, best_d = i, d
    return cumulative[best_i], best_d


def locate_stops(stops, polyline):
    """Return the stops enriched with [lat, lng] from their route_fraction."""
    cumulative = cumulative_miles(polyline)
    return [
        {**stop, "coords": point_at_fraction(polyline, cumulative,
                                             stop["route_fraction"])}
        for stop in stops
    ]
