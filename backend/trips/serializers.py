from rest_framework import serializers

from hos.planner import CYCLE_MAX


class WallClockDateTimeField(serializers.DateTimeField):
    """Preserves the client's UTC offset.

    DRF converts datetimes to the server timezone (UTC) by default — same
    instant, different wall clock. The log sheets must run on the wall
    clock of whoever plans the trip, so aware values are kept as sent.
    """

    def enforce_timezone(self, value):
        if value.tzinfo is not None:
            return value
        return super().enforce_timezone(value)


class CoordsField(serializers.ListField):
    """A [lat, lng] pair, as produced by autocomplete picks or map pins."""

    child = serializers.FloatField()

    def __init__(self, **kwargs):
        kwargs.setdefault("min_length", 2)
        kwargs.setdefault("max_length", 2)
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_null", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        values = super().to_internal_value(data)
        if len(values) != 2:
            raise serializers.ValidationError(
                "Coordinates must be a [lat, lng] pair."
            )
        lat, lng = values
        if not -90 <= lat <= 90 or not -180 <= lng <= 180:
            raise serializers.ValidationError(
                "Coordinates must be a valid [lat, lng] pair."
            )
        return [lat, lng]


class TripRequestSerializer(serializers.Serializer):
    current_location = serializers.CharField(max_length=200)
    pickup_location = serializers.CharField(max_length=200)
    dropoff_location = serializers.CharField(max_length=200)
    current_cycle_used = serializers.FloatField(min_value=0, max_value=CYCLE_MAX)
    # Optional: defaults to "now" (UTC) when omitted. The frontend always
    # sends the user's local time with its offset, preserved as-is.
    start_time = WallClockDateTimeField(required=False)
    # Optional exact coordinates (from an autocomplete pick or a map pin).
    # When present, that location is NOT re-geocoded — the ambiguity is gone.
    current_coords = CoordsField()
    pickup_coords = CoordsField()
    dropoff_coords = CoordsField()

    def validate(self, data):
        pickup = data["pickup_location"].strip().lower()
        dropoff = data["dropoff_location"].strip().lower()
        if pickup == dropoff and not (
            data.get("pickup_coords") or data.get("dropoff_coords")
        ):
            raise serializers.ValidationError(
                "Pickup and drop-off locations must be different."
            )
        if (
            data.get("pickup_coords")
            and data.get("dropoff_coords")
            and data["pickup_coords"] == data["dropoff_coords"]
        ):
            raise serializers.ValidationError(
                "Pickup and drop-off locations must be different."
            )
        return data


class AutocompleteQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=200)


class ReverseQuerySerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)
