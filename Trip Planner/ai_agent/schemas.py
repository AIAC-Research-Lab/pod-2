"""Typed inputs, state, and outputs for the travel-planning graph."""

from typing import Literal, TypedDict

Intent = Literal["plan", "replan", "not_travel"]
WorkflowStatus = Literal[
    "ready",
    "needs_clarification",
    "invalid_request",
    "provider_failed",
    "partial",
    "complete",
    "error",
]


class TripDetails(TypedDict, total=False):
    departure_city: str | None
    destination: str | None
    start_date: str | None
    end_date: str | None
    traveller_count: int | None
    budget_amount: float | None
    budget_currency: str | None
    interests: list[str] | None
    duration_days: int | None
    preferences: dict[str, object]
    selected_transport: dict[str, object]
    selected_accommodation: dict[str, object]


class ProviderResult(TypedDict, total=False):
    provider: str
    simulated: bool
    summary: str
    estimated_cost: float | None
    currency: str | None
    forecast: dict[str, object]


class ItineraryDay(TypedDict):
    date: str
    activities: list[str]
    activity_details: list[dict[str, object]]
    route: dict[str, object]
    weather_note: str | None
    warnings: list[str]


class CostEstimate(TypedDict, total=False):
    total_amount: float | None
    subtotal_amount: float
    currency: str | None
    breakdown: dict[str, float]
    is_partial: bool
    is_simulated: bool
    disclaimer: str
    budget_amount: float | None
    within_budget: bool | None


class AgentInput(TypedDict, total=False):
    """Public graph input. Trip context is supplied by the caller, not persisted."""

    user_request: str
    active_trip_context: TripDetails
    structured_trip_request: TripDetails


class AgentOutput(TypedDict, total=False):
    """Public graph result suitable for a later agreed API/database adapter."""

    status: WorkflowStatus
    intent: Intent
    message: str
    updated_trip_context: TripDetails | None
    itinerary: list[ItineraryDay] | None
    travel_data: dict[str, ProviderResult]
    candidate_places: list[dict[str, object]]
    candidate_status: str
    optimization: dict[str, object]
    daily_notes: dict[str, dict[str, object]]
    cost_estimate: CostEstimate | None
    missing_fields: list[str]
    validation_errors: list[str]
    warnings: list[str]
    error: str | None


class AgentState(AgentInput, total=False):
    """Internal state shared between graph nodes."""

    intent: Intent
    trip_details: TripDetails
    status: WorkflowStatus
    planning_tasks: list[str]
    travel_data: dict[str, ProviderResult]
    candidate_places: list[dict[str, object]]
    candidate_status: str
    optimization: dict[str, object]
    daily_notes: dict[str, dict[str, object]]
    provider_failures: list[str]
    itinerary: list[ItineraryDay] | None
    cost_estimate: CostEstimate | None
    missing_fields: list[str]
    validation_errors: list[str]
    warnings: list[str]
    error: str | None
    message: str
    updated_trip_context: TripDetails | None
