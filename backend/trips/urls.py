from django.urls import path

from .views import AutocompleteView, HealthView, ReverseGeocodeView, TripPlanView

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("trips/", TripPlanView.as_view(), name="trip-plan"),
    path("geocode/autocomplete/", AutocompleteView.as_view(), name="autocomplete"),
    path("geocode/reverse/", ReverseGeocodeView.as_view(), name="reverse-geocode"),
]
