"""Unit tests for backend database foundation, schema, models, and repository."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend import (
    DEFAULT_DB_PATH,
    PROJECT_ROOT,
    SCHEMA_VERSION,
    BackendError,
    ItineraryDayDetail,
    ItineraryDayInput,
    ItineraryItemDetail,
    ItineraryItemInput,
    MigrationError,
    TripCreateInput,
    TripDetail,
    TripNotFoundError,
    TripRequestInput,
    TripSummary,
    TripWorkspace,
    ValidationError,
    add_activity_to_day,
    create_saved_trip,
    create_trip,
    delete_activity,
    delete_agent_state,
    delete_day,
    delete_itinerary_day,
    delete_itinerary_item,
    delete_saved_trip,
    delete_trip,
    get_connection,
    get_schema_version,
    get_trip,
    get_trip_workspace,
    init_db,
    initialize_backend,
    itinerary_days_from_list,
    list_saved_trips,
    list_trips,
    load_agent_state,
    load_trip_progress,
    replace_trip_itinerary,
    resolve_db_path,
    save_agent_state,
    save_itinerary,
    save_trip_progress,
    trip_create_from_dict,
    update_activity,
    update_day,
    update_itinerary_day,
    update_itinerary_item,
    update_saved_trip,
    update_trip_metadata,
)


class TestBackendDatabaseFoundation(unittest.TestCase):
    """Verify SQLite path resolution, initialization, connection lifecycle, and PRAGMAs."""

    def test_init_db_creates_temporary_database_and_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "nested_data" / "test_planner.db"
            self.assertFalse(db_path.exists())

            initialized_path = init_db(db_path)

            self.assertEqual(initialized_path, db_path.resolve())
            self.assertTrue(initialized_path.parent.is_dir())
            self.assertTrue(initialized_path.is_file())

    def test_default_path_resolves_relative_to_project_root(self) -> None:
        original_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                os.chdir(tmp_dir)
                resolved = resolve_db_path()
                self.assertEqual(
                    resolved, (PROJECT_ROOT / "data" / "travel_planner.db").resolve()
                )
                self.assertEqual(resolved, DEFAULT_DB_PATH.resolve())
            finally:
                os.chdir(original_cwd)

    def test_connection_opens_and_closes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "lifecycle.db"
            with get_connection(db_path) as conn:
                row = conn.execute("SELECT 1 AS value;").fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["value"], 1)

            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1;")

    def test_foreign_keys_pragma_is_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "fk_check.db"
            with get_connection(db_path) as conn:
                pragma_row = conn.execute("PRAGMA foreign_keys;").fetchone()
                self.assertIsNotNone(pragma_row)
                self.assertEqual(pragma_row[0], 1)


class TestDatabaseSchemaAndConstraints(unittest.TestCase):
    """Verify MVP SQLite tables, columns, foreign keys, cascades, and unique constraints."""

    def _insert_sample_trip(
        self, conn: sqlite3.Connection, title: str = "Kyoto Trip"
    ) -> int:
        cursor = conn.execute(
            """
            INSERT INTO trips (title, destination, num_days, created_at, updated_at)
            VALUES (?, ?, ?, '2026-05-01T00:00:00', '2026-05-01T00:00:00');
            """,
            (title, "Kyoto", 3),
        )
        return int(cursor.lastrowid)

    def _insert_sample_day(
        self, conn: sqlite3.Connection, trip_id: int, day_number: int = 1
    ) -> int:
        cursor = conn.execute(
            """
            INSERT INTO itinerary_days (trip_id, day_number, date, theme)
            VALUES (?, ?, '2026-05-01', 'Temples & Gardens');
            """,
            (trip_id, day_number),
        )
        return int(cursor.lastrowid)

    def test_all_four_tables_are_created(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "schema.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table';"
                ).fetchall()
                table_names = {row["name"] for row in rows}

            for expected in ("trips", "itinerary_days", "itinerary_items", "agent_states"):
                self.assertIn(expected, table_names)

    def test_init_db_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "idempotent.db"
            init_db(db_path)
            init_db(db_path)

            with get_connection(db_path) as conn:
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table';"
                ).fetchall()
                table_names = {row["name"] for row in rows}

            self.assertTrue(
                {"trips", "itinerary_days", "itinerary_items", "agent_states"}.issubset(
                    table_names
                )
            )

    def test_table_columns_match_intended_schema(self) -> None:
        expected_columns = {
            "trips": [
                "id",
                "title",
                "destination",
                "origin",
                "start_date",
                "end_date",
                "num_days",
                "num_travellers",
                "budget",
                "interests_json",
                "preferences_json",
                "summary",
                "created_at",
                "updated_at",
            ],
            "itinerary_days": ["id", "trip_id", "day_number", "date", "theme"],
            "itinerary_items": [
                "id",
                "day_id",
                "order_index",
                "time_slot",
                "title",
                "category",
                "location",
                "description",
                "estimated_cost",
                "notes",
                "metadata_json",
            ],
            "agent_states": ["id", "trip_id", "thread_id", "state_json", "updated_at"],
        }

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "columns.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                for table, cols in expected_columns.items():
                    info = conn.execute(f"PRAGMA table_info({table});").fetchall()
                    actual_cols = [row["name"] for row in info]
                    self.assertEqual(actual_cols, cols, msg=f"Column mismatch in {table}")

    def test_foreign_keys_are_correctly_defined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "fks.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                days_fks = conn.execute("PRAGMA foreign_key_list(itinerary_days);").fetchall()
                items_fks = conn.execute("PRAGMA foreign_key_list(itinerary_items);").fetchall()
                states_fks = conn.execute("PRAGMA foreign_key_list(agent_states);").fetchall()

            self.assertEqual(len(days_fks), 1)
            self.assertEqual(
                (days_fks[0]["table"], days_fks[0]["from"], days_fks[0]["to"], days_fks[0]["on_delete"]),
                ("trips", "trip_id", "id", "CASCADE"),
            )

            self.assertEqual(len(items_fks), 1)
            self.assertEqual(
                (items_fks[0]["table"], items_fks[0]["from"], items_fks[0]["to"], items_fks[0]["on_delete"]),
                ("itinerary_days", "day_id", "id", "CASCADE"),
            )

            self.assertEqual(len(states_fks), 1)
            self.assertEqual(
                (states_fks[0]["table"], states_fks[0]["from"], states_fks[0]["to"], states_fks[0]["on_delete"]),
                ("trips", "trip_id", "id", "CASCADE"),
            )

    def test_deleting_trip_cascades_to_itinerary_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "cascade_days.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                trip_id = self._insert_sample_trip(conn)
                self._insert_sample_day(conn, trip_id, day_number=1)
                self._insert_sample_day(conn, trip_id, day_number=2)

                conn.execute("DELETE FROM trips WHERE id = ?;", (trip_id,))
                remaining = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM itinerary_days WHERE trip_id = ?;",
                    (trip_id,),
                ).fetchone()["cnt"]
                self.assertEqual(remaining, 0)

    def test_deleting_day_cascades_to_itinerary_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "cascade_items.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                trip_id = self._insert_sample_trip(conn)
                day_id = self._insert_sample_day(conn, trip_id, day_number=1)
                conn.execute(
                    """
                    INSERT INTO itinerary_items (day_id, order_index, title)
                    VALUES (?, 1, 'Fushimi Inari'), (?, 2, 'Kiyomizu-dera');
                    """,
                    (day_id, day_id),
                )

                conn.execute("DELETE FROM itinerary_days WHERE id = ?;", (day_id,))
                remaining = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM itinerary_items WHERE day_id = ?;",
                    (day_id,),
                ).fetchone()["cnt"]
                self.assertEqual(remaining, 0)

    def test_deleting_trip_cascades_to_agent_states(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "cascade_states.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                trip_id = self._insert_sample_trip(conn)
                conn.execute(
                    """
                    INSERT INTO agent_states (trip_id, thread_id, state_json, updated_at)
                    VALUES (?, 'thread-1', '{"messages": []}', '2026-05-01T00:00:00');
                    """,
                    (trip_id,),
                )

                conn.execute("DELETE FROM trips WHERE id = ?;", (trip_id,))
                remaining = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM agent_states WHERE trip_id = ?;",
                    (trip_id,),
                ).fetchone()["cnt"]
                self.assertEqual(remaining, 0)

    def test_duplicate_day_numbers_within_trip_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "dup_days.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                trip_id = self._insert_sample_trip(conn)
                self._insert_sample_day(conn, trip_id, day_number=1)
                with self.assertRaises(sqlite3.IntegrityError):
                    self._insert_sample_day(conn, trip_id, day_number=1)

    def test_duplicate_item_ordering_within_day_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "dup_items.db"
            init_db(db_path)

            with get_connection(db_path) as conn:
                trip_id = self._insert_sample_trip(conn)
                day_id = self._insert_sample_day(conn, trip_id, day_number=1)
                conn.execute(
                    """
                    INSERT INTO itinerary_items (day_id, order_index, title)
                    VALUES (?, 1, 'Morning Walk');
                    """,
                    (day_id,),
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO itinerary_items (day_id, order_index, title)
                        VALUES (?, 1, 'Conflicting Activity');
                        """,
                        (day_id,),
                    )


class TestDataModels(unittest.TestCase):
    """Verify MVP dataclass instantiation and default_factory isolation."""

    def test_dataclasses_instantiate_correctly(self) -> None:
        item = ItineraryItemInput(
            order_index=1,
            title="Visit Arashiyama",
            time_slot="09:00",
            category="sightseeing",
            estimated_cost=15.0,
        )
        day = ItineraryDayInput(
            day_number=1,
            date="2026-05-01",
            theme="West Kyoto",
            items=[item],
        )
        trip_input = TripCreateInput(
            title="Spring in Kyoto",
            destination="Kyoto",
            num_days=3,
            origin="Tokyo",
            start_date="2026-05-01",
            end_date="2026-05-03",
            budget="medium",
            preferences={"pace": "relaxed"},
            days=[day],
        )
        summary = TripSummary(
            id=1,
            title="Spring in Kyoto",
            destination="Kyoto",
            num_days=3,
            start_date="2026-05-01",
            end_date="2026-05-03",
        )
        detail = TripDetail(
            id=1,
            title="Spring in Kyoto",
            destination="Kyoto",
            num_days=3,
        )

        self.assertEqual(trip_input.days[0].items[0].title, "Visit Arashiyama")
        self.assertEqual(summary.destination, "Kyoto")
        self.assertEqual(detail.preferences, {})
        self.assertEqual(detail.days, [])

    def test_mutable_defaults_are_not_shared_across_instances(self) -> None:
        d1 = ItineraryDayInput(day_number=1)
        d2 = ItineraryDayInput(day_number=2)
        d1.items.append(ItineraryItemInput(order_index=1, title="Museum"))
        self.assertEqual(len(d2.items), 0)


class TestRepositoryPersistence(unittest.TestCase):
    """Verify trip CRUD, itinerary replacement/editing, agent state, and rollbacks."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "repo_test.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def _sample_trip(self, with_days: bool = True) -> TripCreateInput:
        days = (
            [
                ItineraryDayInput(
                    day_number=2,
                    date="2026-05-02",
                    theme="Culture",
                    items=[
                        ItineraryItemInput(
                            order_index=2,
                            time_slot="14:00",
                            title="Gion Walk",
                            category="sightseeing",
                            estimated_cost=0.0,
                        ),
                        ItineraryItemInput(
                            order_index=1,
                            time_slot="09:30",
                            title="Nijo Castle",
                            category="sightseeing",
                            estimated_cost=12.0,
                        ),
                    ],
                ),
                ItineraryDayInput(
                    day_number=1,
                    date="2026-05-01",
                    theme="Arrival",
                    items=[
                        ItineraryItemInput(
                            order_index=1,
                            time_slot="10:00",
                            title="Fushimi Inari",
                            category="sightseeing",
                            location="Fushimi",
                            estimated_cost=0.0,
                        )
                    ],
                ),
            ]
            if with_days
            else []
        )
        return TripCreateInput(
            title="Spring in Kyoto",
            destination="Kyoto",
            origin="Tokyo",
            start_date="2026-05-01",
            end_date="2026-05-02",
            num_days=2,
            budget="medium",
            preferences={"pace": "relaxed", "food": ["ramen", "matcha"]},
            summary="Two days in Kyoto.",
            days=days,
        )

    def test_create_and_get_trip_with_nested_ordered_itinerary(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        detail = get_trip(trip_id, db_path=self.db_path)

        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(detail.id, trip_id)
        self.assertEqual(detail.title, "Spring in Kyoto")
        self.assertEqual(detail.preferences, {"pace": "relaxed", "food": ["ramen", "matcha"]})
        self.assertEqual([d["day_number"] for d in detail.days], [1, 2])
        self.assertEqual(
            [item["title"] for item in detail.days[1]["items"]],
            ["Nijo Castle", "Gion Walk"],
        )

    def test_get_trip_returns_none_when_missing(self) -> None:
        self.assertIsNone(get_trip(9999, db_path=self.db_path))

    def test_list_trips_orders_by_most_recently_updated(self) -> None:
        id1 = create_trip(
            TripCreateInput(title="First", destination="Osaka", num_days=2),
            db_path=self.db_path,
        )
        id2 = create_trip(
            TripCreateInput(title="Second", destination="Nara", num_days=1),
            db_path=self.db_path,
        )

        summaries = list_trips(db_path=self.db_path)
        self.assertEqual([s.id for s in summaries], [id2, id1])

        update_trip_metadata(id1, title="First Updated", db_path=self.db_path)
        summaries_after = list_trips(db_path=self.db_path)
        self.assertEqual([s.id for s in summaries_after], [id1, id2])

    def test_update_trip_metadata_distinguishes_omitted_vs_none(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=False), db_path=self.db_path)

        updated = update_trip_metadata(
            trip_id,
            title="Updated Kyoto",
            origin=None,
            preferences=None,
            db_path=self.db_path,
        )
        self.assertTrue(updated)

        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        self.assertEqual(detail.title, "Updated Kyoto")
        self.assertIsNone(detail.origin)
        self.assertEqual(detail.preferences, {})
        self.assertEqual(detail.budget, "medium")

        self.assertFalse(
            update_trip_metadata(9999, title="Nope", db_path=self.db_path)
        )

    def test_delete_trip_cascades_and_returns_status(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        save_agent_state(trip_id, "t1", {"step": 1}, db_path=self.db_path)

        self.assertTrue(delete_trip(trip_id, db_path=self.db_path))
        self.assertFalse(delete_trip(trip_id, db_path=self.db_path))
        self.assertIsNone(get_trip(trip_id, db_path=self.db_path))
        self.assertIsNone(load_agent_state(trip_id, "t1", db_path=self.db_path))

    def test_save_itinerary_replaces_existing_atomically(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)

        save_itinerary(
            trip_id,
            [
                ItineraryDayInput(
                    day_number=1,
                    theme="New Plan",
                    items=[ItineraryItemInput(order_index=1, title="Philosopher's Path")],
                )
            ],
            db_path=self.db_path,
        )

        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        self.assertEqual(len(detail.days), 1)
        self.assertEqual(detail.days[0]["theme"], "New Plan")
        self.assertEqual(len(detail.days[0]["items"]), 1)
        self.assertEqual(detail.days[0]["items"][0]["title"], "Philosopher's Path")

    def test_add_activity_to_existing_day_persists_provider_metadata(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        metadata = {
            "place_id": "node/510",
            "latitude": 35.0116,
            "longitude": 135.7681,
            "source": "OpenStreetMap mapped data",
            "source_url": "https://www.openstreetmap.org/node/510",
        }

        item_id = add_activity_to_day(
            trip_id,
            1,
            ItineraryItemInput(
                order_index=0,
                title="Nishiki Market",
                category="Restaurants",
                location="Nakagyo Ward",
                metadata=metadata,
            ),
            db_path=self.db_path,
        )

        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        day = next(day for day in detail.days if day["day_number"] == 1)
        added = day["items"][-1]
        self.assertEqual(added["id"], item_id)
        self.assertEqual(added["order_index"], 2)
        self.assertEqual(added["metadata"], metadata)

    def test_add_activity_requires_an_existing_trip_day(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        with self.assertRaisesRegex(ValidationError, "no itinerary day 9"):
            add_activity_to_day(
                trip_id,
                9,
                ItineraryItemInput(order_index=0, title="Not added"),
                db_path=self.db_path,
            )
        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        self.assertEqual(sum(len(day["items"]) for day in detail.days), 3)

    def test_activity_metadata_must_be_json_serializable(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        with self.assertRaisesRegex(ValidationError, "JSON-serializable"):
            add_activity_to_day(
                trip_id,
                1,
                ItineraryItemInput(
                    order_index=0,
                    title="Invalid metadata",
                    metadata={"invalid": object()},
                ),
                db_path=self.db_path,
            )

    def test_save_itinerary_rolls_back_on_constraint_failure(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)

        bad_days = [
            ItineraryDayInput(
                day_number=1,
                theme="Broken",
                items=[
                    ItineraryItemInput(order_index=1, title="First"),
                    ItineraryItemInput(order_index=1, title="Duplicate Order"),
                ],
            )
        ]

        with self.assertRaises(sqlite3.IntegrityError):
            save_itinerary(trip_id, bad_days, db_path=self.db_path)

        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        self.assertEqual(len(detail.days), 2)
        self.assertEqual(detail.days[0]["items"][0]["title"], "Fushimi Inari")

    def test_save_itinerary_missing_trip_raises(self) -> None:
        with self.assertRaises(TripNotFoundError):
            save_itinerary(9999, [], db_path=self.db_path)

    def test_update_and_delete_itinerary_item(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=True), db_path=self.db_path)
        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        item_id = detail.days[0]["items"][0]["id"]

        self.assertTrue(
            update_itinerary_item(
                item_id,
                title="Fushimi Inari Early Hike",
                location=None,
                estimated_cost=5.5,
                db_path=self.db_path,
            )
        )
        updated_detail = get_trip(trip_id, db_path=self.db_path)
        assert updated_detail is not None
        updated_item = updated_detail.days[0]["items"][0]
        self.assertEqual(updated_item["title"], "Fushimi Inari Early Hike")
        self.assertIsNone(updated_item["location"])
        self.assertEqual(updated_item["estimated_cost"], 5.5)

        self.assertFalse(
            update_itinerary_item(9999, title="Missing", db_path=self.db_path)
        )
        self.assertTrue(delete_itinerary_item(item_id, db_path=self.db_path))
        self.assertFalse(delete_itinerary_item(item_id, db_path=self.db_path))

    def test_save_update_and_load_agent_state(self) -> None:
        trip_id = create_trip(self._sample_trip(with_days=False), db_path=self.db_path)

        self.assertIsNone(load_agent_state(trip_id, "thread-1", db_path=self.db_path))

        save_agent_state(
            trip_id,
            "thread-1",
            {"messages": [{"role": "user", "content": "Plan Kyoto"}], "step": 1},
            db_path=self.db_path,
        )
        loaded = load_agent_state(trip_id, "thread-1", db_path=self.db_path)
        self.assertEqual(
            loaded,
            {"messages": [{"role": "user", "content": "Plan Kyoto"}], "step": 1},
        )

        save_agent_state(
            trip_id,
            "thread-1",
            {"messages": [{"role": "user", "content": "Add Uji"}], "step": 2},
            db_path=self.db_path,
        )
        reloaded = load_agent_state(trip_id, "thread-1", db_path=self.db_path)
        self.assertEqual(reloaded, {"messages": [{"role": "user", "content": "Add Uji"}], "step": 2})

        with self.assertRaises(TripNotFoundError):
            save_agent_state(9999, "thread-1", {"step": 1}, db_path=self.db_path)

    def test_invalid_inputs_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(title="   ", destination="Kyoto", num_days=2),
                db_path=self.db_path,
            )
        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(title="Trip", destination="", num_days=2),
                db_path=self.db_path,
            )
        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(title="Trip", destination="Kyoto", num_days=0),
                db_path=self.db_path,
            )
        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(
                    title="Trip",
                    destination="Kyoto",
                    num_days=2,
                    preferences={"bad": {1, 2, 3}},
                ),
                db_path=self.db_path,
            )

        trip_id = create_trip(self._sample_trip(with_days=False), db_path=self.db_path)
        with self.assertRaises(ValueError):
            update_trip_metadata(trip_id, title=None, db_path=self.db_path)
        with self.assertRaises(ValueError):
            save_agent_state(trip_id, "  ", {"a": 1}, db_path=self.db_path)
        with self.assertRaises(ValueError):
            save_agent_state(trip_id, "t1", {"bad": object()}, db_path=self.db_path)


class TestBackendIntegrationReadiness(unittest.TestCase):
    """Verify clean package imports and end-to-end persistence integration flow."""

    def test_backend_imports_without_circular_dependencies(self) -> None:
        import importlib
        import sys

        for mod_name in (
            "backend.models",
            "backend.database",
            "backend.repository",
            "backend.services",
            "backend",
        ):
            module = importlib.import_module(mod_name)
            self.assertIsNotNone(module)

        self.assertNotIn("streamlit", sys.modules)

    def test_end_to_end_trip_itinerary_and_agent_state_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "integration_flow.db"
            init_db(db_path)

            trip_id = create_trip(
                TripCreateInput(
                    title="Osaka Food Tour",
                    destination="Osaka",
                    num_days=2,
                    budget="medium",
                    preferences={"interests": ["street food", "castles"]},
                    days=[
                        ItineraryDayInput(
                            day_number=1,
                            date="2026-06-01",
                            theme="Dotonbori",
                            items=[
                                ItineraryItemInput(
                                    order_index=1,
                                    time_slot="18:00",
                                    title="Dotonbori Takoyaki",
                                    category="food",
                                    estimated_cost=10.0,
                                )
                            ],
                        )
                    ],
                ),
                db_path=db_path,
            )

            save_agent_state(
                trip_id,
                "osaka-thread-1",
                {"messages": [{"role": "assistant", "content": "Initial plan ready."}]},
                db_path=db_path,
            )

            summaries = list_trips(db_path=db_path)
            self.assertEqual(len(summaries), 1)
            self.assertEqual(summaries[0].id, trip_id)

            detail = get_trip(trip_id, db_path=db_path)
            self.assertIsNotNone(detail)
            assert detail is not None
            self.assertEqual(detail.days[0]["items"][0]["title"], "Dotonbori Takoyaki")

            restored_state = load_agent_state(trip_id, "osaka-thread-1", db_path=db_path)
            self.assertEqual(
                restored_state,
                {"messages": [{"role": "assistant", "content": "Initial plan ready."}]},
            )


class TestCompletionSprintFeatures(unittest.TestCase):
    """Verify day CRUD, agent-state deletion, strong validation, and service layer."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "sprint_test.db"
        initialize_backend(self.db_path)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_update_and_delete_itinerary_day_cascades(self) -> None:
        trip_id = create_trip(
            TripCreateInput(
                title="Nara Trip",
                destination="Nara",
                num_days=2,
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        date="2026-07-01",
                        theme="Deer Park",
                        items=[ItineraryItemInput(order_index=1, title="Todai-ji")],
                    ),
                    ItineraryDayInput(
                        day_number=2,
                        date="2026-07-02",
                        theme="Temples",
                        items=[ItineraryItemInput(order_index=1, title="Kasuga Taisha")],
                    ),
                ],
            ),
            db_path=self.db_path,
        )
        detail = get_trip(trip_id, db_path=self.db_path)
        assert detail is not None
        day1_id = detail.days[0]["id"]
        day2_id = detail.days[1]["id"]

        self.assertTrue(
            update_itinerary_day(
                day1_id,
                date=None,
                theme="Nara Park Updated",
                db_path=self.db_path,
            )
        )
        updated = get_trip(trip_id, db_path=self.db_path)
        assert updated is not None
        self.assertIsNone(updated.days[0]["date"])
        self.assertEqual(updated.days[0]["theme"], "Nara Park Updated")

        with self.assertRaises(sqlite3.IntegrityError):
            update_itinerary_day(day2_id, day_number=1, db_path=self.db_path)

        self.assertFalse(
            update_itinerary_day(9999, theme="Missing", db_path=self.db_path)
        )

        self.assertTrue(delete_itinerary_day(day1_id, db_path=self.db_path))
        self.assertFalse(delete_itinerary_day(day1_id, db_path=self.db_path))

        after_delete = get_trip(trip_id, db_path=self.db_path)
        assert after_delete is not None
        self.assertEqual(len(after_delete.days), 1)
        self.assertEqual(after_delete.days[0]["day_number"], 2)

    def test_delete_agent_state(self) -> None:
        trip_id = create_trip(
            TripCreateInput(title="Sapporo", destination="Sapporo", num_days=2),
            db_path=self.db_path,
        )
        save_agent_state(trip_id, "t-del", {"step": 1}, db_path=self.db_path)
        self.assertIsNotNone(load_agent_state(trip_id, "t-del", db_path=self.db_path))

        self.assertTrue(delete_agent_state(trip_id, "t-del", db_path=self.db_path))
        self.assertFalse(delete_agent_state(trip_id, "t-del", db_path=self.db_path))
        self.assertIsNone(load_agent_state(trip_id, "t-del", db_path=self.db_path))

    def test_strong_date_cost_and_state_validation(self) -> None:
        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(
                    title="Bad Date",
                    destination="Tokyo",
                    num_days=2,
                    start_date="2026/05/01",
                ),
                db_path=self.db_path,
            )

        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(
                    title="Reversed Dates",
                    destination="Tokyo",
                    num_days=2,
                    start_date="2026-05-10",
                    end_date="2026-05-05",
                ),
                db_path=self.db_path,
            )

        with self.assertRaises(ValueError):
            create_trip(
                TripCreateInput(
                    title="Negative Cost",
                    destination="Tokyo",
                    num_days=1,
                    days=[
                        ItineraryDayInput(
                            day_number=1,
                            items=[
                                ItineraryItemInput(
                                    order_index=1,
                                    title="Dinner",
                                    estimated_cost=-10.0,
                                )
                            ],
                        )
                    ],
                ),
                db_path=self.db_path,
            )

        trip_id = create_trip(
            TripCreateInput(
                title="Valid Dates",
                destination="Tokyo",
                num_days=3,
                start_date="2026-05-10",
                end_date="2026-05-12",
            ),
            db_path=self.db_path,
        )
        with self.assertRaises(ValueError):
            update_trip_metadata(trip_id, end_date="2026-05-01", db_path=self.db_path)

        with self.assertRaises(ValueError):
            save_agent_state(trip_id, "t1", ["not-a-dict"], db_path=self.db_path)  # type: ignore[arg-type]

    def test_service_layer_crud_and_atomic_save_trip_progress(self) -> None:
        trip_id = create_saved_trip(
            TripCreateInput(
                title="Hokkaido",
                destination="Sapporo",
                num_days=2,
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        theme="Original",
                        items=[ItineraryItemInput(order_index=1, title="Odori Park")],
                    )
                ],
            ),
            thread_id="svc-thread",
            agent_state={"messages": [{"role": "user", "content": "Init"}]},
            db_path=self.db_path,
        )

        self.assertEqual(len(list_saved_trips(db_path=self.db_path)), 1)
        self.assertTrue(
            update_saved_trip(trip_id, budget="high", db_path=self.db_path)
        )

        workspace = save_trip_progress(
            trip_id,
            days=[
                ItineraryDayInput(
                    day_number=1,
                    theme="Refined",
                    items=[ItineraryItemInput(order_index=1, title="Sapporo Beer Museum")],
                )
            ],
            thread_id="svc-thread",
            state={"messages": [{"role": "user", "content": "Refined"}]},
            summary="Updated summary",
            db_path=self.db_path,
        )
        self.assertIsInstance(workspace, TripWorkspace)
        self.assertEqual(workspace.trip.budget, "high")
        self.assertEqual(workspace.trip.summary, "Updated summary")
        self.assertEqual(
            workspace.trip.days[0]["items"][0]["title"], "Sapporo Beer Museum"
        )
        self.assertEqual(
            workspace.agent_state,
            {"messages": [{"role": "user", "content": "Refined"}]},
        )

        loaded = load_trip_progress(trip_id, "svc-thread", db_path=self.db_path)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.trip.id, trip_id)

        # Atomic rollback: if agent state serialization fails, itinerary must NOT change
        with self.assertRaises(ValueError):
            save_trip_progress(
                trip_id,
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        theme="Should Roll Back",
                        items=[ItineraryItemInput(order_index=1, title="Uncommitted")],
                    )
                ],
                thread_id="svc-thread",
                state={"bad": object()},
                db_path=self.db_path,
            )

        after_rollback = get_trip_workspace(
            trip_id, thread_id="svc-thread", db_path=self.db_path
        )
        assert after_rollback is not None
        self.assertEqual(
            after_rollback.trip.days[0]["items"][0]["title"], "Sapporo Beer Museum"
        )
        self.assertEqual(
            after_rollback.agent_state,
            {"messages": [{"role": "user", "content": "Refined"}]},
        )

        self.assertTrue(delete_saved_trip(trip_id, db_path=self.db_path))
        self.assertIsNone(
            get_trip_workspace(trip_id, thread_id="svc-thread", db_path=self.db_path)
        )

    def test_structured_detail_dataclasses(self) -> None:
        item = ItineraryItemDetail(id=1, day_id=2, order_index=1, title="Museum")
        day = ItineraryDayDetail(id=2, trip_id=3, day_number=1, items=[item])
        self.assertEqual(day.items[0].title, "Museum")

    def test_create_saved_trip_rolls_back_if_agent_state_invalid(self) -> None:
        with self.assertRaises(ValueError):
            create_saved_trip(
                TripCreateInput(title="Orphan Check", destination="Otaru", num_days=1),
                thread_id="bad-thread",
                agent_state={"bad": object()},
                db_path=self.db_path,
            )
        self.assertEqual(list_saved_trips(db_path=self.db_path), [])

    def test_save_trip_progress_rolls_back_on_itinerary_failure_and_supports_empty_days(
        self,
    ) -> None:
        trip_id = create_saved_trip(
            TripCreateInput(title="Sendai", destination="Sendai", num_days=1),
            thread_id="sendai-thread",
            agent_state={"step": 1},
            db_path=self.db_path,
        )

        # If itinerary fails, agent state must NOT be updated
        with self.assertRaises(sqlite3.IntegrityError):
            save_trip_progress(
                trip_id,
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        items=[
                            ItineraryItemInput(order_index=1, title="A"),
                            ItineraryItemInput(order_index=1, title="B"),
                        ],
                    )
                ],
                thread_id="sendai-thread",
                state={"step": 2},
                db_path=self.db_path,
            )

        workspace = get_trip_workspace(
            trip_id, thread_id="sendai-thread", db_path=self.db_path
        )
        assert workspace is not None
        self.assertEqual(workspace.agent_state, {"step": 1})

        # Empty itinerary list is allowed and clears days cleanly
        cleared = save_trip_progress(
            trip_id,
            days=[],
            thread_id="sendai-thread",
            state={"step": 3},
            db_path=self.db_path,
        )
        self.assertEqual(cleared.trip.days, [])
        self.assertEqual(cleared.agent_state, {"step": 3})

    def test_delete_itinerary_item_updates_trip_timestamp(self) -> None:
        trip_id = create_trip(
            TripCreateInput(
                title="Timestamp Check",
                destination="Kobe",
                num_days=1,
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        items=[ItineraryItemInput(order_index=1, title="Harborland")],
                    )
                ],
            ),
            db_path=self.db_path,
        )
        before = get_trip(trip_id, db_path=self.db_path)
        assert before is not None
        item_id = before.days[0]["items"][0]["id"]

        self.assertTrue(delete_itinerary_item(item_id, db_path=self.db_path))
        after = get_trip(trip_id, db_path=self.db_path)
        assert after is not None
        self.assertGreater(after.updated_at, before.updated_at)


class TestBackendV1Enhancements(unittest.TestCase):
    """Verify V1 traveller/interests fields, migrations, dict converters, and wrappers."""

    def test_num_travellers_and_interests_persistence_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "v1_fields.db"
            initialize_backend(db_path)

            trip_id = create_saved_trip(
                TripCreateInput(
                    title="Family Trip",
                    destination="Fukuoka",
                    num_days=3,
                    num_travellers=4,
                    budget="medium",
                    interests=["ramen", "shrines"],
                    preferences={"pace": "relaxed"},
                ),
                db_path=db_path,
            )

            summaries = list_saved_trips(db_path=db_path)
            self.assertEqual(summaries[0].num_travellers, 4)

            workspace = get_trip_workspace(trip_id, db_path=db_path)
            assert workspace is not None
            self.assertEqual(workspace.trip.num_travellers, 4)
            self.assertEqual(workspace.trip.interests, ["ramen", "shrines"])

            self.assertTrue(
                update_saved_trip(
                    trip_id,
                    num_travellers=5,
                    interests=["beaches"],
                    db_path=db_path,
                )
            )
            updated = get_trip_workspace(trip_id, db_path=db_path)
            assert updated is not None
            self.assertEqual(updated.trip.num_travellers, 5)
            self.assertEqual(updated.trip.interests, ["beaches"])

            with self.assertRaises(ValidationError):
                create_saved_trip(
                    TripCreateInput(
                        title="Bad Travellers",
                        destination="Fukuoka",
                        num_days=2,
                        num_travellers=0,
                    ),
                    db_path=db_path,
                )

            with self.assertRaises(ValidationError):
                create_saved_trip(
                    TripCreateInput(
                        title="Bad Interests",
                        destination="Fukuoka",
                        num_days=2,
                        interests=[""],
                    ),
                    db_path=db_path,
                )

    def test_versioned_migration_upgrades_legacy_v1_database_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "legacy_v1.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE trips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    origin TEXT,
                    start_date TEXT,
                    end_date TEXT,
                    num_days INTEGER NOT NULL,
                    budget TEXT,
                    preferences_json TEXT,
                    summary TEXT,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                INSERT INTO trips (title, destination, num_days)
                VALUES ('Legacy Trip', 'Nagoya', 2);
                """
            )
            conn.commit()
            conn.close()

            initialize_backend(db_path)
            self.assertEqual(get_schema_version(db_path), SCHEMA_VERSION)

            detail = get_trip(1, db_path=db_path)
            assert detail is not None
            self.assertEqual(detail.title, "Legacy Trip")
            self.assertEqual(detail.num_travellers, 1)
            self.assertEqual(detail.interests, [])

    def test_versioned_migration_preserves_v2_itinerary_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "legacy_v2.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE trips (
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
                CREATE TABLE itinerary_days (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    day_number INTEGER NOT NULL,
                    date TEXT,
                    theme TEXT,
                    UNIQUE (trip_id, day_number)
                );
                CREATE TABLE itinerary_items (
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
                    UNIQUE (day_id, order_index)
                );
                INSERT INTO trips (id, title, destination, num_days)
                VALUES (1, 'Legacy itinerary', 'Kyoto', 1);
                INSERT INTO itinerary_days (id, trip_id, day_number, date, theme)
                VALUES (1, 1, 1, '2026-05-01', 'Old town');
                INSERT INTO itinerary_items (id, day_id, order_index, title, location)
                VALUES (1, 1, 1, 'Existing temple', 'Higashiyama');
                PRAGMA user_version = 2;
                """
            )
            conn.commit()
            conn.close()

            initialize_backend(db_path)
            self.assertEqual(get_schema_version(db_path), SCHEMA_VERSION)
            detail = get_trip(1, db_path=db_path)

        assert detail is not None
        self.assertEqual(detail.days[0]["items"][0]["title"], "Existing temple")
        self.assertEqual(detail.days[0]["items"][0]["metadata"], {})

    def test_dict_converters_and_service_wrappers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "wrappers.db"
            initialize_backend(db_path)

            trip_input = trip_create_from_dict(
                {
                    "title": "Dict Trip",
                    "destination": "Hiroshima",
                    "num_days": 2,
                    "num_travellers": 3,
                    "interests": ["history"],
                    "days": [
                        {
                            "day_number": 1,
                            "theme": "Peace Park",
                            "items": [{"order_index": 1, "title": "Peace Memorial"}],
                        }
                    ],
                }
            )
            trip_id = create_saved_trip(trip_input, db_path=db_path)

            replace_trip_itinerary(
                trip_id,
                itinerary_days_from_list(
                    [
                        {
                            "day_number": 1,
                            "theme": "Miyajima",
                            "items": [{"order_index": 1, "title": "Itsukushima Shrine"}],
                        }
                    ]
                ),
                db_path=db_path,
            )

            ws = get_trip_workspace(trip_id, db_path=db_path)
            assert ws is not None
            day_id = ws.trip.days[0]["id"]
            item_id = ws.trip.days[0]["items"][0]["id"]

            self.assertTrue(update_day(day_id, theme="Miyajima Island", db_path=db_path))
            self.assertTrue(update_activity(item_id, estimated_cost=15.0, db_path=db_path))
            self.assertTrue(delete_activity(item_id, db_path=db_path))
            self.assertTrue(delete_day(day_id, db_path=db_path))

            with self.assertRaises(ValidationError):
                trip_create_from_dict({"title": "Missing Dest"})

    def test_config_exceptions_and_connection_recovery(self) -> None:
        import importlib

        for mod_name in ("backend.config", "backend.exceptions", "backend.database"):
            self.assertIsNotNone(importlib.import_module(mod_name))

        req = TripRequestInput(destination="Tokyo", num_days=3, num_travellers=2)
        self.assertEqual(req.num_travellers, 2)
        self.assertTrue(issubclass(MigrationError, BackendError))

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "recovery.db"
            initialize_backend(db_path)
            with self.assertRaises(RuntimeError):
                with get_connection(db_path) as conn:
                    conn.execute(
                        "INSERT INTO trips (title, destination, num_days) VALUES ('X', 'Y', 1);"
                    )
                    raise RuntimeError("Simulated failure")

            # Connection recovers cleanly and failed insert was rolled back
            self.assertEqual(list_saved_trips(db_path=db_path), [])


class TestReleaseHardening(unittest.TestCase):
    """Verify migration regression cases, lock timeout, and concurrent connections."""

    def _create_legacy_db_with_data(self, db_path: Path, user_version: int) -> None:
        conn = sqlite3.connect(db_path)
        conn.executescript(
            f"""
            PRAGMA foreign_keys = ON;
            CREATE TABLE trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                destination TEXT NOT NULL,
                origin TEXT,
                start_date TEXT,
                end_date TEXT,
                num_days INTEGER NOT NULL,
                budget TEXT,
                preferences_json TEXT,
                summary TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE itinerary_days (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trip_id INTEGER NOT NULL,
                day_number INTEGER NOT NULL,
                date TEXT,
                theme TEXT,
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
                UNIQUE (trip_id, day_number)
            );
            CREATE TABLE itinerary_items (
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
                FOREIGN KEY (day_id) REFERENCES itinerary_days(id) ON DELETE CASCADE,
                UNIQUE (day_id, order_index)
            );
            CREATE TABLE agent_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trip_id INTEGER NOT NULL,
                thread_id TEXT NOT NULL,
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
                UNIQUE (trip_id, thread_id)
            );
            INSERT INTO trips (id, title, destination, num_days, budget, preferences_json)
            VALUES (1, 'Legacy V{user_version} Trip', 'Kanazawa', 2, 'medium', '{{"pace": "slow"}}');
            INSERT INTO itinerary_days (id, trip_id, day_number, theme)
            VALUES (1, 1, 1, 'Kenroku-en');
            INSERT INTO itinerary_items (day_id, order_index, title)
            VALUES (1, 1, 'Garden Walk');
            INSERT INTO agent_states (trip_id, thread_id, state_json)
            VALUES (1, 'legacy-thread', '{{"step": 1}}');
            PRAGMA user_version = {user_version};
            """
        )
        conn.commit()
        conn.close()

    def test_migrations_from_v0_and_v1_preserve_all_relationships_and_are_idempotent(
        self,
    ) -> None:
        for starting_version in (0, 1):
            with tempfile.TemporaryDirectory() as tmp_dir:
                db_path = Path(tmp_dir) / f"legacy_v{starting_version}.db"
                self._create_legacy_db_with_data(db_path, starting_version)

                initialize_backend(db_path)
                initialize_backend(db_path)

                self.assertEqual(get_schema_version(db_path), SCHEMA_VERSION)
                ws = get_trip_workspace(1, thread_id="legacy-thread", db_path=db_path)
                self.assertIsNotNone(ws)
                assert ws is not None
                self.assertEqual(ws.trip.title, f"Legacy V{starting_version} Trip")
                self.assertEqual(ws.trip.num_travellers, 1)
                self.assertEqual(ws.trip.interests, [])
                self.assertEqual(ws.trip.preferences, {"pace": "slow"})
                self.assertEqual(ws.trip.days[0]["items"][0]["title"], "Garden Walk")
                self.assertEqual(ws.agent_state, {"step": 1})

    def test_failed_migration_raises_migration_error_without_advancing_version(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "broken_migration.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE VIEW trips AS SELECT 1 AS id;
                PRAGMA user_version = 1;
                """
            )
            conn.commit()
            conn.close()

            with self.assertRaises(MigrationError):
                from backend.database import _apply_migrations

                with get_connection(db_path) as c:
                    _apply_migrations(c)

            self.assertEqual(get_schema_version(db_path), 1)

    def test_database_lock_timeout_and_env_timeout_config(self) -> None:
        from backend.config import get_db_timeout

        original_timeout = os.environ.get("DB_TIMEOUT")
        try:
            os.environ["DB_TIMEOUT"] = "7.5"
            self.assertEqual(get_db_timeout(), 7.5)
        finally:
            if original_timeout is None:
                os.environ.pop("DB_TIMEOUT", None)
            else:
                os.environ["DB_TIMEOUT"] = original_timeout

        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "lock_timeout.db"
            initialize_backend(db_path)

            locker = sqlite3.connect(db_path)
            locker.execute("BEGIN IMMEDIATE;")
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    with get_connection(db_path, timeout=0.05) as conn:
                        conn.execute(
                            "INSERT INTO trips (title, destination, num_days) VALUES ('Lock', 'Test', 1);"
                        )
            finally:
                locker.rollback()
                locker.close()


if __name__ == "__main__":
    unittest.main()
