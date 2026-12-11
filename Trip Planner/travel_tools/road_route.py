"""Cached driving routes and user-assumption-based fuel estimates."""

from __future__ import annotations

import copy
import math
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlparse

import requests

from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    search_destination,
)

_DEFAULT_OSRM_URL = "https://router.project-osrm.org"
_CACHE_TTL_SECONDS = 900
_cache_lock = threading.Lock()
_request_lock = threading.Lock()
_rate_lock = threading.Lock()
_last_request_at = 0.0
_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()


class RoadRouteError(RuntimeError):
    """Raised when geocoding or OSRM cannot provide a usable driving route."""

    def __init__(self, message: str, *, code: str = "provider_error") -> None:
        super().__init__(message)
        self.code = code


def _timeout() -> int:
    raw = os.getenv("TRANSPORT_REQUEST_TIMEOUT_SECONDS", "12")
    try:
        value = int(raw)
    except ValueError as exc:
        raise RoadRouteError(
            "TRANSPORT_REQUEST_TIMEOUT_SECONDS must be an integer.",
            code="invalid_configuration",
        ) from exc
    if not 1 <= value <= 30:
        raise RoadRouteError(
            "TRANSPORT_REQUEST_TIMEOUT_SECONDS must be between 1 and 30.",
            code="invalid_configuration",
        )
    return value


def _base_url() -> str:
    value = os.getenv("OSRM_BASE_URL", _DEFAULT_OSRM_URL).strip().rstrip("/")
    parsed = urlparse(value)
    local_http = parsed.scheme == "http" and parsed.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }
    if (
        (parsed.scheme != "https" and not local_http)
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise RoadRouteError(
            "OSRM_BASE_URL must use HTTPS and must not contain credentials or query parameters.",
            code="invalid_configuration",
        )
    return value


def _respect_rate_limit() -> None:
    global _last_request_at
    with _rate_lock:
        elapsed = time.monotonic() - _last_request_at
        if _last_request_at and elapsed < 1:
            time.sleep(1 - elapsed)
        _last_request_at = time.monotonic()


def _geocode(city: str) -> dict[str, Any]:
    try:
        result = search_destination(city)
    except DestinationDiscoveryError as exc:
        raise RoadRouteError(
            f"Could not locate {city}: {exc}", code=f"geocoding_{exc.code}"
        ) from exc
    locations = result.get("locations")
    if not isinstance(locations, list) or not locations:
        raise RoadRouteError(
            f"No mapped location was found for {city}. Add a country or region to refine the search.",
            code="location_not_found",
        )
    location = locations[0]
    try:
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RoadRouteError(
            f"Nominatim returned unusable coordinates for {city}.",
            code="invalid_location",
        ) from exc
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise RoadRouteError(
            f"Nominatim returned unusable coordinates for {city}.",
            code="invalid_location",
        )
    return {
        "name": str(location.get("display_name") or location.get("name") or city),
        "latitude": latitude,
        "longitude": longitude,
        "source_url": location.get("source_url"),
        "cache_status": location.get("cache_status", "provider_data"),
        "ambiguous": result.get("status") == "ambiguous" or len(locations) > 1,
    }


def _format_duration(seconds: float) -> str:
    minutes = max(round(seconds / 60), 0)
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder}m" if hours else f"{remainder}m"


def _parse_directions(payload: dict[str, Any]) -> list[dict[str, Any]]:
    routes = payload.get("routes")
    route = routes[0] if isinstance(routes, list) and routes else None
    legs = route.get("legs") if isinstance(route, dict) else None
    if not isinstance(legs, list):
        return []
    directions: list[dict[str, Any]] = []
    for leg in legs:
        steps = leg.get("steps") if isinstance(leg, dict) else None
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            maneuver = step.get("maneuver")
            directions.append(
                {
                    "maneuver": maneuver if isinstance(maneuver, dict) else None,
                    "name": step.get("name") or None,
                    "distance_m": step.get("distance"),
                    "duration_seconds": step.get("duration"),
                }
            )
    return directions


def search_road_route(
    origin: str,
    destination: str,
    *,
    mileage_km_per_litre: float | None = None,
    fuel_price_per_litre: float | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    """Resolve city coordinates and return OSRM route and optional fuel estimate."""
    if not isinstance(origin, str) or not origin.strip():
        raise RoadRouteError("Origin must be a non-empty city name.", code="invalid_input")
    if not isinstance(destination, str) or not destination.strip():
        raise RoadRouteError(
            "Destination must be a non-empty city name.", code="invalid_input"
        )
    if origin.strip().casefold() == destination.strip().casefold():
        raise RoadRouteError(
            "Origin and destination must be different.", code="invalid_input"
        )
    if (mileage_km_per_litre is None) != (fuel_price_per_litre is None):
        raise RoadRouteError(
            "Provide both vehicle mileage and fuel price, or leave both blank.",
            code="invalid_fuel_inputs",
        )
    if mileage_km_per_litre is not None and (
        isinstance(mileage_km_per_litre, bool)
        or not math.isfinite(mileage_km_per_litre)
        or mileage_km_per_litre <= 0
    ):
        raise RoadRouteError(
            "Vehicle mileage must be a positive finite number.",
            code="invalid_fuel_inputs",
        )
    if fuel_price_per_litre is not None and (
        isinstance(fuel_price_per_litre, bool)
        or not math.isfinite(fuel_price_per_litre)
        or fuel_price_per_litre <= 0
    ):
        raise RoadRouteError(
            "Fuel price must be a positive finite number.",
            code="invalid_fuel_inputs",
        )
    currency = currency.strip().upper()
    if len(currency) != 3 or not currency.isascii() or not currency.isalpha():
        raise RoadRouteError("Currency must be a 3-letter code.", code="invalid_input")

    start = _geocode(origin.strip())
    end = _geocode(destination.strip())
    coordinates = (
        f"{start['longitude']:.6f},{start['latitude']:.6f};"
        f"{end['longitude']:.6f},{end['latitude']:.6f}"
    )
    base_url = _base_url()
    route_url = f"{base_url}/route/v1/driving/{quote(coordinates, safe=',;')}"
    cache_key = (
        f"{route_url}:overview=full:geometries=geojson:steps=true:"
        f"mileage={mileage_km_per_litre}:fuel={fuel_price_per_litre}:currency={currency}"
    )
    with _cache_lock:
        entry = _cache.get(cache_key)
        if entry and entry[0] > time.monotonic():
            _cache.move_to_end(cache_key)
            result = copy.deepcopy(entry[1])
            result["cache_status"] = "cached"
            return result
        if entry:
            del _cache[cache_key]

    with _request_lock:
        with _cache_lock:
            entry = _cache.get(cache_key)
            if entry and entry[0] > time.monotonic():
                result = copy.deepcopy(entry[1])
                result["cache_status"] = "cached"
                return result
        _respect_rate_limit()
        try:
            response = requests.get(
                route_url,
                params={"overview": "full", "geometries": "geojson", "steps": "true"},
                headers={"User-Agent": "AgentcaseTravelPlanner/1.0 (transport routing)"},
                timeout=_timeout(),
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise RoadRouteError("OSRM route request timed out.", code="timeout") from exc
        except requests.RequestException as exc:
            raise RoadRouteError("OSRM could not be reached.", code="provider_error") from exc
        if not 200 <= response.status_code < 300:
            code = "rate_limited" if response.status_code == 429 else "provider_error"
            raise RoadRouteError(
                f"OSRM returned HTTP {response.status_code}.", code=code
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise RoadRouteError(
                "OSRM returned an invalid response.", code="invalid_response"
            ) from exc
        if not isinstance(payload, dict) or payload.get("code") != "Ok":
            raise RoadRouteError(
                "OSRM could not calculate a driving route for these locations.",
                code="route_not_found",
            )
        routes = payload.get("routes")
        route = routes[0] if isinstance(routes, list) and routes else None
        if not isinstance(route, dict):
            raise RoadRouteError(
                "OSRM returned no driving route.", code="route_not_found"
            )
        try:
            distance_km = float(route["distance"]) / 1000
            duration_seconds = float(route["duration"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RoadRouteError(
                "OSRM returned invalid route distance or duration.",
                code="invalid_response",
            ) from exc
        if (
            not math.isfinite(distance_km)
            or not math.isfinite(duration_seconds)
            or distance_km <= 0
            or duration_seconds < 0
        ):
            raise RoadRouteError(
                "OSRM returned invalid route distance or duration.",
                code="invalid_response",
            )

        price = None
        warnings = [
            "Route distance and duration are provider data; driving conditions may change."
        ]
        if start["ambiguous"]:
            warnings.append(
                "Nominatim returned multiple origin matches; the highest-ranked match was used. Add a region or country to refine it."
            )
        if end["ambiguous"]:
            warnings.append(
                "Nominatim returned multiple destination matches; the highest-ranked match was used. Add a region or country to refine it."
            )
        fuel_estimate = None
        if mileage_km_per_litre is not None and fuel_price_per_litre is not None:
            fuel_cost = round(
                (distance_km / mileage_km_per_litre) * fuel_price_per_litre, 2
            )
            price = fuel_cost
            fuel_estimate = {
                "cost": fuel_cost,
                "currency": currency,
                "distance_km": round(distance_km, 2),
                "vehicle_mileage_km_per_litre": mileage_km_per_litre,
                "fuel_price_per_litre": fuel_price_per_litre,
                "basis": "User-provided vehicle mileage and fuel price.",
            }
            warnings.append(
                "Fuel cost is an estimate based only on your mileage and fuel-price assumptions; tolls and other costs are not included."
            )
        else:
            warnings.append(
                "Enter vehicle mileage and fuel price to calculate an assumption-based fuel estimate."
            )

        geometry = route.get("geometry")
        if not isinstance(geometry, dict) or not isinstance(geometry.get("coordinates"), list):
            geometry = None
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        result = {
            "mode": "road",
            "provider": "OSRM public routing service",
            "origin": start["name"],
            "destination": end["name"],
            "departure": None,
            "arrival": None,
            "duration": _format_duration(duration_seconds),
            "duration_seconds": round(duration_seconds),
            "distance": round(distance_km, 2),
            "distance_unit": "km",
            "price": price,
            "currency": currency if price is not None else None,
            "stops": None,
            "availability_status": "route_found",
            "data_status": "user_estimate" if fuel_estimate else "provider_data",
            "source_url": route_url,
            "external_url": None,
            "retrieved_at": retrieved_at,
            "cache_status": "provider_data",
            "warnings": warnings,
            "route_geometry": geometry,
            "directions": _parse_directions(payload),
            "fuel_estimate": fuel_estimate,
            "origin_location_source_url": start["source_url"],
            "destination_location_source_url": end["source_url"],
            "location_cache_status": (
                "cached"
                if start["cache_status"] == end["cache_status"] == "cached"
                else "provider_data"
            ),
        }
        with _cache_lock:
            _cache[cache_key] = (
                time.monotonic() + _CACHE_TTL_SECONDS,
                copy.deepcopy(result),
            )
            _cache.move_to_end(cache_key)
            while len(_cache) > 128:
                _cache.popitem(last=False)
        return result


def route_waypoints(
    points: list[tuple[float, float]] | tuple[tuple[float, float], ...],
) -> dict[str, Any]:
    """Route a bounded set of latitude/longitude waypoints through shared OSRM."""
    if not isinstance(points, (list, tuple)) or not 2 <= len(points) <= 8:
        raise RoadRouteError(
            "A route needs between 2 and 8 coordinate waypoints.",
            code="invalid_input",
        )

    coordinates: list[str] = []
    for point in points:
        if (
            not isinstance(point, (list, tuple))
            or len(point) != 2
            or any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in point
            )
        ):
            raise RoadRouteError(
                "Each waypoint must contain finite latitude and longitude values.",
                code="invalid_input",
            )
        latitude, longitude = float(point[0]), float(point[1])
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise RoadRouteError(
                "Waypoint coordinates are outside valid latitude/longitude bounds.",
                code="invalid_input",
            )
        coordinates.append(f"{longitude:.6f},{latitude:.6f}")

    route_url = (
        f"{_base_url()}/route/v1/driving/"
        f"{quote(';'.join(coordinates), safe=',;')}"
    )
    cache_key = f"{route_url}:overview=full:geometries=geojson:steps=false"
    with _cache_lock:
        entry = _cache.get(cache_key)
        if entry and entry[0] > time.monotonic():
            result = copy.deepcopy(entry[1])
            result["cache_status"] = "cached"
            return result
        if entry:
            del _cache[cache_key]

    with _request_lock:
        with _cache_lock:
            entry = _cache.get(cache_key)
            if entry and entry[0] > time.monotonic():
                result = copy.deepcopy(entry[1])
                result["cache_status"] = "cached"
                return result
        _respect_rate_limit()
        try:
            response = requests.get(
                route_url,
                params={"overview": "full", "geometries": "geojson", "steps": "false"},
                headers={"User-Agent": "AgentcaseTravelPlanner/1.0 (itinerary routing)"},
                timeout=_timeout(),
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise RoadRouteError("OSRM waypoint request timed out.", code="timeout") from exc
        except requests.RequestException as exc:
            raise RoadRouteError(
                "OSRM could not route these itinerary waypoints.",
                code="provider_error",
            ) from exc
        if not 200 <= response.status_code < 300:
            code = "rate_limited" if response.status_code == 429 else "provider_error"
            raise RoadRouteError(
                f"OSRM returned HTTP {response.status_code}.",
                code=code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise RoadRouteError(
                "OSRM returned an invalid waypoint response.",
                code="invalid_response",
            ) from exc
        routes = payload.get("routes") if isinstance(payload, dict) else None
        route = routes[0] if isinstance(routes, list) and routes else None
        if (
            not isinstance(payload, dict)
            or payload.get("code") != "Ok"
            or not isinstance(route, dict)
        ):
            raise RoadRouteError(
                "OSRM did not return a route for the supplied waypoints.",
                code="route_not_found",
            )
        try:
            distance_km = float(route["distance"]) / 1000
            duration_seconds = float(route["duration"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RoadRouteError(
                "OSRM returned invalid waypoint distance or duration.",
                code="invalid_response",
            ) from exc
        if (
            not math.isfinite(distance_km)
            or not math.isfinite(duration_seconds)
            or distance_km <= 0
            or duration_seconds < 0
        ):
            raise RoadRouteError(
                "OSRM returned invalid waypoint distance or duration.",
                code="invalid_response",
            )
        geometry = route.get("geometry")
        if not isinstance(geometry, dict) or not isinstance(
            geometry.get("coordinates"), list
        ):
            geometry = None
        result = {
            "provider": "OSRM public routing service",
            "distance_km": round(distance_km, 2),
            "duration_seconds": round(duration_seconds),
            "geometry": geometry,
            "source_url": route_url,
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cache_status": "provider_data",
        }
        with _cache_lock:
            _cache[cache_key] = (
                time.monotonic() + _CACHE_TTL_SECONDS,
                copy.deepcopy(result),
            )
            _cache.move_to_end(cache_key)
            while len(_cache) > 128:
                _cache.popitem(last=False)
        return result


def _clear_cache() -> None:
    """Clear route caches and rate-limit state for deterministic tests."""
    global _last_request_at
    with _cache_lock:
        _cache.clear()
    with _rate_lock:
        _last_request_at = 0.0
