"""Accommodation discovery and saved-trip integration."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from api.errors import ApiServiceError
from api.services.trips import get_trip_payload
from backend import get_trip_workspace, update_saved_trip
from backend.exceptions import BackendError
from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    get_accommodation_details,
)


def save_accommodation_selection(
    trip_id: int,
    *,
    property_id: str,
    check_in: str,
    check_out: str,
    guests: int,
    rooms: int,
) -> dict[str, Any]:
    """Persist mapped property metadata and stay dates, never rates or availability."""
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)

    try:
        property_data = get_accommodation_details(property_id)
    except DestinationDiscoveryError as exc:
        if exc.code == "invalid_property_id":
            raise ApiServiceError("invalid_property_id", str(exc), 422) from exc
        raise ApiServiceError(
            "accommodation_not_found",
            "Accommodation details are unavailable; search the destination again first.",
            404,
        ) from exc

    retained_fields = (
        "property_id",
        "name",
        "property_type",
        "address",
        "locality",
        "latitude",
        "longitude",
        "website",
        "phone",
        "amenities",
        "provider",
        "source",
        "source_url",
        "retrieved_at",
        "cache_status",
    )
    selected: dict[str, Any] = {
        key: property_data[key]
        for key in retained_fields
        if key in property_data
    }
    if property_data.get("photo") is not None:
        selected["photo"] = property_data["photo"]
    selected.update(
        {
            "check_in": check_in,
            "check_out": check_out,
            "guests": guests,
            "rooms": rooms,
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    )

    preferences = dict(workspace.trip.preferences or {})
    preferences["selected_accommodation"] = selected
    try:
        updated = update_saved_trip(trip_id, preferences=preferences)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError(
            "accommodation_not_saved",
            "The selected accommodation could not be saved.",
            422,
        ) from exc
    if not updated:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)
    return get_trip_payload(trip_id)
