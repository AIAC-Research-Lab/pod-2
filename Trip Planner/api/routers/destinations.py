"""Destination provider API routes."""

from fastapi import APIRouter, Query

from api.errors import ApiServiceError
from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    PLACE_CATEGORIES,
    discover_places,
    get_place_details,
    map_tile_settings,
    search_destination,
    search_destination_photos,
)

router = APIRouter(prefix="/destinations", tags=["destinations"])


@router.get("/search")
def destination_search(
    query: str = Query(min_length=1, max_length=160),
) -> dict:
    try:
        return search_destination(query)
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(
            exc.code,
            str(exc),
            503 if exc.retryable else 502,
        ) from exc


@router.get("/places")
def destination_places(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    categories: list[str] = Query(default=list(PLACE_CATEGORIES)),
    radius_m: int = Query(default=2500, ge=100, le=10_000),
) -> dict:
    try:
        return discover_places(
            latitude,
            longitude,
            categories=categories,
            radius_m=radius_m,
        )
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(
            exc.code,
            str(exc),
            503 if exc.retryable else 502,
        ) from exc


@router.get("/places/{place_id:path}")
def destination_place_details(place_id: str) -> dict:
    try:
        return get_place_details(place_id)
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(
            "place_not_found",
            "Mapped place details are unavailable; discover the place again first.",
            404,
        ) from exc


@router.get("/photos")
def destination_photos(
    query: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=6, ge=1, le=10),
) -> dict:
    try:
        return search_destination_photos(query, limit=limit)
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(
            exc.code,
            str(exc),
            503 if exc.retryable else 502,
        ) from exc


@router.get("/map-config")
def destination_map_config() -> dict[str, str]:
    try:
        return map_tile_settings()
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(exc.code, str(exc), 500) from exc
