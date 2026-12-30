"""Overview-dashboard business logic.

Views call this; it stays access-scoped by taking the request user and
deferring visibility to ``apps.core.access``. Keeping the logic here (not in
the view) follows the service-module convention in AGENTS.md.

The weather card uses Open-Meteo, a keyless free provider, fetched
server-side and cached so a page load does not hit the network each time
(important for intermittent Philippine rural connectivity). Only a coarse
lat/lon is ever sent off-box -- never any farm, user or account detail.
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from django.contrib.gis.db.models import Extent
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

# Fallback map centre when no farm boundary is available yet: Central Luzon,
# the platform's initial operating region.
DEFAULT_LATITUDE = 15.5
DEFAULT_LONGITUDE = 120.9

WEATHER_CACHE_SECONDS = 60 * 60  # One hour; current conditions change slowly.
WEATHER_TIMEOUT_SECONDS = 5
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

# Minimal WMO weather-code summary (Open-Meteo "weather_code").
_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    71: "Light snow",
    80: "Rain showers",
    81: "Rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Thunderstorm with hail",
}


def overview_dashboard_data(user):
    """Serialize headline portfolio totals for the Overview dashboard.

    Everything here is access-scoped: an admin sees the whole portfolio, a
    manager sees only their assigned farms and the flights covering them.
    """
    from apps.core.access import visible_farms, visible_flights
    from apps.operations.models import Operation

    farms = visible_farms(user)
    flights = visible_flights(user)

    totals = farms.aggregate(
        farm_count=Count("id", distinct=True),
        total_area=Sum("area_hectares"),
    )
    operation_count = Operation.objects.filter(farm__in=farms).count()
    total_area = totals["total_area"] or 0

    return {
        "userName": user.get_short_name() or user.get_username(),
        "isAdmin": bool(user.is_staff),
        "urls": {
            "farms": reverse("farms:list"),
            "farmMap": f"{reverse('farms:list')}?view=map",
            "flights": reverse("flights:list"),
        },
        "metrics": {
            "farms": totals["farm_count"] or 0,
            "area": f"{total_area:,.1f}",
            "flights": flights.count(),
            "surveys": operation_count,
        },
        "activity": _activity_series(flights, farms),
        "weather": current_weather(farms),
    }


def client_portal_data(user):
    """Company-scoped farm and published-result summary for client users."""
    from apps.accounts.services import primary_membership
    from apps.analysis.models import Analysis
    from apps.core.access import (
        visible_analyses,
        visible_farms,
        visible_products,
    )
    from apps.operations.models import Operation

    farms = visible_farms(user)
    operations = Operation.objects.filter(farm__in=farms)
    products = visible_products(user)
    analyses = visible_analyses(user)
    membership = primary_membership(user)

    farm_cards = []
    for farm in farms.order_by("name"):
        latest_survey = operations.filter(farm=farm).first()
        farm_cards.append({
            "farm": farm,
            "survey_count": operations.filter(farm=farm).count(),
            "product_count": products.filter(operation__farm=farm).count(),
            "latest_survey": latest_survey,
        })

    return {
        "organization": membership.organization if membership else None,
        "role": membership.get_role_display() if membership else "Client",
        "metrics": {
            "farms": farms.count(),
            "surveys": operations.count(),
            "products": products.count(),
            "completed_analyses": analyses.filter(
                status=Analysis.Status.COMPLETED
            ).count(),
        },
        "farms": farm_cards,
        "recent_products": products.select_related(
            "operation", "operation__farm", "kind"
        ).order_by("-created_at")[:6],
        "recent_analyses": analyses.select_related(
            "product", "product__operation", "product__operation__farm"
        ).order_by("-created_at")[:6],
    }


def _activity_series(flights, farms):
    """Flights flown and surveys captured per month for the last 6 months.

    Returned as plain lists the template can hand straight to ECharts; the
    authoritative counting stays here in Python, never in chart config.
    """
    from apps.operations.models import Operation

    today = timezone.localdate()
    months = _recent_months(today, 6)
    labels = [d.strftime("%b") for d in months]
    keys = [(d.year, d.month) for d in months]

    flight_counts = _monthly_counts(
        flights.exclude(flight_date=None).values_list("flight_date", flat=True),
        keys,
    )
    survey_counts = _monthly_counts(
        Operation.objects.filter(farm__in=farms)
        .exclude(operation_date=None)
        .values_list("operation_date", flat=True),
        keys,
    )
    return {
        "labels": labels,
        "flights": flight_counts,
        "surveys": survey_counts,
        "rows": [
            {"month": label, "flights": f, "surveys": s}
            for label, f, s in zip(labels, flight_counts, survey_counts)
        ],
    }


def _recent_months(anchor, count):
    """Return the first-of-month dates for the last ``count`` months."""
    months = []
    year, month = anchor.year, anchor.month
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


def _monthly_counts(dates, keys):
    buckets = {key: 0 for key in keys}
    for d in dates:
        key = (d.year, d.month)
        if key in buckets:
            buckets[key] += 1
    return [buckets[key] for key in keys]


def _portfolio_centre(farms):
    """Approximate lat/lon for the weather lookup from farm boundaries.

    Uses the bounding-box midpoint of mapped boundaries (cheap, and precise
    enough for regional weather). Falls back to the Central Luzon default.
    """
    extent = farms.exclude(boundary=None).aggregate(bbox=Extent("boundary"))
    bbox = extent.get("bbox")
    if not bbox:
        return DEFAULT_LATITUDE, DEFAULT_LONGITUDE
    xmin, ymin, xmax, ymax = bbox
    return (ymin + ymax) / 2, (xmin + xmax) / 2


def current_weather(farms):
    """Current conditions for the portfolio centre, cached for an hour.

    Never raises: on any network/parse failure it returns an unavailable
    marker so the template can show an error state instead of a blank card.
    """
    latitude, longitude = _portfolio_centre(farms)
    return _fetch_weather(round(latitude, 2), round(longitude, 2))


def _fetch_weather(latitude, longitude):
    cache_key = f"overview:weather:{latitude}:{longitude}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    params = urllib.parse.urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,relative_humidity_2m,precipitation,"
            "weather_code,wind_speed_10m"
        ),
        "timezone": "Asia/Manila",
    })
    url = f"{OPEN_METEO_URL}?{params}"
    try:
        request = urllib.request.Request(url, headers={
            "User-Agent": "verdant-overview/1.0",
        })
        with urllib.request.urlopen(
            request, timeout=WEATHER_TIMEOUT_SECONDS
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        weather = _parse_weather(payload)
    except (urllib.error.URLError, ValueError, KeyError, TimeoutError) as exc:
        logger.warning("Weather lookup failed: %s", exc)
        return {"available": False}

    cache.set(cache_key, weather, WEATHER_CACHE_SECONDS)
    return weather


def _parse_weather(payload):
    current = payload["current"]
    code = int(current.get("weather_code", -1))
    return {
        "available": True,
        "temperature": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "precipitation": current.get("precipitation"),
        "wind": current.get("wind_speed_10m"),
        "summary": _WEATHER_CODES.get(code, "Current conditions"),
        "units": {
            "temperature": payload.get("current_units", {}).get(
                "temperature_2m", "°C"
            ),
            "wind": payload.get("current_units", {}).get(
                "wind_speed_10m", "km/h"
            ),
            "precipitation": payload.get("current_units", {}).get(
                "precipitation", "mm"
            ),
        },
    }


def get_gis_settings():
    """The platform GIS defaults, created with a 10 m margin if absent."""
    from apps.core.models import GISSettings

    return GISSettings.objects.get_or_create(singleton=True)[0]


def update_gis_settings(user, *, clip_margin_value, clip_margin_unit):
    """Validate and store new defaults. Staff only."""
    from apps.core.access import is_admin

    if not is_admin(user):
        raise PermissionDenied("Administrator access required.")
    record = get_gis_settings()
    record.clip_margin_value = clip_margin_value
    record.clip_margin_unit = clip_margin_unit
    record.updated_by = user
    record.full_clean()
    record.save()
    return record
