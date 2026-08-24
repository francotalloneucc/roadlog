"""Django settings — 12-factor style: everything configurable via env vars.

The API is stateless (no models, no database writes); the default SQLite
config exists only because Django requires a DATABASES entry.
"""
import os
from pathlib import Path

import dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
dotenv.load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-key")
DEBUG = os.environ.get("DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "*").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "trips",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = []

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "UNAUTHENTICATED_USER": None,
}

# CORS: in production restrict to the deployed frontend origin(s).
_cors = os.environ.get("CORS_ORIGINS", "")
if _cors:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors.split(",") if o.strip()]
else:
    CORS_ALLOW_ALL_ORIGINS = DEBUG

# OpenRouteService
ORS_API_KEY = os.environ.get("ORS_API_KEY", "")
ORS_BASE_URL = os.environ.get("ORS_BASE_URL", "https://api.openrouteservice.org")
ORS_TIMEOUT_SECONDS = float(os.environ.get("ORS_TIMEOUT_SECONDS", "20"))

# Real fuel-station resolution (Overpass / OpenStreetMap)
OVERPASS_URLS = [
    u.strip()
    for u in os.environ.get(
        "OVERPASS_URLS",
        # mail.ru first: overpass-api.de throttles shared cloud IPs, which
        # wastes a full timeout on every hosted request before failing over
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter,"
        "https://overpass-api.de/api/interpreter,"
        "https://overpass.private.coffee/api/interpreter",
    ).split(",")
    if u.strip()
]
OVERPASS_TIMEOUT_SECONDS = float(os.environ.get("OVERPASS_TIMEOUT_SECONDS", "12"))
# How far back from each 1000 mi deadline to search for a station, and how
# far off the route a station may sit ("without deviating too much").
# 60 mi covers the sparse stretches of the rural interstates (e.g. western
# Kansas) while keeping the Overpass corridor query fast enough. Detour is
# capped at ~1 mi: interstate truck stops sit at the exits, and a wider
# buffer starts pulling in stations from neighboring towns.
FUEL_SEARCH_WINDOW_MILES = float(os.environ.get("FUEL_SEARCH_WINDOW_MILES", "60"))
FUEL_MAX_DETOUR_METERS = float(os.environ.get("FUEL_MAX_DETOUR_METERS", "1609"))
