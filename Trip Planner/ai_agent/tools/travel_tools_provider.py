"""Adapter from the travel_tools package to the workflow provider interface."""

import travel_tools
from travel_tools.destination_discovery import DestinationDiscoveryError

from ..schemas import ProviderResult, TripDetails
from .mock_providers import TravelDataProviderError

_INTEREST_CATEGORIES = (
    (("beach", "coast", "swim"), "Beaches"),
    (("museum", "art"), "Museums"),
    (("history", "historic", "heritage", "temple"), "Historical places"),
    (("food", "restaurant", "cuisine", "eat"), "Restaurants"),
    (("cafe", "coffee"), "Cafes"),
    (("waterfall",), "Waterfalls"),
    (("park", "nature", "garden", "hike"), "Parks"),
    (("sightseeing", "attraction", "landmark"), "Tourist attractions"),
)


class TravelToolsProvider:
    """Delegate workflow estimates to the exported travel_tools functions."""

    def transport_estimate(self, trip: TripDetails) -> ProviderResult:
        return travel_tools.transport_estimate(trip)

    def lodging_estimate(self, trip: TripDetails) -> ProviderResult:
        return travel_tools.lodging_estimate(trip)

    def weather_summary(self, trip: TripDetails) -> ProviderResult:
        return travel_tools.weather_summary(trip)

    def destination_candidates(self, trip: TripDetails) -> dict:
        """Return mapped OSM place candidates related to the user's interests."""
        destination = trip.get("destination")
        if not isinstance(destination, str) or not destination.strip():
            return {
                "status": "not_found",
                "places": [],
                "warnings": ["A destination is required to search mapped places."],
            }

        categories: list[str] = []
        interests = trip.get("interests") or []
        for interest in interests:
            if not isinstance(interest, str):
                continue
            normalized = interest.casefold()
            for keywords, category in _INTEREST_CATEGORIES:
                if any(keyword in normalized for keyword in keywords):
                    if category not in categories:
                        categories.append(category)
                    break
            if len(categories) == 4:
                break
        if not categories:
            categories = [
                "Tourist attractions",
                "Museums",
                "Restaurants",
                "Parks",
            ]

        try:
            matches = travel_tools.search_destination(destination)
            locations = matches.get("locations", [])
            if not locations:
                return {
                    "status": "not_found",
                    "places": [],
                    "provider": "OpenStreetMap Nominatim and Overpass",
                    "source": "OpenStreetMap mapped data",
                    "warnings": [
                        "No destination coordinates were found; no mapped place candidates are available."
                    ],
                }
            location = locations[0]
            result = travel_tools.discover_places(
                float(location["latitude"]),
                float(location["longitude"]),
                categories=categories,
                radius_m=5000,
            )
        except DestinationDiscoveryError as exc:
            raise TravelDataProviderError(
                f"Mapped destination-place discovery failed: {exc}"
            ) from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise TravelDataProviderError(
                "Mapped destination-place discovery returned unusable location data."
            ) from exc

        warnings = list(result.get("warnings") or [])
        if matches.get("warnings"):
            warnings.extend(matches["warnings"])
        if matches.get("status") == "ambiguous":
            warnings.append(
                "Several destination matches were found; place discovery used the highest-ranked match."
            )
        return {
            "status": result.get("status", "unavailable"),
            "places": result.get("places", [])[:30],
            "categories": categories,
            "provider": result.get("provider", "Overpass API"),
            "source": result.get("source", "OpenStreetMap mapped data"),
            "retrieved_at": result.get("retrieved_at"),
            "cache_status": result.get("cache_status"),
            "warnings": warnings,
        }
