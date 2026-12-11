"""Provider-backed transport comparisons with explicit unavailable states."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal

try:
    from ai_agent.tools.mock_providers import (
        TravelDataProviderError as _BaseProviderError,
    )
except ImportError:
    _BaseProviderError = RuntimeError

from travel_tools.amadeus import (
    AmadeusProviderError,
    provider_configuration as amadeus_provider_configuration,
    search_flight_offers,
)

TransportMode = Literal["all", "flight", "train", "bus", "road"]
IRCTC_SEARCH_URL = "https://www.irctc.co.in/nget/train-search"
BUS_SEARCH_URLS = (
    ("redBus", "https://www.redbus.in/"),
    ("AbhiBus", "https://www.abhibus.com/"),
)
_AMADEUS_OFFERS_URL = "https://developers.amadeus.com/self-service/category/flights/api-doc/flight-offers-search/api-reference"


class TransportSearchError(_BaseProviderError):
    """Raised when transport search inputs are invalid or no priced offer exists."""


def _validate_search(
    origin: str,
    destination: str,
    departure_date: str,
    return_date: str | None,
    traveller_count: int,
    mode: str,
    currency: str,
) -> tuple[str, str, str]:
    if not isinstance(origin, str) or not origin.strip():
        raise TransportSearchError("Origin must be a non-empty city name.")
    if not isinstance(destination, str) or not destination.strip():
        raise TransportSearchError("Destination must be a non-empty city name.")
    clean_origin = origin.strip()
    clean_destination = destination.strip()
    if clean_origin.casefold() == clean_destination.casefold():
        raise TransportSearchError("Origin and destination must be different.")
    try:
        depart = date.fromisoformat(departure_date)
        return_day = date.fromisoformat(return_date) if return_date else None
    except (TypeError, ValueError) as exc:
        raise TransportSearchError(
            "Departure and return dates must use YYYY-MM-DD."
        ) from exc
    if return_day is not None and return_day <= depart:
        raise TransportSearchError("Return date must be after departure date.")
    if (
        not isinstance(traveller_count, int)
        or isinstance(traveller_count, bool)
        or not 1 <= traveller_count <= 20
    ):
        raise TransportSearchError("Traveller count must be between 1 and 20.")
    if mode not in {"all", "flight", "train", "bus", "road"}:
        raise TransportSearchError("Mode must be flight, train, bus, road, or all.")
    clean_currency = currency.strip().upper() if isinstance(currency, str) else ""
    if len(clean_currency) != 3 or not clean_currency.isascii() or not clean_currency.isalpha():
        raise TransportSearchError("Currency must be a 3-letter code.")
    return clean_origin, clean_destination, clean_currency


def _unavailable_flight(
    origin: str,
    destination: str,
    message: str,
    code: str,
) -> dict[str, Any]:
    provider = amadeus_provider_configuration()["provider"]
    return {
        "mode": "flight",
        "provider": provider,
        "origin": origin,
        "destination": destination,
        "departure": None,
        "arrival": None,
        "duration": None,
        "duration_seconds": None,
        "distance": None,
        "price": None,
        "currency": None,
        "stops": None,
        "availability_status": "unavailable",
        "data_status": "unavailable",
        "source_url": _AMADEUS_OFFERS_URL,
        "external_url": None,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cache_status": None,
        "warnings": [message],
        "error_code": code,
    }


def _external_search_result(
    mode: Literal["train", "bus"],
    origin: str,
    destination: str,
    departure_date: str,
    provider: str,
    url: str,
) -> dict[str, Any]:
    return {
        "mode": mode,
        "provider": provider,
        "origin": origin,
        "destination": destination,
        "departure": departure_date,
        "arrival": None,
        "duration": None,
        "duration_seconds": None,
        "distance": None,
        "price": None,
        "currency": None,
        "stops": None,
        "availability_status": "external_search",
        "data_status": "external_search",
        "source_url": url,
        "external_url": url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cache_status": None,
        "warnings": [
            "No authorized schedule, fare, or availability provider is configured. "
            "Open the external service to check current details."
        ],
    }


def transport_provider_status() -> dict[str, Any]:
    """Describe configured provider capability without exposing credentials."""
    amadeus = amadeus_provider_configuration()
    return {
        "providers": [
            {
                **amadeus,
                "mode": "flight",
                "description": (
                    "Amadeus Self-Service test offers; results may be cached or "
                    "incomplete and do not guarantee availability."
                ),
                "docs_url": _AMADEUS_OFFERS_URL,
            },
            {
                "provider": "Official railway search",
                "mode": "train",
                "configured": False,
                "status": "external_search",
                "source_url": IRCTC_SEARCH_URL,
                "description": "No authorized train timetable or fare feed is configured.",
            },
            *[
                {
                    "provider": f"{name} external search",
                    "mode": "bus",
                    "configured": False,
                    "status": "external_search",
                    "source_url": url,
                    "description": (
                        "No authorized bus schedule, fare, or inventory feed is configured."
                    ),
                }
                for name, url in BUS_SEARCH_URLS
            ],
            {
                "provider": "OSRM public routing service",
                "mode": "road",
                "configured": True,
                "status": "available",
                "source_url": "https://router.project-osrm.org",
                "description": (
                    "Driving routes and distances; fuel cost is only calculated "
                    "from user-entered assumptions."
                ),
            },
        ]
    }


def search_transport_comparison(
    origin: str,
    destination: str,
    departure_date: str,
    traveller_count: int = 1,
    currency: str = "INR",
    return_date: str | None = None,
    mode: TransportMode = "all",
) -> dict[str, Any]:
    """Return real test flight offers and explicit external/unavailable modes."""
    clean_origin, clean_destination, clean_currency = _validate_search(
        origin,
        destination,
        departure_date,
        return_date,
        traveller_count,
        mode,
        currency,
    )
    results: list[dict[str, Any]] = []
    warnings: list[str] = []

    if mode in {"all", "flight"}:
        if traveller_count > 9:
            message = (
                "Amadeus supports 1 to 9 travellers per request; no flight offer was searched."
            )
            results.append(
                _unavailable_flight(
                    clean_origin, clean_destination, message, "passenger_limit"
                )
            )
        else:
            try:
                flight_response = search_flight_offers(
                    clean_origin,
                    clean_destination,
                    departure_date,
                    traveller_count,
                    clean_currency,
                    return_date,
                )
                results.extend(flight_response["offers"])
                if not flight_response["offers"]:
                    results.append(
                        _unavailable_flight(
                            clean_origin,
                            clean_destination,
                            "Amadeus returned no usable flight offers for this search.",
                            "no_offers",
                        )
                    )
            except AmadeusProviderError as exc:
                results.append(
                    _unavailable_flight(
                        clean_origin, clean_destination, str(exc), exc.code
                    )
                )

    if mode in {"all", "train"}:
        results.append(
            _external_search_result(
                "train",
                clean_origin,
                clean_destination,
                departure_date,
                "Official railway search (external)",
                IRCTC_SEARCH_URL,
            )
        )
    if mode in {"all", "bus"}:
        results.extend(
            _external_search_result(
                "bus",
                clean_origin,
                clean_destination,
                departure_date,
                f"{provider} external search",
                url,
            )
            for provider, url in BUS_SEARCH_URLS
        )
    if mode == "road":
        warnings.append(
            "Road routing is returned by POST /api/transport/road-route."
        )

    return {
        "origin": clean_origin,
        "destination": clean_destination,
        "departure_date": departure_date,
        "return_date": return_date,
        "traveller_count": traveller_count,
        "currency": clean_currency,
        "mode": mode,
        "results": results,
        "warnings": warnings,
    }


def search_transport(
    source: str,
    destination: str,
    travel_date: str,
    traveller_count: int = 1,
    currency: str = "INR",
) -> dict[str, Any]:
    """Keep the original GET adapter while removing invented route catalog data."""
    result = search_transport_comparison(
        source,
        destination,
        travel_date,
        traveller_count=traveller_count,
        currency=currency,
        mode="flight",
    )
    options = [
        item
        for item in result["results"]
        if item.get("availability_status") in {"test_offer", "provider_offer"}
    ]
    return {
        "route_found": bool(options),
        "source": result["origin"],
        "destination": result["destination"],
        "travel_date": result["departure_date"],
        "currency": result["currency"],
        "is_simulated": any(
            item.get("data_status") == "cached_test_provider_data" for item in options
        ),
        "options": options,
        "message": (
            f"Found {len(options)} Amadeus test flight offer(s)."
            if options
            else next(
                iter(
                    item["warnings"][0]
                    for item in result["results"]
                    if item.get("warnings")
                ),
                "No flight offer is available for this search.",
            )
        ),
    }


def transport_estimate(trip: dict[str, Any]) -> dict[str, Any]:
    """Adapt a priced Amadeus test offer to the AI workflow provider contract."""
    source = trip.get("departure_city") or ""
    destination = trip.get("destination") or ""
    travel_date = trip.get("start_date") or ""
    traveller_count = trip.get("traveller_count", 1)
    currency = trip.get("budget_currency") or "INR"
    result = search_transport_comparison(
        source,
        destination,
        travel_date,
        traveller_count=traveller_count,
        currency=currency,
        mode="flight",
    )
    offers = [
        option
        for option in result["results"]
        if isinstance(option.get("price"), (int, float))
        and option["availability_status"] in {"test_offer", "provider_offer"}
    ]
    if not offers:
        message = next(
            iter(
                option["warnings"][0]
                for option in result["results"]
                if option.get("warnings")
            ),
            "No priced flight offer is available.",
        )
        raise TransportSearchError(message)
    cheapest = min(offers, key=lambda option: option["price"])
    offer_label = (
        "Amadeus test-environment flight offer"
        if cheapest["data_status"] == "cached_test_provider_data"
        else "Amadeus flight offer"
    )
    return {
        "provider": cheapest["provider"],
        "simulated": cheapest["data_status"] == "cached_test_provider_data",
        "summary": (
            f"{offer_label} from {result['origin']} to "
            f"{result['destination']}: {cheapest.get('airline') or 'airline unavailable'}, "
            f"{cheapest['price']} {cheapest['currency']} for "
            f"{traveller_count} traveller(s). Availability is not guaranteed."
        ),
        "estimated_cost": cheapest["price"],
        "currency": cheapest["currency"],
    }
