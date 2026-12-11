"""Preview and explicitly confirm AI itinerary changes."""

from __future__ import annotations

import threading
import time
from uuid import uuid4
from typing import Any

from ai_agent.database_adapter import (
    build_persisted_agent_state,
    itinerary_to_backend_days,
    trip_details_to_create_input,
)
from ai_agent.database_service import (
    preview_saved_trip_replanning,
    validate_replan_output,
)
from backend import (
    ItineraryItemInput,
    get_trip_workspace,
    update_saved_trip_full,
)
from api.errors import ApiServiceError
from api.services.trips import _workspace_payload

_PROPOSAL_TTL_SECONDS = 3600
_MAX_PENDING_PROPOSALS = 200
_proposals: dict[str, tuple[float, int, dict[str, Any]]] = {}
_proposals_lock = threading.Lock()


def preview_trip_change(
    trip_id: int,
    message: str,
    conversation_history: list[dict[str, str]],
) -> dict[str, Any]:
    preview = preview_saved_trip_replanning(
        trip_id,
        message,
        conversation_history=conversation_history,
    )
    status = str(preview.get("status", "error"))
    agent_result = preview.get("agent_result")
    if status not in {"complete", "partial"} or validate_replan_output(agent_result):
        message_text = (
            (agent_result or {}).get("message")
            or preview.get("error")
            or f"The assistant could not create a valid proposal ({status})."
        )
        return {
            "status": status,
            "message": message_text,
            "proposal_id": None,
            "proposal": agent_result,
        }

    preview["conversation_history"] = [
        *conversation_history,
        {"role": "user", "content": message},
        {
            "role": "assistant",
            "content": agent_result.get("message") or "Review the proposed trip changes.",
        },
    ]
    proposal_id = uuid4().hex
    now = time.monotonic()
    with _proposals_lock:
        expired = [
            key for key, (expires_at, _, _) in _proposals.items() if expires_at <= now
        ]
        for key in expired:
            _proposals.pop(key, None)
        if len(_proposals) >= _MAX_PENDING_PROPOSALS:
            oldest = min(_proposals, key=lambda key: _proposals[key][0])
            _proposals.pop(oldest, None)
        _proposals[proposal_id] = (
            now + _PROPOSAL_TTL_SECONDS,
            trip_id,
            preview,
        )
    return {
        "status": status,
        "message": agent_result.get("message") or "Review the proposed trip changes.",
        "proposal_id": proposal_id,
        "proposal": agent_result,
    }


def confirm_trip_change(trip_id: int, proposal_id: str) -> dict[str, Any]:
    now = time.monotonic()
    with _proposals_lock:
        stored = _proposals.get(proposal_id)
        if stored and stored[0] <= now:
            _proposals.pop(proposal_id, None)
            stored = None
    if stored is None or stored[1] != trip_id:
        raise ApiServiceError(
            "proposal_expired",
            "This proposal is no longer available. Ask the assistant to create a new one.",
            409,
        )

    preview = stored[2]
    agent_result = preview["agent_result"]
    workspace = preview["workspace"]
    trip_details = agent_result["updated_trip_context"]
    itinerary = agent_result["itinerary"]
    trip_input = trip_details_to_create_input(
        trip_details,
        itinerary,
        title=workspace.trip.title,
    )
    days = itinerary_to_backend_days(itinerary)

    mapped_items_by_day: dict[int, list[dict[str, Any]]] = {}
    for old_day in workspace.trip.days:
        retained = [
            item
            for item in old_day.get("items", [])
            if isinstance(item.get("metadata"), dict)
            and item["metadata"].get("place_id")
        ]
        if retained:
            mapped_items_by_day[int(old_day["day_number"])] = retained

    for day in days:
        for item_data in mapped_items_by_day.get(day.day_number, []):
            item = ItineraryItemInput(
                order_index=max(
                    (existing.order_index for existing in day.items),
                    default=0,
                )
                + 1,
                title=item_data["title"],
                time_slot=item_data.get("time_slot"),
                category=item_data.get("category"),
                location=item_data.get("location"),
                description=item_data.get("description"),
                estimated_cost=item_data.get("estimated_cost"),
                notes=item_data.get("notes"),
                metadata=item_data["metadata"],
            )
            day.items.append(item)

    messages = list(preview.get("conversation_history") or [])
    state = build_persisted_agent_state(agent_result)
    state["messages"] = messages
    try:
        updated_workspace = update_saved_trip_full(
            trip_id,
            days=days,
            thread_id=f"trip-{trip_id}",
            state=state,
            destination=trip_input.destination,
            origin=trip_input.origin,
            start_date=trip_input.start_date,
            end_date=trip_input.end_date,
            num_days=trip_input.num_days,
            num_travellers=trip_input.num_travellers,
            budget=trip_input.budget,
            interests=trip_input.interests,
            preferences=trip_input.preferences,
            summary=agent_result.get("message"),
        )
    except (ValueError, KeyError) as exc:
        raise ApiServiceError("replan_persistence_failed", str(exc), 422) from exc

    with _proposals_lock:
        _proposals.pop(proposal_id, None)
    return _workspace_payload(updated_workspace)
