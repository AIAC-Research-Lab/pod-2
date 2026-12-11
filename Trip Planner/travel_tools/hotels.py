"""Compatibility adapter for accommodation rates, which are not currently available."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

try:
    from ai_agent.tools.mock_providers import (
        TravelDataProviderError as _BaseProviderError,
    )
except ImportError:
    _BaseProviderError = RuntimeError


_UNAVAILABLE_MESSAGE = (
    "Price and room availability unavailable – visit property website to check."
)


class HotelSearchError(_BaseProviderError):
    """Raised when accommodation search inputs are invalid."""


def _validate_hotel_inputs(
    destination: str,
    budget: float | None,
    nights: int | None,
) -> str:
    if not isinstance(destination, str) or not destination.strip():
        raise HotelSearchError("destination must be a non-empty city name.")
    if budget is not None:
        if (
            not isinstance(budget, (int, float))
            or isinstance(budget, bool)
            or not math.isfinite(budget)
            or budget <= 0
        ):
            raise HotelSearchError("budget must be a finite number greater than zero.")
    if nights is not None:
        if not isinstance(nights, int) or isinstance(nights, bool) or nights < 1:
            raise HotelSearchError("nights must be an integer >= 1.")
    return destination.strip()


def search_hotels(
    destination: str,
    budget: float | None = None,
    currency: str = "INR",
    nights: int | None = None,
) -> dict[str, Any]:
    """Keep the former endpoint shape without returning fabricated prices or properties."""
    clean_destination = _validate_hotel_inputs(destination, budget, nights)
    return {
        "hotels_found": False,
        "destination": clean_destination,
        "currency": currency,
        "is_simulated": False,
        "options": [],
        "message": _UNAVAILABLE_MESSAGE,
    }


def lodging_estimate(trip: dict[str, Any]) -> dict[str, Any]:
    """Return an explicit unavailable-rate result to the existing agent workflow."""
    destination = trip.get("destination")
    currency = trip.get("budget_currency") or "INR"
    traveller_count = trip.get("traveller_count", 1)
    if not isinstance(destination, str) or not destination.strip():
        raise HotelSearchError("destination must be a non-empty city name.")
    if (
        not isinstance(traveller_count, int)
        or isinstance(traveller_count, bool)
        or traveller_count < 1
    ):
        raise HotelSearchError("traveller_count must be an integer >= 1.")

    try:
        start = date.fromisoformat(trip["start_date"])
        end = date.fromisoformat(trip["end_date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HotelSearchError(
            "start_date and end_date must be valid ISO dates (YYYY-MM-DD)."
        ) from exc
    if (end - start).days < 1:
        raise HotelSearchError("end_date must be after start_date.")

    return {
        "provider": "OpenStreetMap accommodation discovery",
        "simulated": False,
        "summary": _UNAVAILABLE_MESSAGE,
        "estimated_cost": None,
        "currency": currency,
    }
