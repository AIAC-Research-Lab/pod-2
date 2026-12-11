"""Tests for persistent replanning through the AI and SQLite adapter."""

from pathlib import Path
from typing import Any

import pytest

from backend import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripCreateInput,
    create_saved_trip,
    get_trip_workspace,
    initialize_backend,
)
from ai_agent.database_service import (
    create_trip_with_agent,
    load_saved_trip,
    replan_saved_trip,
)


class FakeGraph:
    def __init__(self, result: dict[str, Any] | Exception) -> None:
        self.result = result
        self.invocations: list[dict[str, Any]] = []

    def invoke(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.invocations.append(payload)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _create_trip(db_path: Path) -> int:
    initialize_backend(db_path)
    return create_saved_trip(
        TripCreateInput(
            title="Original title",
            destination="Kyoto",
            origin="Osaka",
            start_date="2027-05-01",
            end_date="2027-05-03",
            num_days=2,
            num_travellers=2,
            budget="15000 INR",
            interests=["temples"],
            preferences={"budget_amount": 15000, "budget_currency": "INR"},
            summary="Old summary",
            days=[
                ItineraryDayInput(
                    day_number=1,
                    date="2027-05-01",
                    theme="Old",
                    items=[ItineraryItemInput(order_index=1, title="Old activity")],
                )
            ],
        ),
        thread_id="trip-placeholder",
        agent_state={"status": "complete", "message": "Old state"},
        db_path=db_path,
    )


def _success_output(destination: str = "Tokyo") -> dict[str, Any]:
    return {
        "status": "complete",
        "message": "Replanned successfully",
        "updated_trip_context": {
            "departure_city": "Osaka",
            "destination": destination,
            "start_date": "2027-06-01",
            "end_date": "2027-06-03",
            "traveller_count": 3,
            "budget_amount": 20000,
            "budget_currency": "INR",
            "interests": ["food", "museums"],
        },
        "itinerary": [
            {"date": "2027-06-01", "activities": ["Visit a museum"]},
            {"date": "2027-06-02", "activities": ["Try local food"]},
            {"date": "2027-06-03", "activities": ["Explore the city"]},
        ],
        "travel_data": {"weather": {"provider": "fake", "simulated": True}},
        "warnings": [],
        "error": None,
    }


def test_form_interests_are_persisted_and_restored_when_agent_omits_them(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "travel.sqlite"
    output = _success_output()
    output["updated_trip_context"].pop("interests")

    created = create_trip_with_agent(
        "Plan a trip.",
        graph=FakeGraph(output),
        db_path=db_path,
        interests=["hiking", "food"],
    )

    assert created["trip_id"] is not None
    assert created["agent_result"]["updated_trip_context"]["interests"] == [
        "hiking",
        "food",
    ]
    loaded = load_saved_trip(created["trip_id"], db_path=db_path)
    assert loaded is not None
    assert loaded["workspace"].trip.interests == ["hiking", "food"]
    assert loaded["agent_context"]["interests"] == ["hiking", "food"]


def test_structured_trip_request_is_passed_to_agent_and_selected_options_persist(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "structured.sqlite"
    selected_transport = {"mode": "train", "price": 120, "currency": "INR"}
    selected_accommodation = {"property_id": "node/88", "name": "Mapped Stay"}
    structured_request = {
        "departure_city": "Osaka",
        "destination": "Kyoto",
        "start_date": "2027-05-01",
        "end_date": "2027-05-03",
        "traveller_count": 2,
        "budget_amount": 15000,
        "budget_currency": "INR",
        "interests": ["culture"],
        "preferences": {
            "selected_transport": selected_transport,
            "selected_accommodation": selected_accommodation,
        },
    }
    output = _success_output(destination="Kyoto")
    output["updated_trip_context"].update(
        {
            **structured_request,
            "selected_transport": selected_transport,
            "selected_accommodation": selected_accommodation,
        }
    )
    graph = FakeGraph(output)

    created = create_trip_with_agent(
        "Plan a structured trip.",
        graph=graph,
        db_path=db_path,
        structured_trip_request=structured_request,
    )

    assert graph.invocations[0]["structured_trip_request"] == structured_request
    loaded = load_saved_trip(created["trip_id"], db_path=db_path)
    assert loaded is not None
    assert loaded["agent_context"]["selected_transport"] == selected_transport
    assert loaded["agent_context"]["selected_accommodation"] == selected_accommodation
    assert loaded["workspace"].trip.preferences["selected_transport"] == selected_transport
    assert loaded["workspace"].trip.preferences["selected_accommodation"] == selected_accommodation


def test_successful_replanning_restores_context_and_updates_same_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "travel.sqlite"
    trip_id = _create_trip(db_path)
    graph = FakeGraph(_success_output())

    result = replan_saved_trip(trip_id, "Move the trip to Tokyo.", graph=graph, db_path=db_path)

    assert result["status"] == "complete"
    assert result["trip_id"] == trip_id
    assert graph.invocations[0]["user_request"] == "Move the trip to Tokyo."
    assert graph.invocations[0]["active_trip_context"]["destination"] == "Kyoto"

    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}", db_path=db_path)
    assert workspace is not None
    assert workspace.trip.id == trip_id
    assert workspace.trip.title == "Original title"
    assert workspace.trip.destination == "Tokyo"
    assert workspace.trip.summary == "Replanned successfully"
    assert workspace.trip.days[0]["items"][0]["title"] == "Visit a museum"
    assert workspace.agent_state["status"] == "complete"
    assert workspace.agent_state["updated_trip_context"]["destination"] == "Tokyo"


@pytest.mark.parametrize(
    "output",
    [
        {"status": "needs_clarification", "message": "Which date?", "itinerary": None},
        {"status": "provider_failed", "message": "Provider unavailable", "itinerary": None},
        {"status": "complete", "message": "No itinerary", "updated_trip_context": {"destination": "Tokyo"}, "itinerary": []},
    ],
)
def test_unsuccessful_replanning_keeps_existing_record(tmp_path: Path, output: dict[str, Any]) -> None:
    db_path = tmp_path / "travel.sqlite"
    trip_id = _create_trip(db_path)

    result = replan_saved_trip(trip_id, "Change it.", graph=FakeGraph(output), db_path=db_path)

    assert result["trip_id"] == trip_id
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}", db_path=db_path)
    assert workspace is not None
    assert workspace.trip.destination == "Kyoto"
    assert workspace.trip.summary == "Old summary"
    assert workspace.trip.days[0]["items"][0]["title"] == "Old activity"
    assert workspace.agent_state is None


def test_provider_exception_keeps_existing_record(tmp_path: Path) -> None:
    db_path = tmp_path / "travel.sqlite"
    trip_id = _create_trip(db_path)

    result = replan_saved_trip(trip_id, "Change it.", graph=FakeGraph(RuntimeError("provider down")), db_path=db_path)

    assert result["status"] == "provider_failed"
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}", db_path=db_path)
    assert workspace is not None
    assert workspace.trip.destination == "Kyoto"
    assert workspace.trip.days[0]["items"][0]["title"] == "Old activity"


def test_missing_trip_returns_error_and_creates_no_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "travel.sqlite"
    graph = FakeGraph(_success_output())

    result = replan_saved_trip(999, "Plan Tokyo.", graph=graph, db_path=db_path)

    assert result["status"] == "trip_not_found"
    assert result["trip_id"] == 999
    assert graph.invocations == []
    workspace = get_trip_workspace(999, db_path=db_path)
    assert workspace is None


def test_full_update_rolls_back_metadata_itinerary_and_agent_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "travel.sqlite"
    trip_id = _create_trip(db_path)
    graph = FakeGraph(_success_output())

    import backend.services as services

    def fail_agent_state(*args: Any, **kwargs: Any) -> None:
        raise ValueError("simulated state failure")

    monkeypatch.setattr(services, "_save_agent_state_in_tx", fail_agent_state)
    result = replan_saved_trip(trip_id, "Move it.", graph=graph, db_path=db_path)

    assert result["status"] == "persistence_failed"
    workspace = get_trip_workspace(trip_id, thread_id=f"trip-{trip_id}", db_path=db_path)
    assert workspace is not None
    assert workspace.trip.destination == "Kyoto"
    assert workspace.trip.summary == "Old summary"
    assert workspace.trip.days[0]["items"][0]["title"] == "Old activity"
