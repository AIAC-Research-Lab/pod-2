# Backend Integration Contract

This document records the backend, agent, travel-tool, and HTTP API contracts used by the React application.

---

## 1. Confirmed vs. Pending Contracts

### Confirmed (Implemented & Tested in `backend/`)
- **Configuration & Logging (`backend/config.py`):** `PROJECT_ROOT`, `DEFAULT_DB_PATH`, `DEFAULT_DB_TIMEOUT`, `SCHEMA_VERSION` (`3`), `resolve_db_path()`, `get_backend_logger()`
- **Exceptions (`backend/exceptions.py`):** `BackendError`, `ValidationError(ValueError)`, `TripNotFoundError(LookupError)`, `DatabaseError`, `MigrationError`
- **Database & Migrations (`backend/database.py`):** `init_db()`, `get_connection()`, `get_schema_version()`
- **Models & Helpers (`backend/models.py`):** `TripRequestInput`, `TripCreateInput`, `ItineraryDayInput`, `ItineraryItemInput`, `TripSummary`, `TripDetail`, `ItineraryDayDetail`, `ItineraryItemDetail`, `TripWorkspace`, `trip_create_from_dict()`, `itinerary_days_from_list()`
- **Repository (`backend/repository.py`):** Full CRUD for trips, days, items, and agent state (`UNSET` sentinel supported)
- **Service Layer (`backend/services.py`):** `initialize_backend()`, `create_saved_trip()`, `list_saved_trips()`, `get_trip_workspace()`, `update_saved_trip()`, `delete_saved_trip()`, `replace_trip_itinerary()`, `add_activity_to_day()`, `update_day()`, `delete_day()`, `update_activity()`, `delete_activity()`, `save_trip_progress()`, `load_trip_progress()`

### Application Layers
- **AI agent (`ai_agent/`):** LangGraph workflow, Groq integration, and SQLite persistence adapters.
- **Travel providers (`travel_tools/`):** Destination discovery, mapped-place parsing, Commons photo metadata, transport, lodging, weather, and budget services.
- **HTTP API (`api/`):** FastAPI routes and typed React-facing request/response contracts.
- **Frontend (`frontend/`):** React + TypeScript pages, including destination discovery and React Leaflet maps.

---

## 2. Database Schema & Versioned Migration (`SCHEMA_VERSION = 3`)

- **`trips`**: `id`, `title`, `destination`, `origin`, `start_date`, `end_date`, `num_days`, `num_travellers`, `budget`, `interests_json`, `preferences_json`, `summary`, `created_at`, `updated_at`
- **`itinerary_days`**: `id`, `trip_id` (FK → `trips.id` `ON DELETE CASCADE`), `day_number`, `date`, `theme`, `UNIQUE(trip_id, day_number)`
- **`itinerary_items`**: `id`, `day_id` (FK → `itinerary_days.id` `ON DELETE CASCADE`), `order_index`, `time_slot`, `title`, `category`, `location`, `description`, `estimated_cost`, `notes`, `metadata_json`, `UNIQUE(day_id, order_index)`. `metadata_json` stores optional JSON-serializable provenance and location fields such as mapped place ID, coordinates, provider, and source URL.
- **`agent_states`**: `id`, `trip_id` (FK → `trips.id` `ON DELETE CASCADE`), `thread_id`, `state_json`, `updated_at`, `UNIQUE(trip_id, thread_id)`

**Migration Procedure:** `init_db()` runs `_apply_migrations()` using SQLite `PRAGMA user_version`. Pre-existing v0/v1 databases are upgraded sequentially; the v2-to-v3 migration adds nullable `itinerary_items.metadata_json` in place without replacing trips, itinerary days, or activities. `PRAGMA user_version` is set to `3` only after successful migration.

---

## 3. Public Service-Layer Interfaces (`backend/services.py`)

| Function | Signature | Return | Purpose |
| --- | --- | --- | --- |
| `initialize_backend` | `initialize_backend(db_path=None)` | `Path` | Initialize SQLite DB, tables, and migrations. |
| `create_saved_trip` | `create_saved_trip(trip: TripCreateInput, thread_id=None, agent_state=None, db_path=None)` | `int` | Atomically create trip, optional itinerary, and optional initial agent state. |
| `list_saved_trips` | `list_saved_trips(db_path=None)` | `list[TripSummary]` | List trips ordered by `updated_at DESC, id DESC`. |
| `get_trip_workspace` | `get_trip_workspace(trip_id: int, thread_id=None, db_path=None)` | `Optional[TripWorkspace]` | Load `TripDetail` and optional `agent_state`. |
| `update_saved_trip` | `update_saved_trip(trip_id: int, ..., num_travellers=UNSET, interests=UNSET, db_path=None)` | `bool` | Update trip metadata (`UNSET` vs `None` supported). |
| `delete_saved_trip` | `delete_saved_trip(trip_id: int, db_path=None)` | `bool` | Delete trip and cascade to days, items, and agent state. |
| `replace_trip_itinerary` | `replace_trip_itinerary(trip_id: int, days: list[ItineraryDayInput], db_path=None)` | `None` | Atomically replace a trip's itinerary. |
| `add_activity_to_day` | `add_activity_to_day(trip_id: int, day_number: int, item: ItineraryItemInput, db_path=None)` | `int` | Append one activity to an existing day, preserving item metadata and updating the trip timestamp in a transaction. |
| `update_day` | `update_day(day_id: int, day_number=UNSET, date=UNSET, theme=UNSET, db_path=None)` | `bool` | Update an itinerary day. |
| `delete_day` | `delete_day(day_id: int, db_path=None)` | `bool` | Delete a day and cascade to its items. |
| `update_activity` | `update_activity(item_id: int, ..., db_path=None)` | `bool` | Update an itinerary activity item. |
| `delete_activity` | `delete_activity(item_id: int, db_path=None)` | `bool` | Delete an itinerary activity item. |
| `save_trip_progress` | `save_trip_progress(trip_id: int, days: list[ItineraryDayInput], thread_id: str, state: dict[str, Any], summary=UNSET, db_path=None)` | `TripWorkspace` | Atomically replace itinerary and upsert agent state in one transaction. |
| `load_trip_progress` | `load_trip_progress(trip_id: int, thread_id: str, db_path=None)` | `Optional[TripWorkspace]` | Load `TripWorkspace` for `(trip_id, thread_id)`. |

---

## 4. Backend-to-Frontend Contract

- **Startup:** FastAPI initializes the existing SQLite backend during application lifespan.
- **Submit & Save:** React posts typed trip requests to `/api/trips`; the API validates the structured trip contract and passes its origin, destination, dates, traveller count, budget/currency, interests, and preferences directly into the existing agent/database service. Selected transport and accommodation remain optional preference objects.
- **History & Open:** React uses `/api/trips` and `/api/trips/{trip_id}` for saved trip summaries and workspaces.
- **Mapped discovery results:** React uses `/api/destinations/search`, `/api/destinations/places`, `/api/destinations/photos`, and `/api/destinations/places/{place_id}`. `POST /api/trips/{trip_id}/days/{day_id}/places` resolves the mapped place from the provider cache and stores its coordinates, OSM identifiers, source links, and optional Wikimedia attribution in itinerary metadata.
- **Edit & Delete:** Call `update_saved_trip(...)`, `update_day(...)`, `delete_day(...)`, `update_activity(...)`, `delete_activity(...)`, or `delete_saved_trip(trip_id)`.
- **Replan Preview & Confirmation:** `POST /api/trips/{trip_id}/chat` returns a proposal without changing saved itinerary data. `POST /api/trips/{trip_id}/replan` applies a proposal only when its `proposal_id` is confirmed, using the existing atomic `save_trip_progress(...)` path to persist itinerary and agent state together.

---

## 5. Backend-to-Agent Contract (Member 1 ↔ Member 3)

- **Input to Agent (via Frontend or Caller):** `TripDetail` / `TripWorkspace` provides `origin`, `destination`, `start_date`, `end_date`, `num_days`, `num_travellers`, `budget`, `interests`, `preferences`, `days`, and `agent_state`.
- **Structured Planning:** Initial planning passes the already validated request as `structured_trip_request`; the workflow skips redundant intent/extraction model calls and validates dates, travellers, currency, budget, preferences, and selected options before generating an itinerary.
- **Mapped Places & Route Quality:** The agent receives capped OpenStreetMap candidates from the existing destination-discovery provider. An activity is provider-mapped only when its place ID matches a returned record. Itinerary ordering uses mapped coordinates and the shared OSRM service where available; straight-line fallback is labelled approximate, and missing coordinates prevent a claim of geographic optimization.
- **Budget & Forecast Limits:** Unknown expense categories remain missing rather than zero, and `within_budget` stays unknown until required categories have compatible currency values. Weather notes require a non-simulated forecast for the exact itinerary date. Opening hours and AI-estimated durations remain unverified.
- **Saving Generated/Revised Plans:** Convert generated days into `list[ItineraryDayInput]` (using `itinerary_days_from_list()` if starting from dicts) and call `save_trip_progress(trip_id, days, thread_id, state, summary=...)` to persist both atomically.
- **State Format:** `state` must be a JSON-serializable `dict[str, Any]`; it includes selected workflow status, cost estimate, candidate provenance, route summaries, and per-date weather/schedule notes when available. `thread_id` must be a non-empty `str`.

---

## 6. Error Handling & Transactions

- `ValidationError` (subclass of `ValueError`): Raised on invalid dates, `end_date < start_date`, empty required strings, non-positive `num_days`/`num_travellers`/`day_number`, negative `order_index`/`estimated_cost`, non-list `interests`, or non-dict/non-JSON-serializable `state`.
- `TripNotFoundError` (subclass of `LookupError`): Raised when `trip_id` does not exist in `save_itinerary()`, `save_agent_state()`, or `save_trip_progress()`.
- `MigrationError` (subclass of `DatabaseError`): Raised if a schema migration fails.
- All multi-table writes (`create_saved_trip`, `save_itinerary`, `save_trip_progress`) run inside a single `get_connection()` transaction that rolls back completely on any error.

---

## 7. Complete Contract Examples

### 1. Initialize the Backend
```python
from backend import initialize_backend

db_path = initialize_backend()
```

### 2. Create a `TripRequestInput`
```python
from backend import TripRequestInput

request = TripRequestInput(
    origin="Tokyo",
    destination="Kyoto",
    start_date="2026-05-01",
    end_date="2026-05-03",
    num_days=3,
    num_travellers=2,
    budget="medium",
    interests=["temples", "food"],
    preferences={"pace": "relaxed"},
)
```

### 3. Create a Saved Trip
```python
from backend import TripCreateInput, create_saved_trip

trip_id = create_saved_trip(
    TripCreateInput(
        title="Spring in Kyoto",
        origin=request.origin,
        destination=request.destination,
        start_date=request.start_date,
        end_date=request.end_date,
        num_days=request.num_days,
        num_travellers=request.num_travellers,
        budget=request.budget,
        interests=request.interests,
        preferences=request.preferences,
        summary="3-day Kyoto highlights.",
    )
)
```

### 4. List Trip History
```python
from backend import list_saved_trips

summaries = list_saved_trips()
```

### 5. Open a Saved `TripWorkspace`
```python
from backend import get_trip_workspace

workspace = get_trip_workspace(trip_id, thread_id="thread-kyoto-1")
```

### 6. Save a Generated Itinerary
```python
from backend import ItineraryDayInput, ItineraryItemInput, replace_trip_itinerary

replace_trip_itinerary(
    trip_id,
    [
        ItineraryDayInput(
            day_number=1,
            date="2026-05-01",
            theme="Eastern Kyoto",
            items=[
                ItineraryItemInput(
                    order_index=1,
                    time_slot="09:00",
                    title="Fushimi Inari Taisha",
                    category="sightseeing",
                    estimated_cost=0.0,
                )
            ],
        )
    ],
)
```

### 7. Save Agent State
```python
from backend import save_agent_state

save_agent_state(
    trip_id,
    thread_id="thread-kyoto-1",
    state={"messages": [{"role": "assistant", "content": "Initial itinerary ready."}]},
)
```

### 8. Atomically Save Revised Itinerary and Agent State
```python
from backend import ItineraryDayInput, ItineraryItemInput, save_trip_progress

updated_workspace = save_trip_progress(
    trip_id,
    days=[
        ItineraryDayInput(
            day_number=1,
            date="2026-05-01",
            theme="Eastern Kyoto (Revised)",
            items=[
                ItineraryItemInput(order_index=1, title="Fushimi Inari Early Walk"),
                ItineraryItemInput(order_index=2, title="Nishiki Market Lunch", estimated_cost=20.0),
            ],
        )
    ],
    thread_id="thread-kyoto-1",
    state={"messages": [{"role": "user", "content": "Add Nishiki Market lunch."}]},
    summary="Revised 3-day Kyoto plan.",
)
```

### 9. Update and Delete Activities
```python
from backend import delete_activity, update_activity

item_id = updated_workspace.trip.days[0]["items"][1]["id"]
update_activity(item_id, estimated_cost=25.0, notes="Try matcha sweets")
delete_activity(item_id)
```

### 10. Delete a Trip
```python
from backend import delete_saved_trip

deleted = delete_saved_trip(trip_id)
```
