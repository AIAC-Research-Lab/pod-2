"""Mappings between AI-agent schemas and the SQLite backend models."""

from typing import Any

from backend import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripCreateInput,
    TripWorkspace,
)

from .schemas import AgentOutput, ItineraryDay, TripDetails


def itinerary_to_backend_days(
    itinerary: list[ItineraryDay],
) -> list[ItineraryDayInput]:
    """Convert agent itinerary days into backend input models."""
    return [
        ItineraryDayInput(
            day_number=day_number,
            date=day["date"],
            items=[
                ItineraryItemInput(
                    order_index=order_index,
                    title=activity,
                    time_slot=(
                        day.get("activity_details", [])[order_index - 1].get("time_slot")
                        if order_index - 1 < len(day.get("activity_details", []))
                        else None
                    ),
                    category=(
                        day.get("activity_details", [])[order_index - 1].get("category")
                        if order_index - 1 < len(day.get("activity_details", []))
                        else None
                    ),
                    location=(
                        _activity_location(
                            day.get("activity_details", [])[order_index - 1]
                        )
                        if order_index - 1 < len(day.get("activity_details", []))
                        else None
                    ),
                    description=(
                        day.get("activity_details", [])[order_index - 1].get("description")
                        if order_index - 1 < len(day.get("activity_details", []))
                        else None
                    ),
                    metadata=(
                        _activity_metadata(
                            day.get("activity_details", [])[order_index - 1]
                        )
                        if order_index - 1 < len(day.get("activity_details", []))
                        else {"activity_status": "suggestion"}
                    ),
                )
                for order_index, activity in enumerate(day["activities"], start=1)
            ],
        )
        for day_number, day in enumerate(itinerary, start=1)
    ]


def _activity_location(activity: dict[str, Any]) -> str | None:
    address = activity.get("address") or activity.get("locality")
    return address if isinstance(address, str) else None


def _activity_metadata(activity: dict[str, Any]) -> dict[str, Any]:
    retained = (
        "activity_status",
        "duration_minutes",
        "duration_status",
        "schedule_status",
        "place_id",
        "latitude",
        "longitude",
        "address",
        "locality",
        "opening_hours",
        "source",
        "source_url",
        "provider",
        "retrieved_at",
        "cache_status",
    )
    return {key: activity[key] for key in retained if key in activity}


def trip_details_to_create_input(
    trip_details: TripDetails,
    itinerary: list[ItineraryDay],
    title: str | None = None,
) -> TripCreateInput:
    """Map validated agent trip details and itinerary to a backend create input."""
    destination = trip_details.get("destination")
    if not destination:
        raise ValueError("trip_details must include a destination.")

    budget_amount = trip_details.get("budget_amount")
    budget_currency = trip_details.get("budget_currency")
    budget = None
    if budget_amount is not None:
        amount_text = format(budget_amount, "g")
        budget = (
            f"{amount_text} {budget_currency}"
            if budget_currency
            else amount_text
        )

    preferences = dict(trip_details.get("preferences") or {})
    preferences.update(
        {
            "budget_amount": budget_amount,
            "budget_currency": budget_currency,
        }
    )
    for field in ("selected_transport", "selected_accommodation"):
        selected = trip_details.get(field)
        if isinstance(selected, dict):
            preferences[field] = dict(selected)

    return TripCreateInput(
        title=title if title is not None else f"Trip to {destination}",
        destination=destination,
        origin=trip_details.get("departure_city"),
        start_date=trip_details.get("start_date"),
        end_date=trip_details.get("end_date"),
        num_days=len(itinerary),
        num_travellers=(
            trip_details.get("traveller_count")
            if trip_details.get("traveller_count") is not None
            else 1
        ),
        budget=budget,
        interests=list(trip_details.get("interests") or []),
        preferences=preferences,
        days=itinerary_to_backend_days(itinerary),
    )


def workspace_to_agent_context(workspace: TripWorkspace) -> TripDetails:
    """Restore agent trip details from a backend workspace without parsing budget text."""
    trip = workspace.trip
    context: TripDetails = {
        "departure_city": trip.origin,
        "destination": trip.destination,
        "start_date": trip.start_date,
        "end_date": trip.end_date,
        "traveller_count": trip.num_travellers,
        "interests": list(trip.interests),
    }

    preferences = trip.preferences or {}
    context["preferences"] = dict(preferences)
    if isinstance(preferences.get("selected_transport"), dict):
        context["selected_transport"] = dict(preferences["selected_transport"])
    if isinstance(preferences.get("selected_accommodation"), dict):
        context["selected_accommodation"] = dict(
            preferences["selected_accommodation"]
        )
    budget_amount = preferences.get("budget_amount")
    if isinstance(budget_amount, (int, float)) and not isinstance(
        budget_amount, bool
    ):
        context["budget_amount"] = float(budget_amount)

    budget_currency = preferences.get("budget_currency")
    if isinstance(budget_currency, str):
        context["budget_currency"] = budget_currency

    return context


def build_persisted_agent_state(agent_output: AgentOutput) -> dict[str, Any]:
    """Select JSON-compatible public workflow fields for backend persistence."""
    fields = (
        "status",
        "message",
        "updated_trip_context",
        "travel_data",
        "cost_estimate",
        "warnings",
        "error",
        "candidate_places",
        "candidate_status",
        "optimization",
        "daily_notes",
    )
    return {field: agent_output.get(field) for field in fields}
