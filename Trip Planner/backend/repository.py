"""Database repository operations for the AI Travel Planner Agent backend."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.config import get_backend_logger
from backend.database import get_connection
from backend.exceptions import TripNotFoundError, ValidationError
from backend.models import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripCreateInput,
    TripDetail,
    TripSummary,
)

UNSET: Any = object()
logger = get_backend_logger("backend.repository")


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def _require_non_empty_str(value: Any, field_name: str) -> str:
    """Validate that a value is a non-empty string and return it stripped."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"'{field_name}' must be a non-empty string.")
    return value.strip()


def _require_positive_int(value: Any, field_name: str) -> int:
    """Validate that a value is a positive integer (excluding booleans)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"'{field_name}' must be a positive integer.")
    return value


def _require_non_negative_int(value: Any, field_name: str) -> int:
    """Validate that a value is a non-negative integer (excluding booleans)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"'{field_name}' must be a non-negative integer.")
    return value


def _validate_iso_date(value: Any, field_name: str) -> Optional[str]:
    """Validate an optional ISO-8601 date string (YYYY-MM-DD)."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value.strip()) != 10:
        raise ValidationError(
            f"'{field_name}' must be an ISO date string (YYYY-MM-DD)."
        )
    cleaned = value.strip()
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(
            f"'{field_name}' must be a valid ISO date string (YYYY-MM-DD)."
        ) from exc
    return cleaned


def _validate_date_range(
    start_date: Optional[str], end_date: Optional[str]
) -> None:
    """Ensure end_date does not precede start_date when both are provided."""
    if start_date is not None and end_date is not None:
        if date.fromisoformat(end_date) < date.fromisoformat(start_date):
            raise ValidationError("'end_date' must not precede 'start_date'.")


def _validate_estimated_cost(
    value: Any, field_name: str = "estimated_cost"
) -> Optional[float]:
    """Validate an optional non-negative numeric cost."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"'{field_name}' must be a non-negative number.")
    if value < 0:
        raise ValidationError(f"'{field_name}' must not be negative.")
    return float(value)


def _validate_interests(value: Any) -> Optional[list[str]]:
    """Validate an optional list of non-empty interest strings."""
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValidationError("'interests' must be a list of strings.")
    cleaned: list[str] = []
    for item in value:
        cleaned.append(_require_non_empty_str(item, "interests[]"))
    return cleaned


def _serialize_json(value: Any, field_name: str) -> str:
    """Serialize a Python object to JSON, raising ValidationError on failure."""
    try:
        return json.dumps(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"'{field_name}' must be JSON-serializable.") from exc


def _ensure_trip_exists(conn: sqlite3.Connection, trip_id: int) -> None:
    """Verify that a trip exists in the database or raise TripNotFoundError."""
    row = conn.execute("SELECT 1 FROM trips WHERE id = ?;", (trip_id,)).fetchone()
    if row is None:
        raise TripNotFoundError(f"Trip with id {trip_id} does not exist.")


def _insert_itinerary_days(
    conn: sqlite3.Connection, trip_id: int, days: list[ItineraryDayInput]
) -> None:
    """Insert itinerary days and their items for a trip within an open transaction."""
    for day in days:
        day_number = _require_positive_int(day.day_number, "day_number")
        day_date = _validate_iso_date(day.date, "day.date")
        day_cursor = conn.execute(
            """
            INSERT INTO itinerary_days (trip_id, day_number, date, theme)
            VALUES (?, ?, ?, ?);
            """,
            (trip_id, day_number, day_date, day.theme),
        )
        day_id = int(day_cursor.lastrowid)

        for item in day.items:
            _insert_itinerary_item(conn, day_id, item)


def _insert_itinerary_item(
    conn: sqlite3.Connection, day_id: int, item: ItineraryItemInput
) -> int:
    """Insert a single itinerary item for a day within an open transaction."""
    order_index = _require_non_negative_int(item.order_index, "order_index")
    title = _require_non_empty_str(item.title, "item.title")
    estimated_cost = _validate_estimated_cost(item.estimated_cost, "estimated_cost")
    if not isinstance(item.metadata, dict):
        raise ValidationError("'item.metadata' must be a dictionary.")
    try:
        metadata_json = json.dumps(item.metadata, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "'item.metadata' must be JSON-serializable."
        ) from exc
    cursor = conn.execute(
        """
        INSERT INTO itinerary_items (
            day_id, order_index, time_slot, title, category,
            location, description, estimated_cost, notes, metadata_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            day_id,
            order_index,
            item.time_slot,
            title,
            item.category,
            item.location,
            item.description,
            estimated_cost,
            item.notes,
            metadata_json,
        ),
    )
    return int(cursor.lastrowid)


def _save_itinerary_in_tx(
    conn: sqlite3.Connection, trip_id: int, days: list[ItineraryDayInput]
) -> None:
    """Replace a trip's itinerary within an existing open transaction."""
    _ensure_trip_exists(conn, trip_id)
    conn.execute("DELETE FROM itinerary_days WHERE trip_id = ?;", (trip_id,))
    _insert_itinerary_days(conn, trip_id, days)
    conn.execute(
        "UPDATE trips SET updated_at = ? WHERE id = ?;",
        (_utc_now_iso(), trip_id),
    )


def _save_agent_state_in_tx(
    conn: sqlite3.Connection,
    trip_id: int,
    thread_id: str,
    state: dict[str, Any],
) -> None:
    """Upsert JSON-serializable agent state within an existing open transaction."""
    clean_thread_id = _require_non_empty_str(thread_id, "thread_id")
    if not isinstance(state, dict):
        raise ValidationError("'state' must be a JSON-serializable dictionary.")
    state_json = _serialize_json(state, "state")
    now = _utc_now_iso()

    _ensure_trip_exists(conn, trip_id)
    conn.execute(
        """
        INSERT INTO agent_states (trip_id, thread_id, state_json, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(trip_id, thread_id) DO UPDATE SET
            state_json = excluded.state_json,
            updated_at = excluded.updated_at;
        """,
        (trip_id, clean_thread_id, state_json, now),
    )


def _create_trip_in_tx(conn: sqlite3.Connection, trip: TripCreateInput) -> int:
    """Create a trip and optional initial itinerary within an open transaction."""
    title = _require_non_empty_str(trip.title, "title")
    destination = _require_non_empty_str(trip.destination, "destination")
    num_days = _require_positive_int(trip.num_days, "num_days")
    num_travellers = _require_positive_int(trip.num_travellers, "num_travellers")
    start_date = _validate_iso_date(trip.start_date, "start_date")
    end_date = _validate_iso_date(trip.end_date, "end_date")
    _validate_date_range(start_date, end_date)
    interests = _validate_interests(trip.interests)
    interests_json = (
        _serialize_json(interests, "interests") if interests is not None else None
    )
    preferences_json = (
        _serialize_json(trip.preferences, "preferences")
        if trip.preferences is not None
        else None
    )
    now = _utc_now_iso()

    cursor = conn.execute(
        """
        INSERT INTO trips (
            title, destination, origin, start_date, end_date,
            num_days, num_travellers, budget, interests_json,
            preferences_json, summary, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            title,
            destination,
            trip.origin,
            start_date,
            end_date,
            num_days,
            num_travellers,
            trip.budget,
            interests_json,
            preferences_json,
            trip.summary,
            now,
            now,
        ),
    )
    trip_id = int(cursor.lastrowid)
    if trip.days:
        _insert_itinerary_days(conn, trip_id, trip.days)
    logger.info("Created trip id=%s destination=%s", trip_id, destination)
    return trip_id


def create_trip(
    trip: TripCreateInput, db_path: Path | str | None = None
) -> int:
    """Create a new trip and optionally persist its initial itinerary atomically."""
    with get_connection(db_path) as conn:
        return _create_trip_in_tx(conn, trip)


def list_trips(db_path: Path | str | None = None) -> list[TripSummary]:
    """Return all saved trips ordered by most recently updated first."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, title, destination, num_days, num_travellers,
                   start_date, end_date, budget, created_at, updated_at
            FROM trips
            ORDER BY updated_at DESC, id DESC;
            """
        ).fetchall()

    return [
        TripSummary(
            id=row["id"],
            title=row["title"],
            destination=row["destination"],
            num_days=row["num_days"],
            num_travellers=row["num_travellers"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            budget=row["budget"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]


def get_trip(
    trip_id: int, db_path: Path | str | None = None
) -> Optional[TripDetail]:
    """Retrieve a complete trip with nested itinerary days and ordered items."""
    with get_connection(db_path) as conn:
        trip_row = conn.execute(
            """
            SELECT id, title, destination, origin, start_date, end_date,
                   num_days, num_travellers, budget, interests_json,
                   preferences_json, summary, created_at, updated_at
            FROM trips
            WHERE id = ?;
            """,
            (trip_id,),
        ).fetchone()
        if trip_row is None:
            return None

        day_rows = conn.execute(
            """
            SELECT id, trip_id, day_number, date, theme
            FROM itinerary_days
            WHERE trip_id = ?
            ORDER BY day_number ASC;
            """,
            (trip_id,),
        ).fetchall()

        days: list[dict[str, Any]] = []
        for day_row in day_rows:
            item_rows = conn.execute(
                """
                SELECT id, day_id, order_index, time_slot, title, category,
                       location, description, estimated_cost, notes, metadata_json
                FROM itinerary_items
                WHERE day_id = ?
                ORDER BY order_index ASC, id ASC;
                """,
                (day_row["id"],),
            ).fetchall()

            items: list[dict[str, Any]] = []
            for item_row in item_rows:
                item_data = dict(item_row)
                raw_metadata = item_data.pop("metadata_json", None)
                item_data["metadata"] = json.loads(raw_metadata) if raw_metadata else {}
                items.append(item_data)

            days.append(
                {
                    "id": day_row["id"],
                    "trip_id": day_row["trip_id"],
                    "day_number": day_row["day_number"],
                    "date": day_row["date"],
                    "theme": day_row["theme"],
                    "items": items,
                }
            )

    interests: list[str] = (
        json.loads(trip_row["interests_json"])
        if trip_row["interests_json"]
        else []
    )
    preferences: dict[str, Any] = (
        json.loads(trip_row["preferences_json"])
        if trip_row["preferences_json"]
        else {}
    )

    return TripDetail(
        id=trip_row["id"],
        title=trip_row["title"],
        destination=trip_row["destination"],
        num_days=trip_row["num_days"],
        origin=trip_row["origin"],
        start_date=trip_row["start_date"],
        end_date=trip_row["end_date"],
        num_travellers=trip_row["num_travellers"],
        budget=trip_row["budget"],
        interests=interests,
        preferences=preferences,
        summary=trip_row["summary"],
        created_at=trip_row["created_at"],
        updated_at=trip_row["updated_at"],
        days=days,
    )


def _update_trip_metadata_in_tx(
    conn: sqlite3.Connection,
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
) -> bool:
    """Update selected trip metadata within an existing SQLite transaction."""
    assignments: list[str] = []
    params: list[Any] = []

    if title is not UNSET:
        assignments.append("title = ?")
        params.append(_require_non_empty_str(title, "title"))
    if destination is not UNSET:
        assignments.append("destination = ?")
        params.append(_require_non_empty_str(destination, "destination"))
    if origin is not UNSET:
        assignments.append("origin = ?")
        params.append(origin)
    validated_start = UNSET
    if start_date is not UNSET:
        validated_start = _validate_iso_date(start_date, "start_date")
        assignments.append("start_date = ?")
        params.append(validated_start)
    validated_end = UNSET
    if end_date is not UNSET:
        validated_end = _validate_iso_date(end_date, "end_date")
        assignments.append("end_date = ?")
        params.append(validated_end)
    if num_days is not UNSET:
        assignments.append("num_days = ?")
        params.append(_require_positive_int(num_days, "num_days"))
    if num_travellers is not UNSET:
        assignments.append("num_travellers = ?")
        params.append(_require_positive_int(num_travellers, "num_travellers"))
    if budget is not UNSET:
        assignments.append("budget = ?")
        params.append(budget)
    if interests is not UNSET:
        validated_interests = _validate_interests(interests)
        assignments.append("interests_json = ?")
        params.append(
            _serialize_json(validated_interests, "interests")
            if validated_interests is not None
            else None
        )
    if preferences is not UNSET:
        assignments.append("preferences_json = ?")
        params.append(
            _serialize_json(preferences, "preferences")
            if preferences is not None
            else None
        )
    if summary is not UNSET:
        assignments.append("summary = ?")
        params.append(summary)

    existing = conn.execute(
        "SELECT start_date, end_date FROM trips WHERE id = ?;", (trip_id,)
    ).fetchone()
    if existing is None:
        return False

    effective_start = (
        existing["start_date"] if validated_start is UNSET else validated_start
    )
    effective_end = (
        existing["end_date"] if validated_end is UNSET else validated_end
    )
    _validate_date_range(effective_start, effective_end)

    if not assignments:
        return True

    assignments.append("updated_at = ?")
    params.append(_utc_now_iso())
    params.append(trip_id)

    sql = f"UPDATE trips SET {', '.join(assignments)} WHERE id = ?;"
    cursor = conn.execute(sql, params)
    return cursor.rowcount > 0


def update_trip_metadata(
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
) -> bool:
    """Update selected trip metadata, distinguishing omitted vs None values."""
    with get_connection(db_path) as conn:
        return _update_trip_metadata_in_tx(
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


def delete_trip(trip_id: int, db_path: Path | str | None = None) -> bool:
    """Delete a trip and cascade to its days, items, and agent states."""
    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM trips WHERE id = ?;", (trip_id,))
        return cursor.rowcount > 0


def save_itinerary(
    trip_id: int,
    days: list[ItineraryDayInput],
    db_path: Path | str | None = None,
) -> None:
    """Atomically replace a trip's entire itinerary with new days and items."""
    with get_connection(db_path) as conn:
        _save_itinerary_in_tx(conn, trip_id, days)


def add_itinerary_item_to_day(
    trip_id: int,
    day_number: int,
    item: ItineraryItemInput,
    db_path: Path | str | None = None,
) -> int:
    """Append one itinerary activity to a trip day in a single transaction."""
    clean_trip_id = _require_positive_int(trip_id, "trip_id")
    clean_day_number = _require_positive_int(day_number, "day_number")
    if not isinstance(item, ItineraryItemInput):
        raise ValidationError("'item' must be an ItineraryItemInput.")

    with get_connection(db_path) as conn:
        _ensure_trip_exists(conn, clean_trip_id)
        day_row = conn.execute(
            """
            SELECT id FROM itinerary_days
            WHERE trip_id = ? AND day_number = ?;
            """,
            (clean_trip_id, clean_day_number),
        ).fetchone()
        if day_row is None:
            raise ValidationError(
                f"Trip {clean_trip_id} has no itinerary day {clean_day_number}."
            )
        current_order = conn.execute(
            "SELECT COALESCE(MAX(order_index), 0) FROM itinerary_items WHERE day_id = ?;",
            (day_row["id"],),
        ).fetchone()[0]
        item_id = _insert_itinerary_item(
            conn,
            int(day_row["id"]),
            replace(item, order_index=int(current_order) + 1),
        )
        conn.execute(
            "UPDATE trips SET updated_at = ? WHERE id = ?;",
            (_utc_now_iso(), clean_trip_id),
        )
        return item_id


def update_itinerary_day(
    day_id: int,
    day_number: Any = UNSET,
    date: Any = UNSET,
    theme: Any = UNSET,
    db_path: Path | str | None = None,
) -> bool:
    """Update selected fields on an itinerary day, distinguishing omitted vs None."""
    assignments: list[str] = []
    params: list[Any] = []

    if day_number is not UNSET:
        assignments.append("day_number = ?")
        params.append(_require_positive_int(day_number, "day_number"))
    if date is not UNSET:
        assignments.append("date = ?")
        params.append(_validate_iso_date(date, "date"))
    if theme is not UNSET:
        assignments.append("theme = ?")
        params.append(theme)

    with get_connection(db_path) as conn:
        if not assignments:
            exists = conn.execute(
                "SELECT 1 FROM itinerary_days WHERE id = ?;", (day_id,)
            ).fetchone()
            return exists is not None

        params.append(day_id)
        sql = f"UPDATE itinerary_days SET {', '.join(assignments)} WHERE id = ?;"
        cursor = conn.execute(sql, params)
        if cursor.rowcount == 0:
            return False

        conn.execute(
            """
            UPDATE trips
            SET updated_at = ?
            WHERE id = (SELECT trip_id FROM itinerary_days WHERE id = ?);
            """,
            (_utc_now_iso(), day_id),
        )
        return True


def delete_itinerary_day(
    day_id: int, db_path: Path | str | None = None
) -> bool:
    """Delete an itinerary day (cascading to its items) and update trip timestamp."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT trip_id FROM itinerary_days WHERE id = ?;", (day_id,)
        ).fetchone()
        if row is None:
            return False

        cursor = conn.execute(
            "DELETE FROM itinerary_days WHERE id = ?;", (day_id,)
        )
        if cursor.rowcount > 0:
            conn.execute(
                "UPDATE trips SET updated_at = ? WHERE id = ?;",
                (_utc_now_iso(), row["trip_id"]),
            )
            return True
        return False


def update_itinerary_item(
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
    """Update selected fields on an itinerary item, distinguishing omitted vs None."""
    assignments: list[str] = []
    params: list[Any] = []

    if order_index is not UNSET:
        assignments.append("order_index = ?")
        params.append(_require_non_negative_int(order_index, "order_index"))
    if time_slot is not UNSET:
        assignments.append("time_slot = ?")
        params.append(time_slot)
    if title is not UNSET:
        assignments.append("title = ?")
        params.append(_require_non_empty_str(title, "title"))
    if category is not UNSET:
        assignments.append("category = ?")
        params.append(category)
    if location is not UNSET:
        assignments.append("location = ?")
        params.append(location)
    if description is not UNSET:
        assignments.append("description = ?")
        params.append(description)
    if estimated_cost is not UNSET:
        assignments.append("estimated_cost = ?")
        params.append(_validate_estimated_cost(estimated_cost, "estimated_cost"))
    if notes is not UNSET:
        assignments.append("notes = ?")
        params.append(notes)

    with get_connection(db_path) as conn:
        if not assignments:
            exists = conn.execute(
                "SELECT 1 FROM itinerary_items WHERE id = ?;", (item_id,)
            ).fetchone()
            return exists is not None

        params.append(item_id)
        sql = f"UPDATE itinerary_items SET {', '.join(assignments)} WHERE id = ?;"
        cursor = conn.execute(sql, params)
        if cursor.rowcount == 0:
            return False

        conn.execute(
            """
            UPDATE trips
            SET updated_at = ?
            WHERE id = (
                SELECT d.trip_id
                FROM itinerary_days d
                JOIN itinerary_items i ON i.day_id = d.id
                WHERE i.id = ?
            );
            """,
            (_utc_now_iso(), item_id),
        )
        return True


def delete_itinerary_item(
    item_id: int, db_path: Path | str | None = None
) -> bool:
    """Delete a single itinerary item by ID and update its parent trip timestamp."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT d.trip_id
            FROM itinerary_days d
            JOIN itinerary_items i ON i.day_id = d.id
            WHERE i.id = ?;
            """,
            (item_id,),
        ).fetchone()
        if row is None:
            return False

        cursor = conn.execute(
            "DELETE FROM itinerary_items WHERE id = ?;", (item_id,)
        )
        if cursor.rowcount > 0:
            conn.execute(
                "UPDATE trips SET updated_at = ? WHERE id = ?;",
                (_utc_now_iso(), row["trip_id"]),
            )
            return True
        return False


def save_agent_state(
    trip_id: int,
    thread_id: str,
    state: dict[str, Any],
    db_path: Path | str | None = None,
) -> None:
    """Persist or update JSON-serializable agent state for a trip and thread."""
    with get_connection(db_path) as conn:
        _save_agent_state_in_tx(conn, trip_id, thread_id, state)


def load_agent_state(
    trip_id: int,
    thread_id: str,
    db_path: Path | str | None = None,
) -> Optional[dict[str, Any]]:
    """Load and deserialize agent state for a trip and thread, or return None."""
    clean_thread_id = _require_non_empty_str(thread_id, "thread_id")
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT state_json
            FROM agent_states
            WHERE trip_id = ? AND thread_id = ?;
            """,
            (trip_id, clean_thread_id),
        ).fetchone()

    if row is None:
        return None
    return json.loads(row["state_json"])


def delete_agent_state(
    trip_id: int,
    thread_id: str,
    db_path: Path | str | None = None,
) -> bool:
    """Delete persisted agent state for a trip and thread."""
    clean_thread_id = _require_non_empty_str(thread_id, "thread_id")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            DELETE FROM agent_states
            WHERE trip_id = ? AND thread_id = ?;
            """,
            (trip_id, clean_thread_id),
        )
        return cursor.rowcount > 0
