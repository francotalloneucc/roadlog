"""Stateless API: geocoding helpers plus the one POST that turns trip
inputs into a full HOS plan."""
import logging
from datetime import datetime, timezone

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from hos.planner import plan_trip
from .serializers import (
    AutocompleteQuerySerializer,
    ReverseQuerySerializer,
    TripRequestSerializer,
)
from .services import routing
from .services.fuel_stations import resolve_fuel_stops
from .services.geometry import cumulative_miles, locate_stops

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344


class HealthView(APIView):
    def get(self, request):
        return Response({"status": "ok"})


def _routing_error_response(exc):
    if isinstance(exc, (routing.LocationNotFound, routing.UnroutablePoint)):
        return Response(
            {"error": str(exc), "field": "location"},
            status=status.HTTP_400_BAD_REQUEST,
        )
    logger.error("Routing failure: %s", exc)
    return Response(
        {"error": "The routing service is unavailable right now. "
                  "Please try again in a moment."},
        status=status.HTTP_502_BAD_GATEWAY,
    )


class AutocompleteView(APIView):
    """GET /api/geocode/autocomplete/?q=chic — typeahead suggestions."""

    def get(self, request):
        serializer = AutocompleteQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            matches = routing.autocomplete(serializer.validated_data["q"])
        except routing.RoutingUnavailable as exc:
            return _routing_error_response(exc)
        return Response({
            "results": [
                {"label": m.label, "coords": [m.lat, m.lng]} for m in matches
            ]
        })


class ReverseGeocodeView(APIView):
    """GET /api/geocode/reverse/?lat=..&lng=.. — label for a map-picked pin."""

    def get(self, request):
        serializer = ReverseQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        q = serializer.validated_data
        try:
            loc = routing.reverse_geocode(q["lat"], q["lng"])
        except routing.RoutingUnavailable as exc:
            return _routing_error_response(exc)
        return Response({"label": loc.label, "coords": [loc.lat, loc.lng]})


class TripPlanView(APIView):
    """POST /api/trips/ — geocode (unless exact coords are given), route,
    resolve fuel stops to real stations, plan HOS, and return everything the
    frontend needs to draw the map and the daily log sheets."""

    def post(self, request):
        serializer = TripRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        def resolve(text_key, coords_key):
            coords = data.get(coords_key)
            if coords:
                return routing.GeocodedLocation(
                    lat=coords[0], lng=coords[1], label=data[text_key].strip()
                )
            return routing.geocode(data[text_key])

        try:
            current = resolve("current_location", "current_coords")
            pickup = resolve("pickup_location", "pickup_coords")
            dropoff = resolve("dropoff_location", "dropoff_coords")

            same_start = (abs(current.lat - pickup.lat) < 1e-6
                          and abs(current.lng - pickup.lng) < 1e-6)
            leg1 = None if same_start else routing.directions(current, pickup)
            leg2 = routing.directions(pickup, dropoff)
        except routing.RoutingError as exc:
            return _routing_error_response(exc)

        geometry = (leg1.geometry if leg1 else []) + leg2.geometry
        total_miles = (leg1.distance_miles if leg1 else 0.0) + leg2.distance_miles
        cumulative = cumulative_miles(geometry)
        # Snap fuel deadlines to real stations BEFORE planning: the 1000 mi
        # rule chains off the actual fueling mile. Haversine miles along the
        # geometry differ slightly from ORS's road miles, so scale to the
        # planner's mile axis.
        scale = total_miles / cumulative[-1] if cumulative[-1] > 0 else 1.0
        scaled = [m * scale for m in cumulative]
        fuel_stops = resolve_fuel_stops(geometry, scaled, total_miles)

        start = data.get("start_time") or datetime.now(timezone.utc)
        try:
            plan = plan_trip(
                leg1_miles=leg1.distance_miles if leg1 else 0.0,
                leg1_hours=leg1.duration_hours if leg1 else 0.0,
                leg2_miles=leg2.distance_miles,
                leg2_hours=leg2.duration_hours,
                cycle_used_hours=data["current_cycle_used"],
                start=start,
                fuel_miles=[f["mile"] for f in fuel_stops] or None,
            )
        except ValueError as exc:
            # e.g. implied speed outside sane bounds, trip too long
            return Response({"error": str(exc)},
                            status=status.HTTP_400_BAD_REQUEST)

        plan_dict = plan.to_dict()
        plan_dict["stops"] = locate_stops(plan_dict["stops"], geometry)
        stations = [f["station"] for f in fuel_stops]
        for stop in plan_dict["stops"]:
            if stop["kind"] != "fuel":
                continue
            station = stations.pop(0) if stations else None
            stop["station"] = (
                {k: station[k] for k in ("name", "coords",
                                         "distance_from_route_miles",
                                         "brand", "opening_hours", "diesel")}
                if station else None
            )
            if station:
                # pin on the real station; keep the on-route point so the
                # frontend can draw the short detour spur off the highway
                stop["route_point"] = stop["coords"]
                stop["coords"] = station["coords"]

        return Response({
            "route": {
                "geometry": geometry,
                "distance_miles": round(plan.total_miles, 1),
                "duration_hours": round(plan.total_miles / plan.speed_mph, 2),
                "locations": {
                    "current": {"label": current.label,
                                "coords": [current.lat, current.lng]},
                    "pickup": {"label": pickup.label,
                               "coords": [pickup.lat, pickup.lng]},
                    "dropoff": {"label": dropoff.label,
                                "coords": [dropoff.lat, dropoff.lng]},
                },
            },
            "plan": plan_dict,
        })
