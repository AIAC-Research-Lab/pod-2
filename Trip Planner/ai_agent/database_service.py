"""Coordinate agent runs with saved trips and backend persistence."""


from datetime import date as date_type
import math
from pathlib import Path
from typing import Any

from backend import (
    create_saved_trip,
    initialize_backend,
    load_trip_progress,
    save_trip_progress,
    update_saved_trip_full,
)

from .database_adapter import (
    build_persisted_agent_state,
    itinerary_to_backend_days,
    trip_details_to_create_input,
    workspace_to_agent_context,
)
from .schemas import AgentOutput
from .workflow import build_travel_planner_graph


def create_trip_with_agent(
    user_request: str,
    graph: Any | None = None,
    title: str | None = None,
    db_path: Path | str | None = None,
    interests: list[str] | None = None,
    structured_trip_request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the planner and persist a complete or partial trip result.

    When supplied, structured interests take precedence over extracted interests.
    Returns ``{"trip_id": int | None, "agent_result": AgentOutput}``.
    ``trip_id`` is ``None`` when the workflow is unsuccessful or its result
    lacks an itinerary or destination needed for persistence.
    """
    initialize_backend(db_path)
    planner = graph if graph is not None else build_travel_planner_graph()
    agent_input: dict[str, Any] = {
        "user_request": user_request,
        "active_trip_context": {},
    }
    if structured_trip_request is not None:
        agent_input["structured_trip_request"] = structured_trip_request
    agent_result: AgentOutput = planner.invoke(agent_input)

    if agent_result.get("status") not in {"complete", "partial"}:
        return {"trip_id": None, "agent_result": agent_result}

    itinerary = agent_result.get("itinerary")
    trip_details = agent_result.get("updated_trip_context")
    if interests is not None:
        trip_details = dict(trip_details) if isinstance(trip_details, dict) else {}
        trip_details["interests"] = list(interests)
        agent_result = {**agent_result, "updated_trip_context": trip_details}
    destination = trip_details.get("destination") if trip_details else None
    if not itinerary or not isinstance(destination, str) or not destination.strip():
        return {"trip_id": None, "agent_result": agent_result}

    trip_input = trip_details_to_create_input(trip_details, itinerary, title=title)
    days = trip_input.days
    trip_id = create_saved_trip(
    trip_input,
    db_path=db_path,
)
    thread_id = f"trip-{trip_id}"
    save_trip_progress(
        trip_id=trip_id,
        days=days,
        thread_id=thread_id,
        state=build_persisted_agent_state(agent_result),
        summary=agent_result.get("message"),
        db_path=db_path,
    )
    return {"trip_id": trip_id, "agent_result": agent_result}


def load_saved_trip(
    trip_id: int,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Load a saved workspace and its restored agent trip context without invoking Groq."""
    initialize_backend(db_path)
    workspace = load_trip_progress(
        trip_id,
        thread_id=f"trip-{trip_id}",
        db_path=db_path,
    )
    if workspace is None:
        return None

    return {
        "workspace": workspace,
        "agent_context": workspace_to_agent_context(workspace),
    }


def _valid_replanned_itinerary(itinerary: Any) -> bool:
    """Return whether an agent itinerary is structurally safe to persist."""
    if not isinstance(itinerary, list) or not itinerary:
        return False
    for day in itinerary:
        if not isinstance(day, dict):
            return False
        day_date = day.get("date")
        activities = day.get("activities")
        if not isinstance(day_date, str) or not day_date.strip():
            return False
        try:
            if date_type.fromisoformat(day_date).isoformat() != day_date:
                return False
        except ValueError:
            return False
        if not isinstance(activities, list):
            return False
        if not activities:
            return False
        if any(not isinstance(activity, str) or not activity.strip() for activity in activities):
            return False
    return True


def validate_replan_output(agent_result: Any) -> str | None:
    """Return a validation status when an agent result cannot be applied."""
    if not isinstance(agent_result, dict):
        return "error"
    if agent_result.get("status") not in {"complete", "partial"}:
        return agent_result.get("status") or "error"
    itinerary = agent_result.get("itinerary")
    if not _valid_replanned_itinerary(itinerary):
        return "invalid_itinerary"
    trip_details = agent_result.get("updated_trip_context")
    if not isinstance(trip_details, dict):
        return "invalid_trip_details"
    for field in ("departure_city", "destination", "budget_currency"):
        value = trip_details.get(field)
        if not isinstance(value, str) or not value.strip():
            return "invalid_trip_details"

    start_date = trip_details.get("start_date")
    end_date = trip_details.get("end_date")
    try:
        start = date_type.fromisoformat(start_date)
        end = date_type.fromisoformat(end_date)
    except (TypeError, ValueError):
        return "invalid_trip_details"
    if start.isoformat() != start_date or end.isoformat() != end_date or end <= start:
        return "invalid_trip_details"

    traveller_count = trip_details.get("traveller_count")
    if (
        isinstance(traveller_count, bool)
        or not isinstance(traveller_count, int)
        or traveller_count < 1
    ):
        return "invalid_trip_details"
    budget_amount = trip_details.get("budget_amount")
    if (
        isinstance(budget_amount, bool)
        or not isinstance(budget_amount, (int, float))
        or not math.isfinite(budget_amount)
        or budget_amount <= 0
    ):
        return "invalid_trip_details"

    expected_day_count = (end - start).days + 1
    if len(itinerary) != expected_day_count:
        return "invalid_itinerary"
    expected_dates = [
        date_type.fromordinal(start.toordinal() + offset).isoformat()
        for offset in range(len(itinerary))
    ]
    if [day["date"] for day in itinerary] != expected_dates:
        return "invalid_itinerary"

    interests = trip_details.get("interests")
    if interests is not None and (
        not isinstance(interests, list)
        or any(not isinstance(interest, str) for interest in interests)
    ):
        return "invalid_trip_details"
    return None


def preview_saved_trip_replanning(
    trip_id: int,
    user_request: str,
    graph: Any | None = None,
    db_path: Path | str | None = None,
    conversation_history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Preview a replan for a saved trip without modifying its database record.

    The existing trip and agent context are loaded before invocation. Prior chat
    turns may be supplied so clarification replies retain their conversation
    context. Successful results are validated and returned for later confirmation.
    """
    initialize_backend(db_path)
    loaded = load_saved_trip(trip_id, db_path=db_path)
    if loaded is None:
        return {
            "trip_id": trip_id,
            "agent_result": None,
            "status": "trip_not_found",
            "error": f"Trip with id {trip_id} does not exist.",
        }

    workspace = loaded["workspace"]
    planner = graph if graph is not None else build_travel_planner_graph()
    history_lines: list[str] = []
    for message in conversation_history or []:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            history_lines.append(f"{role.title()}: {content.strip()}")
    contextual_request = user_request
    if history_lines:
        contextual_request = (
            "Prior conversation about this trip (oldest first):\n"
            + "\n".join(history_lines)
            + "\n\nLatest user message:\n"
            + user_request
            + "\n\nInterpret the latest message as a continuation of this conversation."
        )

    try:
        agent_result: AgentOutput = planner.invoke(
            {
                "user_request": contextual_request,
                "active_trip_context": loaded["agent_context"],
            }
        )
    except Exception as exc:
        agent_result = {
            "status": "provider_failed",
            "message": "The travel provider or workflow failed.",
            "error": str(exc),
            "updated_trip_context": None,
            "itinerary": None,
        }

    validation_status = validate_replan_output(agent_result)
    if validation_status is not None:
        return {
            "trip_id": trip_id,
            "agent_result": agent_result,
            "status": validation_status,
            "workspace": workspace,
            "agent_context": loaded["agent_context"],
        }

    return {
        "trip_id": trip_id,
        "agent_result": agent_result,
        "status": agent_result["status"],
        "workspace": workspace,
        "agent_context": loaded["agent_context"],
    }


def replan_saved_trip(
    trip_id: int,
    user_request: str,
    graph: Any | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Replan and atomically persist a valid result to the same saved trip."""
    preview = preview_saved_trip_replanning(
        trip_id,
        user_request,
        graph=graph,
        db_path=db_path,
    )
    if preview["status"] not in {"complete", "partial"}:
        return preview

    agent_result = preview["agent_result"]
    workspace = preview["workspace"]
    itinerary = agent_result["itinerary"]
    trip_details = agent_result.get("updated_trip_context")

    try:
        trip_input = trip_details_to_create_input(
            trip_details,
            itinerary,
            title=workspace.trip.title,
        )
        days = itinerary_to_backend_days(itinerary)
        thread_id = f"trip-{trip_id}"
        updated_workspace = update_saved_trip_full(
            trip_id,
            title=workspace.trip.title,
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
            days=days,
            thread_id=thread_id,
            state=build_persisted_agent_state(agent_result),
            db_path=db_path,
        )
    except Exception as exc:
        return {
            "trip_id": trip_id,
            "agent_result": agent_result,
            "status": "persistence_failed",
            "error": str(exc),
            "workspace": workspace,
        }

    return {
        "trip_id": trip_id,
        "agent_result": agent_result,
        "status": agent_result["status"],
        "workspace": updated_workspace,
    }
