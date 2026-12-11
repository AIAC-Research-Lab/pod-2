"""Application-facing service layer coordinating backend persistence operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from backend.database import get_connection, init_db
from backend.exceptions import TripNotFoundError, ValidationError
from backend.models import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripCreateInput,
    TripSummary,
    TripWorkspace,
)
from backend.repository import (
    UNSET,
    add_itinerary_item_to_day,
    _create_trip_in_tx,
    _save_agent_state_in_tx,
    _save_itinerary_in_tx,
    _update_trip_metadata_in_tx,
    _ensure_trip_exists,
    delete_itinerary_day,
    delete_itinerary_item,
    delete_trip,
    get_trip,
    list_trips,
    load_agent_state,
    save_itinerary,
    update_itinerary_day,
    update_itinerary_item,
    update_trip_metadata,
)


def initialize_backend(db_path: Path | str | None = None) -> Path:
    """Initialize the backend SQLite database and return its resolved path."""
    return init_db(db_path)


def create_saved_trip(
    trip: TripCreateInput,
    thread_id: Optional[str] = None,
    agent_state: Optional[dict[str, Any]] = None,
    db_path: Path | str | None = None,
) -> int:
    """Create a saved trip and optionally persist initial agent state atomically."""
    if agent_state is not None and (not thread_id or not thread_id.strip()):
        raise ValidationError(
            "'thread_id' is required when 'agent_state' is provided."
        )

    with get_connection(db_path) as conn:
        trip_id = _create_trip_in_tx(conn, trip)
        if thread_id is not None and agent_state is not None:
            _save_agent_state_in_tx(conn, trip_id, thread_id, agent_state)
    return trip_id


def list_saved_trips(db_path: Path | str | None = None) -> list[TripSummary]:
    """List all saved trips ordered by most recently updated first."""
    return list_trips(db_path=db_path)


def get_trip_workspace(
    trip_id: int,
    thread_id: Optional[str] = None,
    db_path: Path | str | None = None,
) -> Optional[TripWorkspace]:
    """Load a trip's full detail and optional agent state as a TripWorkspace."""
    detail = get_trip(trip_id, db_path=db_path)
    if detail is None:
        return None

    state: Optional[dict[str, Any]] = None
    if thread_id is not None:
        state = load_agent_state(trip_id, thread_id, db_path=db_path)

    return TripWorkspace(trip=detail, thread_id=thread_id, agent_state=state)


def update_saved_trip(
    trip_id: int,
    title: Any = UNSET,
    destination: Any = UNSET,
    origin: Any = UNSET,
    start_date: Any = UNSET,
    end_date: Any = UNSET,
    num_days: Any = UNSET,
    budget: Any = UNSET,
    preferences: Any = UNSET,
    summary: Any = UNSET,
    num_travellers: Any = UNSET,
    interests: Any = UNSET,
    db_path: Path | str | None = None,
    days: list[ItineraryDayInput] | None = None,
    itinerary: list[ItineraryDayInput] | None = None,
    thread_id: Optional[str] = None,
    state: dict[str, Any] | None = None,
    agent_state: dict[str, Any] | None = None,
) -> bool | TripWorkspace:
    """Update saved trip metadata, preserving UNSET vs None semantics.

    Supplying itinerary data and agent state switches this operation to the
    atomic full-trip implementation; existing metadata-only callers remain
    unchanged and receive a boolean result.
    """
    replacement_days = days if days is not None else itinerary
    replacement_state = state if state is not None else agent_state
    if replacement_days is not None or replacement_state is not None or thread_id is not None:
        if replacement_days is None:
            raise ValidationError("'days' or 'itinerary' is required for a full trip update.")
        if not thread_id or not thread_id.strip():
            raise ValidationError("'thread_id' is required for a full trip update.")
        if replacement_state is None:
            raise ValidationError("'state' or 'agent_state' is required for a full trip update.")
        return update_saved_trip_full(
            trip_id,
            days=replacement_days,
            thread_id=thread_id,
            state=replacement_state,
            title=title,
            destination=destination,
            origin=origin,
            start_date=start_date,
            end_date=end_date,
            num_days=num_days,
            num_travellers=num_travellers,
            budget=budget,
            interests=interests,
            preferences=preferences,
            summary=summary,
            db_path=db_path,
        )
    return update_trip_metadata(
        trip_id=trip_id,
        title=title,
        destination=destination,
        origin=origin,
        start_date=start_date,
        end_date=end_date,
        num_days=num_days,
        budget=budget,
        preferences=preferences,
        summary=summary,
        num_travellers=num_travellers,
        interests=interests,
        db_path=db_path,
    )


def delete_saved_trip(trip_id: int, db_path: Path | str | None = None) -> bool:
    """Delete a saved trip and cascade to its itinerary and agent states."""
    return delete_trip(trip_id, db_path=db_path)


def replace_trip_itinerary(
    trip_id: int,
    days: list[ItineraryDayInput],
    db_path: Path | str | None = None,
) -> None:
    """Atomically replace a saved trip's itinerary."""
    save_itinerary(trip_id=trip_id, days=days, db_path=db_path)


def add_activity_to_day(
    trip_id: int,
    day_number: int,
    item: ItineraryItemInput,
    db_path: Path | str | None = None,
) -> int:
    """Append a single activity to an existing trip day and return its item ID."""
    return add_itinerary_item_to_day(
        trip_id=trip_id,
        day_number=day_number,
        item=item,
        db_path=db_path,
    )


def update_day(
    day_id: int,
    day_number: Any = UNSET,
    date: Any = UNSET,
    theme: Any = UNSET,
    db_path: Path | str | None = None,
) -> bool:
    """Update an itinerary day's metadata."""
    return update_itinerary_day(
        day_id=day_id,
        day_number=day_number,
        date=date,
        theme=theme,
        db_path=db_path,
    )


def delete_day(day_id: int, db_path: Path | str | None = None) -> bool:
    """Delete an itinerary day and cascade to its activities."""
    return delete_itinerary_day(day_id=day_id, db_path=db_path)


def update_activity(
    item_id: int,
    order_index: Any = UNSET,
    time_slot: Any = UNSET,
    title: Any = UNSET,
    category: Any = UNSET,
    location: Any = UNSET,
    description: Any = UNSET,
    estimated_cost: Any = UNSET,
    notes: Any = UNSET,
    db_path: Path | str | None = None,
) -> bool:
    """Update an itinerary activity item."""
    return update_itinerary_item(
        item_id=item_id,
        order_index=order_index,
        time_slot=time_slot,
        title=title,
        category=category,
        location=location,
        description=description,
        estimated_cost=estimated_cost,
        notes=notes,
        db_path=db_path,
    )


def delete_activity(item_id: int, db_path: Path | str | None = None) -> bool:
    """Delete an itinerary activity item."""
    return delete_itinerary_item(item_id=item_id, db_path=db_path)


def save_trip_progress(
    trip_id: int,
    days: list[ItineraryDayInput],
    thread_id: str,
    state: dict[str, Any],
    summary: Any = UNSET,
    db_path: Path | str | None = None,
) -> TripWorkspace:
    """Atomically replace a trip's itinerary and save its agent state in one transaction."""
    with get_connection(db_path) as conn:
        _save_itinerary_in_tx(conn, trip_id, days)
        _save_agent_state_in_tx(conn, trip_id, thread_id, state)
        if summary is not UNSET:
            conn.execute(
                "UPDATE trips SET summary = ? WHERE id = ?;",
                (summary, trip_id),
            )

    workspace = get_trip_workspace(trip_id, thread_id=thread_id, db_path=db_path)
    assert workspace is not None
    return workspace


def update_saved_trip_full(
    trip_id: int,
    days: list[ItineraryDayInput],
    thread_id: str,
    state: dict[str, Any],
    title: Any = UNSET,
    destination: Any = UNSET,
    origin: Any = UNSET,
    start_date: Any = UNSET,
    end_date: Any = UNSET,
    num_days: Any = UNSET,
    num_travellers: Any = UNSET,
    budget: Any = UNSET,
    interests: Any = UNSET,
    preferences: Any = UNSET,
    summary: Any = UNSET,
    db_path: Path | str | None = None,
) -> TripWorkspace:
    """Atomically update metadata, itinerary, summary, and agent state of a trip.

    The trip ID and its existing title are caller-controlled inputs and are never
    replaced by creating a second trip. UNSET fields leave their stored values
    unchanged.
    """
    with get_connection(db_path) as conn:
        _ensure_trip_exists(conn, trip_id)
        updated = _update_trip_metadata_in_tx(
            conn,
            trip_id,
            title=title,
            destination=destination,
            origin=origin,
            start_date=start_date,
            end_date=end_date,
            num_days=num_days,
            budget=budget,
            preferences=preferences,
            summary=summary,
            num_travellers=num_travellers,
            interests=interests,
        )
        if not updated:
            raise TripNotFoundError(f"Trip with id {trip_id} does not exist.")
        _save_itinerary_in_tx(conn, trip_id, days)
        _save_agent_state_in_tx(conn, trip_id, thread_id, state)

    workspace = get_trip_workspace(trip_id, thread_id=thread_id, db_path=db_path)
    if workspace is None:
        raise TripNotFoundError(f"Trip with id {trip_id} does not exist.")
    return workspace


update_saved_trip_complete = update_saved_trip_full
update_saved_trip_atomically = update_saved_trip_full


def load_trip_progress(
    trip_id: int,
    thread_id: str,
    db_path: Path | str | None = None,
) -> Optional[TripWorkspace]:
    """Load a saved trip together with its agent state for a given thread."""
    return get_trip_workspace(trip_id, thread_id=thread_id, db_path=db_path)
