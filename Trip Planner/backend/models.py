"""Data models and dictionary conversion helpers for the AI Travel Planner backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from backend.exceptions import ValidationError


@dataclass
class ItineraryItemInput:
    """Input data model representing a single activity or item in a day."""

    order_index: int
    title: str
    time_slot: Optional[str] = None
    category: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    estimated_cost: Optional[float] = None
    notes: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ItineraryDayInput:
    """Input data model representing one day of a trip itinerary."""

    day_number: int
    date: Optional[str] = None
    theme: Optional[str] = None
    items: list[ItineraryItemInput] = field(default_factory=list)


@dataclass
class TripRequestInput:
    """User-submitted trip planning request before an itinerary is generated."""

    destination: str
    num_days: int
    origin: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    num_travellers: int = 1
    budget: Optional[str] = None
    interests: list[str] = field(default_factory=list)
    preferences: dict[str, Any] = field(default_factory=dict)


@dataclass
class TripCreateInput:
    """Input data model for creating and persisting a new trip and its itinerary."""

    title: str
    destination: str
    num_days: int
    origin: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    num_travellers: int = 1
    budget: Optional[str] = None
    interests: list[str] = field(default_factory=list)
    preferences: dict[str, Any] = field(default_factory=dict)
    summary: Optional[str] = None
    days: list[ItineraryDayInput] = field(default_factory=list)


@dataclass
class TripSummary:
    """Lightweight trip summary model for listing saved trips in the UI."""

    id: int
    title: str
    destination: str
    num_days: int
    num_travellers: int = 1
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    budget: Optional[str] = None
    created_at: str = ""
    updated_at: str = ""


@dataclass
class TripDetail:
    """Complete trip model including metadata and nested itinerary days/items."""

    id: int
    title: str
    destination: str
    num_days: int
    origin: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    num_travellers: int = 1
    budget: Optional[str] = None
    interests: list[str] = field(default_factory=list)
    preferences: dict[str, Any] = field(default_factory=dict)
    summary: Optional[str] = None
    created_at: str = ""
    updated_at: str = ""
    days: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ItineraryItemDetail:
    """Structured output model for a persisted itinerary item."""

    id: int
    day_id: int
    order_index: int
    title: str
    time_slot: Optional[str] = None
    category: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    estimated_cost: Optional[float] = None
    notes: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ItineraryDayDetail:
    """Structured output model for a persisted itinerary day with ordered items."""

    id: int
    trip_id: int
    day_number: int
    date: Optional[str] = None
    theme: Optional[str] = None
    items: list[ItineraryItemDetail] = field(default_factory=list)


@dataclass
class TripWorkspace:
    """Service-layer workspace model combining trip details and optional agent state."""

    trip: TripDetail
    thread_id: Optional[str] = None
    agent_state: Optional[dict[str, Any]] = None


def itinerary_days_from_list(days_data: list[dict[str, Any]]) -> list[ItineraryDayInput]:
    """Convert a list of plain day dictionaries into ItineraryDayInput dataclasses."""
    if not isinstance(days_data, list):
        raise ValidationError("'days' must be a list of day dictionaries.")

    parsed_days: list[ItineraryDayInput] = []
    for day_raw in days_data:
        if not isinstance(day_raw, dict):
            raise ValidationError("Each entry in 'days' must be a dictionary.")
        if "day_number" not in day_raw:
            raise ValidationError("Each day dictionary must include 'day_number'.")

        items_raw = day_raw.get("items", [])
        if items_raw is None:
            items_raw = []
        if not isinstance(items_raw, list):
            raise ValidationError("'items' in a day dictionary must be a list.")

        parsed_items: list[ItineraryItemInput] = []
        for item_raw in items_raw:
            if not isinstance(item_raw, dict):
                raise ValidationError("Each entry in 'items' must be a dictionary.")
            if "order_index" not in item_raw or "title" not in item_raw:
                raise ValidationError(
                    "Each item dictionary must include 'order_index' and 'title'."
                )
            parsed_items.append(
                ItineraryItemInput(
                    order_index=item_raw["order_index"],
                    title=item_raw["title"],
                    time_slot=item_raw.get("time_slot"),
                    category=item_raw.get("category"),
                    location=item_raw.get("location"),
                    description=item_raw.get("description"),
                    estimated_cost=item_raw.get("estimated_cost"),
                    notes=item_raw.get("notes"),
                    metadata=item_raw.get("metadata", {}),
                )
            )

        parsed_days.append(
            ItineraryDayInput(
                day_number=day_raw["day_number"],
                date=day_raw.get("date"),
                theme=day_raw.get("theme"),
                items=parsed_items,
            )
        )
    return parsed_days


def trip_create_from_dict(payload: dict[str, Any]) -> TripCreateInput:
    """Convert a plain trip dictionary into a TripCreateInput dataclass."""
    if not isinstance(payload, dict):
        raise ValidationError("Trip payload must be a dictionary.")

    for required in ("title", "destination", "num_days"):
        if required not in payload:
            raise ValidationError(f"Missing required field '{required}'.")

    interests = payload.get("interests", [])
    if interests is None:
        interests = []

    preferences = payload.get("preferences", {})
    if preferences is None:
        preferences = {}

    days_raw = payload.get("days", [])
    days = itinerary_days_from_list(days_raw) if days_raw else []

    return TripCreateInput(
        title=payload["title"],
        destination=payload["destination"],
        num_days=payload["num_days"],
        origin=payload.get("origin"),
        start_date=payload.get("start_date"),
        end_date=payload.get("end_date"),
        num_travellers=payload.get("num_travellers", 1),
        budget=payload.get("budget"),
        interests=interests,
        preferences=preferences,
        summary=payload.get("summary"),
        days=days,
    )
