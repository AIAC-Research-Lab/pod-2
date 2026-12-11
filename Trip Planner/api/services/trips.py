"""Trip and itinerary operations backed by the existing SQLite service layer."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict
from datetime import date, datetime, timezone
from typing import Any

from ai_agent.database_adapter import workspace_to_agent_context
from ai_agent.database_service import create_trip_with_agent, load_saved_trip
from backend import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripNotFoundError,
    TripWorkspace,
    add_activity_to_day,
    delete_activity,
    delete_day,
    delete_saved_trip,
    get_trip_workspace,
    initialize_backend,
    list_saved_trips,
    replace_trip_itinerary,
    update_activity,
    update_day,
    update_saved_trip,
)
from backend.exceptions import BackendError
from backend.models import itinerary_days_from_list
from api.errors import ApiServiceError
from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    get_place_details,
)

logger = logging.getLogger(__name__)


def _workspace_payload(workspace: TripWorkspace) -> dict[str, Any]:
    return {
        "trip": asdict(workspace.trip),
        "thread_id": workspace.thread_id,
        "agent_state": workspace.agent_state,
        "agent_context": workspace_to_agent_context(workspace),
    }


def get_trip_payload(trip_id: int) -> dict[str, Any]:
    initialize_backend()
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)
    return _workspace_payload(workspace)


def list_trip_payloads() -> list[dict[str, Any]]:
    initialize_backend()
    return [asdict(trip) for trip in list_saved_trips()]


def plan_trip(payload: Any) -> dict[str, Any]:
    start_date = payload.start_date
    end_date = payload.end_date
    duration = (end_date - start_date).days + 1
    user_request = (
        f"Plan a trip from {payload.origin.strip()} to {payload.destination.strip()}, "
        f"from {start_date.isoformat()} through {end_date.isoformat()} "
        f"({duration} days), for {payload.num_travellers} travellers. "
        f"Total budget: {payload.budget_amount:g} {payload.currency.upper()}. "
        f"Interests: {', '.join(payload.interests)}."
    )
    structured_trip_request = {
        "departure_city": payload.origin.strip(),
        "destination": payload.destination.strip(),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "traveller_count": payload.num_travellers,
        "budget_amount": payload.budget_amount,
        "budget_currency": payload.currency.upper(),
        "interests": list(payload.interests),
        "duration_days": duration,
        "preferences": dict(payload.preferences),
    }
    try:
        created = create_trip_with_agent(
            user_request,
            interests=payload.interests,
            structured_trip_request=structured_trip_request,
        )
    except Exception as exc:
        logger.exception("AI trip planning failed")
        raise ApiServiceError(
            "planner_failed",
            "The AI planner could not complete this request.",
            502,
        ) from exc

    trip_id = created.get("trip_id")
    if trip_id is None:
        agent_result = created.get("agent_result") or {}
        status = agent_result.get("status", "provider_failed")
        message = agent_result.get("message") or "The AI planner did not create an itinerary."
        raise ApiServiceError(f"planner_{status}", message, 422)

    workspace = get_trip_workspace(int(trip_id), thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError(
            "trip_reload_failed",
            "The trip was saved but could not be reloaded.",
            500,
        )
    if payload.preferences:
        preferences = dict(workspace.trip.preferences or {})
        preferences.update(payload.preferences)
        update_saved_trip(int(trip_id), preferences=preferences)
        workspace = get_trip_workspace(int(trip_id), thread_id=f"trip-{trip_id}")
        if workspace is None:
            raise ApiServiceError(
                "trip_reload_failed",
                "The saved trip preferences could not be reloaded.",
                500,
            )
    result = _workspace_payload(workspace)
    result["agent_result"] = created.get("agent_result")
    return result


def patch_trip(trip_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    clean_changes = dict(changes)
    for key in ("start_date", "end_date"):
        if isinstance(clean_changes.get(key), date):
            clean_changes[key] = clean_changes[key].isoformat()
    try:
        changed = update_saved_trip(trip_id, **clean_changes)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError("invalid_trip_update", str(exc), 422) from exc
    if not changed:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)
    return get_trip_payload(trip_id)


def remove_trip(trip_id: int) -> None:
    if not delete_saved_trip(trip_id):
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)


def get_itinerary_payload(trip_id: int) -> dict[str, Any]:
    payload = get_trip_payload(trip_id)
    return {"trip_id": trip_id, "days": payload["trip"]["days"]}


def replace_itinerary(trip_id: int, days: list[dict[str, Any]]) -> dict[str, Any]:
    get_trip_payload(trip_id)
    try:
        replace_trip_itinerary(trip_id, itinerary_days_from_list(days))
    except (BackendError, ValueError) as exc:
        raise ApiServiceError("invalid_itinerary", str(exc), 422) from exc
    return get_itinerary_payload(trip_id)


def append_place_activity(
    trip_id: int,
    day_number: int,
    item_data: dict[str, Any],
) -> dict[str, Any]:
    try:
        item = ItineraryItemInput(**item_data)
        item_id = add_activity_to_day(trip_id, day_number, item)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError("activity_not_added", str(exc), 422) from exc
    return {"item_id": item_id, **get_itinerary_payload(trip_id)}


def append_discovered_place(
    trip_id: int,
    day_id: int,
    place_id: str,
    photo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)

    day = next(
        (candidate for candidate in workspace.trip.days if candidate["id"] == day_id),
        None,
    )
    if day is None:
        raise ApiServiceError(
            "day_not_found",
            f"Itinerary day {day_id} was not found for trip {trip_id}.",
            404,
        )

    try:
        place = get_place_details(place_id)
    except DestinationDiscoveryError as exc:
        raise ApiServiceError(
            "place_not_found",
            "Mapped place details are unavailable; discover the place again first.",
            404,
        ) from exc

    if place.get("place_id") != place_id:
        raise ApiServiceError("place_not_found", "Mapped place was not found.", 404)

    metadata_fields = (
        "place_id",
        "latitude",
        "longitude",
        "address",
        "locality",
        "website",
        "phone",
        "opening_hours",
        "source",
        "source_url",
        "provider",
        "retrieved_at",
        "cache_status",
    )
    metadata = {
        key: place[key]
        for key in metadata_fields
        if key in place
    }
    if photo is not None:
        metadata["photo"] = photo

    try:
        item_id = add_activity_to_day(
            trip_id,
            int(day["day_number"]),
            ItineraryItemInput(
                order_index=0,
                title=place["name"],
                category=place.get("category"),
                location=place.get("address") or place.get("locality"),
                description=place.get("description"),
                metadata=metadata,
            ),
        )
    except (BackendError, ValueError, KeyError) as exc:
        raise ApiServiceError("activity_not_added", str(exc), 422) from exc
    return {"item_id": item_id, **get_itinerary_payload(trip_id)}


def save_transport_selection(
    trip_id: int,
    result_data: dict[str, Any],
) -> dict[str, Any]:
    """Persist only a selected, priced transport result in trip preferences."""
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)

    mode = result_data.get("mode")
    provider = result_data.get("provider")
    if (
        (
            mode == "flight"
            and provider
            not in {
                "Amadeus Self-Service Test API",
                "Amadeus Self-Service API",
            }
        )
        or (
            mode == "road"
            and provider != "OSRM public routing service"
        )
    ):
        raise ApiServiceError(
            "unsupported_transport_provider",
            "Only results from the configured Amadeus test API or OSRM can update a trip budget.",
            422,
        )

    currency = str(result_data.get("currency") or "").upper()
    preferences = dict(workspace.trip.preferences or {})
    trip_currency = str(preferences.get("budget_currency") or "").upper()
    if not trip_currency:
        match = re.search(r"\b([A-Za-z]{3})\s*$", workspace.trip.budget or "")
        if match:
            trip_currency = match.group(1).upper()
    if trip_currency and currency != trip_currency:
        raise ApiServiceError(
            "transport_currency_mismatch",
            f"The selected transport result is in {currency}, but this trip budget is in {trip_currency}.",
            422,
        )

    retained_fields = (
        "mode",
        "provider",
        "origin",
        "destination",
        "departure",
        "arrival",
        "duration",
        "duration_seconds",
        "distance",
        "distance_unit",
        "price",
        "currency",
        "stops",
        "availability_status",
        "data_status",
        "source_url",
        "retrieved_at",
        "cache_status",
        "warnings",
        "airline",
        "airline_code",
        "flight_numbers",
    )
    selected = {
        key: result_data[key]
        for key in retained_fields
        if key in result_data
    }
    selected["selected_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    preferences["selected_transport"] = selected
    try:
        updated = update_saved_trip(trip_id, preferences=preferences)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError(
            "transport_selection_not_saved",
            "The selected transport estimate could not be saved.",
            422,
        ) from exc
    if not updated:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)
    return get_trip_payload(trip_id)


def patch_itinerary_day(day_id: int, changes: dict[str, Any]) -> None:
    if isinstance(changes.get("date"), date):
        changes["date"] = changes["date"].isoformat()
    try:
        updated = update_day(day_id, **changes)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError("invalid_day_update", str(exc), 422) from exc
    if not updated:
        raise ApiServiceError("day_not_found", f"Itinerary day {day_id} was not found.", 404)


def remove_itinerary_day(day_id: int) -> None:
    if not delete_day(day_id):
        raise ApiServiceError("day_not_found", f"Itinerary day {day_id} was not found.", 404)


def patch_itinerary_item(item_id: int, changes: dict[str, Any]) -> None:
    try:
        updated = update_activity(item_id, **changes)
    except (BackendError, ValueError) as exc:
        raise ApiServiceError("invalid_activity_update", str(exc), 422) from exc
    if not updated:
        raise ApiServiceError(
            "activity_not_found",
            f"Itinerary activity {item_id} was not found.",
            404,
        )


def remove_itinerary_item(item_id: int) -> None:
    if not delete_activity(item_id):
        raise ApiServiceError(
            "activity_not_found",
            f"Itinerary activity {item_id} was not found.",
            404,
        )
