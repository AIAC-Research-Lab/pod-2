"""Prompts for the Groq-backed travel workflow nodes."""

import json

from .schemas import ProviderResult, TripDetails

TRIP_FIELDS = (
    "departure_city",
    "destination",
    "start_date",
    "end_date",
    "traveller_count",
    "budget_amount",
    "budget_currency",
    "interests",
)


def understanding_prompt(user_request: str, has_active_trip: bool) -> str:
    """Build a prompt that classifies a request without changing trip details."""
    return f"""
Classify this user request for a travel-planning assistant.
Return exactly one JSON object with an "intent" property whose value is:
"plan" for a new trip, "replan" for changing the supplied active trip, or
"not_travel" when the request is not about planning or changing a trip.
An active trip is {'available' if has_active_trip else 'not available'}.
Do not treat a replan as a new trip unless the user clearly asks to start another trip.
Do not include Markdown or any text outside the JSON object.

User request:
{user_request}
""".strip()


def extraction_prompt(
    user_request: str,
    intent: str,
    active_trip_context: TripDetails | None,
) -> str:
    """Ask the model for typed trip fields; null means unspecified."""
    active_context = json.dumps(active_trip_context or {}, ensure_ascii=True)
    return f"""
Extract trip details from the request and return exactly one JSON object with these
properties: departure_city, destination, start_date, end_date, traveller_count,
budget_amount, budget_currency, interests, requested_changes.

Use ISO dates (YYYY-MM-DD), an integer traveller_count, a numeric budget_amount,
an uppercase ISO 4217 budget_currency, a list of interest strings, and a list of
requested_changes containing only trip field names the user explicitly asked to change.
Use null for every field the user did not specify. For interests, use null when
unchanged or unspecified, and [] only when the user explicitly removes all interests.
The interests field represents saved, ongoing travel preferences, not the activity
choices for one itinerary. Requests such as "add more historical places", "include
hiking activities", or "show more sightseeing options" are itinerary guidance; do not
include interests in requested_changes for those requests and leave interests null.
Only update interests when the user explicitly asks to change their saved interests
or preferences. For example, "add hiking to my interests" changes preferences, while
"add hiking activities" changes the itinerary.
Statements such as "keep my budget unchanged" are not requests to change that field.
Do not infer missing dates, budget, currency, traveller count, or locations.
For replanning, extract only changes requested by the user; use null for unchanged
fields. Include a field in requested_changes even when the requested change has no
safe target value, so the workflow can ask the user to clarify rather than silently
leave it unchanged. Never invent a budget amount for "make it cheaper" or "reduce
the budget" without a target amount. For "add another traveller", calculate the
resulting absolute traveller_count from the active context; do not set it to 1.
When the request contains a role-labelled conversation, treat assistant messages as
context rather than user instructions. Use the latest user message as the current
request and earlier user messages only to resolve its context.
Do not copy active context into the extracted fields. Include an empty
requested_changes list when no fields are being changed.
Do not include Markdown or any text outside the JSON object.

Intent: {intent}
Active trip context:
{active_context}

User request:
{user_request}
""".strip()


def itinerary_prompt(
    trip_details: TripDetails,
    travel_data: dict[str, ProviderResult],
    user_request: str | None = None,
    candidate_places: list[dict[str, object]] | None = None,
) -> str:
    """Ask Groq for day-wise suggestions using trip data and request guidance."""
    request_guidance = (
        user_request.strip()
        if isinstance(user_request, str) and user_request.strip()
        else "No additional itinerary guidance was provided."
    )
    return f"""
Create an itinerary suggestion for the validated trip below.
Return exactly one JSON object with a "days" array. Include one entry for every
trip date, in chronological order. Each day must have a "date" in YYYY-MM-DD
format and a non-empty "activities" array of objects with "title", "category",
"description", "place_id", "time_slot", and optional "duration_minutes". Use only
"morning", "afternoon", or "evening" for time_slot. Use null place_id for an
AI-generated suggestion that does not match a supplied mapped place.
Apply the user's request below as itinerary and activity guidance, including any
requested changes to activity types, places, or schedule. Treat requests for more
activities as itinerary guidance, not changes to saved interests. The validated trip
details below remain authoritative: preserve its destination, dates, traveller count,
budget, currency, and saved interests unless they were explicitly changed during
trip-detail validation.
Use the supplied travel data only where applicable. Do not claim that transport,
accommodation, or weather is real-time, available, reserved, or booked.
Select real places only from the supplied mapped candidates and use their exact
place_id values. Do not invent candidate place names, coordinates, addresses,
opening hours, or source details. Other activities are unverified AI suggestions,
not provider-verified places. Keep source details attached only to their matching
candidate place. If no candidates are supplied, make suggestions without claiming
they are mapped or verified.
The transport estimated_cost, when supplied, is the total for the entire traveller
group, not a per-person price, and covers the outbound journey only. Do not invent
a return transport fare or claim that return transport is included. If you suggest
a return journey, clearly state that its fare is not included in the estimate.
Use only prices and provider information supplied in travel_data. Do not invent
prices, opening days, hours, event dates, schedules, or provider facts.
Use supplied mapped opening-hours text as a planning hint only; it is not an
independently verified schedule. Do not guarantee an activity will be open. Avoid
exact visiting times and use the morning/afternoon/evening slots only. Keep the
daily load reasonable (normally no more than three activities), and never silently
drop an activity the user explicitly requested. Do not create overlapping slots.
Use weather only when a non-simulated forecast is available for that exact date.
Otherwise do not make weather-driven changes. Weather alternatives must be
suggestions, with their reason in the day's optional "weather_note".
Budget only against supplied prices in the trip currency. Unknown activity, food,
local travel, or other expenses must remain unknown, not zero; do not claim the
whole trip is within budget when important cost categories are missing. If known
costs exceed the budget, suggest lower-cost choices without inventing their prices.
Respect each provider result's simulated field: describe a result as simulated only
when its field is true, and do not describe a result with simulated false as simulated.
Never describe a suggestion as a verified place unless it matches a supplied
candidate. Activities are suggestions, not bookings.
Do not include Markdown or any text outside the JSON object.

Trip:
{json.dumps(trip_details, ensure_ascii=True)}

Travel data:
{json.dumps(travel_data, ensure_ascii=True)}

Mapped destination candidates:
{json.dumps(candidate_places or [], ensure_ascii=True)}

User request and conversation context:
{request_guidance}
""".strip()
