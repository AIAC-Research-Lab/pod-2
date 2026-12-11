"""Deterministic simulated travel data; not connected to external providers."""

from datetime import date
from math import ceil
from typing import Protocol

from ..schemas import ProviderResult, TripDetails


class TravelDataProviderError(RuntimeError):
    """Raised when a travel-data provider cannot return usable data."""


class TravelDataProvider(Protocol):
    """Interface implemented by workflow travel-data providers."""

    def transport_estimate(self, trip: TripDetails) -> ProviderResult: ...

    def lodging_estimate(self, trip: TripDetails) -> ProviderResult: ...

    def weather_summary(self, trip: TripDetails) -> ProviderResult: ...

    def destination_candidates(self, trip: TripDetails) -> dict[str, object]: ...


class MockTravelProviders:
    """Return clearly-labelled simulated transport, lodging, and weather data."""

    def transport_estimate(self, trip: TripDetails) -> ProviderResult:
        traveller_count = trip["traveller_count"]
        return {
            "provider": "mock_transport",
            "simulated": True,
            "summary": (
                f"SIMULATED round-trip transport estimate for "
                f"{traveller_count} traveller(s)."
            ),
            "estimated_cost": round(120.0 * traveller_count, 2),
            "currency": trip["budget_currency"],
        }

    def lodging_estimate(self, trip: TripDetails) -> ProviderResult:
        start = date.fromisoformat(trip["start_date"])
        end = date.fromisoformat(trip["end_date"])
        nights = (end - start).days
        rooms = ceil(trip["traveller_count"] / 2)
        amount = round(95.0 * nights * rooms, 2)
        return {
            "provider": "mock_lodging",
            "simulated": True,
            "summary": f"SIMULATED lodging estimate for {nights} night(s).",
            "estimated_cost": amount,
            "currency": trip["budget_currency"],
        }

    def weather_summary(self, trip: TripDetails) -> ProviderResult:
        return {
            "provider": "mock_weather",
            "simulated": True,
            "summary": (
                "SIMULATED weather placeholder; this is not a forecast. "
                f"Destination: {trip['destination']}."
            ),
            "estimated_cost": None,
            "currency": None,
        }

    def destination_candidates(self, trip: TripDetails) -> dict[str, object]:
        """Do not invent place data when discovery is not configured in a test."""
        return {
            "status": "not_configured",
            "places": [],
            "provider": "No destination provider configured",
            "warnings": [],
        }
