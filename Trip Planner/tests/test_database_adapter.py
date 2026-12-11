"""Tests for mappings between the agent and backend data models."""

import json

import pytest
from backend import TripDetail, TripWorkspace

from ai_agent.database_adapter import (
    build_persisted_agent_state,
    itinerary_to_backend_days,
    trip_details_to_create_input,
    workspace_to_agent_context,
)


def test_itinerary_to_backend_days_maps_days_and_activities() -> None:
    itinerary = [
        {"date": "2027-05-01", "activities": ["Visit a museum", "Have lunch"]},
        {"date": "2027-05-02", "activities": []},
    ]

    days = itinerary_to_backend_days(itinerary)

    assert [day.day_number for day in days] == [1, 2]
    assert [day.date for day in days] == ["2027-05-01", "2027-05-02"]
    assert [(item.order_index, item.title) for item in days[0].items] == [
        (1, "Visit a museum"),
        (2, "Have lunch"),
    ]
    assert days[1].items == []
    assert days[0].items[0].description is None
    assert days[0].items[0].location is None
    assert days[0].items[0].estimated_cost is None


def test_itinerary_to_backend_days_preserves_activity_provenance_and_schedule() -> None:
    days = itinerary_to_backend_days(
        [
            {
                "date": "2027-05-01",
                "activities": ["Kyoto Museum"],
                "activity_details": [
                    {
                        "title": "Kyoto Museum",
                        "time_slot": "morning",
                        "category": "museum",
                        "activity_status": "mapped_place",
                        "duration_minutes": 90,
                        "schedule_status": "unverified",
                        "place_id": "node/44",
                        "latitude": 35.01,
                        "longitude": 135.76,
                        "address": "Kyoto",
                        "source": "OpenStreetMap",
                        "source_url": "https://www.openstreetmap.org/node/44",
                    }
                ],
            }
        ]
    )

    item = days[0].items[0]
    assert item.time_slot == "morning"
    assert item.category == "museum"
    assert item.location == "Kyoto"
    assert item.metadata == {
        "activity_status": "mapped_place",
        "duration_minutes": 90,
        "schedule_status": "unverified",
        "place_id": "node/44",
        "latitude": 35.01,
        "longitude": 135.76,
        "address": "Kyoto",
        "source": "OpenStreetMap",
        "source_url": "https://www.openstreetmap.org/node/44",
    }


def test_trip_details_to_create_input_maps_trip_and_defaults_title() -> None:
    trip_details = {
        "departure_city": "Osaka",
        "destination": "Kyoto",
        "start_date": "2027-05-01",
        "end_date": "2027-05-03",
        "traveller_count": 3,
        "budget_amount": 15000,
        "budget_currency": "INR",
        "interests": ["temples", "food"],
    }
    itinerary = [
        {"date": "2027-05-01", "activities": ["Visit a temple"]},
        {"date": "2027-05-02", "activities": ["Explore a market"]},
    ]

    trip = trip_details_to_create_input(trip_details, itinerary)

    assert trip.title == "Trip to Kyoto"
    assert trip.destination == "Kyoto"
    assert trip.origin == "Osaka"
    assert trip.start_date == "2027-05-01"
    assert trip.end_date == "2027-05-03"
    assert trip.num_travellers == 3
    assert trip.interests == ["temples", "food"]
    assert trip.num_days == 2
    assert trip.budget == "15000 INR"
    assert trip.preferences == {
        "budget_amount": 15000,
        "budget_currency": "INR",
    }


@pytest.mark.parametrize(
    ("trip_details", "expected_budget", "expected_preferences"),
    [
        (
            {"destination": "Kyoto", "budget_amount": 15000},
            "15000",
            {"budget_amount": 15000, "budget_currency": None},
        ),
        (
            {"destination": "Kyoto", "budget_currency": "INR"},
            None,
            {"budget_amount": None, "budget_currency": "INR"},
        ),
    ],
)
def test_trip_details_preserve_partial_budget_information(
    trip_details: dict[str, object],
    expected_budget: str | None,
    expected_preferences: dict[str, object],
) -> None:
    trip = trip_details_to_create_input(trip_details, [])

    assert trip.budget == expected_budget
    assert trip.preferences == expected_preferences


def test_trip_details_defaults_missing_traveller_count_to_one() -> None:
    trip = trip_details_to_create_input({"destination": "Kyoto"}, [])

    assert trip.num_travellers == 1


def _workspace(
    *, preferences: dict[str, object] | None = None, budget: str | None = None
) -> TripWorkspace:
    return TripWorkspace(
        trip=TripDetail(
            id=7,
            title="Kyoto trip",
            destination="Kyoto",
            num_days=2,
            origin="Osaka",
            start_date="2027-05-01",
            end_date="2027-05-03",
            num_travellers=3,
            budget=budget,
            interests=["temples", "food"],
            preferences=preferences or {},
        )
    )


def test_workspace_to_agent_context_restores_saved_trip_and_numeric_budget() -> None:
    context = workspace_to_agent_context(
        _workspace(
            preferences={"budget_amount": 15000, "budget_currency": "INR"},
            budget="15000 INR",
        )
    )

    assert context == {
        "departure_city": "Osaka",
        "destination": "Kyoto",
        "start_date": "2027-05-01",
        "end_date": "2027-05-03",
        "traveller_count": 3,
        "interests": ["temples", "food"],
        "preferences": {"budget_amount": 15000, "budget_currency": "INR"},
        "budget_amount": 15000.0,
        "budget_currency": "INR",
    }


def test_workspace_does_not_parse_string_budget_into_numeric_amount() -> None:
    context = workspace_to_agent_context(
        _workspace(
            preferences={"budget_amount": "15000", "budget_currency": "INR"},
            budget="15000 INR",
        )
    )

    assert "budget_amount" not in context
    assert context["budget_currency"] == "INR"


def test_workspace_handles_missing_budget_preferences() -> None:
    context = workspace_to_agent_context(_workspace())

    assert "budget_amount" not in context
    assert "budget_currency" not in context
    assert context["destination"] == "Kyoto"


def test_build_persisted_agent_state_selects_json_serializable_fields() -> None:
    output = {
        "status": "complete",
        "message": "Trip is ready.",
        "updated_trip_context": {"destination": "Kyoto"},
        "travel_data": {"weather": {"simulated": True}},
        "cost_estimate": {"total_amount": 15000.0},
        "warnings": ["Confirm local schedules."],
        "error": None,
        "candidate_places": [],
        "candidate_status": "unavailable",
        "optimization": {"status": "unavailable"},
        "daily_notes": {
            "2027-05-01": {
                "weather_note": None,
                "warnings": ["Opening hours are unverified."],
            }
        },
        "intent": "plan",
        "api_key": "must not be persisted",
    }

    persisted = build_persisted_agent_state(output)

    assert set(persisted) == {
        "status",
        "message",
        "updated_trip_context",
        "travel_data",
        "cost_estimate",
        "warnings",
        "error",
        "candidate_places",
        "candidate_status",
        "optimization",
        "daily_notes",
    }
    assert "intent" not in persisted
    assert "api_key" not in persisted
    assert persisted["daily_notes"]["2027-05-01"]["weather_note"] is None
    json.dumps(persisted)
