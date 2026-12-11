"""Free-first destination discovery using OpenStreetMap and Wikimedia Commons."""

from __future__ import annotations

import copy
import html
import json
import math
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, TypedDict
from urllib.parse import quote, urlparse

import requests
from dotenv import load_dotenv

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
_COMMONS_URL = "https://commons.wikimedia.org/w/api.php"
_OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
_OSM_ATTRIBUTION = (
    '&copy; <a href="https://www.openstreetmap.org/copyright">'
    "OpenStreetMap</a> contributors"
)
_USER_AGENT = "AgentcaseTravelPlanner/1.0 (destination discovery)"
_MAX_RESULTS = 100
_MAX_PHOTO_RESULTS = 10
_DEFAULT_CACHE_TTL_SECONDS = 900
_DEFAULT_TIMEOUT_SECONDS = 15
_MAX_RADIUS_METERS = 10_000


class DestinationDiscoveryError(RuntimeError):
    """Raised when a destination provider cannot return valid data."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        code: str = "provider_error",
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


class LocationResult(TypedDict, total=False):
    place_id: str
    name: str
    display_name: str
    latitude: float
    longitude: float
    address: str
    source: str
    source_url: str
    provider: str
    retrieved_at: str
    cache_status: str


class PlaceResult(TypedDict, total=False):
    place_id: str
    name: str
    category: str
    latitude: float
    longitude: float
    address: str
    locality: str
    description: str
    website: str
    phone: str
    opening_hours: str
    source: str
    source_url: str
    provider: str
    retrieved_at: str
    cache_status: str


class PlacePhoto(TypedDict, total=False):
    image_url: str
    thumbnail_url: str
    title: str
    author: str
    license: str
    license_url: str
    attribution: str
    source_page_url: str
    source: str
    search_query: str
    retrieved_at: str
    cache_status: str


class AccommodationResult(TypedDict, total=False):
    property_id: str
    name: str
    property_type: str
    latitude: float
    longitude: float
    distance_km: float
    address: str
    locality: str
    website: str
    phone: str
    amenities: list[str]
    source: str
    source_url: str
    provider: str
    retrieved_at: str
    cache_status: str
    destination: str
    photo: PlacePhoto | None
    photo_status: str
    photo_message: str
    warnings: list[str]
    _property_photo_searched: bool


PLACE_CATEGORIES: tuple[str, ...] = (
    "Tourist attractions",
    "Beaches",
    "Restaurants",
    "Cafes",
    "Museums",
    "Historical places",
    "Parks",
    "Waterfalls",
    "Hotels",
    "Hostels",
    "Resorts",
    "Guest houses",
    "Homestays",
)

_CATEGORY_FILTERS: dict[str, tuple[tuple[str, str | None], ...]] = {
    "Tourist attractions": (
        ("tourism", "attraction"),
        ("tourism", "viewpoint"),
        ("tourism", "zoo"),
        ("tourism", "aquarium"),
        ("leisure", "theme_park"),
        ("leisure", "water_park"),
    ),
    "Beaches": (("natural", "beach"), ("leisure", "beach_resort")),
    "Restaurants": (("amenity", "restaurant"),),
    "Cafes": (("amenity", "cafe"),),
    "Museums": (("tourism", "museum"),),
    "Historical places": (("historic", None),),
    "Parks": (("leisure", "park"), ("leisure", "garden")),
    "Waterfalls": (("natural", "waterfall"), ("waterway", "waterfall")),
    "Hotels": (("tourism", "hotel"),),
    "Hostels": (("tourism", "hostel"),),
    "Resorts": (("tourism", "resort"), ("resort", "yes")),
    "Guest houses": (
        ("tourism", "guest_house"),
        ("tourism", "bed_and_breakfast"),
    ),
    "Homestays": (
        ("accommodation", "homestay"),
        ("homestay", "yes"),
    ),
}

ACCOMMODATION_TYPES: tuple[str, ...] = (
    "hotel",
    "luxury_resort",
    "budget_hotel",
    "hostel",
    "homestay",
    "guest_house",
    "serviced_apartment",
    "motel",
    "chalet",
    "camp_site",
)

_ACCOMMODATION_FILTERS: dict[str, tuple[tuple[str, str], ...]] = {
    "hotel": (("tourism", "hotel"),),
    "luxury_resort": (("tourism", "resort"),),
    "hostel": (("tourism", "hostel"),),
    "homestay": (("accommodation", "homestay"), ("homestay", "yes")),
    "guest_house": (
        ("tourism", "guest_house"),
        ("tourism", "bed_and_breakfast"),
    ),
    "serviced_apartment": (("tourism", "apartment"),),
    "motel": (("tourism", "motel"),),
    "chalet": (("tourism", "chalet"),),
    "camp_site": (("tourism", "camp_site"),),
}

_cache: OrderedDict[
    str, tuple[float, Any, str]
] = OrderedDict()
_cache_lock = threading.Lock()
_request_lock = threading.Lock()
_nominatim_lock = threading.Lock()
_last_nominatim_request = 0.0
_place_details_by_id: dict[str, PlaceResult] = {}
_accommodation_details_by_id: dict[str, AccommodationResult] = {}


def _load_environment() -> None:
    load_dotenv(dotenv_path=os.path.join(_PROJECT_ROOT, ".env"))


def _setting(name: str, default: str) -> str:
    _load_environment()
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    if not value:
        raise DestinationDiscoveryError(f"{name} must not be empty.")
    return value


def _positive_int_setting(name: str, default: int) -> int:
    raw_value = _setting(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise DestinationDiscoveryError(f"{name} must be a positive integer.") from exc
    if value < 1:
        raise DestinationDiscoveryError(f"{name} must be a positive integer.")
    return value


def _request_timeout() -> int:
    timeout = _positive_int_setting(
        "DESTINATION_REQUEST_TIMEOUT_SECONDS", _DEFAULT_TIMEOUT_SECONDS
    )
    if timeout > 60:
        raise DestinationDiscoveryError(
            "DESTINATION_REQUEST_TIMEOUT_SECONDS must not exceed 60."
        )
    return timeout


def _cache_ttl() -> int:
    return _positive_int_setting(
        "DESTINATION_CACHE_TTL_SECONDS", _DEFAULT_CACHE_TTL_SECONDS
    )


def _retrieved_at() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _cache_key(provider: str, url: str, params: dict[str, Any]) -> str:
    encoded_params = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return f"{provider}:{url}:{encoded_params}"


def _cached_payload(cache_key: str) -> tuple[Any, str] | None:
    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(cache_key)
        if entry is None:
            return None
        expires_at, payload, retrieved_at = entry
        if expires_at <= now:
            del _cache[cache_key]
            return None
        _cache.move_to_end(cache_key)
        return copy.deepcopy(payload), retrieved_at


def _respect_nominatim_rate_limit() -> None:
    global _last_nominatim_request
    with _nominatim_lock:
        elapsed = time.monotonic() - _last_nominatim_request
        if _last_nominatim_request and elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        _last_nominatim_request = time.monotonic()


def _fetch_json(
    provider: str,
    url: str,
    params: dict[str, Any],
    *,
    method: str = "get",
    nominatim: bool = False,
) -> tuple[Any, str, bool]:
    key = _cache_key(provider, url, params)
    cached = _cached_payload(key)
    if cached is not None:
        payload, retrieved_at = cached
        return payload, retrieved_at, True

    with _request_lock:
        cached = _cached_payload(key)
        if cached is not None:
            payload, retrieved_at = cached
            return payload, retrieved_at, True

        ttl = _cache_ttl()
        if nominatim:
            _respect_nominatim_rate_limit()

        headers = {"User-Agent": _setting("DESTINATION_USER_AGENT", _USER_AGENT)}
        timeout = _request_timeout()
        max_attempts = 2 if provider == "Overpass API" else 1
        for attempt in range(max_attempts):
            try:
                if method == "post":
                    response = requests.post(
                        url, data=params, headers=headers, timeout=timeout
                    )
                else:
                    response = requests.get(
                        url, params=params, headers=headers, timeout=timeout
                    )
                response.raise_for_status()
                payload = response.json()
                break
            except requests.Timeout as exc:
                raise DestinationDiscoveryError(
                    f"{provider} request timed out.",
                    provider=provider,
                    code="timeout",
                    retryable=True,
                ) from exc
            except requests.HTTPError as exc:
                status_code = (
                    exc.response.status_code if exc.response is not None else None
                )
                retryable = (
                    provider == "Overpass API"
                    and status_code in {429, 502, 504}
                    and attempt + 1 < max_attempts
                )
                if retryable:
                    time.sleep(2**attempt)
                    continue
                if provider == "Overpass API" and status_code == 502:
                    raise DestinationDiscoveryError(
                        "Overpass API request failed because the public instance is "
                        "at capacity (HTTP 502). Please retry later or narrow the search.",
                        provider=provider,
                        code="capacity",
                        status_code=status_code,
                        retryable=True,
                    ) from exc
                if provider == "Overpass API" and status_code == 429:
                    raise DestinationDiscoveryError(
                        "Overpass API request failed because the public instance is "
                        "rate-limiting requests (HTTP 429). Please retry later.",
                        provider=provider,
                        code="rate_limited",
                        status_code=status_code,
                        retryable=True,
                    ) from exc
                suffix = f" (HTTP {status_code})" if status_code else ""
                raise DestinationDiscoveryError(
                    f"{provider} request failed{suffix}.",
                    provider=provider,
                    code="http_error",
                    status_code=status_code,
                    retryable=status_code == 504,
                ) from exc
            except (requests.exceptions.JSONDecodeError, ValueError) as exc:
                raise DestinationDiscoveryError(
                    f"{provider} returned invalid JSON.",
                    provider=provider,
                    code="invalid_json",
                ) from exc
            except requests.RequestException as exc:
                raise DestinationDiscoveryError(
                    f"{provider} request failed.",
                    provider=provider,
                    code="request_failed",
                    retryable=True,
                ) from exc

        retrieved_at = _retrieved_at()
        with _cache_lock:
            _cache[key] = (
                time.monotonic() + ttl,
                copy.deepcopy(payload),
                retrieved_at,
            )
            _cache.move_to_end(key)
            while len(_cache) > 512:
                _cache.popitem(last=False)
        return payload, retrieved_at, False


def _coordinate(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise DestinationDiscoveryError(f"{name} must be a valid coordinate.")
    try:
        coordinate = float(value)
    except (TypeError, ValueError) as exc:
        raise DestinationDiscoveryError(f"{name} must be a valid coordinate.") from exc
    if not math.isfinite(coordinate):
        raise DestinationDiscoveryError(f"{name} must be a finite coordinate.")
    limit = 90 if name == "latitude" else 180
    if not -limit <= coordinate <= limit:
        raise DestinationDiscoveryError(f"{name} is outside its valid range.")
    return coordinate


def _cache_status(cached: bool) -> str:
    return "cached" if cached else "provider_data"


def _nominatim_location(raw: Any, retrieved_at: str, cached: bool) -> LocationResult:
    if not isinstance(raw, dict):
        raise DestinationDiscoveryError("Nominatim returned an invalid location.")
    latitude = _coordinate(raw.get("lat"), "latitude")
    longitude = _coordinate(raw.get("lon"), "longitude")
    display_name = raw.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        raise DestinationDiscoveryError("Nominatim returned a location without a name.")

    osm_type = raw.get("osm_type")
    osm_id = raw.get("osm_id")
    if osm_type in {"node", "way", "relation"} and osm_id is not None:
        place_id = f"{osm_type}/{osm_id}"
        source_url = f"https://www.openstreetmap.org/{place_id}"
    else:
        fallback_id = raw.get("place_id")
        place_id = (
            f"nominatim:{fallback_id}"
            if fallback_id is not None
            else f"coordinate:{latitude:.6f},{longitude:.6f}"
        )
        source_url = (
            "https://www.openstreetmap.org/"
            f"?mlat={latitude:.6f}&mlon={longitude:.6f}#map=14/"
            f"{latitude:.6f}/{longitude:.6f}"
        )

    result: LocationResult = {
        "place_id": place_id,
        "display_name": display_name.strip(),
        "latitude": latitude,
        "longitude": longitude,
        "address": display_name.strip(),
        "source": "OpenStreetMap Nominatim",
        "source_url": source_url,
        "provider": "nominatim",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    name = raw.get("name")
    if isinstance(name, str) and name.strip():
        result["name"] = name.strip()
    return result


def search_destination(query: str) -> dict[str, Any]:
    """Geocode a destination and retain up to five candidates for ambiguity handling."""
    if not isinstance(query, str) or not query.strip():
        raise DestinationDiscoveryError("Destination search requires a non-empty query.")

    url = _setting("NOMINATIM_SEARCH_URL", _NOMINATIM_URL)
    payload, retrieved_at, cached = _fetch_json(
        "Nominatim",
        url,
        {
            "q": query.strip(),
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": 5,
        },
        nominatim=True,
    )
    if not isinstance(payload, list):
        raise DestinationDiscoveryError("Nominatim returned an invalid response.")

    locations: list[LocationResult] = []
    invalid_count = 0
    for raw in payload:
        try:
            locations.append(_nominatim_location(raw, retrieved_at, cached))
        except DestinationDiscoveryError:
            invalid_count += 1
    if payload and not locations:
        raise DestinationDiscoveryError("Nominatim returned unusable location data.")

    status = "not_found" if not locations else "found" if len(locations) == 1 else "ambiguous"
    result: dict[str, Any] = {
        "query": query.strip(),
        "status": status,
        "locations": locations,
        "provider": "nominatim",
        "source": "OpenStreetMap Nominatim",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    if invalid_count:
        result["warnings"] = [
            f"Ignored {invalid_count} malformed Nominatim result(s)."
        ]
    return result


def _overpass_selector(key: str, value: str | None, around: str) -> str:
    tag_filter = f'["{key}"]' if value is None else f'["{key}"="{value}"]'
    return f"nwr{tag_filter}({around});"


def _build_overpass_query(
    latitude: float, longitude: float, radius_m: int, categories: tuple[str, ...]
) -> str:
    around = f"(around:{radius_m},{latitude:.6f},{longitude:.6f})"
    selectors: list[str] = []
    seen: set[tuple[str, str | None]] = set()
    for category in categories:
        for key, value in _CATEGORY_FILTERS[category]:
            selector = (key, value)
            if selector not in seen:
                seen.add(selector)
                selectors.append(_overpass_selector(key, value, around))
    return (
        "[out:json][timeout:20][maxsize:67108864];\n("
        + "\n".join(selectors)
        + "\n);\nout center tags "
        + str(_MAX_RESULTS)
        + ";"
    )


def _normalized_accommodation_types(
    property_types: list[str] | tuple[str, ...] | None,
) -> tuple[str, ...]:
    if property_types is None:
        return tuple(
            property_type
            for property_type in ACCOMMODATION_TYPES
            if property_type != "budget_hotel"
        )
    if not isinstance(property_types, (list, tuple)) or not property_types:
        raise DestinationDiscoveryError("Select at least one accommodation type.")
    unknown = [
        property_type
        for property_type in property_types
        if not isinstance(property_type, str)
        or property_type not in ACCOMMODATION_TYPES
    ]
    if unknown:
        raise DestinationDiscoveryError(
            "Unsupported accommodation type: " + ", ".join(map(str, unknown))
        )
    return tuple(
        property_type
        for property_type in ACCOMMODATION_TYPES
        if property_type in property_types
    )


def _build_accommodation_query(
    latitude: float,
    longitude: float,
    radius_m: int,
    property_types: tuple[str, ...],
) -> str:
    around = f"(around:{radius_m},{latitude:.6f},{longitude:.6f})"
    selectors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for property_type in property_types:
        for key, value in _ACCOMMODATION_FILTERS.get(property_type, ()):
            selector = (key, value)
            if selector not in seen:
                seen.add(selector)
                selectors.append(
                    f'nwr["{key}"="{value}"]{around};'
                )
    return (
        "[out:json][timeout:20][maxsize:67108864];\n("
        + "\n".join(selectors)
        + "\n);\nout center tags "
        + str(_MAX_RESULTS)
        + ";"
    )


def _accommodation_type_for_tags(tags: dict[str, Any]) -> str | None:
    tourism = str(tags.get("tourism", "")).casefold()
    accommodation = str(tags.get("accommodation", "")).casefold()
    homestay = str(tags.get("homestay", "")).casefold()
    if accommodation == "homestay" or homestay == "yes":
        return "homestay"
    return {
        "hotel": "hotel",
        "resort": "resort",
        "hostel": "hostel",
        "guest_house": "guest_house",
        "bed_and_breakfast": "guest_house",
        "apartment": "serviced_apartment",
        "motel": "motel",
        "chalet": "chalet",
        "camp_site": "camp_site",
    }.get(tourism)


def _amenities_from_tags(tags: dict[str, Any]) -> list[str]:
    amenity_tags = (
        ("Wi-Fi", ("internet_access",), {"yes", "wlan", "wifi"}),
        ("Parking", ("parking",), {"yes", "surface", "underground", "street_side"}),
        ("Breakfast", ("breakfast",), {"yes", "included", "available"}),
        ("Swimming pool", ("swimming_pool",), {"yes", "outdoor", "indoor"}),
        ("Fitness centre", ("fitness_centre",), {"yes"}),
        ("Wheelchair access", ("wheelchair",), {"yes", "limited"}),
        ("Pets allowed", ("pets",), {"yes", "allowed"}),
        ("Air conditioning", ("air_conditioning",), {"yes"}),
        ("Kitchen", ("kitchen",), {"yes"}),
        ("Laundry", ("laundry",), {"yes"}),
        ("Sauna", ("sauna",), {"yes"}),
        ("Bar", ("bar",), {"yes"}),
        ("Restaurant", ("restaurant",), {"yes"}),
    )
    amenities = []
    for label, keys, positive_values in amenity_tags:
        if any(
            isinstance(tags.get(key), str)
            and tags[key].strip().casefold() in positive_values
            for key in keys
        ):
            amenities.append(label)
    return amenities


def _distance_km(
    first_latitude: float,
    first_longitude: float,
    second_latitude: float,
    second_longitude: float,
) -> float:
    latitude_delta = math.radians(second_latitude - first_latitude)
    longitude_delta = math.radians(second_longitude - first_longitude)
    first_radians = math.radians(first_latitude)
    second_radians = math.radians(second_latitude)
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(first_radians)
        * math.cos(second_radians)
        * math.sin(longitude_delta / 2) ** 2
    )
    return 6371 * 2 * math.atan2(math.sqrt(haversine), math.sqrt(1 - haversine))


def _overpass_accommodation(
    raw: Any,
    *,
    destination: str,
    center_latitude: float,
    center_longitude: float,
    retrieved_at: str,
    cached: bool,
) -> AccommodationResult | None:
    if not isinstance(raw, dict):
        return None
    element_type = raw.get("type")
    element_id = raw.get("id")
    tags = raw.get("tags")
    if (
        element_type not in {"node", "way", "relation"}
        or isinstance(element_id, bool)
        or not isinstance(element_id, (int, str))
        or not isinstance(tags, dict)
    ):
        return None
    name = tags.get("name")
    property_type = _accommodation_type_for_tags(tags)
    if not isinstance(name, str) or not name.strip() or property_type is None:
        return None

    center = raw.get("center") if isinstance(raw.get("center"), dict) else {}
    try:
        latitude = _coordinate(raw.get("lat", center.get("lat")), "latitude")
        longitude = _coordinate(raw.get("lon", center.get("lon")), "longitude")
    except DestinationDiscoveryError:
        return None

    property_id = f"{element_type}/{element_id}"
    result: AccommodationResult = {
        "property_id": property_id,
        "name": name.strip(),
        "property_type": property_type,
        "latitude": latitude,
        "longitude": longitude,
        "distance_km": round(
            _distance_km(center_latitude, center_longitude, latitude, longitude), 2
        ),
        "amenities": _amenities_from_tags(tags),
        "source": "OpenStreetMap mapped data",
        "source_url": f"https://www.openstreetmap.org/{property_id}",
        "provider": "Overpass API",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
        "photo_status": "illustrative_only",
        "_property_photo_searched": False,
        "destination": destination,
    }
    address = _address_from_tags(tags)
    if address:
        result["address"] = address
    locality = next(
        (
            tags[key].strip()
            for key in ("addr:suburb", "addr:city", "addr:town", "addr:village")
            if isinstance(tags.get(key), str) and tags[key].strip()
        ),
        None,
    )
    if locality:
        result["locality"] = locality
    website = next(
        (
            safe_url
            for key in ("website", "contact:website")
            if (safe_url := _safe_url(tags.get(key))) is not None
        ),
        None,
    )
    if website:
        result["website"] = website
    phone = next(
        (
            tags[key].strip()
            for key in ("phone", "contact:phone")
            if isinstance(tags.get(key), str) and tags[key].strip()
        ),
        None,
    )
    if phone:
        result["phone"] = phone
    return result


def _normalized_categories(categories: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    if categories is None:
        return PLACE_CATEGORIES
    if not isinstance(categories, (list, tuple)) or not categories:
        raise DestinationDiscoveryError("Select at least one place category.")
    unknown = [
        category
        for category in categories
        if not isinstance(category, str) or category not in _CATEGORY_FILTERS
    ]
    if unknown:
        raise DestinationDiscoveryError(
            "Unsupported place category: " + ", ".join(map(str, unknown))
        )
    return tuple(category for category in PLACE_CATEGORIES if category in categories)


def _category_for_tags(tags: dict[str, Any]) -> str | None:
    tourism = str(tags.get("tourism", "")).casefold()
    amenity = str(tags.get("amenity", "")).casefold()
    leisure = str(tags.get("leisure", "")).casefold()
    natural = str(tags.get("natural", "")).casefold()
    waterway = str(tags.get("waterway", "")).casefold()
    accommodation = str(tags.get("accommodation", "")).casefold()

    if accommodation == "homestay" or str(tags.get("homestay", "")).casefold() == "yes":
        return "Homestays"
    if tourism == "resort" or str(tags.get("resort", "")).casefold() == "yes":
        return "Resorts"
    if tourism == "hotel":
        return "Hotels"
    if tourism == "hostel":
        return "Hostels"
    if tourism in {"guest_house", "bed_and_breakfast"}:
        return "Guest houses"
    if tourism == "museum":
        return "Museums"
    if amenity == "restaurant":
        return "Restaurants"
    if amenity == "cafe":
        return "Cafes"
    if natural == "beach" or leisure == "beach_resort":
        return "Beaches"
    if natural == "waterfall" or waterway == "waterfall":
        return "Waterfalls"
    if "historic" in tags:
        return "Historical places"
    if leisure in {"park", "garden"}:
        return "Parks"
    if tourism in {"attraction", "viewpoint", "zoo", "aquarium"} or leisure in {
        "theme_park",
        "water_park",
    }:
        return "Tourist attractions"
    return None


def _address_from_tags(tags: dict[str, Any]) -> str | None:
    full_address = tags.get("addr:full")
    if isinstance(full_address, str) and full_address.strip():
        return full_address.strip()
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb"),
        tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"),
        tags.get("addr:postcode"),
        tags.get("addr:country"),
    ]
    address = ", ".join(
        part.strip() for part in parts if isinstance(part, str) and part.strip()
    )
    return address or None


def _overpass_place(
    raw: Any, retrieved_at: str, cached: bool
) -> PlaceResult | None:
    if not isinstance(raw, dict):
        return None
    element_type = raw.get("type")
    element_id = raw.get("id")
    tags = raw.get("tags")
    if (
        element_type not in {"node", "way", "relation"}
        or element_id is None
        or not isinstance(tags, dict)
    ):
        return None
    name = tags.get("name")
    category = _category_for_tags(tags)
    if not isinstance(name, str) or not name.strip() or category is None:
        return None

    center = raw.get("center") if isinstance(raw.get("center"), dict) else {}
    latitude = raw.get("lat", center.get("lat"))
    longitude = raw.get("lon", center.get("lon"))
    try:
        lat = _coordinate(latitude, "latitude")
        lon = _coordinate(longitude, "longitude")
    except DestinationDiscoveryError:
        return None

    place_id = f"{element_type}/{element_id}"
    result: PlaceResult = {
        "place_id": place_id,
        "name": name.strip(),
        "category": category,
        "latitude": lat,
        "longitude": lon,
        "source": "OpenStreetMap mapped data",
        "source_url": f"https://www.openstreetmap.org/{place_id}",
        "provider": "Overpass API",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    address = _address_from_tags(tags)
    if address:
        result["address"] = address
    locality = next(
        (
            tags[key].strip()
            for key in ("addr:city", "addr:town", "addr:village", "addr:suburb")
            if isinstance(tags.get(key), str) and tags[key].strip()
        ),
        None,
    )
    if locality:
        result["locality"] = locality
    description = tags.get("description")
    if isinstance(description, str) and description.strip():
        result["description"] = description.strip()
    for output_key, candidates in (
        ("website", ("website", "contact:website")),
        ("phone", ("phone", "contact:phone")),
        ("opening_hours", ("opening_hours",)),
    ):
        value = next(
            (
                tags[key].strip()
                for key in candidates
                if isinstance(tags.get(key), str) and tags[key].strip()
            ),
            None,
        )
        if value:
            result[output_key] = value
    return result


def discover_places(
    latitude: float,
    longitude: float,
    categories: list[str] | tuple[str, ...] | None = None,
    radius_m: int = 2500,
) -> dict[str, Any]:
    """Discover named mapped places with one bounded, combined Overpass query."""
    lat = _coordinate(latitude, "latitude")
    lon = _coordinate(longitude, "longitude")
    if (
        not isinstance(radius_m, int)
        or isinstance(radius_m, bool)
        or not 100 <= radius_m <= _MAX_RADIUS_METERS
    ):
        raise DestinationDiscoveryError(
            f"radius_m must be an integer between 100 and {_MAX_RADIUS_METERS}."
        )
    selected_categories = _normalized_categories(categories)
    url = _setting("OVERPASS_API_URL", _OVERPASS_URL)
    query = _build_overpass_query(lat, lon, radius_m, selected_categories)
    payload, retrieved_at, cached = _fetch_json(
        "Overpass API", url, {"data": query}, method="post"
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise DestinationDiscoveryError("Overpass API returned an invalid response.")

    places: list[PlaceResult] = []
    seen_ids: set[str] = set()
    seen_places: set[tuple[str, float, float]] = set()
    invalid_count = 0
    for raw in payload["elements"]:
        place = _overpass_place(raw, retrieved_at, cached)
        if place is None:
            invalid_count += 1
            continue
        if place["category"] not in selected_categories:
            continue
        place_id = place["place_id"]
        duplicate_key = (
            place["name"].casefold(),
            round(place["latitude"], 5),
            round(place["longitude"], 5),
        )
        if place_id in seen_ids or duplicate_key in seen_places:
            continue
        seen_ids.add(place_id)
        seen_places.add(duplicate_key)
        places.append(place)

    if payload["elements"] and not places and invalid_count == len(payload["elements"]):
        raise DestinationDiscoveryError("Overpass API returned unusable place data.")

    with _cache_lock:
        for place in places:
            _place_details_by_id[place["place_id"]] = copy.deepcopy(place)
    result: dict[str, Any] = {
        "status": "found" if places else "not_found",
        "places": places,
        "count": len(places),
        "categories": list(selected_categories),
        "radius_m": radius_m,
        "provider": "Overpass API",
        "source": "OpenStreetMap mapped data",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    if invalid_count:
        result["warnings"] = [
            f"Ignored {invalid_count} malformed Overpass element(s)."
        ]
    return result


def _photo_title_matches_property(photo: PlacePhoto, name: str) -> bool:
    title = photo.get("title", "").casefold()
    normalized_title = re.sub(r"[^a-z0-9]+", " ", title).strip()
    normalized_name = re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()
    return len(normalized_name) >= 5 and normalized_name in normalized_title


def discover_accommodations(
    destination: str,
    *,
    property_types: list[str] | tuple[str, ...] | None = None,
    radius_m: int = 5000,
) -> dict[str, Any]:
    """Discover mapped accommodation and licensed destination photos."""
    if not isinstance(destination, str) or not destination.strip():
        raise DestinationDiscoveryError(
            "Accommodation search requires a non-empty destination.",
            code="invalid_input",
        )
    if (
        not isinstance(radius_m, int)
        or isinstance(radius_m, bool)
        or not 100 <= radius_m <= _MAX_RADIUS_METERS
    ):
        raise DestinationDiscoveryError(
            f"radius_m must be an integer between 100 and {_MAX_RADIUS_METERS}.",
            code="invalid_input",
        )
    selected_types = _normalized_accommodation_types(property_types)
    clean_destination = destination.strip()

    location_result = search_destination(clean_destination)
    locations = location_result.get("locations", [])
    if not locations:
        return {
            "status": "not_found",
            "destination": None,
            "properties": [],
            "count": 0,
            "property_types": list(selected_types),
            "provider": "Overpass API",
            "retrieved_at": location_result.get("retrieved_at"),
            "cache_status": location_result.get("cache_status", "provider_data"),
            "illustrative_photos": [],
            "photo_status": "not_found",
            "price_status": "unavailable",
            "availability_status": "unavailable",
            "message": "No destination match was found. Try adding a region or country.",
            "warnings": [],
        }

    location = locations[0]
    latitude = _coordinate(location.get("latitude"), "latitude")
    longitude = _coordinate(location.get("longitude"), "longitude")
    warnings: list[str] = []
    if len(locations) > 1:
        warnings.append(
            "Nominatim returned multiple destination matches; the highest-ranked "
            "location was used. Add a region or country to refine the search."
        )

    query_types = tuple(
        property_type
        for property_type in selected_types
        if property_type != "budget_hotel"
    )
    properties: list[AccommodationResult] = []
    retrieved_at = str(location_result.get("retrieved_at") or _retrieved_at())
    cached = location_result.get("cache_status") == "cached"
    if query_types:
        url = _setting("OVERPASS_API_URL", _OVERPASS_URL)
        query = _build_accommodation_query(latitude, longitude, radius_m, query_types)
        payload, retrieved_at, cached = _fetch_json(
            "Overpass API", url, {"data": query}, method="post"
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
            raise DestinationDiscoveryError(
                "Overpass API returned an invalid accommodation response.",
                provider="Overpass API",
                code="invalid_response",
            )

        seen_ids: set[str] = set()
        seen_names_and_positions: set[tuple[str, float, float]] = set()
        invalid_count = 0
        selected_set = set(selected_types)
        for raw in payload["elements"]:
            property_data = _overpass_accommodation(
                raw,
                destination=clean_destination,
                center_latitude=latitude,
                center_longitude=longitude,
                retrieved_at=retrieved_at,
                cached=cached,
            )
            if property_data is None:
                invalid_count += 1
                continue
            property_type = property_data["property_type"]
            if not (
                property_type in selected_set
                or property_type == "resort" and "luxury_resort" in selected_set
            ):
                continue
            property_id = property_data["property_id"]
            duplicate_key = (
                property_data["name"].casefold(),
                round(property_data["latitude"], 5),
                round(property_data["longitude"], 5),
            )
            if property_id in seen_ids or duplicate_key in seen_names_and_positions:
                continue
            seen_ids.add(property_id)
            seen_names_and_positions.add(duplicate_key)
            properties.append(property_data)
        if payload["elements"] and not properties and invalid_count == len(payload["elements"]):
            raise DestinationDiscoveryError(
                "Overpass API returned unusable accommodation data.",
                provider="Overpass API",
                code="invalid_response",
            )
        if invalid_count:
            warnings.append(
                f"Ignored {invalid_count} malformed Overpass accommodation record(s)."
            )

    if "budget_hotel" in selected_types:
        warnings.append(
            "OpenStreetMap does not verify hotel price bands; budget classification "
            "and live rates are unavailable."
        )
    if "luxury_resort" in selected_types:
        warnings.append(
            "OpenStreetMap identifies resort properties only; luxury classification "
            "is not verified."
        )
    if "serviced_apartment" in selected_types:
        warnings.append(
            "OpenStreetMap identifies tourist apartments; serviced-apartment status "
            "is not verified."
        )

    illustrative_photos: list[PlacePhoto] = []
    photo_status = "not_found"
    if properties:
        try:
            photo_result = search_destination_photos(
                f"{clean_destination} hotel accommodation", limit=4
            )
            illustrative_photos = photo_result["photos"]
            photo_status = photo_result["status"]
            for property_data in properties:
                matching_photo = next(
                    (
                        photo
                        for photo in illustrative_photos
                        if _photo_title_matches_property(photo, property_data["name"])
                    ),
                    None,
                )
                if matching_photo:
                    property_data["photo"] = matching_photo
                    property_data["photo_status"] = "property_specific"
                    property_data["_property_photo_searched"] = True
        except DestinationDiscoveryError as exc:
            photo_status = "unavailable"
            warnings.append(f"Wikimedia Commons photo search unavailable: {exc}")

    with _cache_lock:
        for property_data in properties:
            _accommodation_details_by_id[property_data["property_id"]] = copy.deepcopy(
                property_data
            )
        while len(_accommodation_details_by_id) > 512:
            _accommodation_details_by_id.pop(next(iter(_accommodation_details_by_id)))

    if location_result.get("warnings"):
        warnings.extend(location_result["warnings"])
    return {
        "status": "found" if properties else "not_found",
        "destination": location,
        "properties": properties,
        "count": len(properties),
        "property_types": list(selected_types),
        "radius_m": radius_m,
        "provider": "Overpass API",
        "source": "OpenStreetMap mapped data",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
        "illustrative_photos": illustrative_photos,
        "photo_status": photo_status,
        "price_status": "unavailable",
        "availability_status": "unavailable",
        "message": (
            "Price and room availability unavailable – visit property website to check."
        ),
        "warnings": warnings,
    }


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return None
    return value.strip()


def _metadata_value(metadata: Any, key: str) -> str | None:
    if not isinstance(metadata, dict):
        return None
    entry = metadata.get(key)
    value = entry.get("value") if isinstance(entry, dict) else entry
    if not isinstance(value, str) or not value.strip():
        return None
    text = html.unescape(re.sub(r"<[^>]*>", "", value)).strip()
    return text or None


def _commons_photo(
    raw: Any, query: str, retrieved_at: str, cached: bool
) -> PlacePhoto | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("title"), str):
        return None
    imageinfo = raw.get("imageinfo")
    if not isinstance(imageinfo, list) or not imageinfo or not isinstance(imageinfo[0], dict):
        return None
    info = imageinfo[0]
    metadata = info.get("extmetadata")
    image_url = _safe_url(info.get("url"))
    thumbnail_url = _safe_url(info.get("thumburl")) or image_url
    source_page_url = _safe_url(info.get("descriptionurl"))
    if source_page_url is None:
        source_page_url = (
            "https://commons.wikimedia.org/wiki/"
            + quote(raw["title"].replace(" ", "_"), safe=":/")
        )
    license_name = _metadata_value(metadata, "LicenseShortName") or _metadata_value(
        metadata, "UsageTerms"
    )
    if not image_url or not thumbnail_url or not license_name:
        return None

    photo: PlacePhoto = {
        "image_url": image_url,
        "thumbnail_url": thumbnail_url,
        "title": raw["title"],
        "license": license_name,
        "source_page_url": source_page_url,
        "source": "Wikimedia Commons",
        "search_query": query,
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    for output_key, metadata_key in (
        ("author", "Artist"),
        ("license_url", "LicenseUrl"),
        ("attribution", "Attribution"),
    ):
        value = _metadata_value(metadata, metadata_key)
        if value:
            if output_key == "license_url":
                safe_license_url = _safe_url(value)
                if safe_license_url:
                    photo[output_key] = safe_license_url
            else:
                photo[output_key] = value
    return photo


def search_destination_photos(query: str, limit: int = 4) -> dict[str, Any]:
    """Search Commons for licensed image results, preserving per-file attribution."""
    if not isinstance(query, str) or not query.strip():
        raise DestinationDiscoveryError("Photo search requires a non-empty query.")
    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= _MAX_PHOTO_RESULTS
    ):
        raise DestinationDiscoveryError(
            f"limit must be an integer between 1 and {_MAX_PHOTO_RESULTS}."
        )

    url = _setting("WIKIMEDIA_COMMONS_API_URL", _COMMONS_URL)
    payload, retrieved_at, cached = _fetch_json(
        "Wikimedia Commons",
        url,
        {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query.strip()}",
            "gsrnamespace": 6,
            "gsrlimit": limit,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": 640,
            "iiextmetadatafilter": (
                "Artist|Attribution|LicenseShortName|LicenseUrl|UsageTerms"
            ),
        },
    )
    if not isinstance(payload, dict):
        raise DestinationDiscoveryError("Wikimedia Commons returned an invalid response.")
    if payload.get("error"):
        raise DestinationDiscoveryError("Wikimedia Commons rejected the search.")
    query_data = payload.get("query")
    pages = query_data.get("pages") if isinstance(query_data, dict) else None
    if pages is None:
        pages = []
    if not isinstance(pages, list):
        raise DestinationDiscoveryError("Wikimedia Commons returned invalid image data.")

    photos: list[PlacePhoto] = []
    invalid_count = 0
    for page in pages:
        photo = _commons_photo(page, query.strip(), retrieved_at, cached)
        if photo is None:
            invalid_count += 1
            continue
        photos.append(photo)
        if len(photos) >= limit:
            break
    if pages and not photos and invalid_count == len(pages):
        raise DestinationDiscoveryError(
            "Wikimedia Commons returned images without usable license metadata."
        )
    result: dict[str, Any] = {
        "status": "found" if photos else "not_found",
        "query": query.strip(),
        "photos": photos,
        "count": len(photos),
        "provider": "Wikimedia Commons",
        "source": "Wikimedia Commons",
        "retrieved_at": retrieved_at,
        "cache_status": _cache_status(cached),
    }
    if invalid_count:
        result["warnings"] = [
            f"Ignored {invalid_count} image result(s) without usable metadata."
        ]
    return result


def get_accommodation_details(property_id: str) -> AccommodationResult:
    """Load a discovered property and lazily search for an identity-matched photo."""
    if not isinstance(property_id, str) or not re.fullmatch(
        r"(?:node|way|relation)/[1-9][0-9]*",
        property_id.strip(),
    ):
        raise DestinationDiscoveryError(
            "property_id must be a valid OpenStreetMap element identifier.",
            provider="OpenStreetMap Overpass",
            code="invalid_property_id",
        )
    clean_property_id = property_id.strip()
    with _cache_lock:
        property_data = _accommodation_details_by_id.get(clean_property_id)
        if property_data is None:
            raise DestinationDiscoveryError(
                "Accommodation details are unavailable; search the destination again first.",
                provider="OpenStreetMap Overpass",
                code="property_not_found",
            )
        property_data = copy.deepcopy(property_data)

    if not property_data.get("_property_photo_searched"):
        photo_warnings: list[str] = []
        try:
            photo_result = search_destination_photos(
                f'"{property_data["name"]}" {property_data["destination"]}',
                limit=4,
            )
            matching_photo = next(
                (
                    photo
                    for photo in photo_result["photos"]
                    if _photo_title_matches_property(photo, property_data["name"])
                ),
                None,
            )
            property_data["photo"] = matching_photo
            property_data["photo_status"] = (
                "property_specific" if matching_photo else "illustrative_only"
            )
            if not matching_photo:
                property_data["photo_message"] = (
                    "No Commons file title identifies this property; use an "
                    "illustrative destination image instead."
                )
        except DestinationDiscoveryError as exc:
            property_data["photo"] = None
            property_data["photo_status"] = "unavailable"
            photo_warnings.append(f"Wikimedia Commons photo search unavailable: {exc}")
        property_data["_property_photo_searched"] = True
        if photo_warnings:
            property_data["warnings"] = photo_warnings
        with _cache_lock:
            _accommodation_details_by_id[clean_property_id] = copy.deepcopy(
                property_data
            )

    property_data.pop("_property_photo_searched", None)
    return property_data


def get_place_details(place_id: str) -> PlaceResult:
    """Return a place from the most recent discovery response without another API call."""
    if not isinstance(place_id, str) or not re.fullmatch(
        r"(?:node|way|relation)/[1-9][0-9]*",
        place_id.strip(),
    ):
        raise DestinationDiscoveryError(
            "place_id must be a valid OpenStreetMap element identifier.",
            provider="OpenStreetMap Overpass",
            code="invalid_place_id",
        )
    with _cache_lock:
        place = _place_details_by_id.get(place_id.strip())
        if place is None:
            raise DestinationDiscoveryError(
                "Place details are unavailable; discover the place again first."
            )
        return copy.deepcopy(place)


def get_destination_overview(destination: str) -> dict[str, Any]:
    """Combine destination geocoding and image results, allowing partial results."""
    location_result = search_destination(destination)
    if location_result["status"] == "not_found":
        photo_result: dict[str, Any] = {
            "status": "unavailable",
            "photos": [],
            "count": 0,
            "message": "Photo search was skipped because no destination was found.",
        }
    else:
        try:
            photo_result = search_destination_photos(destination)
        except DestinationDiscoveryError as exc:
            photo_result = {
                "status": "unavailable",
                "photos": [],
                "count": 0,
                "message": str(exc),
            }
    return {
        "status": (
            "not_found"
            if location_result["status"] == "not_found"
            else "partial"
            if photo_result["status"] == "unavailable"
            else "available"
        ),
        "destination": location_result,
        "photos": photo_result,
    }


def map_tile_settings() -> dict[str, str]:
    """Return configurable tile URL and attribution for the React map."""
    _load_environment()
    custom_url = os.getenv("OSM_TILE_URL")
    custom_attribution = os.getenv("OSM_TILE_ATTRIBUTION")
    if (
        custom_url
        and custom_url.strip() != _OSM_TILE_URL
        and not (custom_attribution and custom_attribution.strip())
    ):
        raise DestinationDiscoveryError(
            "OSM_TILE_ATTRIBUTION is required when OSM_TILE_URL is customized."
        )
    return {
        "url": _setting("OSM_TILE_URL", _OSM_TILE_URL),
        "attribution": _setting("OSM_TILE_ATTRIBUTION", _OSM_ATTRIBUTION),
    }


def _clear_cache() -> None:
    """Clear provider and place caches; intended for deterministic unit tests."""
    global _last_nominatim_request
    with _cache_lock:
        _cache.clear()
        _place_details_by_id.clear()
        _accommodation_details_by_id.clear()
    with _nominatim_lock:
        _last_nominatim_request = 0.0
