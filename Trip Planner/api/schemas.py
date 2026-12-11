"""Pydantic request and response models for the public HTTP API."""

from __future__ import annotations

from datetime import date as Date
from typing import Any, Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(BaseModel):
    status: str
    database: str


class HomeResponse(BaseModel):
    recent_trips: list[dict[str, Any]]
    popular_destinations: list[dict[str, Any]]


TransportMode = Literal["all", "flight", "train", "bus", "road"]


class TransportSearchRequest(StrictModel):
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    departure_date: Date
    return_date: Date | None = None
    traveller_count: int = Field(ge=1, le=20)
    mode: TransportMode = "all"
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")

    @model_validator(mode="after")
    def validate_route(self) -> TransportSearchRequest:
        if not self.origin.strip() or not self.destination.strip():
            raise ValueError("Origin and destination must not be empty.")
        if self.origin.strip().casefold() == self.destination.strip().casefold():
            raise ValueError("Origin and destination must be different.")
        if self.departure_date < Date.today():
            raise ValueError("Departure date must not be in the past.")
        if self.return_date is not None and self.return_date <= self.departure_date:
            raise ValueError("Return date must be after departure date.")
        return self


class RoadRouteRequest(StrictModel):
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    mileage_km_per_litre: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    fuel_price_per_litre: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    currency: str = Field(default="INR", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")

    @model_validator(mode="after")
    def validate_route_and_fuel_inputs(self) -> RoadRouteRequest:
        if not self.origin.strip() or not self.destination.strip():
            raise ValueError("Origin and destination must not be empty.")
        if self.origin.strip().casefold() == self.destination.strip().casefold():
            raise ValueError("Origin and destination must be different.")
        if (self.mileage_km_per_litre is None) != (self.fuel_price_per_litre is None):
            raise ValueError(
                "Provide both vehicle mileage and fuel price, or leave both blank."
            )
        return self


class TransportResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    mode: Literal["flight", "train", "bus", "road"]
    provider: str
    origin: str
    destination: str
    departure: str | None = None
    arrival: str | None = None
    duration: str | None = None
    duration_seconds: int | None = Field(default=None, ge=0)
    distance: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    distance_unit: str | None = None
    price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    currency: str | None = None
    stops: int | None = Field(default=None, ge=0)
    availability_status: str
    data_status: str
    source_url: str | None = None
    external_url: str | None = None
    retrieved_at: str | None = None
    cache_status: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    airline: str | None = None
    airline_code: str | None = None
    flight_numbers: list[str] | None = None
    route_geometry: dict[str, Any] | None = None
    directions: list[dict[str, Any]] | None = None
    fuel_estimate: dict[str, Any] | None = None


class TransportSearchResponse(BaseModel):
    origin: str
    destination: str
    departure_date: Date
    return_date: Date | None
    traveller_count: int
    currency: str
    mode: TransportMode
    results: list[TransportResult]
    warnings: list[str] = Field(default_factory=list)


class TransportProviderStatus(BaseModel):
    model_config = ConfigDict(extra="allow")

    provider: str
    mode: str
    configured: bool
    status: str
    source_url: str | None = None
    description: str | None = None
    docs_url: str | None = None


class TransportProvidersResponse(BaseModel):
    providers: list[TransportProviderStatus]


AccommodationType = Literal[
    "hotel",
    "luxury_resort",
    "budget_hotel",
    "hostel",
    "homestay",
    "guest_house",
    "serviced_apartment",
    "motel",
    "chalet",
    "camp_site",
]


class AccommodationPhotoResponse(BaseModel):
    thumbnail_url: str
    title: str
    author: str | None = None
    license: str | None = None
    license_url: str | None = None
    attribution: str | None = None
    source_page_url: str
    source: str
    search_query: str | None = None
    retrieved_at: str | None = None
    cache_status: str | None = None


class AccommodationPropertyResponse(BaseModel):
    property_id: str
    name: str
    property_type: str
    latitude: float
    longitude: float
    distance_km: float | None = None
    address: str | None = None
    locality: str | None = None
    website: str | None = None
    phone: str | None = None
    amenities: list[str] = Field(default_factory=list)
    source: str
    source_url: str
    provider: str
    retrieved_at: str
    cache_status: str
    photo: AccommodationPhotoResponse | None = None
    photo_status: str


class AccommodationDetailResponse(AccommodationPropertyResponse):
    photo_message: str | None = None
    warnings: list[str] = Field(default_factory=list)


class AccommodationSearchResponse(BaseModel):
    status: str
    destination: dict[str, Any] | None = None
    properties: list[AccommodationPropertyResponse]
    count: int
    property_types: list[str]
    radius_m: int | None = None
    provider: str
    source: str | None = None
    retrieved_at: str | None = None
    cache_status: str
    illustrative_photos: list[AccommodationPhotoResponse] = Field(default_factory=list)
    photo_status: str
    price_status: Literal["unavailable"] = "unavailable"
    availability_status: Literal["unavailable"] = "unavailable"
    message: str
    warnings: list[str] = Field(default_factory=list)


class AccommodationProviderResponse(BaseModel):
    provider: str
    role: str
    status: str
    source_url: str
    cache_ttl_seconds: int | None = None
    notes: str


class AccommodationProvidersResponse(BaseModel):
    providers: list[AccommodationProviderResponse]
    price_status: Literal["unavailable"] = "unavailable"
    availability_status: Literal["unavailable"] = "unavailable"


class AccommodationSelectionRequest(StrictModel):
    property_id: str = Field(min_length=5, max_length=100)
    check_in: Date
    check_out: Date
    guests: int = Field(ge=1, le=20)
    rooms: int = Field(ge=1, le=10)

    @model_validator(mode="after")
    def validate_stay(self) -> AccommodationSelectionRequest:
        if self.check_in < Date.today():
            raise ValueError("Check-in date must not be in the past.")
        if self.check_out <= self.check_in:
            raise ValueError("Check-out date must be after check-in.")
        if self.rooms > self.guests:
            raise ValueError("Room count cannot exceed guest count.")
        return self


class TransportSelectionRequest(StrictModel):
    result: TransportResult

    @model_validator(mode="after")
    def validate_selectable_result(self) -> TransportSelectionRequest:
        result = self.result
        if result.mode not in {"flight", "road"}:
            raise ValueError("Only priced flight offers or road estimates can be selected.")
        if result.availability_status not in {
            "test_offer",
            "provider_offer",
            "route_found",
        }:
            raise ValueError("The selected transport result is unavailable.")
        if result.price is None or result.price <= 0 or not result.currency:
            raise ValueError("The selected transport result has no usable price.")
        if result.data_status not in {
            "cached_test_provider_data",
            "provider_offer",
            "user_estimate",
        }:
            raise ValueError("The selected transport result has an unsupported data status.")
        return self


class TripPlanRequest(StrictModel):
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    start_date: Date
    end_date: Date
    num_travellers: int = Field(ge=1, le=20)
    budget_amount: float = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    interests: list[str] = Field(min_length=1, max_length=20)
    preferences: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_trip_range(self) -> TripPlanRequest:
        if self.origin.strip().casefold() == self.destination.strip().casefold():
            raise ValueError("Departure city and destination must be different.")
        if self.end_date <= self.start_date:
            raise ValueError("End date must be after start date.")
        if (self.end_date - self.start_date).days + 1 > 30:
            raise ValueError("Trip duration must be between 2 and 30 days.")
        if any(not interest.strip() for interest in self.interests):
            raise ValueError("Interests must not be empty.")
        for field in ("selected_transport", "selected_accommodation"):
            selected = self.preferences.get(field)
            if selected is not None and not isinstance(selected, dict):
                raise ValueError(f"preferences.{field} must be an object.")
        return self


class TripPatchRequest(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    destination: str | None = Field(default=None, min_length=1, max_length=120)
    origin: str | None = Field(default=None, max_length=120)
    start_date: Date | None = None
    end_date: Date | None = None
    num_days: int | None = Field(default=None, ge=1, le=30)
    num_travellers: int | None = Field(default=None, ge=1, le=20)
    budget: str | None = Field(default=None, max_length=80)
    interests: list[str] | None = Field(default=None, max_length=20)
    preferences: dict[str, Any] | None = None
    summary: str | None = Field(default=None, max_length=4000)


class ItineraryItemRequest(StrictModel):
    order_index: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=300)
    time_slot: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    estimated_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    notes: str | None = Field(default=None, max_length=4000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlacePhotoRequest(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    thumbnail_url: AnyHttpUrl
    image_url: AnyHttpUrl | None = None
    source_page_url: AnyHttpUrl
    author: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=300)
    license_url: AnyHttpUrl | None = None
    attribution: str | None = Field(default=None, max_length=2000)
    source: str = Field(default="Wikimedia Commons", pattern=r"^Wikimedia Commons$")
    retrieved_at: str | None = Field(default=None, max_length=80)

    @field_validator("thumbnail_url")
    @classmethod
    def validate_thumbnail_source(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.host != "upload.wikimedia.org":
            raise ValueError("Photo thumbnails must be served by Wikimedia Commons.")
        return value

    @field_validator("source_page_url")
    @classmethod
    def validate_photo_source_page(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.host != "commons.wikimedia.org":
            raise ValueError("Photo source pages must be on Wikimedia Commons.")
        return value


class PlaceActivityRequest(StrictModel):
    place_id: str = Field(pattern=r"^(node|way|relation)/[1-9][0-9]*$")
    photo: PlacePhotoRequest | None = None


class ItineraryDayRequest(StrictModel):
    day_number: int = Field(ge=1, le=30)
    date: Date | None = None
    theme: str | None = Field(default=None, max_length=300)
    items: list[ItineraryItemRequest] = Field(default_factory=list, max_length=100)


class ItineraryRequest(StrictModel):
    days: list[ItineraryDayRequest] = Field(max_length=30)


class DayPatchRequest(StrictModel):
    day_number: int | None = Field(default=None, ge=1, le=30)
    date: Date | None = None
    theme: str | None = Field(default=None, max_length=300)


class ItineraryItemPatchRequest(StrictModel):
    order_index: int | None = Field(default=None, ge=0)
    time_slot: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    category: str | None = Field(default=None, max_length=120)
    location: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    estimated_cost: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    notes: str | None = Field(default=None, max_length=4000)


class ChatMessage(StrictModel):
    role: str = Field(pattern=r"^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_history: list[ChatMessage] = Field(default_factory=list, max_length=40)


class ConfirmReplanRequest(StrictModel):
    proposal_id: str = Field(min_length=16, max_length=80)


class BudgetResponse(BaseModel):
    trip_id: int
    currency: str | None
    target_budget: float | None
    estimated_total: float | None
    remaining_budget: float | None
    over_budget_by: float | None
    categories: dict[str, float]
    is_simulated: bool
    disclaimer: str | None


class TripSummaryResponse(BaseModel):
    id: int
    title: str
    destination: str
    num_days: int
    num_travellers: int
    start_date: str | None
    end_date: str | None
    budget: str | None
    created_at: str
    updated_at: str


class TripDetailResponse(TripSummaryResponse):
    origin: str | None = None
    interests: list[str] = Field(default_factory=list)
    preferences: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
    days: list[dict[str, Any]] = Field(default_factory=list)


class TripWorkspaceResponse(BaseModel):
    trip: TripDetailResponse
    thread_id: str | None
    agent_state: dict[str, Any] | None
    agent_context: dict[str, Any] | None


class TripListResponse(BaseModel):
    trips: list[TripSummaryResponse]


class ItineraryResponse(BaseModel):
    trip_id: int
    days: list[dict[str, Any]]


class ChatResponse(BaseModel):
    status: str
    message: str
    proposal_id: str | None = None
    proposal: dict[str, Any] | None = None


class ApiErrorBody(BaseModel):
    code: str
    message: str


class ApiErrorResponse(BaseModel):
    error: ApiErrorBody
