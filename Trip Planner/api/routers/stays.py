"""Mapped accommodation discovery and saved-trip routes."""

from datetime import date as Date

from fastapi import APIRouter, Query

from api.errors import ApiServiceError
from api.schemas import (
    AccommodationDetailResponse,
    AccommodationProvidersResponse,
    AccommodationSearchResponse,
    AccommodationSelectionRequest,
    AccommodationType,
    TripWorkspaceResponse,
)
from api.services.accommodation import save_accommodation_selection
from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    discover_accommodations,
    get_accommodation_details,
)

router = APIRouter(tags=["stays"])


def _discovery_error(exc: DestinationDiscoveryError) -> ApiServiceError:
    if exc.code == "invalid_input":
        status_code = 422
    else:
        status_code = 503 if exc.retryable else 502
    return ApiServiceError(exc.code, str(exc), status_code)


@router.get("/stays/search", response_model=AccommodationSearchResponse)
def search_stays(
    destination: str = Query(min_length=1, max_length=160),
    check_in: Date = Query(),
    check_out: Date = Query(),
    guests: int = Query(default=2, ge=1, le=20),
    rooms: int = Query(default=1, ge=1, le=10),
    property_types: list[AccommodationType] = Query(default=[]),
    radius_m: int = Query(default=5000, ge=100, le=10_000),
) -> dict:
    if check_in < Date.today():
        raise ApiServiceError(
            "invalid_stay_dates", "Check-in date must not be in the past.", 422
        )
    if check_out <= check_in:
        raise ApiServiceError(
            "invalid_stay_dates", "Check-out date must be after check-in.", 422
        )
    if rooms > guests:
        raise ApiServiceError(
            "invalid_guest_room_count",
            "Room count cannot exceed guest count.",
            422,
        )
    try:
        return discover_accommodations(
            destination,
            property_types=property_types or None,
            radius_m=radius_m,
        )
    except DestinationDiscoveryError as exc:
        raise _discovery_error(exc) from exc


@router.get("/stays/providers", response_model=AccommodationProvidersResponse)
def stay_providers() -> dict:
    return {
        "providers": [
            {
                "provider": "OpenStreetMap Nominatim",
                "role": "Destination geocoding",
                "status": "available",
                "source_url": "https://nominatim.openstreetmap.org/",
                "cache_ttl_seconds": 900,
                "notes": "Public usage policy limits requests to one per second.",
            },
            {
                "provider": "OpenStreetMap Overpass API",
                "role": "Mapped property details",
                "status": "available",
                "source_url": "https://overpass-api.de/",
                "cache_ttl_seconds": 900,
                "notes": "Results include only information mapped in OpenStreetMap.",
            },
            {
                "provider": "Wikimedia Commons",
                "role": "Licensed property and illustrative photographs",
                "status": "available",
                "source_url": "https://commons.wikimedia.org/",
                "cache_ttl_seconds": 900,
                "notes": "Property-specific photos are shown only when the file title identifies the property.",
            },
        ],
        "price_status": "unavailable",
        "availability_status": "unavailable",
    }


@router.get(
    "/stays/{property_id:path}",
    response_model=AccommodationDetailResponse,
)
def stay_details(property_id: str) -> dict:
    try:
        return get_accommodation_details(property_id)
    except DestinationDiscoveryError as exc:
        if exc.code == "invalid_property_id":
            raise ApiServiceError(exc.code, str(exc), 422) from exc
        if exc.code == "property_not_found":
            raise ApiServiceError(
                "accommodation_not_found",
                "Accommodation details are unavailable; search the destination again first.",
                404,
            ) from exc
        raise _discovery_error(exc) from exc


@router.post(
    "/trips/{trip_id}/accommodation",
    response_model=TripWorkspaceResponse,
)
def save_stay(
    trip_id: int,
    payload: AccommodationSelectionRequest,
) -> dict:
    return save_accommodation_selection(
        trip_id,
        property_id=payload.property_id,
        check_in=payload.check_in.isoformat(),
        check_out=payload.check_out.isoformat(),
        guests=payload.guests,
        rooms=payload.rooms,
    )
