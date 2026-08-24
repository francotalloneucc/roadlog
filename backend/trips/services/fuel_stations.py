"""Resolve planned fuel stops to real gas stations along the route.

Data source: the Overpass API (OpenStreetMap), querying `amenity=fuel`
POIs along a corridor of the route.

The 1,000-mile rule chains off the ACTUAL fueling mile: if a station sits
at mile 987, the next deadline is 1,987. Stations are therefore resolved
first, deadline by deadline, and the planner receives the explicit miles.
Any failure (Overpass down, nothing found) falls back to the theoretical
deadline mile with `station: None`, keeping the plan legal either way.
"""
from __future__ import annotations

import logging
import time

import requests
from django.conf import settings

from .geometry import nearest_vertex_mile

logger = logging.getLogger(__name__)

QUERY_TEMPLATE = (
    "[out:json][timeout:{timeout}];"
    "nwr[amenity=fuel](around:{radius_m},{points});"
    "out center {limit};"
)
MAX_CORRIDOR_POINTS = 40
STATION_LIMIT = 60
# OSM usage policy asks clients to identify themselves; Overpass's frontend
# also rejects the default python-requests agent with 406.
HEADERS = {"User-Agent": "RoadLog-HOS-Planner/1.0 (trip planning assessment)"}


def _corridor_points(polyline, cumulative, start_mile, end_mile):
    """Route vertices between two miles, thinned to MAX_CORRIDOR_POINTS.

    With sparse geometries the window may contain fewer than 2 vertices;
    fall back to the pair of vertices bracketing the window so there is
    always a segment to search around.
    """
    pts = [p for p, mile in zip(polyline, cumulative)
           if start_mile <= mile <= end_mile]
    if len(pts) < 2:
        i0 = max((i for i, m in enumerate(cumulative) if m <= start_mile),
                 default=0)
        i1 = min((i for i, m in enumerate(cumulative) if m >= end_mile),
                 default=len(polyline) - 1)
        pts = polyline[i0:i1 + 1]
    if len(pts) > MAX_CORRIDOR_POINTS:
        step = len(pts) / MAX_CORRIDOR_POINTS
        pts = [pts[int(i * step)] for i in range(MAX_CORRIDOR_POINTS)]
    return pts


def find_stations_along(polyline, cumulative, start_mile, end_mile):
    """Fuel stations within the detour buffer of the route corridor between
    two miles. Returns [{name, coords, mile, distance_from_route_miles}],
    or [] on any failure (logged, never raised)."""
    pts = _corridor_points(polyline, cumulative, start_mile, end_mile)
    if len(pts) < 2:
        return []
    query = QUERY_TEMPLATE.format(
        timeout=int(settings.OVERPASS_TIMEOUT_SECONDS),
        radius_m=int(settings.FUEL_MAX_DETOUR_METERS),
        points=",".join(f"{lat:.5f},{lng:.5f}" for lat, lng in pts),
        limit=STATION_LIMIT,
    )
    # two rounds over the mirror list: public Overpass instances rate-limit
    # in short bursts, so a brief pause often rescues the second attempt
    for attempt in range(2):
        for url in settings.OVERPASS_URLS:
            try:
                resp = requests.post(
                    url, data={"data": query}, headers=HEADERS,
                    timeout=settings.OVERPASS_TIMEOUT_SECONDS + 5,
                )
                if resp.status_code != 200:
                    logger.warning("Overpass %s returned %s", url, resp.status_code)
                    continue
                elements = resp.json().get("elements", [])
                return _parse_stations(elements, polyline, cumulative)
            except (requests.RequestException, ValueError) as exc:
                logger.warning("Overpass %s failed: %s", url, exc)
        if attempt == 0:
            time.sleep(1.5)
    return []


def _parse_stations(elements, polyline, cumulative):
    stations = []
    for el in elements:
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lng = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lng is None:
            continue
        tags = el.get("tags", {})
        name = tags.get("name") or tags.get("brand") or "Fuel station"
        mile, dist = nearest_vertex_mile(polyline, cumulative, (lat, lng))
        diesel = tags.get("fuel:diesel") or tags.get("fuel:HGV_diesel")
        stations.append({
            "name": name,
            "coords": [lat, lng],
            "mile": mile,
            "distance_from_route_miles": round(dist, 2),
            # extra OSM detail for the popup (all optional in the data)
            "brand": tags.get("brand"),
            "opening_hours": tags.get("opening_hours"),
            "diesel": diesel == "yes" if diesel is not None else None,
        })
    return stations


def resolve_fuel_stops(polyline, cumulative, total_miles):
    """Chain fueling deadlines, snapping each stop to a real station.

    Returns a list of {"mile": float, "station": dict | None} in route
    order. `station` is None when nothing suitable was found (the mile then
    falls back to the theoretical deadline — plan stays legal either way).
    """
    from hos.planner import FUEL_EVERY  # single source for the 1000 mi rule

    resolved = []
    last_fuel = 0.0
    while total_miles - last_fuel > FUEL_EVERY + 1e-9:
        deadline = last_fuel + FUEL_EVERY
        window_start = max(last_fuel, deadline - settings.FUEL_SEARCH_WINDOW_MILES)
        candidates = [
            s for s in find_stations_along(polyline, cumulative,
                                           window_start, deadline)
            # must be reachable with the miles we have left ("<= deadline")
            # and past the previous stop
            if window_start - 1e-6 <= s["mile"] <= deadline + 1e-6
        ]
        if candidates:
            # latest reachable station = fewest stops later; among the
            # stations clustered around that mile (same exit/town), prefer
            # one with a real name, then the smallest detour
            top_mile = max(s["mile"] for s in candidates)
            cluster = [s for s in candidates if top_mile - s["mile"] <= 1.5]
            best = min(
                cluster,
                key=lambda s: (s["name"] == "Fuel station",
                               s["distance_from_route_miles"]),
            )
            resolved.append({"mile": min(best["mile"], deadline), "station": best})
            last_fuel = min(best["mile"], deadline)
        else:
            resolved.append({"mile": deadline, "station": None})
            last_fuel = deadline
    return resolved
