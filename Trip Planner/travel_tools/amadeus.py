"""Amadeus Self-Service test flight offers with server-side credentials."""

from __future__ import annotations

import copy
import math
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

import requests

_TEST_BASE_URL = "https://test.api.amadeus.com"
_FLIGHT_SEARCH_PATH = "/v2/shopping/flight-offers"
_TOKEN_PATH = "/v1/security/oauth2/token"
_LOCATION_PATH = "/v1/reference-data/locations"
_DOCUMENTATION_URL = "https://developers.amadeus.com/self-service/category/flights/api-doc/flight-offers-search/api-reference"
_CACHE_TTL_SECONDS = 900
_TIMEOUT_SECONDS = 12


class AmadeusProviderError(RuntimeError):
    """A sanitized Amadeus configuration, response, or transport failure."""

    def __init__(self, message: str, *, code: str = "provider_error") -> None:
        super().__init__(message)
        self.code = code


_token_lock = threading.Lock()
_token_value: str | None = None
_token_expires_at = 0.0
_token_base_url: str | None = None
_token_client_id: str | None = None
_cache_lock = threading.Lock()
_cache: OrderedDict[str, tuple[float, Any, str]] = OrderedDict()
_request_lock = threading.Lock()


def _base_url() -> str:
    value = os.getenv("AMADEUS_BASE_URL", _TEST_BASE_URL).strip().rstrip("/")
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
        raise AmadeusProviderError(
            "AMADEUS_BASE_URL must use HTTPS and must not contain credentials or query parameters.",
            code="invalid_configuration",
        )
    return value


def _timeout() -> int:
    raw = os.getenv("TRANSPORT_REQUEST_TIMEOUT_SECONDS", str(_TIMEOUT_SECONDS))
    try:
        timeout = int(raw)
    except ValueError as exc:
        raise AmadeusProviderError(
            "TRANSPORT_REQUEST_TIMEOUT_SECONDS must be an integer.",
            code="invalid_configuration",
        ) from exc
    if not 1 <= timeout <= 30:
        raise AmadeusProviderError(
            "TRANSPORT_REQUEST_TIMEOUT_SECONDS must be between 1 and 30.",
            code="invalid_configuration",
        )
    return timeout


def provider_configuration() -> dict[str, Any]:
    """Return non-secret provider readiness information for the UI."""
    client_id = os.getenv("AMADEUS_CLIENT_ID", "").strip()
    client_secret = os.getenv("AMADEUS_CLIENT_SECRET", "").strip()
    try:
        base_url = _base_url()
        configuration_error = None
    except AmadeusProviderError as exc:
        base_url = None
        configuration_error = str(exc)
    configured = bool(client_id and client_secret and not configuration_error)
    test_environment = (
        urlparse(base_url).hostname == "test.api.amadeus.com"
        if base_url
        else True
    )
    return {
        "provider": (
            "Amadeus Self-Service Test API"
            if test_environment
            else "Amadeus Self-Service API"
        ),
        "environment": "test" if test_environment else "custom",
        "configured": configured,
        "status": "configured" if configured else "unavailable",
        "source_url": base_url,
        "configuration_error": configuration_error,
    }


def _provider_error(response: requests.Response) -> AmadeusProviderError:
    if response.status_code == 429:
        return AmadeusProviderError(
            "Amadeus rate limit reached. Wait before searching again.",
            code="rate_limited",
        )
    if response.status_code in {401, 403}:
        return AmadeusProviderError(
            "Amadeus rejected the server credentials. Check the test API credentials.",
            code="invalid_credentials",
        )
    return AmadeusProviderError(
        f"Amadeus returned HTTP {response.status_code}.",
        code="provider_error",
    )


def _request_json(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    try:
        response = requests.request(
            method,
            url,
            params=params,
            data=data,
            headers=headers,
            timeout=_timeout(),
            allow_redirects=False,
        )
    except requests.Timeout as exc:
        raise AmadeusProviderError(
            "Amadeus request timed out.", code="timeout"
        ) from exc
    except requests.RequestException as exc:
        raise AmadeusProviderError(
            "Amadeus could not be reached.", code="provider_error"
        ) from exc

    if not 200 <= response.status_code < 300:
        raise _provider_error(response)
    try:
        payload = response.json()
    except ValueError as exc:
        raise AmadeusProviderError(
            "Amadeus returned an invalid response.", code="invalid_response"
        ) from exc
    if not isinstance(payload, dict):
        raise AmadeusProviderError(
            "Amadeus returned an invalid response.", code="invalid_response"
        )
    return payload


def _access_token() -> str:
    global _token_value, _token_expires_at, _token_base_url, _token_client_id
    now = time.monotonic()
    base_url = _base_url()
    client_id = os.getenv("AMADEUS_CLIENT_ID", "").strip()
    if (
        _token_value
        and now < _token_expires_at
        and _token_base_url == base_url
        and _token_client_id == client_id
    ):
        return _token_value

    with _token_lock:
        now = time.monotonic()
        if (
            _token_value
            and now < _token_expires_at
            and _token_base_url == base_url
            and _token_client_id == client_id
        ):
            return _token_value

        client_secret = os.getenv("AMADEUS_CLIENT_SECRET", "").strip()
        if not client_id or not client_secret:
            raise AmadeusProviderError(
                "Flight search is unavailable. Configure AMADEUS_CLIENT_ID and "
                "AMADEUS_CLIENT_SECRET on the server.",
                code="missing_credentials",
            )

        payload = _request_json(
            "POST",
            f"{_base_url()}{_TOKEN_PATH}",
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Accept": "application/json"},
        )
        token = payload.get("access_token")
        expires_in = payload.get("expires_in")
        if not isinstance(token, str) or not token or not isinstance(expires_in, (int, float)):
            raise AmadeusProviderError(
                "Amadeus returned an invalid OAuth token response.",
                code="invalid_response",
            )
        _token_value = token
        _token_expires_at = time.monotonic() + max(float(expires_in) - 60.0, 1.0)
        _token_base_url = base_url
        _token_client_id = client_id
        return token


def _cached(key: str) -> tuple[Any, str] | None:
    with _cache_lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        expires_at, value, retrieved_at = entry
        if expires_at <= time.monotonic():
            del _cache[key]
            return None
        _cache.move_to_end(key)
        return copy.deepcopy(value), retrieved_at


def _store(key: str, value: Any, retrieved_at: str) -> None:
    with _cache_lock:
        _cache[key] = (
            time.monotonic() + _CACHE_TTL_SECONDS,
            copy.deepcopy(value),
            retrieved_at,
        )
        _cache.move_to_end(key)
        while len(_cache) > 256:
            _cache.popitem(last=False)


def _location_code(city: str, token: str) -> tuple[str, str]:
    key = f"location:{_base_url()}:{city.casefold()}"
    cached = _cached(key)
    if cached is not None:
        value, _ = cached
        return value["iata_code"], value["name"]

    payload = _request_json(
        "GET",
        f"{_base_url()}{_LOCATION_PATH}",
        params={"subType": "CITY", "keyword": city, "page[limit]": 5},
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    locations = payload.get("data")
    if not isinstance(locations, list):
        raise AmadeusProviderError(
            "Amadeus returned invalid city search data.", code="invalid_response"
        )
    usable = [
        location
        for location in locations
        if isinstance(location, dict)
        and isinstance(location.get("iataCode"), str)
        and re.fullmatch(r"[A-Z]{3}", location["iataCode"])
    ]
    if not usable:
        raise AmadeusProviderError(
            f"No Amadeus city code was found for {city}.",
            code="location_not_found",
        )

    city_key = city.casefold().strip()
    exact = []
    for item in usable:
        address = item.get("address")
        city_name = address.get("cityName", "") if isinstance(address, dict) else ""
        if (
            str(item.get("name", "")).casefold().strip() == city_key
            or str(city_name).casefold().strip() == city_key
        ):
            exact.append(item)
    selected = (exact or usable)[0]
    name = str(selected.get("name") or city).strip()
    result = {"iata_code": selected["iataCode"], "name": name}
    _store(key, result, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return result["iata_code"], result["name"]


def _duration_minutes(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", value)
    if match is None:
        return None
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def _format_duration(value: Any) -> str | None:
    minutes = _duration_minutes(value)
    if minutes is None:
        return value if isinstance(value, str) else None
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h {remainder}m" if hours else f"{remainder}m"


def _parse_offer(
    raw: Any,
    carriers: dict[str, Any],
    *,
    origin: str,
    destination: str,
    currency: str,
    retrieved_at: str,
    cache_status: str,
    source_url: str,
    provider_endpoint: str,
    traveller_count: int,
    test_environment: bool,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    itineraries = raw.get("itineraries")
    if not isinstance(itineraries, list) or not itineraries:
        return None
    outbound = itineraries[0]
    segments = outbound.get("segments") if isinstance(outbound, dict) else None
    if not isinstance(segments, list) or not segments:
        return None

    first_segment = segments[0]
    last_segment = segments[-1]
    if not isinstance(first_segment, dict) or not isinstance(last_segment, dict):
        return None
    departure = first_segment.get("departure")
    arrival = last_segment.get("arrival")
    if not isinstance(departure, dict) or not isinstance(arrival, dict):
        return None
    price_data = raw.get("price")
    total = price_data.get("grandTotal", price_data.get("total")) if isinstance(price_data, dict) else None
    try:
        price = float(total) if total is not None else None
    except (TypeError, ValueError):
        price = None
    if price is not None and (not math.isfinite(price) or price <= 0):
        price = None

    carrier_code = first_segment.get("carrierCode")
    flight_numbers = [
        f"{segment.get('carrierCode', '')}{segment.get('number', '')}"
        for segment in segments
        if isinstance(segment, dict)
    ]
    raw_duration = outbound.get("duration")
    duration_minutes = _duration_minutes(raw_duration)
    itinerary_stops = [
        max(len(item.get("segments", [])) - 1, 0)
        for item in itineraries
        if isinstance(item, dict) and isinstance(item.get("segments"), list)
    ]
    result: dict[str, Any] = {
        "mode": "flight",
        "provider": (
            "Amadeus Self-Service Test API"
            if test_environment
            else "Amadeus Self-Service API"
        ),
        "origin": origin,
        "destination": destination,
        "departure": departure.get("at"),
        "arrival": arrival.get("at"),
        "duration": _format_duration(raw_duration),
        "duration_seconds": duration_minutes * 60 if duration_minutes is not None else None,
        "distance": None,
        "price": price,
        "currency": (
            str(price_data.get("currency") or currency).upper()
            if isinstance(price_data, dict)
            else currency
        ),
        "stops": max(itinerary_stops) if itinerary_stops else None,
        "availability_status": (
            ("test_offer" if test_environment else "provider_offer")
            if price is not None
            else "price_unavailable"
        ),
        "data_status": (
            "cached_test_provider_data" if test_environment else "provider_offer"
        ),
        "source_url": source_url,
        "provider_endpoint": provider_endpoint,
        "external_url": None,
        "retrieved_at": retrieved_at,
        "cache_status": cache_status,
        "airline_code": carrier_code,
        "airline": carriers.get(carrier_code, carrier_code),
        "flight_numbers": flight_numbers,
        "traveller_count_included": traveller_count,
        "warnings": (
            [
                "Amadeus test-environment data may be cached or incomplete; fare availability is not guaranteed.",
                "This application does not book tickets or process payments.",
            ]
            if test_environment
            else [
                "Provider fares do not guarantee continued availability.",
                "This application does not book tickets or process payments.",
            ]
        ),
    }
    if price is None:
        result["warnings"].append("The provider did not return a usable fare.")
    return result


def search_flight_offers(
    origin: str,
    destination: str,
    departure_date: str,
    traveller_count: int,
    currency: str = "INR",
    return_date: str | None = None,
) -> dict[str, Any]:
    """Resolve city codes and return cached, clearly labelled test offers."""
    if not origin.strip() or not destination.strip():
        raise AmadeusProviderError("Origin and destination are required.", code="invalid_input")
    if origin.strip().casefold() == destination.strip().casefold():
        raise AmadeusProviderError(
            "Origin and destination must be different.", code="invalid_input"
        )
    try:
        depart = date.fromisoformat(departure_date)
        return_day = date.fromisoformat(return_date) if return_date else None
    except (TypeError, ValueError) as exc:
        raise AmadeusProviderError(
            "Departure and return dates must use YYYY-MM-DD.", code="invalid_input"
        ) from exc
    if return_day is not None and return_day <= depart:
        raise AmadeusProviderError(
            "Return date must be after departure date.", code="invalid_input"
        )
    if not isinstance(traveller_count, int) or isinstance(traveller_count, bool) or not 1 <= traveller_count <= 9:
        raise AmadeusProviderError(
            "Amadeus test flight searches support 1 to 9 travellers per request.",
            code="invalid_passenger_count",
        )
    currency = currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise AmadeusProviderError("Currency must be a 3-letter code.", code="invalid_input")

    base_url = _base_url()
    test_environment = urlparse(base_url).hostname == "test.api.amadeus.com"
    query = {
        "origin": origin.strip(),
        "destination": destination.strip(),
        "departure_date": depart.isoformat(),
        "return_date": return_day.isoformat() if return_day else None,
        "travellers": traveller_count,
        "currency": currency,
        "base_url": base_url,
    }
    cache_key = f"offers:{query!r}"
    cached = _cached(cache_key)
    if cached is not None:
        value, retrieved_at = cached
        value["cache_status"] = "cached"
        value["retrieved_at"] = retrieved_at
        for offer in value["offers"]:
            offer["cache_status"] = "cached"
        return value

    with _request_lock:
        cached = _cached(cache_key)
        if cached is not None:
            value, retrieved_at = cached
            value["cache_status"] = "cached"
            value["retrieved_at"] = retrieved_at
            for offer in value["offers"]:
                offer["cache_status"] = "cached"
            return value

        token = _access_token()
        origin_code, resolved_origin = _location_code(origin.strip(), token)
        destination_code, resolved_destination = _location_code(destination.strip(), token)
        params: dict[str, Any] = {
            "originLocationCode": origin_code,
            "destinationLocationCode": destination_code,
            "departureDate": depart.isoformat(),
            "adults": traveller_count,
            "currencyCode": currency,
            "max": 20,
        }
        if return_day is not None:
            params["returnDate"] = return_day.isoformat()
        source_url = f"{base_url}{_FLIGHT_SEARCH_PATH}"
        payload = _request_json(
            "GET",
            source_url,
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        raw_offers = payload.get("data")
        if not isinstance(raw_offers, list):
            raise AmadeusProviderError(
                "Amadeus returned invalid flight-offer data.", code="invalid_response"
            )
        dictionaries = payload.get("dictionaries")
        carriers = dictionaries.get("carriers", {}) if isinstance(dictionaries, dict) else {}
        if not isinstance(carriers, dict):
            carriers = {}
        retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        offers = [
            result
            for result in (
                _parse_offer(
                    raw,
                    carriers,
                    origin=resolved_origin,
                    destination=resolved_destination,
                    currency=currency,
                    retrieved_at=retrieved_at,
                    cache_status="provider_data",
                    source_url=_DOCUMENTATION_URL,
                    provider_endpoint=source_url,
                    traveller_count=traveller_count,
                    test_environment=test_environment,
                )
                for raw in raw_offers
            )
            if result is not None
        ]
        result = {
            "offers": offers,
            "retrieved_at": retrieved_at,
            "cache_status": "provider_data",
            "provider": "Amadeus Self-Service Test API",
        }
        _store(cache_key, result, retrieved_at)
        return result


def _clear_cache() -> None:
    """Clear provider caches for deterministic tests."""
    global _token_value, _token_expires_at, _token_base_url, _token_client_id
    with _cache_lock:
        _cache.clear()
    with _token_lock:
        _token_value = None
        _token_expires_at = 0.0
        _token_base_url = None
        _token_client_id = None
