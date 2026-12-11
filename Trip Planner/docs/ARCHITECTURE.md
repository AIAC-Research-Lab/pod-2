# Architecture and data flow

## System context

```mermaid
flowchart LR
  User["User"] --> UI["React + TypeScript / Vite"]
  UI -->|"HTTP JSON under /api"| API["FastAPI"]
  API --> Schema["Pydantic contracts"]
  API --> TripSvc["Trip / stay / provider services"]
  TripSvc --> Agent["LangGraph workflow"]
  Agent --> Groq["Groq API"]
  TripSvc --> Tools["travel_tools adapters"]
  Tools --> OSM["Nominatim + Overpass"]
  Tools --> Commons["Wikimedia Commons"]
  Tools --> Amadeus["Amadeus test API"]
  Tools --> OSRM["OSRM public demo"]
  Tools --> Weather["OpenWeatherMap (optional)"]
  TripSvc --> Repo["backend repository and services"]
  Repo --> DB[("SQLite")]
```

The browser does not call credentialed providers directly. It calls FastAPI;
provider credentials, caching, response normalization, and timeouts are owned
by server-side Python modules. In local development, Vite forwards `/api`
requests to `http://127.0.0.1:8000`.

## Package responsibilities

| Package | Responsibility |
|---|---|
| `frontend/src/pages/` | Home, trip planning, destination exploration, transport, stays, itinerary, budget, saved trips, and assistant screens |
| `frontend/src/services/` | Typed browser-side API calls and transport/accommodation contracts |
| `api/routers/` | HTTP methods and route parameters grouped by home, destinations, trips, travel, and stays |
| `api/schemas.py` | Strict Pydantic request/response types and input validation |
| `api/services/` | Orchestration between routers, agent, discovery providers, and backend |
| `backend/` | SQLite schema, versioned migrations, repository, data models, and atomic persistence services |
| `ai_agent/` | LangGraph state/nodes, prompts, Groq integration, database adapter, and itinerary optimizer |
| `travel_tools/` | Destination discovery, Commons metadata, flights, road routing, weather, budget, and compatibility adapters |
| `tests/` | Mocked API, backend, agent, frontend, provider, and optimizer checks |

## Initial trip planning

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant S as Trip service
  participant G as LangGraph / Groq
  participant T as Travel tools
  participant D as SQLite
  B->>A: POST /api/trips (validated structured request)
  A->>S: plan_trip(request)
  S->>G: Invoke planning graph with trip context
  G->>T: Request configured provider context
  T-->>G: Provider data, unavailable states, and warnings
  G->>G: Generate and validate itinerary proposal
  G-->>S: Structured context, itinerary, costs, warnings, state
  S->>D: Persist trip, days, items, and agent state
  S-->>B: Trip workspace response
```

The planner uses the current implementation's existing workflow rather than
starting a second agent. Inputs are validated before planning. Provider outputs
remain optional and status-bearing; a failed provider does not become an
invented place, fare, accommodation price, or forecast. Candidate places can
carry coordinates and source metadata. Suggestions without such provenance
remain AI suggestions.

The itinerary optimizer can use coordinates and available OSRM routes. When
only coordinate distance is available it is approximate; with missing location
or route data, it does not claim complete route optimization. Schedule/opening
time and forecast uncertainty are returned as warnings for the UI.

## Replanning and persistence boundary

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant G as Agent service
  participant D as SQLite
  B->>A: POST /api/trips/{id}/chat (message + history)
  A->>G: Load workspace and create preview proposal
  G->>D: Read saved trip, itinerary, and agent state
  G-->>A: Proposal, impact, warnings, proposal_id
  A-->>B: Preview (saved trip unchanged)
  B->>A: POST /api/trips/{id}/replan (proposal_id)
  A->>G: Confirm unexpired proposal for this trip
  G->>D: Atomically save revised trip, itinerary, and state
  G-->>B: Updated trip workspace
```

Pending proposal data is held in process memory with a one-hour time-to-live and
a bounded in-memory queue. A service restart invalidates pending proposals;
the browser must request a new proposal. Confirmation checks the proposal ID
and trip ID. The backend persistence service writes the itinerary and
corresponding agent state together, avoiding an accepted-but-partially-saved
replan.

## Persistence model

```mermaid
erDiagram
  trips ||--o{ itinerary_days : contains
  trips ||--o{ agent_states : stores
  itinerary_days ||--o{ itinerary_items : contains
  trips {
    integer id PK
    text title
    text origin
    text destination
    text start_date
    text end_date
    integer num_days
    integer num_travellers
    text budget
    text interests_json
    text preferences_json
    text summary
  }
  itinerary_days {
    integer id PK
    integer trip_id FK
    integer day_number
    text date
    text theme
  }
  itinerary_items {
    integer id PK
    integer day_id FK
    integer order_index
    text title
    text time_slot
    text category
    text location
    real estimated_cost
    text metadata_json
  }
  agent_states {
    integer id PK
    integer trip_id FK
    text thread_id
    text state_json
    text updated_at
  }
```

The current SQLite `PRAGMA user_version` is 3. Migrations add traveller and
interest fields at v2 and item metadata at v3. `agent_states` is part of the
current initialized schema. Foreign keys are enabled per connection; deleting
a trip cascades to its days/items and agent state. Accommodation selection is
stored in the existing trip preferences rather than a separate property table.

## External provider boundaries

| Data | Request location | Cache / constraints | What the application does not claim |
|---|---|---|---|
| Destination geocoding | `travel_tools/destination_discovery.py` | Nominatim serialized at one request/second; 15-minute default cache | A geocoder result is not proof of a user's intended location |
| Mapped points/properties | Same discovery module via Overpass | Bounded query, max result/radius limits, 15-minute default cache | Mapping completeness, prices, ratings, or opening hours not present in OSM |
| Images | Wikimedia Commons API | Metadata and source links retained; cache shared with discovery | Search relevance alone does not establish property/place identity |
| Flights | Amadeus Self-Service | Test base URL default, cached OAuth token and offers, provider timeout | Current live availability, complete inventory, booking or payment |
| Trains/buses | Official/external search links | No schedule/fare provider client is configured | No fabricated timetable, fare, operator, or availability |
| Road route | OSRM public routing | One request/second per process, cache, timeout, no excessive retries | Toll/taxi cost; fuel estimate only when both user assumptions are supplied |
| Weather | OpenWeatherMap adapter | Optional key; controlled provider/fallback behavior | Long-range forecast certainty or guaranteed conditions |

Public provider availability and policies can change. Respect their current
acceptable-use, rate, attribution, and caching requirements before deployment.
See the project [provider and configuration guide](../README.md#k-external-providers-data-and-limitations).

## Security and deployment boundaries

- API keys are read by Python from server environment configuration. They are
  not part of frontend environment variables or provider-status responses.
- CORS defaults to local Vite origins and can be overridden with
  `CORS_ORIGINS`; production deployments should set only their actual trusted
  origins.
- The application has no user authentication or account isolation. Do not
  expose this local SQLite app as a multi-user service without adding
  authentication, authorization, privacy controls, and an appropriate database.
- Do not commit `.env`, SQLite data, logs with personal trip details, or
  screenshots containing secrets/personal data.
