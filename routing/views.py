from datetime import datetime, timedelta, timezone

from django.http import JsonResponse
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services.geocoder import GeocodingError, get_gazetteer
from .services.planner import plan_trip
from .services.routes import RoutingError
from .services.weather import WeatherError

ALLOWED_INTERVALS = (10, 25, 50)
MAX_LOAD_LBS = 120000


def health(request):
    return JsonResponse({"status": "ok"})


def _parse_departure(value):
    if value in (None, ""):
        return datetime.now(timezone.utc)
    if not isinstance(value, str):
        raise ValueError("departure_time must be an ISO 8601 date/time string.")
    text = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(
            "departure_time must be an ISO 8601 date/time, e.g. 2026-12-27T08:00:00Z."
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate(data):
    errors = {}
    origin = str(data.get("origin") or "").strip()
    destination = str(data.get("destination") or "").strip()
    if not origin:
        errors["origin"] = "Origin is required."
    if not destination:
        errors["destination"] = "Destination is required."

    try:
        departure = _parse_departure(data.get("departure_time"))
    except ValueError as exc:
        errors["departure_time"] = str(exc)
        departure = None

    load_raw = data.get("load_weight_lbs", 0)
    try:
        load = float(load_raw if load_raw not in (None, "") else 0)
        if load < 0 or load > MAX_LOAD_LBS:
            raise ValueError
    except (TypeError, ValueError):
        errors["load_weight_lbs"] = f"Load weight must be a number between 0 and {MAX_LOAD_LBS:,} lb."
        load = 0

    interval_raw = data.get("interval_miles", 25)
    try:
        interval = float(interval_raw)
    except (TypeError, ValueError):
        interval = -1
    if interval not in ALLOWED_INTERVALS:
        errors["interval_miles"] = "Sampling interval must be 10, 25 or 50 miles."

    if departure is not None:
        now = datetime.now(timezone.utc)
        if departure < now - timedelta(hours=12):
            errors["departure_time"] = "Departure time cannot be more than 12 hours in the past."
        elif departure > now + timedelta(days=13):
            errors["departure_time"] = "Departure time must be within the next 13 days."

    return origin, destination, departure, load, interval, errors


def _geocode(text):
    point = get_gazetteer().geocode_us_location(text)
    return {
        "query": text,
        "name": point.display_name,
        "lat": round(point.latitude, 5),
        "lng": round(point.longitude, 5),
    }


@api_view(["POST"])
def plan(request):
    origin_text, dest_text, departure, load, interval, errors = _validate(request.data)
    if errors:
        return Response({"errors": errors}, status=status.HTTP_400_BAD_REQUEST)

    try:
        origin = _geocode(origin_text)
    except GeocodingError as exc:
        return Response({"errors": {"origin": str(exc)}}, status=status.HTTP_400_BAD_REQUEST)
    try:
        destination = _geocode(dest_text)
    except GeocodingError as exc:
        return Response({"errors": {"destination": str(exc)}}, status=status.HTTP_400_BAD_REQUEST)

    try:
        result = plan_trip(origin, destination, departure, load, interval)
    except RoutingError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    except WeatherError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    return Response(result)


@api_view(["GET"])
def geocode(request):
    q = (request.query_params.get("q") or "").strip()
    if not q:
        return Response({"errors": {"q": "Query is required."}}, status=status.HTTP_400_BAD_REQUEST)
    try:
        return Response(_geocode(q))
    except GeocodingError as exc:
        return Response({"errors": {"q": str(exc)}}, status=status.HTTP_400_BAD_REQUEST)
