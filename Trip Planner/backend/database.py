"""SQLite database connection, schema initialization, and versioned migrations."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.config import (
    DEFAULT_DB_PATH,
    DEFAULT_DB_TIMEOUT,
    DEFAULT_RELATIVE_DB_PATH,
    PROJECT_ROOT,
    SCHEMA_VERSION,
    get_backend_logger,
    get_db_timeout,
    resolve_db_path,
)
from backend.exceptions import MigrationError

logger = get_backend_logger("backend.database")

SCHEMA_SQL: str = """
CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    destination TEXT NOT NULL,
    origin TEXT,
    start_date TEXT,
    end_date TEXT,
    num_days INTEGER NOT NULL,
    num_travellers INTEGER NOT NULL DEFAULT 1,
    budget TEXT,
    interests_json TEXT,
    preferences_json TEXT,
    summary TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS itinerary_days (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL,
    day_number INTEGER NOT NULL,
    date TEXT,
    theme TEXT,
    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
    UNIQUE (trip_id, day_number)
);

CREATE TABLE IF NOT EXISTS itinerary_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day_id INTEGER NOT NULL,
    order_index INTEGER NOT NULL,
    time_slot TEXT,
    title TEXT NOT NULL,
    category TEXT,
    location TEXT,
    description TEXT,
    estimated_cost REAL,
    notes TEXT,
    metadata_json TEXT,
    FOREIGN KEY (day_id) REFERENCES itinerary_days(id) ON DELETE CASCADE,
    UNIQUE (day_id, order_index)
);

CREATE TABLE IF NOT EXISTS agent_states (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL,
    thread_id TEXT NOT NULL,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
    UNIQUE (trip_id, thread_id)
);

CREATE INDEX IF NOT EXISTS idx_itinerary_days_trip_id
    ON itinerary_days(trip_id);

CREATE INDEX IF NOT EXISTS idx_itinerary_items_day_id
    ON itinerary_items(day_id);

CREATE INDEX IF NOT EXISTS idx_agent_states_trip_id
    ON agent_states(trip_id);
"""


@contextmanager
def get_connection(
    db_path: Path | str | None = None,
    timeout: float | None = None,
) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with foreign keys enabled and transaction safety.

    Commits the transaction on normal exit, rolls back on exception, and always
    closes the connection.
    """
    resolved_path = resolve_db_path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    effective_timeout = timeout if timeout is not None else get_db_timeout()

    conn = sqlite3.connect(resolved_path, timeout=effective_timeout)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply idempotent versioned schema migrations using PRAGMA user_version."""
    try:
        current_version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        original_version = current_version

        if current_version < 2:
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(trips);").fetchall()
            }
            if "num_travellers" not in existing_cols:
                conn.execute(
                    "ALTER TABLE trips ADD COLUMN num_travellers INTEGER NOT NULL DEFAULT 1;"
                )
            if "interests_json" not in existing_cols:
                conn.execute("ALTER TABLE trips ADD COLUMN interests_json TEXT;")
            conn.execute("PRAGMA user_version = 2;")
            current_version = 2

        if current_version < 3:
            existing_item_cols = {
                row["name"]
                for row in conn.execute(
                    "PRAGMA table_info(itinerary_items);"
                ).fetchall()
            }
            if "metadata_json" not in existing_item_cols:
                conn.execute(
                    "ALTER TABLE itinerary_items ADD COLUMN metadata_json TEXT;"
                )
            conn.execute("PRAGMA user_version = 3;")
            current_version = 3

        if current_version != original_version:
            logger.info(
                "Migrated database schema from v%s to v%s",
                original_version,
                current_version,
            )
        return current_version
    except sqlite3.Error as exc:
        raise MigrationError(f"Failed to apply database migrations: {exc}") from exc


def get_schema_version(db_path: Path | str | None = None) -> int:
    """Return the current SQLite schema user_version."""
    with get_connection(db_path) as conn:
        return int(conn.execute("PRAGMA user_version;").fetchone()[0])


def init_db(db_path: Path | str | None = None) -> Path:
    """Initialize the SQLite database directory, create tables, and run migrations."""
    resolved_path = resolve_db_path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    with get_connection(resolved_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _apply_migrations(conn)

    return resolved_path


__all__ = [
    "DEFAULT_DB_PATH",
    "DEFAULT_DB_TIMEOUT",
    "DEFAULT_RELATIVE_DB_PATH",
    "PROJECT_ROOT",
    "SCHEMA_SQL",
    "SCHEMA_VERSION",
    "get_connection",
    "get_schema_version",
    "init_db",
    "resolve_db_path",
]
