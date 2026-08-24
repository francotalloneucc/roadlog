"""OpenRouteService client: geocoding and truck routing.

All external calls happen server-side so the API key never reaches the
browser. Errors are mapped to typed exceptions the view translates into
clear HTTP responses.
"""
from __future__ import annotations

from dataclasses import dataclass

import requests
from django.conf import settings

METERS_PER_MILE = 1609.344

# Routing profile: driving-hgv is ORS's heavy-goods-vehicle profile.
PROFILE = "driving-hgv"


class RoutingError(Exception):
    """Base class for routing-layer failures."""


class LocationNotFound(RoutingError):
    """Geocoding returned no results for the given text."""

    def __init__(self, query):
        self.query = query
        super().__init__(f"Could not find a location matching '{query}'")


class RoutingUnavailable(RoutingError):
    """ORS is unreachable, misconfigured, or returned an unexpected error."""


class UnroutablePoint(RoutingError):
    """No drivable road could be reached from one of the points (e.g. a map
    pin dropped in the middle of a lake or outside the road network)."""

    def __init__(self):
        super().__init__(
            "One of the locations is not reachable by road. "
            "Try moving its pin closer to a highway."
        )


@dataclass(frozen=True)
class GeocodedLocation:
    lat: float
    lng: float
    label: str


@dataclass(frozen=True)
class RouteLeg:
    distance_miles: float
    duration_hours: float
    geometry: list          # [[lat, lng], ...] polyline of the leg


def _request(method, path, **kwargs):
    if not settings.ORS_API_KEY:
        raise RoutingUnavailable("ORS_API_KEY is not configured")
    url = f"{settings.ORS_BASE_URL}{path}"
    headers = {"Authorization": settings.ORS_API_KEY}
    headers.update(kwargs.pop("headers", {}))
    try:
        resp = requests.request(
            method, url, headers=headers,
            timeout=settings.ORS_TIMEOUT_SECONDS, **kwargs,
        )
    except requests.RequestException as exc:
        raise RoutingUnavailable(f"Routing service unreachable: {exc}") from exc
    if resp.status_code in (401, 403):
        raise RoutingUnavailable("Routing service rejected the API key")
    if resp.status_code >= 400:
        raise RoutingUnavailable(
            f"Routing service error {resp.status_code}: {resp.text[:200]}"
        )
    return resp.json()


def geocode(text: str) -> GeocodedLocation:
    """Resolve a free-text location to coordinates (US-focused search)."""
    data = _request(
        "GET", "/geocode/search",
        params={"text": text, "size": 1, "boundary.country": "US"},
    )
    features = data.get("features") or []
    if not features:
        # retry without the country filter (e.g. border towns, full addresses)
        data = _request("GET", "/geocode/search", params={"text": text, "size": 1})
        features = data.get("features") or []
    if not features:
        raise LocationNotFound(text)
    feat = features[0]
    lng, lat = feat["geometry"]["coordinates"]
    label = feat.get("properties", {}).get("label", text)
    return GeocodedLocation(lat=lat, lng=lng, label=label)


def autocomplete(text: str) -> list:
    """Top matches for a partial location query, for the typeahead dropdown.

    An empty list is a valid result (the user simply sees no suggestions).
    """
    data = _request(
        "GET", "/geocode/autocomplete",
        params={"text": text, "size": 5, "boundary.country": "US"},
    )
    features = data.get("features") or []
    if not features:
        data = _request("GET", "/geocode/autocomplete",
                        params={"text": text, "size": 5})
        features = data.get("features") or []
    results = []
    for feat in features:
        lng, lat = feat["geometry"]["coordinates"]
        label = feat.get("properties", {}).get("label", text)
        results.append(GeocodedLocation(lat=lat, lng=lng, label=label))
    return results


def reverse_geocode(lat: float, lng: float) -> GeocodedLocation:
    """Human-readable label for a map-picked point. Never fails on empty
    results — falls back to formatted coordinates."""
    data = _request(
        "GET", "/geocode/reverse",
        params={"point.lat": lat, "point.lon": lng, "size": 1},
    )
    features = data.get("features") or []
    if features:
        label = features[0].get("properties", {}).get("label")
        if label:
            return GeocodedLocation(lat=lat, lng=lng, label=label)
    return GeocodedLocation(lat=lat, lng=lng, label=f"{lat:.4f}, {lng:.4f}")


def directions(origin: GeocodedLocation, dest: GeocodedLocation) -> RouteLeg:
    """Truck route between two points; falls back to driving-car if the HGV
    profile is unavailable on the account."""
    body = {
        "coordinates": [[origin.lng, origin.lat], [dest.lng, dest.lat]],
        # map-picked pins can sit far from a road (ORS default snapping is
        # only 350 m): -1 = snap to the nearest routable road, unlimited
        "radiuses": [-1, -1],
        # GeoJSON output includes the route geometry decoded
    }
    try:
        data = _request(
            "POST", f"/v2/directions/{PROFILE}/geojson", json=body,
        )
    except RoutingUnavailable:
        try:
            data = _request(
                "POST", "/v2/directions/driving-car/geojson", json=body,
            )
        except RoutingUnavailable as exc:
            # ORS error 2010: no routable point near a coordinate
            if '"code":2010' in str(exc).replace(" ", ""):
                raise UnroutablePoint() from exc
            raise
    features = data.get("features") or []
    if not features:
        raise RoutingUnavailable("Routing service returned no route")
    feat = features[0]
    summary = feat["properties"]["summary"]
    coords = feat["geometry"]["coordinates"]  # [[lng, lat], ...]
    if not summary.get("distance") or not summary.get("duration"):
        raise RoutingUnavailable("Route has zero distance or duration")
    return RouteLeg(
        distance_miles=summary["distance"] / METERS_PER_MILE,
        duration_hours=summary["duration"] / 3600.0,
        geometry=[[lat, lng] for lng, lat in coords],
    )
