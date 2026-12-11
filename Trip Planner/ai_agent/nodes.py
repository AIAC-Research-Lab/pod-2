"""LangGraph node functions for understanding and planning trips."""

import json
import math
import re
from datetime import date, timedelta
from functools import partial
from typing import Any

import pycountry

from .exceptions import AgentResponseError, GroqClientError
from .groq_client import GroqClient
from .itinerary_optimizer import optimize_itinerary
from .prompts import (
    TRIP_FIELDS,
    extraction_prompt,
    itinerary_prompt,
    understanding_prompt,
)
from .schemas import AgentState, ItineraryDay, ProviderResult, TripDetails
from .tools.mock_providers import TravelDataProvider, TravelDataProviderError
from travel_tools.budget import BudgetCalculationError, calculate_budget

_REQUIRED_FIELDS = (
    "departure_city",
    "destination",
    "start_date",
    "end_date",
    "traveller_count",
    "budget_amount",
    "budget_currency",
)
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_NON_SPENDABLE_CURRENCY_CODES = frozenset(
    {
        "BOV",
        "CHE",
        "CHW",
        "CLF",
        "COU",
        "MXV",
        "USN",
        "UYI",
        "UYW",
        "XAD",
        "XAG",
        "XAU",
        "XBA",
        "XBB",
        "XBC",
        "XBD",
        "XDR",
        "XPD",
        "XPT",
        "XSU",
        "XTS",
        "XUA",
        "XXX",
    }
)
_WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
_WEEKDAY_PATTERN = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
    re.IGNORECASE,
)
_COST_ESTIMATE_DISCLAIMER = (
    "This is a partial subtotal of supplied prices and explicit user estimates. "
    "Unknown costs are omitted, not treated as zero. It is not a quote or booking."
)
_SCHEDULE_WARNING = (
    "Activity opening days, operating hours, and event schedules are not verified; "
    "confirm locally before visiting."
)


def _parse_object(response: str, label: str) -> dict[str, Any]:
    try:
        value = json.loads(response)
    except json.JSONDecodeError as exc:
        raise AgentResponseError(f"{label} response was not valid JSON.") from exc
    if not isinstance(value, dict):
        raise AgentResponseError(f"{label} response must be a JSON object.")
    return value


def _failure_update(error: Exception) -> dict[str, Any]:
    """Return safe workflow error state without creating downstream content."""
    return {
        "status": "error",
        "error": str(error),
        "itinerary": None,
        "cost_estimate": None,
    }


def understand_request_node(
    state: AgentState, *, groq_client: GroqClient
) -> dict[str, Any]:
    structured_trip = state.get("structured_trip_request")
    if structured_trip is not None:
        if not isinstance(structured_trip, dict):
            return {
                "status": "invalid_request",
                "validation_errors": ["structured_trip_request must be an object."],
            }
        return {"intent": "plan", "trip_details": dict(structured_trip)}

    user_request = state.get("user_request", "")
    if not isinstance(user_request, str):
        return {
            "status": "invalid_request",
            "validation_errors": ["user_request must be text."],
        }
    active_context = state.get("active_trip_context")
    if active_context is not None and not isinstance(active_context, dict):
        return {
            "status": "invalid_request",
            "validation_errors": ["active_trip_context must be an object."],
        }
    if active_context is not None:
        try:
            json.dumps(active_context, ensure_ascii=True, allow_nan=False)
        except (TypeError, ValueError):
            return {
                "status": "invalid_request",
                "validation_errors": [
                    "active_trip_context must contain JSON-serializable values."
                ],
            }
    user_request = user_request.strip()
    if not user_request:
        return {
            "status": "needs_clarification",
            "missing_fields": ["user_request"],
            "intent": "plan",
        }

    try:
        response = groq_client.generate_response(
            understanding_prompt(user_request, active_context is not None)
        )
        parsed = _parse_object(response, "Request understanding")
        intent = parsed.get("intent")
        if intent not in {"plan", "replan", "not_travel"}:
            raise AgentResponseError(
                "Request understanding returned an unsupported intent."
            )
    except (GroqClientError, AgentResponseError) as exc:
        return _failure_update(exc)

    if intent == "not_travel":
        return {
            "intent": intent,
            "status": "invalid_request",
            "validation_errors": ["The request is not a travel-planning request."],
        }
    if intent == "replan" and active_context is None:
        return {
            "intent": intent,
            "status": "invalid_request",
            "validation_errors": [
                "A replan request requires an active trip context."
            ],
        }
    return {"intent": intent}


def extract_trip_information_node(
    state: AgentState, *, groq_client: GroqClient
) -> dict[str, Any]:
    try:
        response = groq_client.generate_response(
            extraction_prompt(
                state.get("user_request", ""),
                state["intent"],
                state.get("active_trip_context"),
            )
        )
        parsed = _parse_object(response, "Trip extraction")
        if not any(field in parsed for field in TRIP_FIELDS):
            raise AgentResponseError("Trip extraction returned no trip fields.")
        requested_changes = _validated_requested_changes(parsed)
        extracted = _validated_extracted_fields(parsed)
    except (GroqClientError, AgentResponseError) as exc:
        return _failure_update(exc)

    if state["intent"] == "replan" and any(
        extracted[field] is not None and field not in requested_changes
        for field in TRIP_FIELDS
    ):
        return _failure_update(
            AgentResponseError(
                "Trip extraction returned values for fields not listed in requested_changes."
            )
        )

    active_context = state.get("active_trip_context") or {}
    trip_details: TripDetails = dict(active_context) if state["intent"] == "replan" else {}
    for field in TRIP_FIELDS:
        value = extracted.get(field)
        if state["intent"] == "replan" and field not in requested_changes:
            continue
        if value is not None:
            trip_details[field] = value

    ambiguous_changes = [
        field
        for field in requested_changes
        if state["intent"] == "replan" and extracted[field] is None
    ]
    if ambiguous_changes:
        return {
            "trip_details": trip_details,
            "status": "needs_clarification",
            "missing_fields": ambiguous_changes,
            "validation_errors": [],
        }

    if isinstance(trip_details.get("budget_currency"), str):
        trip_details["budget_currency"] = trip_details["budget_currency"].upper()

    return {"trip_details": trip_details}


def _validated_requested_changes(parsed: dict[str, Any]) -> list[str]:
    requested_changes = parsed.get("requested_changes")
    if not isinstance(requested_changes, list) or any(
        not isinstance(field, str) or field not in TRIP_FIELDS
        for field in requested_changes
    ):
        raise AgentResponseError(
            "Trip extraction 'requested_changes' must be a list of supported trip fields."
        )
    return requested_changes


def _validated_extracted_fields(parsed: dict[str, Any]) -> TripDetails:
    extracted: TripDetails = {}
    string_fields = (
        "departure_city",
        "destination",
        "start_date",
        "end_date",
        "budget_currency",
    )
    for field in string_fields:
        value = parsed.get(field)
        if value is not None and not isinstance(value, str):
            raise AgentResponseError(f"Trip extraction field '{field}' must be text.")
        extracted[field] = value

    traveller_count = parsed.get("traveller_count")
    if traveller_count is not None and (
        not isinstance(traveller_count, int) or isinstance(traveller_count, bool)
    ):
        raise AgentResponseError(
            "Trip extraction field 'traveller_count' must be an integer."
        )
    extracted["traveller_count"] = traveller_count

    budget_amount = parsed.get("budget_amount")
    if budget_amount is not None and (
        not isinstance(budget_amount, (int, float))
        or isinstance(budget_amount, bool)
    ):
        raise AgentResponseError(
            "Trip extraction field 'budget_amount' must be numeric."
        )
    extracted["budget_amount"] = (
        float(budget_amount) if budget_amount is not None else None
    )

    interests = parsed.get("interests")
    if interests is not None and (
        not isinstance(interests, list)
        or any(not isinstance(interest, str) for interest in interests)
    ):
        raise AgentResponseError(
            "Trip extraction field 'interests' must be a list of text values or null."
        )
    extracted["interests"] = interests
    return extracted


def validate_trip_information_node(state: AgentState) -> dict[str, Any]:
    trip = dict(state.get("trip_details", {}))
    missing_fields = [
        field
        for field in _REQUIRED_FIELDS
        if trip.get(field) is None
        or (isinstance(trip.get(field), str) and not trip[field].strip())
    ]
    if missing_fields:
        return {
            "status": "needs_clarification",
            "missing_fields": missing_fields,
            "validation_errors": [],
        }

    errors: list[str] = []
    for field in ("departure_city", "destination"):
        if not isinstance(trip[field], str):
            errors.append(f"{field} must be text.")

    try:
        if not _is_iso_date(trip["start_date"]) or not _is_iso_date(trip["end_date"]):
            raise ValueError("Dates must use YYYY-MM-DD format.")
        start = date.fromisoformat(trip["start_date"])
        end = date.fromisoformat(trip["end_date"])
        if end <= start:
            errors.append("end_date must be after start_date.")
        elif (end - start).days + 1 > 30:
            errors.append("Trip duration must be between 2 and 30 days.")
        else:
            trip["duration_days"] = (end - start).days + 1
    except (TypeError, ValueError):
        errors.append("start_date and end_date must be valid ISO dates (YYYY-MM-DD).")

    budget = trip["budget_amount"]
    if (
        not isinstance(budget, (int, float))
        or isinstance(budget, bool)
        or not math.isfinite(budget)
        or budget <= 0
    ):
        errors.append("budget_amount must be a finite number greater than zero.")
    currency = trip["budget_currency"]
    if isinstance(currency, str):
        currency = currency.strip().upper()
        trip["budget_currency"] = currency
    if not _is_supported_currency(currency):
        errors.append("budget_currency must be a supported ISO 4217 currency code.")
    if not isinstance(trip["traveller_count"], int) or isinstance(
        trip["traveller_count"], bool
    ):
        errors.append("traveller_count must be a whole number.")
    elif trip["traveller_count"] < 1:
        errors.append("traveller_count must be at least one.")
    interests = trip.get("interests")
    if interests is not None and (
        not isinstance(interests, list)
        or any(
            not isinstance(interest, str) or not interest.strip()
            for interest in interests
        )
    ):
        errors.append("interests must be a list of text values.")
    preferences = trip.get("preferences", {})
    if not isinstance(preferences, dict):
        errors.append("preferences must be an object.")
    else:
        trip["preferences"] = dict(preferences)
        for field in ("selected_transport", "selected_accommodation"):
            selected = preferences.get(field)
            if selected is not None and not isinstance(selected, dict):
                errors.append(f"preferences.{field} must be an object when supplied.")
            elif isinstance(selected, dict):
                trip[field] = dict(selected)

    if errors:
        return {
            "status": "invalid_request",
            "missing_fields": [],
            "validation_errors": errors,
        }
    return {
        "status": "ready",
        "missing_fields": [],
        "validation_errors": [],
        "updated_trip_context": trip,
        "trip_details": trip,
    }


def _is_iso_date(value: object) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is not None
    )


def _is_supported_currency(value: object) -> bool:
    if (
        not isinstance(value, str)
        or not _CURRENCY_PATTERN.fullmatch(value)
        or value in _NON_SPENDABLE_CURRENCY_CODES
    ):
        return False
    currency = pycountry.currencies.get(alpha_3=value)
    return currency is not None and not getattr(currency, "withdrawal_date", None)


def planning_node(state: AgentState) -> dict[str, Any]:
    return {
        "planning_tasks": [
            "obtain transport estimate",
            "obtain lodging estimate",
            "obtain weather summary",
            "generate day-wise itinerary",
            "calculate estimated costs",
        ]
    }


def mock_travel_data_node(
    state: AgentState, *, providers: TravelDataProvider
) -> dict[str, Any]:
    trip = state["trip_details"]
    calls = (
        ("transport", providers.transport_estimate),
        ("lodging", providers.lodging_estimate),
        ("weather", providers.weather_summary),
    )
    travel_data: dict[str, ProviderResult] = {}
    failures: list[str] = []
    for name, provider_call in calls:
        try:
            travel_data[name] = provider_call(trip)
        except TravelDataProviderError as exc:
            failures.append(f"{name}: {exc}")

    candidate_places: list[dict[str, Any]] = []
    candidate_status = "not_configured"
    candidate_warnings: list[str] = []
    candidate_provider = getattr(providers, "destination_candidates", None)
    if callable(candidate_provider):
        try:
            candidate_result = candidate_provider(trip)
        except TravelDataProviderError as exc:
            candidate_status = "unavailable"
            failures.append(f"destination discovery: {exc}")
        else:
            if isinstance(candidate_result, dict):
                candidate_status = str(candidate_result.get("status", "unavailable"))
                raw_places = candidate_result.get("places", [])
                if isinstance(raw_places, list):
                    candidate_places = [
                        dict(place)
                        for place in raw_places
                        if isinstance(place, dict)
                    ][:30]
                    if len(candidate_places) != len(raw_places):
                        candidate_warnings.append(
                            "Destination discovery returned malformed place records; invalid records were ignored."
                        )
                else:
                    candidate_status = "unavailable"
                    candidate_places = []
                for warning in candidate_result.get("warnings", []):
                    if isinstance(warning, str) and warning:
                        candidate_warnings.append(warning)
                if candidate_status == "unavailable":
                    failures.append(
                        "destination discovery: mapped place provider is unavailable"
                    )
                elif not candidate_places:
                    candidate_warnings.append(
                        "No mapped destination candidates were found; activities will remain unverified suggestions."
                    )
            else:
                candidate_status = "unavailable"
                failures.append(
                    "destination discovery: provider returned an invalid response"
                )
    else:
        candidate_warnings.append(
            "Destination discovery is not configured; place suggestions will be unverified."
        )

    warnings = [
        f"{name.capitalize()} provider data is unavailable: {message}"
        for name, message in (failure.split(": ", 1) for failure in failures)
    ]
    warnings.extend(candidate_warnings)
    if "transport" not in travel_data and "lodging" not in travel_data:
        return {
            "travel_data": travel_data,
            "candidate_places": candidate_places,
            "candidate_status": candidate_status,
            "provider_failures": failures,
            "warnings": warnings,
            "status": "provider_failed",
        }
    return {
        "travel_data": travel_data,
        "candidate_places": candidate_places,
        "candidate_status": candidate_status,
        "provider_failures": failures,
        "warnings": warnings,
        "status": "partial" if failures else "ready",
    }


def generate_itinerary_node(
    state: AgentState, *, groq_client: GroqClient
) -> dict[str, Any]:
    try:
        candidate_places = state.get("candidate_places", [])
        response = groq_client.generate_response(
            itinerary_prompt(
                state["trip_details"],
                state.get("travel_data", {}),
                state.get("user_request"),
                candidate_places,
            )
        )
        parsed = _parse_object(response, "Itinerary")
        itinerary = _validated_itinerary(
            parsed,
            state["trip_details"],
            candidate_places=candidate_places,
            travel_data=state.get("travel_data", {}),
        )
        itinerary, optimization = optimize_itinerary(itinerary)
    except (GroqClientError, AgentResponseError) as exc:
        return _failure_update(exc)

    update: dict[str, Any] = {"itinerary": itinerary}
    warnings = list(state.get("warnings", []))
    warnings.extend(optimization.get("warnings", []))
    forecast = (state.get("travel_data", {}).get("weather") or {}).get("forecast")
    if not isinstance(forecast, dict) or forecast.get("available") is not True:
        warnings.append(
            "No reliable date-specific weather forecast is available; weather-based changes remain unverified suggestions."
        )
    if any(
        activity["activity_status"] != "mapped_place"
        for day in itinerary
        for activity in day["activity_details"]
    ):
        warnings.append(
            "AI-generated activities without matching mapped place IDs are suggestions, not verified places."
        )
    update["optimization"] = optimization
    if any(
        _WEEKDAY_PATTERN.search(activity)
        for day in itinerary
        for activity in day["activities"]
    ):
        warnings.append(
            "A weekday is mentioned in an activity, but its event schedule is unverified."
        )
    update["warnings"] = list(dict.fromkeys(warnings))
    return update


def _validated_itinerary(
    parsed: dict[str, Any],
    trip: TripDetails,
    *,
    candidate_places: list[dict[str, Any]] | None = None,
    travel_data: dict[str, Any] | None = None,
) -> list[ItineraryDay]:
    days = parsed.get("days")
    if not isinstance(days, list):
        raise AgentResponseError("Itinerary response must contain a days array.")

    start = date.fromisoformat(trip["start_date"])
    end = date.fromisoformat(trip["end_date"])
    expected_dates: list[str] = []
    current = start
    while current <= end:
        expected_dates.append(current.isoformat())
        current += timedelta(days=1)

    places = candidate_places or []
    places_by_id = {
        str(place["place_id"]): place
        for place in places
        if isinstance(place.get("place_id"), str)
    }

    forecast = ((travel_data or {}).get("weather") or {}).get("forecast")
    itinerary: list[ItineraryDay] = []
    seen_activities: set[str] = set()
    for item in days:
        if not isinstance(item, dict):
            raise AgentResponseError("Each itinerary day must be an object.")
        day_date = item.get("date")
        activities = item.get("activities")
        if not isinstance(activities, list) or not activities:
            raise AgentResponseError(
                "Each itinerary day needs an ISO date and non-empty activities."
            )
        if not _is_iso_date(day_date):
            raise AgentResponseError("Itinerary dates must use YYYY-MM-DD format.")
        try:
            date.fromisoformat(day_date)
        except ValueError as exc:
            raise AgentResponseError(
                "Itinerary dates must use YYYY-MM-DD format."
            ) from exc
        details: list[dict[str, Any]] = []
        day_warnings: list[str] = []
        for raw_activity in activities:
            if isinstance(raw_activity, str):
                title = raw_activity.strip()
                category = None
                description = None
                requested_place_id = None
                duration_minutes = None
            elif isinstance(raw_activity, dict):
                title = raw_activity.get("title")
                if not isinstance(title, str) or not title.strip():
                    raise AgentResponseError(
                        "Structured activities need a non-empty title."
                    )
                title = title.strip()
                category = raw_activity.get("category")
                description = raw_activity.get("description")
                requested_place_id = raw_activity.get("place_id")
                duration_minutes = raw_activity.get("duration_minutes")
                if category is not None and not isinstance(category, str):
                    raise AgentResponseError("Activity category must be text or null.")
                if description is not None and not isinstance(description, str):
                    raise AgentResponseError(
                        "Activity description must be text or null."
                    )
                if requested_place_id is not None and not isinstance(
                    requested_place_id, str
                ):
                    raise AgentResponseError("Activity place_id must be text or null.")
                if duration_minutes is not None and (
                    not isinstance(duration_minutes, int)
                    or isinstance(duration_minutes, bool)
                    or not 15 <= duration_minutes <= 480
                ):
                    raise AgentResponseError(
                        "Activity duration_minutes must be an integer from 15 to 480."
                    )
            else:
                raise AgentResponseError(
                    "Activities must be text suggestions or structured objects."
                )

            title = _label_unverified_schedule(title, day_date)
            place = places_by_id.get(requested_place_id or "")
            if requested_place_id and place is None:
                day_warnings.append(
                    f"Unmatched provider place ID for '{title}'; retained as an unverified suggestion."
                )

            activity: dict[str, Any] = {
                "title": str(place.get("name")) if place else title,
                "category": (
                    place.get("category")
                    if place and isinstance(place.get("category"), str)
                    else category
                ),
                "description": (
                    description
                    if description
                    else place.get("description") if place else None
                ),
                "activity_status": "mapped_place" if place else "suggestion",
                "duration_minutes": duration_minutes,
            }
            if duration_minutes is not None:
                activity["duration_status"] = "AI estimate"
                day_warnings.append(
                    "Activity durations are AI estimates and have not been independently verified."
                )
            if place:
                for field in (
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
                ):
                    if field in place:
                        activity[field] = place[field]
                if place.get("opening_hours"):
                    day_warnings.append(
                        f"Mapped opening hours for {place.get('name')} are unverified; confirm with the venue."
                    )
            signature = str(
                activity.get("place_id") or activity["title"]
            ).strip().casefold()
            if signature in seen_activities:
                day_warnings.append(
                    f"Duplicate activity '{activity['title']}' retained for review."
                )
            seen_activities.add(signature)
            details.append(activity)

        forecast_is_reliable_for_day = (
            isinstance(forecast, dict)
            and forecast.get("available") is True
            and forecast.get("simulated") is False
            and forecast.get("date") == day_date
        )
        weather_note = item.get("weather_note")
        if weather_note is not None and (
            not isinstance(weather_note, str) or not weather_note.strip()
        ):
            raise AgentResponseError("weather_note must be non-empty text or null.")
        if weather_note and not forecast_is_reliable_for_day:
            day_warnings.append(
                "A weather-based change was not applied because no reliable forecast is available for this date."
            )
            weather_note = None

        activity_titles = [activity["title"] for activity in details]
        itinerary.append(
            {
                "date": day_date,
                "activities": activity_titles,
                "activity_details": details,
                "weather_note": weather_note,
                "warnings": list(dict.fromkeys(day_warnings)),
                "route": {"status": "pending"},
            }
        )

    actual_dates = [day["date"] for day in itinerary]
    if actual_dates != expected_dates:
        raise AgentResponseError(
            "Itinerary must include each trip date exactly once in chronological order."
        )
    return itinerary


def _label_unverified_schedule(activity: str, day_date: str) -> str:
    weekday_matches = _WEEKDAY_PATTERN.findall(activity)
    if not weekday_matches:
        return activity

    date_weekday = _WEEKDAY_NAMES[date.fromisoformat(day_date).weekday()]
    if any(weekday.casefold() != date_weekday.casefold() for weekday in weekday_matches):
        note = (
            "UNVERIFIED SCHEDULE: weekday reference does not match this itinerary "
            f"date ({day_date}); confirm the event date before visiting."
        )
    else:
        note = (
            "UNVERIFIED SCHEDULE: confirm the event date, opening days, and hours "
            "before visiting."
        )
    return f"{activity} [{note}]"


def estimate_costs_node(state: AgentState) -> dict[str, Any]:
    trip = state["trip_details"]
    travel_data = state.get("travel_data", {})
    breakdown: dict[str, float] = {}
    cost_sources: dict[str, str] = {}
    warnings = list(state.get("warnings", []))
    currency = trip["budget_currency"]
    preferences = trip.get("preferences") or {}

    def add_cost(category: str, amount: Any, source_currency: Any, source: str) -> None:
        if (
            not isinstance(amount, (int, float))
            or isinstance(amount, bool)
            or not math.isfinite(amount)
            or amount < 0
        ):
            return
        if source_currency != currency:
            warnings.append(
                f"The {category} cost uses a different or unavailable currency and was excluded."
            )
            return
        breakdown[category] = round(float(amount), 2)
        cost_sources[category] = source

    selected_transport = trip.get("selected_transport")
    if isinstance(selected_transport, dict):
        add_cost(
            "transport",
            selected_transport.get("price"),
            selected_transport.get("currency"),
            "selected provider result",
        )
    else:
        transport = travel_data.get("transport")
        if isinstance(transport, dict):
            add_cost(
                "transport",
                transport.get("estimated_cost"),
                transport.get("currency"),
                str(transport.get("provider") or "transport provider"),
            )

    selected_accommodation = trip.get("selected_accommodation")
    if isinstance(selected_accommodation, dict):
        add_cost(
            "lodging",
            selected_accommodation.get("estimated_cost"),
            selected_accommodation.get("currency"),
            "user-entered accommodation estimate",
        )
    else:
        lodging = travel_data.get("lodging")
        if isinstance(lodging, dict):
            add_cost(
                "lodging",
                lodging.get("estimated_cost"),
                lodging.get("currency"),
                str(lodging.get("provider") or "accommodation provider"),
            )

    duration_days = trip.get("duration_days")
    traveller_count = trip.get("traveller_count")
    if isinstance(duration_days, int) and isinstance(traveller_count, int):
        for preference, category, multiplier in (
            ("daily_food_estimate", "food", duration_days * traveller_count),
            ("daily_local_travel_estimate", "local_travel", duration_days),
        ):
            amount = preferences.get(preference) if isinstance(preferences, dict) else None
            if amount is not None:
                total_amount = (
                    amount * multiplier if isinstance(amount, (int, float)) else amount
                )
                add_cost(
                    category,
                    total_amount,
                    currency,
                    "user-provided estimate",
                )
    activity_estimate = (
        preferences.get("activity_cost_estimate")
        if isinstance(preferences, dict)
        else None
    )
    if activity_estimate is not None:
        add_cost(
            "activities",
            activity_estimate,
            currency,
            "user-provided estimate",
        )

    required_categories = {
        "transport",
        "lodging",
        "food",
        "local_travel",
        "activities",
    }
    all_cost_categories_available = required_categories.issubset(breakdown)
    subtotal = round(sum(breakdown.values()), 2) if breakdown else None
    if {"transport", "lodging"}.issubset(breakdown):
        try:
            core_budget = calculate_budget(
                transport_options={"estimated_cost": breakdown["transport"]},
                hotel_choice={"total_cost": breakdown["lodging"]},
                num_nights=max(int(duration_days or 2) - 1, 1),
                daily_food_estimate=0,
                target_budget=trip["budget_amount"],
                currency=currency,
                traveller_count=int(traveller_count or 1),
            )
        except BudgetCalculationError as exc:
            subtotal = None
            warnings.append(
                "The existing budget service could not validate the supplied "
                f"transport and lodging estimates: {exc}"
            )
        else:
            other_known_costs = sum(
                amount
                for category, amount in breakdown.items()
                if category not in {"transport", "lodging"}
            )
            subtotal = round(core_budget["estimated_total"] + other_known_costs, 2)
    total = subtotal if all_cost_categories_available else None
    within_budget = total <= trip["budget_amount"] if total is not None else None
    missing_costs = sorted(required_categories - set(breakdown))
    if missing_costs:
        warnings.append(
            "Budget feasibility cannot be verified; missing cost categories: "
            + ", ".join(missing_costs)
            + "."
        )
    if subtotal is not None and subtotal > trip["budget_amount"]:
        over_by = round(subtotal - trip["budget_amount"], 2)
        warnings.append(
            f"Known costs alone exceed the budget by {over_by:g} {currency}. "
            "Consider a lower-cost transport or accommodation option; no alternative price is available."
        )
    elif not missing_costs and within_budget is True:
        warnings.append(
            "The supplied estimates fit the budget, but they are not guaranteed prices."
        )

    estimate = {
        "total_amount": total,
        "subtotal_amount": subtotal,
        "currency": currency,
        "breakdown": breakdown,
        "cost_sources": cost_sources,
        "missing_categories": missing_costs,
        "is_partial": not all_cost_categories_available,
        "is_simulated": any(
            source == "user-provided estimate"
            for source in cost_sources.values()
        )
        or any(
            isinstance(travel_data.get(category), dict)
            and travel_data[category].get("simulated") is True
            for category in ("transport", "lodging")
            if category in cost_sources
        ),
        "disclaimer": _COST_ESTIMATE_DISCLAIMER,
        "budget_amount": trip["budget_amount"],
        "within_budget": within_budget,
    }
    return {
        "cost_estimate": estimate,
        "status": (
            "partial"
            if state.get("status") != "ready"
            or bool({"transport", "lodging"} & set(missing_costs))
            or within_budget is False
            else "complete"
        ),
        "warnings": list(dict.fromkeys(warnings)),
    }


def final_result_node(state: AgentState) -> dict[str, Any]:
    status = state.get("status", "error")
    warnings = list(state.get("warnings", []))
    missing = state.get("missing_fields", [])
    validation_errors = state.get("validation_errors", [])
    travel_data = state.get("travel_data", {})
    itinerary = state.get("itinerary") or []
    daily_notes = {
        str(day["date"]): {
            "weather_note": day.get("weather_note"),
            "warnings": list(day.get("warnings") or []),
        }
        for day in itinerary
        if isinstance(day, dict) and isinstance(day.get("date"), str)
    }
    provider_statuses = []
    for name, result in travel_data.items():
        if result.get("simulated") is True:
            data_status = "simulated"
        elif result.get("simulated") is False:
            data_status = "non-simulated"
        else:
            data_status = "simulation status unavailable"
        provider_statuses.append(f"{name.capitalize()} data is {data_status}")
    provider_status = (
        "Provider data: " + "; ".join(provider_statuses) + "."
        if provider_statuses
        else "Provider data status is unavailable."
    )

    if status == "complete":
        warnings.append(_SCHEDULE_WARNING)
        message = (
            "A trip-planning draft is ready. "
            f"{provider_status} Cost totals include only supplied estimates; "
            "unknown categories are not treated as zero. Activities are suggestions, "
            "and opening hours and schedules remain unverified."
        )
    elif status == "partial":
        warnings.append(_SCHEDULE_WARNING)
        message = (
            "A partial trip plan is ready. Some provider data or cost categories are "
            f"unavailable. {provider_status} Cost totals include only supplied "
            "estimates; unknown categories are not treated as zero. Activities are "
            "suggestions, and opening hours and schedules remain unverified."
        )
    elif status == "needs_clarification":
        message = "Please provide the missing trip details: " + ", ".join(missing) + "."
    elif status == "invalid_request":
        message = "The trip request could not be validated: " + " ".join(
            validation_errors
        )
    elif status == "provider_failed":
        message = "Travel-data providers failed; there is not enough data to build a plan."
    else:
        status = "error"
        message = state.get("error") or "The travel-planning workflow failed."
        warnings.append("No itinerary was generated because the workflow failed.")

    return {
        "status": status,
        "message": message,
        "updated_trip_context": state.get("updated_trip_context"),
        "itinerary": state.get("itinerary"),
        "travel_data": travel_data,
        "candidate_places": state.get("candidate_places", []),
        "candidate_status": state.get("candidate_status", "not_configured"),
        "optimization": state.get("optimization"),
        "daily_notes": daily_notes,
        "cost_estimate": state.get("cost_estimate"),
        "missing_fields": missing,
        "validation_errors": validation_errors,
        "warnings": warnings,
        "error": state.get("error"),
    }


def bind_groq_nodes(groq_client: GroqClient) -> tuple[Any, Any, Any]:
    """Bind the existing Groq client to the three LLM-backed graph nodes."""
    return (
        partial(understand_request_node, groq_client=groq_client),
        partial(extract_trip_information_node, groq_client=groq_client),
        partial(generate_itinerary_node, groq_client=groq_client),
    )
