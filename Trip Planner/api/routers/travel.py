"""Transparent transport, accommodation, and weather provider routes."""

from fastapi import APIRouter, Query

from api.errors import ApiServiceError
from api.schemas import (
    RoadRouteRequest,
    TransportProvidersResponse,
    TransportSearchRequest,
    TransportSearchResponse,
    TransportResult,
)
from travel_tools.hotels import HotelSearchError, search_hotels
from travel_tools.road_route import RoadRouteError, search_road_route
from travel_tools.transport import (
    TransportSearchError,
    search_transport,
    search_transport_comparison,
    transport_provider_status,
)
from travel_tools.weather import WeatherLookupError, get_weather

router = APIRouter(tags=["travel"])


@router.post("/transport/search", response_model=TransportSearchResponse)
def transport_comparison(payload: TransportSearchRequest) -> dict:
    try:
        return search_transport_comparison(
            payload.origin,
            payload.destination,
            payload.departure_date.isoformat(),
            traveller_count=payload.traveller_count,
            currency=payload.currency,
            return_date=(
                payload.return_date.isoformat() if payload.return_date else None
            ),
            mode=payload.mode,
        )
    except TransportSearchError as exc:
        raise ApiServiceError("transport_search_failed", str(exc), 422) from exc


@router.post("/transport/road-route", response_model=TransportResult)
def road_route(payload: RoadRouteRequest) -> dict:
    try:
        return search_road_route(
            payload.origin,
            payload.destination,
            mileage_km_per_litre=payload.mileage_km_per_litre,
            fuel_price_per_litre=payload.fuel_price_per_litre,
            currency=payload.currency,
        )
    except RoadRouteError as exc:
        status_code = (
            422 if exc.code in {"invalid_input", "invalid_fuel_inputs"} else 503
        )
        raise ApiServiceError(f"road_route_{exc.code}", str(exc), status_code) from exc


@router.get("/transport/providers", response_model=TransportProvidersResponse)
def transport_providers() -> dict:
    return transport_provider_status()


@router.get("/transport/search")
def transport_search(
    source: str = Query(min_length=1, max_length=120),
    destination: str = Query(min_length=1, max_length=120),
    travel_date: str = Query(min_length=10, max_length=10),
    traveller_count: int = Query(default=1, ge=1, le=20),
    currency: str = Query(default="INR", min_length=3, max_length=3),
) -> dict:
    try:
        return search_transport(source, destination, travel_date, traveller_count, currency)
    except TransportSearchError as exc:
        raise ApiServiceError("transport_search_failed", str(exc), 422) from exc


@router.get("/accommodation/search")
def accommodation_search(
    destination: str = Query(min_length=1, max_length=120),
    budget: float | None = Query(default=None, gt=0),
    currency: str = Query(default="INR", min_length=3, max_length=3),
    nights: int | None = Query(default=None, ge=1, le=30),
) -> dict:
    try:
        return search_hotels(destination, budget, currency, nights)
    except HotelSearchError as exc:
        raise ApiServiceError("accommodation_search_failed", str(exc), 422) from exc


@router.get("/weather")
def weather_search(
    city: str = Query(min_length=1, max_length=120),
    date: str = Query(min_length=10, max_length=10),
) -> dict:
    try:
        return get_weather(city, date)
    except WeatherLookupError as exc:
        raise ApiServiceError("weather_search_failed", str(exc), 422) from exc
