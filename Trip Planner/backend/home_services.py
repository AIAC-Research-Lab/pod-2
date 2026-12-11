"""Homepage data access and trip-search validation outside the UI framework."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import date
from typing import Any

from backend.services import list_saved_trips
from travel_tools.destination_discovery import (
    DestinationDiscoveryError,
    search_destination,
    search_destination_photos,
)

_CURATED_DESTINATIONS = (
    "Kyoto, Japan",
    "Goa, India",
    "Lisbon, Portugal",
    "Jaipur, India",
)


def _validate_limit(limit: int) -> None:
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer.")


def _saved_trip_dicts() -> list[dict[str, Any]]:
    return [asdict(trip) for trip in list_saved_trips()]


def get_recent_saved_trips(
    limit: int = 4,
    *,
    saved_trips: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return saved trip summaries in most-recent-first order."""
    _validate_limit(limit)
    trips = _saved_trip_dicts() if saved_trips is None else saved_trips
    return list(trips[:limit])


def get_popular_destination_suggestions(
    limit: int = 4,
    *,
    saved_trips: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Suggest frequently saved destinations, then curated inspiration."""
    _validate_limit(limit)
    trips = _saved_trip_dicts() if saved_trips is None else saved_trips
    counts: Counter[str] = Counter()
    display_names: dict[str, str] = {}
    for trip in trips:
        destination = trip.get("destination")
        if not isinstance(destination, str) or not destination.strip():
            continue
        clean_destination = destination.strip()
        key = clean_destination.casefold()
        counts[key] += 1
        display_names.setdefault(key, clean_destination)

    suggestions = [
        {
            "destination": display_names[key],
            "basis": "saved_trips",
            "saved_trip_count": count,
        }
        for key, count in counts.most_common(limit)
    ]
    included = {item["destination"].casefold() for item in suggestions}
    for destination in _CURATED_DESTINATIONS:
        if len(suggestions) >= limit:
            break
        if destination.casefold() not in included:
            suggestions.append(
                {"destination": destination, "basis": "curated_inspiration"}
            )
            included.add(destination.casefold())

    for suggestion in suggestions:
        try:
            result = search_destination_photos(suggestion["destination"], limit=1)
        except DestinationDiscoveryError as exc:
            suggestion.update(
                {"photo": None, "photo_status": "unavailable", "photo_error": str(exc)}
            )
            continue
        photos = result.get("photos") or []
        suggestion["photo"] = photos[0] if photos else None
        suggestion["photo_status"] = result.get("status", "not_found")
    return suggestions


def get_homepage_data() -> dict[str, list[dict[str, Any]]]:
    """Load saved trips once and prepare homepage destination suggestions."""
    saved_trips = _saved_trip_dicts()
    return {
        "recent_trips": get_recent_saved_trips(saved_trips=saved_trips),
        "popular_destinations": get_popular_destination_suggestions(
            saved_trips=saved_trips
        ),
    }


def search_home_destination(query: str) -> dict[str, Any]:
    """Delegate homepage destination search to the existing Nominatim provider."""
    return search_destination(query)


def validate_home_trip(
    origin: str,
    destination: str,
    start_date: date,
    end_date: date,
    traveller_count: int,
) -> list[str]:
    """Validate trip form values using the planner's existing date/count bounds."""
    errors: list[str] = []
    clean_origin = origin.strip() if isinstance(origin, str) else ""
    clean_destination = destination.strip() if isinstance(destination, str) else ""
    if not clean_origin:
        errors.append("Enter a departure location.")
    if not clean_destination:
        errors.append("Enter a destination.")
    if (
        clean_origin
        and clean_destination
        and clean_origin.casefold() == clean_destination.casefold()
    ):
        errors.append("Departure and destination must be different.")

    if not isinstance(start_date, date) or not isinstance(end_date, date):
        errors.append("Choose valid start and end dates.")
    elif end_date <= start_date:
        errors.append("End date must be after the start date.")
    elif (end_date - start_date).days + 1 > 30:
        errors.append("Trip duration must be between 2 and 30 days.")

    if (
        not isinstance(traveller_count, int)
        or isinstance(traveller_count, bool)
        or not 1 <= traveller_count <= 20
    ):
        errors.append("Traveller count must be between 1 and 20.")
    return errors
