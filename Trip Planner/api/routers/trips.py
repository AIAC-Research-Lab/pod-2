"""Trip, itinerary, and AI assistant API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from api.errors import ApiServiceError
from api.schemas import (
    ChatRequest,
    ChatResponse,
    ConfirmReplanRequest,
    DayPatchRequest,
    ItineraryItemRequest,
    ItineraryItemPatchRequest,
    ItineraryRequest,
    ItineraryResponse,
    PlaceActivityRequest,
    TransportSelectionRequest,
    TripListResponse,
    TripPatchRequest,
    TripPlanRequest,
    TripWorkspaceResponse,
)
from api.services.agent import confirm_trip_change, preview_trip_change
from api.services.trips import (
    append_place_activity,
    append_discovered_place,
    get_itinerary_payload,
    get_trip_payload,
    list_trip_payloads,
    patch_itinerary_day,
    patch_itinerary_item,
    patch_trip,
    plan_trip,
    remove_itinerary_day,
    remove_itinerary_item,
    remove_trip,
    replace_itinerary,
    save_transport_selection,
)
from backend import get_trip_workspace
from api.services.trips import _workspace_payload

router = APIRouter(tags=["trips"])


@router.post("/trips", response_model=TripWorkspaceResponse)
def create_trip(payload: TripPlanRequest) -> dict[str, Any]:
    return plan_trip(payload)


@router.get("/trips", response_model=TripListResponse)
def list_trips() -> dict[str, Any]:
    return {"trips": list_trip_payloads()}


@router.get("/trips/{trip_id}", response_model=TripWorkspaceResponse)
def get_trip(trip_id: int) -> dict[str, Any]:
    return get_trip_payload(trip_id)


@router.patch("/trips/{trip_id}", response_model=TripWorkspaceResponse)
def update_trip(trip_id: int, payload: TripPatchRequest) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    return patch_trip(trip_id, changes)


@router.delete("/trips/{trip_id}", status_code=204)
def delete_trip(trip_id: int) -> None:
    remove_trip(trip_id)


@router.get("/trips/{trip_id}/itinerary", response_model=ItineraryResponse)
def get_itinerary(trip_id: int) -> dict[str, Any]:
    return get_itinerary_payload(trip_id)


@router.put("/trips/{trip_id}/itinerary", response_model=ItineraryResponse)
def put_itinerary(trip_id: int, payload: ItineraryRequest) -> dict[str, Any]:
    days: list[dict[str, Any]] = []
    for day in payload.days:
        day_data = day.model_dump(mode="json")
        days.append(day_data)
    return replace_itinerary(trip_id, days)


@router.post("/trips/{trip_id}/itinerary/days/{day_number}/items")
def add_itinerary_activity(
    trip_id: int,
    day_number: int,
    item: ItineraryItemRequest,
) -> dict[str, Any]:
    return append_place_activity(trip_id, day_number, item.model_dump())


@router.post("/trips/{trip_id}/days/{day_id}/places", status_code=201)
def add_discovered_place_to_day(
    trip_id: int,
    day_id: int,
    payload: PlaceActivityRequest,
) -> dict[str, Any]:
    photo = (
        payload.photo.model_dump(mode="json", exclude_none=True)
        if payload.photo is not None
        else None
    )
    return append_discovered_place(trip_id, day_id, payload.place_id, photo)


@router.patch("/itinerary/days/{day_id}", status_code=204)
def patch_day(day_id: int, payload: DayPatchRequest) -> None:
    patch_itinerary_day(day_id, payload.model_dump(exclude_unset=True))


@router.delete("/itinerary/days/{day_id}", status_code=204)
def delete_itinerary_day(day_id: int) -> None:
    remove_itinerary_day(day_id)


@router.patch("/itinerary/items/{item_id}", status_code=204)
def patch_item(item_id: int, payload: ItineraryItemPatchRequest) -> None:
    patch_itinerary_item(item_id, payload.model_dump(exclude_unset=True))


@router.delete("/itinerary/items/{item_id}", status_code=204)
def delete_itinerary_item(item_id: int) -> None:
    remove_itinerary_item(item_id)


@router.post("/trips/{trip_id}/chat", response_model=ChatResponse)
def trip_chat(trip_id: int, payload: ChatRequest) -> dict[str, Any]:
    history = [message.model_dump() for message in payload.conversation_history]
    result = preview_trip_change(trip_id, payload.message, history)
    return result


@router.post("/trips/{trip_id}/replan", response_model=TripWorkspaceResponse)
def confirm_replan(
    trip_id: int,
    payload: ConfirmReplanRequest,
) -> dict[str, Any]:
    return confirm_trip_change(trip_id, payload.proposal_id)


@router.get("/trips/{trip_id}/budget")
def get_trip_budget(trip_id: int) -> dict[str, Any]:
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}")
    if workspace is None:
        raise ApiServiceError("trip_not_found", f"Trip {trip_id} was not found.", 404)
    state = workspace.agent_state or {}
    estimate = state.get("cost_estimate") or {}
    context = state.get("updated_trip_context") or {}
    preferences = workspace.trip.preferences or {}
    target = context.get("budget_amount", preferences.get("budget_amount"))
    total = estimate.get("total_amount")
    categories = {
        str(key): float(value)
        for key, value in (estimate.get("breakdown") or {}).items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    selected_transport = preferences.get("selected_transport")
    if isinstance(selected_transport, dict):
        selected_amount = selected_transport.get("price")
        selected_currency = selected_transport.get("currency")
        if (
            isinstance(selected_amount, (int, float))
            and not isinstance(selected_amount, bool)
            and selected_amount > 0
        ):
            previous_transport = categories.get("transport")
            categories["transport"] = float(selected_amount)
            if isinstance(total, (int, float)) and not isinstance(total, bool):
                total = (
                    float(total) - previous_transport + float(selected_amount)
                    if previous_transport is not None
                    else float(total) + float(selected_amount)
                )
            elif categories:
                total = sum(categories.values())
        else:
            selected_currency = None
    else:
        selected_currency = None

    currency = (
        context.get("budget_currency")
        or preferences.get("budget_currency")
        or selected_currency
    )
    remaining = target - total if isinstance(target, (int, float)) and isinstance(total, (int, float)) else None
    return {
        "trip_id": trip_id,
        "currency": currency,
        "target_budget": target,
        "estimated_total": total,
        "remaining_budget": max(remaining, 0) if remaining is not None else None,
        "over_budget_by": abs(remaining) if remaining is not None and remaining < 0 else None,
        "categories": categories,
        "is_simulated": bool(estimate.get("is_simulated", False))
        or (
            isinstance(selected_transport, dict)
            and selected_transport.get("data_status")
            in {"cached_test_provider_data", "user_estimate"}
        ),
        "disclaimer": estimate.get("disclaimer")
        or (
            "Transport uses a test-provider offer or a user-assumption-based estimate."
            if isinstance(selected_transport, dict)
            else None
        ),
    }


@router.post("/trips/{trip_id}/transport-selection", response_model=TripWorkspaceResponse)
def persist_transport_selection(
    trip_id: int,
    payload: TransportSelectionRequest,
) -> dict[str, Any]:
    return save_transport_selection(
        trip_id,
        payload.result.model_dump(mode="json", exclude_none=True),
    )
