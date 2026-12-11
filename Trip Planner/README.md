# AI Travel Planner — Project Guide

## A. Project overview

AI Travel Planner is a full-stack application for researching a destination,
comparing available transport information, discovering mapped accommodation,
creating a personalized itinerary, and saving trip plans for later editing.
The interface is branded Fieldnotes.

The project is intentionally free-first. It uses public geographic and image
metadata services, offers Amadeus test-environment flights when credentials
are configured, and makes data gaps visible. It does not book travel, process
payments, scrape booking sites, or claim that suggestions are verified facts.

## B. Problem statement and objectives

Travel planning information is scattered across maps, provider sites, and
personal notes. The application brings planning inputs and sourced discovery
into one workspace while keeping the distinction between provider facts,
AI-generated suggestions, estimates, cached test data, and unavailable data
clear.

Project objectives:

1. Accept a validated trip request with dates, origin, destination, traveller
   count, budget, currency, interests, and preferences.
2. Use real mapped candidates where provider data is available; preserve their
   source and retrieval metadata.
3. Generate an itinerary proposal with a bounded daily schedule, route context,
   weather and budget caveats, and user-controlled replanning.
4. Persist trips, itinerary items, and agent state in a local SQLite database.
5. Provide clear setup, API, provider, and testing documentation.

## C. Features

### Trip planning and AI assistant

- LangGraph workflow backed by Groq for request understanding, itinerary
  generation, and chat-based change proposals.
- Structured date range, origin/destination, traveller count, currency, budget,
  interests, and preferences.
- Destination candidates from the existing discovery integration are supplied
  when available. AI-generated suggestions are not represented as verified
  places unless matched to provider data.
- The optimizer uses mapped coordinates and OSRM route data when available;
  coordinate-only distance is approximate. Missing location or route data is
  surfaced as a limitation, not described as precise optimization.
- Daily activities are organized into time-of-day slots. Unavailable opening
  hours are unverified; exact opening times are not guaranteed.
- Weather alternatives and budget changes are proposals, not automatic changes.
- AI replan requests create a proposal and identifier. The itinerary is saved
  only after explicit confirmation; confirmation persists itinerary and agent
  state together.

### Destination discovery

- Nominatim geocoding returns candidate locations for ambiguous city names.
- Overpass returns mapped attractions and categories within a bounded radius.
- Wikimedia Commons provides photo metadata, license/author/attribution, and a
  source page. Search relevance alone does not establish that an image depicts
  the named place.
- React Leaflet map uses OpenStreetMap tiles and attribution.
- No invented ratings, opening hours, prices, or provider availability.

### Transport

- Amadeus Self-Service flight offers in its test environment, when server-side
  credentials are configured. Offers may be cached or incomplete and do not
  guarantee current availability.
- Train search links to official IRCTC search; bus search links to redBus and
  AbhiBus. There is no authorized timetable, inventory, or fare feed configured.
- OSRM public routing for route geometry, distance, duration, and directions.
- Optional fuel estimate uses only user-entered mileage and fuel price:
  `(distance / km per litre) × price per litre`. It excludes tolls, parking, and
  taxi costs.
- No bookings or payment flows.

### Accommodation

- OpenStreetMap/Overpass mapped property discovery, with amenities and contact
  details only when mapped.
- Wikimedia Commons photos retain license and attribution details; a photo is
  property-specific only when source identity supports that association.
- Property can be saved to a trip with dates and guest/room counts.
- No authorized room inventory or price provider is configured. The UI states:
  “Price and room availability unavailable – visit property website to check.”

### Saved trips and budgets

- Create, list, load, edit, and delete saved trips.
- Add and edit itinerary days and activities; attach discovered places and image
  attribution.
- Persist confirmed AI state with its itinerary; preview proposals remain
  uncommitted.
- Budget totals contain known cost categories only. Unknown costs are not
  treated as zero. Only selected, supported transport options or fuel estimates
  can update the transport category.

## D. Technology stack

| Area | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, React Router |
| UI and maps | Framer Motion, Lucide, React Leaflet, Leaflet |
| Backend API | Python, FastAPI, Pydantic |
| AI workflow | LangGraph, Groq |
| Persistence | SQLite, versioned schema migrations |
| Provider adapters | Requests, OpenStreetMap/Nominatim/Overpass, Wikimedia Commons, Amadeus test API, OSRM, OpenWeatherMap |
| Tests | pytest, Vitest, Testing Library, TypeScript compiler, Vite production build |

## E. Architecture

```mermaid
flowchart LR
  Browser["React + TypeScript SPA"] -->|"JSON /api/*"| API["FastAPI"]
  API --> Services["API services and Pydantic contracts"]
  Services --> Agent["LangGraph + Groq"]
  Services --> Tools["travel_tools provider adapters"]
  Services --> Backend["backend services / repository"]
  Backend --> DB[("SQLite v3")]
  Tools --> OSM["Nominatim + Overpass"]
  Tools --> Commons["Wikimedia Commons"]
  Tools --> Amadeus["Amadeus Self-Service test"]
  Tools --> OSRM["OSRM public routing"]
  Tools --> Weather["OpenWeatherMap (optional)"]
```

The React application calls FastAPI through `/api`. During Vite development,
the frontend proxy forwards those requests to `http://127.0.0.1:8000`. FastAPI
validates inputs and delegates to service functions. The `backend/` package
owns SQLite initialization, migrations, repository operations, and atomic
trip-progress persistence. `ai_agent/` owns the LangGraph workflow and
itinerary optimization. `travel_tools/` owns provider behavior and source
normalization.

See [Architecture and data flow](docs/ARCHITECTURE.md) for request sequences,
trust boundaries, and persistence details.

## F. Repository structure

```text
Trip Planner/
├── ai_agent/                 # Workflow nodes, prompts, schemas, optimizer
├── api/
│   ├── routers/              # HTTP route groups
│   ├── services/             # Application and persistence orchestration
│   ├── main.py               # FastAPI app, CORS, error handlers, health
│   └── schemas.py            # Request/response Pydantic models
├── backend/                  # SQLite models, repository, migrations, services
├── data/
│   └── .gitkeep              # Local DB directory; the database is not tracked
├── docs/                     # API, architecture, integration contract
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── services/
│   ├── package.json
│   └── vite.config.ts
├── scripts/                  # Isolated backend demonstration
├── tests/                     # Mock-based Python test suite
├── travel_tools/              # Discovery, transport, lodging, weather, budget
├── .env.example
├── .gitignore                 # Project-local secret/build/data exclusions
├── requirements.txt
└── README.md
```

The existing code uses `ai_agent/` and `backend/` for agent and database
responsibilities; separate `agents/` or `database/` folders would duplicate the
current structure and are intentionally not added.

The project is intentionally kept in this one folder. No GitHub Actions
workflow is included: GitHub only discovers workflows under the repository-root
`.github/workflows/`, not under this folder. See the local validation commands
below; do not add a nested workflow and assume it will run.

## G. AI planning workflow

1. The frontend submits a structured trip request to `POST /api/trips`.
2. Pydantic validates dates, travellers, interests, currency, and preferences.
3. The trip service creates the saved workspace and initializes agent state.
4. LangGraph validates and normalizes request context.
5. The configured travel-tools provider obtains available transport, lodging,
   weather, and destination candidate information. Missing provider information
   stays unavailable; external requests are not represented as confirmed offers.
6. Groq generates a structured itinerary proposal; the optimizer groups nearby
   activities where coordinates/routes support it and creates a day-wise plan.
7. Schedule, date, source, and budget checks attach warnings where information
   is missing or uncertain.
8. The backend persists the initial plan and state. Later AI changes are
   generated as a proposal and only saved by the explicit confirmation route.

The workflow is not an autonomous booking agent. See the [API reference](docs/API_REFERENCE.md)
for actual routes and request shapes.

## H. Database and data model

SQLite is initialized automatically by the backend. The current schema version
is **3**. `DB_PATH` may override the location; relative paths resolve from the
project directory. The default local file is `data/travel_planner.db` and is
ignored by Git.

| Table | Purpose | Important fields |
|---|---|---|
| `trips` | Saved trip metadata and preferences | `id`, `title`, `origin`, `destination`, `start_date`, `end_date`, `num_days`, `num_travellers`, `budget`, `interests_json`, `preferences_json`, `summary` |
| `itinerary_days` | Ordered trip dates/themes | `id`, `trip_id`, `day_number`, `date`, `theme` |
| `itinerary_items` | Activities and optional cost/source metadata | `id`, `day_id`, `order_index`, `title`, `time_slot`, `category`, `location`, `description`, `estimated_cost`, `notes`, `metadata_json` |
| `agent_states` | Serialized workflow state per trip/thread | `id`, `trip_id`, `thread_id`, `state_json`, `updated_at` |

Foreign keys cascade from trip to days and agent state, and from day to
activities. The database creates indexes for trip/day ordering and agent-state
lookups. Schema v2 adds traveller and interest fields; v3 adds itinerary item
metadata. `agent_states` is part of the current initialized schema; migrations
preserve existing trips.
There is no separate accommodation table: a selected property is saved into
existing trip preferences, and discovery details/attribution are retained there.

Use the isolated sample flow with `python -m scripts.demo_backend`; it creates
and deletes its demonstration data in a temporary directory.

## I. API

FastAPI publishes interactive Swagger UI at `http://127.0.0.1:8000/docs` and
OpenAPI JSON at `http://127.0.0.1:8000/openapi.json` when the backend runs.
The route-by-route reference, query parameters, validation, and response
conventions are in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

Core endpoint groups:

- Health/home: `/api/health`, `/api/home`
- Destination discovery: `/api/destinations/*`
- Transport/weather/legacy accommodation: `/api/transport/*`, `/api/weather`,
  `/api/accommodation/search`
- Stays: `/api/stays/*`
- Saved trips, itinerary, budget, and replan: `/api/trips/*`

The current implementation uses `POST /api/trips` for initial planning,
`POST /api/trips/{trip_id}/chat` to create a replan proposal, and
`POST /api/trips/{trip_id}/replan` to confirm that proposal. It does not expose
a separate `/plan`, `/optimize`, or `/replan/confirm` endpoint.

## J. Configuration and environment variables

Copy the safe template to a local `.env` file:

```bash
cp .env.example .env
```

Keep actual keys only in `.env`; `.env` is ignored. Never place provider
credentials in React/Vite variables, commits, screenshots, issue reports, or
logs.

| Variable | Required | Default / purpose |
|---|---:|---|
| `GROQ_API_KEY` | For AI itinerary generation | Secret Groq API key; leave blank until configured |
| `GROQ_MODEL` | No | `openai/gpt-oss-20b` |
| `WEATHER_API_KEY` | No | OpenWeatherMap key; absent/unavailable data is disclosed |
| `AMADEUS_CLIENT_ID` | To search flights | Server-side Amadeus OAuth client ID |
| `AMADEUS_CLIENT_SECRET` | To search flights | Server-side Amadeus OAuth secret |
| `AMADEUS_BASE_URL` | No | `https://test.api.amadeus.com` |
| `DB_PATH` | No | `data/travel_planner.db` |
| `DB_TIMEOUT` | No | `10` seconds |
| `CORS_ORIGINS` | No | Comma-separated development origins |
| `NOMINATIM_SEARCH_URL` | No | Public Nominatim search endpoint |
| `OVERPASS_API_URL` | No | Public Overpass interpreter endpoint |
| `WIKIMEDIA_COMMONS_API_URL` | No | Wikimedia Commons API endpoint |
| `OSM_TILE_URL` | No | OpenStreetMap tile URL template |
| `OSM_TILE_ATTRIBUTION` | No | Attribution displayed with map tiles |
| `DESTINATION_USER_AGENT` | No | Identifiable HTTP user agent for discovery services |
| `DESTINATION_CACHE_TTL_SECONDS` | No | `900` seconds |
| `DESTINATION_REQUEST_TIMEOUT_SECONDS` | No | `15` seconds (allowed range 1–60) |
| `OSRM_BASE_URL` | No | `https://router.project-osrm.org` |
| `TRANSPORT_REQUEST_TIMEOUT_SECONDS` | No | `12` seconds (allowed range 1–30) |

Amadeus credentials and Groq keys are read by the backend only. No secret is
returned from the provider-status endpoints.

## K. External providers, data, and limitations

| Provider | Used for | Data honesty / policy |
|---|---|---|
| Nominatim | Destination geocoding | One request per second; serialized and cached. |
| Overpass API | Mapped attractions/accommodation | Public shared capacity; bounded query, cache, transparent errors. |
| Wikimedia Commons | Search photos and license metadata | Retain author/license/source attribution; uncertain matches are illustrative. |
| OpenStreetMap tiles | Interactive maps | Visible attribution; tiles are loaded for map views only. |
| Amadeus Self-Service | Flight offers | Test API by default; cached/incomplete, not guaranteed live availability or bookable. |
| IRCTC | Train search link only | No timetable/fare API; no scraping. |
| redBus / AbhiBus | Bus search links only | No inventory/fare API; no scraping. |
| OSRM public demo | Road routing | One request/second per process, cache, timeout, no excessive retry. |
| OpenWeatherMap | Weather lookup | Optional key; fallback data, when used, is labeled simulated. |

Discovery cache defaults to 15 minutes. Transport/route provider results are
also cached in process. Provider failures produce explicit unavailable/error
states; the application does not fabricate prices, ratings, schedules, room
availability, fuel costs without user inputs, or guaranteed weather/opening
hours. Review provider terms and attribution requirements before changing
endpoints or deploying at scale.

## L. Installation and local development

Requirements: Python 3.10 or newer (Python 3.11 was validated for this
project), Node.js 20 or newer, and npm. From the repository root:

```bash
cd "Trip Planner"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Add a Groq key to `.env` to enable AI itinerary generation. Add Amadeus test
credentials or a weather key only if those integrations are to be tested.
Destination discovery, public mapping, route lookup, and the UI do not require
these secrets, though public provider availability is not guaranteed.

Start the backend in one terminal:

```bash
cd "Trip Planner"
source .venv/bin/activate
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

Start the frontend in another:

```bash
cd "Trip Planner/frontend"
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` requests to the local
FastAPI service. To verify the API independently, open
`http://127.0.0.1:8000/api/health` and `http://127.0.0.1:8000/docs`.

### Production frontend build

```bash
cd "Trip Planner/frontend"
npm run build
npm run preview
```

The API is a separate process and must be deployed/configured separately.

## M. Tests and quality checks

Backend tests mock external provider responses and do not require credentials:

```bash
cd "Trip Planner"
source .venv/bin/activate
python -m pytest tests -v
python -m compileall -q api backend ai_agent travel_tools tests scripts
python -m scripts.demo_backend
```

Frontend tests, TypeScript checks, and production build:

```bash
cd "Trip Planner/frontend"
npm ci
npm test
npm run build
```

`npm run build` runs the TypeScript build/check and Vite production build.
The Python and frontend test suites use mocks and do not call live providers.
This single-folder repository currently has no GitHub Actions workflow, so run
the commands above to validate changes locally.

An optional live Groq test exists and is skipped unless explicitly enabled;
it sends a real request and may incur provider usage. Do not enable it in
routine validation.

## Troubleshooting

- **API startup or database health fails:** start Uvicorn from `Trip Planner/`,
  activate its Python environment, and verify that the directory containing
  `DB_PATH` is writable. The default database is created at
  `data/travel_planner.db` relative to this project folder.
- **The frontend cannot reach `/api`:** run FastAPI on `127.0.0.1:8000` and
  Vite on `127.0.0.1:5173`; the Vite development proxy targets that API port.
  Check the API directly at `/api/health`.
- **AI planning is unavailable:** configure `GROQ_API_KEY` in the project
  `.env`, verify `GROQ_MODEL` is supported by the account, and restart FastAPI.
  Other pages can still load without the Groq key.
- **Flights are unavailable:** set both Amadeus credentials on the backend.
  Requests use the test environment by default; test offers can be incomplete
  or cached and are not bookable. Missing credentials/provider results are not
  replaced with invented fares.
- **Discovery or accommodation search returns no results or errors:** public
  Nominatim/Overpass services can be rate-limited or incomplete. Retry later,
  reduce the query scope, and check provider status/source messages. Empty
  mapped results do not prove that no real-world places exist.
- **Weather is absent or simulated:** set a valid `WEATHER_API_KEY` for
  OpenWeatherMap. Treat fallback data as simulated and long-range forecasts as
  uncertain.
- **Frontend dependencies or tests behave unexpectedly:** from
  `Trip Planner/frontend/`, run `npm ci` to restore exactly the lockfile
  dependencies, then run `npm test` and `npm run build`.
- **Python imports or tests fail after changing directories:** run Python
  commands from `Trip Planner/` with the project virtual environment active.
  Do not run API modules from a separate package directory.

## N. Team roles and contribution areas

The implementation was integrated by functional responsibility. No verified
individual contributor names are published here.

| Role | Contribution area |
|---|---|
| Member 1 — AI Agent | LangGraph workflow, Groq integration, planning prompts/state, itinerary generation and replanning |
| Member 2 — Travel Tools | Travel provider adapters, destinations, weather, transport, accommodation discovery, routing, budget |
| Member 3 — Backend & Database | FastAPI contracts/services, SQLite schema and migrations, persistence, backend tests |
| Member 4 — Frontend | React/TypeScript Fieldnotes UI, trip planning, discovery, transport, stays, itinerary, saved trips |
| Shared integration | Provider configuration, adapters, cross-module contracts, documentation, and verification |

See [DEVELOPMENT_WORKFLOW.md](docs/DEVELOPMENT_WORKFLOW.md) for the branch,
review, test, and release workflow.

## O. Git and validation workflow

- Work from a topic branch and keep changes scoped to a feature or fix.
- Avoid committing `.env`, local SQLite data, dependency folders, or generated
  output; `Trip Planner/.gitignore` protects these project-local paths.
- Add or update focused tests with behavior changes, then run the relevant
  Python and frontend checks.
- Open a pull request against `main`; review API contracts and provider honesty
  alongside UI behavior.

There is no committed GitHub Actions workflow. GitHub does not discover a
workflow nested inside `Trip Planner/`; keeping this repository to one project
folder means automated Actions checks will not run unless repository-root
workflow metadata is deliberately added. Run the documented checks locally in
the meantime.

Contributors should not force-push shared branches or include secrets in commits.

## P. Application screenshots

This section is intentionally ready for genuine screenshots from a running
application. No application screenshots are included yet. Add captures only
after verifying the represented screen against the running UI, and avoid
including API keys, personal trip data, or private browser information.

Suggested captures:

- Home page and trip request form.
- Explore results with map attribution and source labels.
- Transport results showing test/unavailable status clearly.
- Stays results showing photo attribution and price limitations.
- Saved itinerary with budget/schedule warnings.

## Q. Security, privacy, and data management

- Provider secrets belong in backend `.env` configuration and must never be
  exposed to the browser.
- Do not commit `.env`, provider credentials, local SQLite files, or real user
  trip data.
- SQLite is local application storage, not a multi-user hosted database.
- Review generated itinerary text; AI suggestions are not bookings or verified
  opening-hour/event information.
- Configure appropriate access control, backups, data-retention policy, and
  production database hosting before public multi-user deployment. The current
  app is not an authenticated public booking service.

## R. Future improvements

- Add authorized provider integrations for train/bus timetables, fares, and
  accommodation inventory where terms and credentials permit.
- Add deployment-specific authentication, account ownership, and managed DB
  support before multi-user hosting.
- Expand route-aware and time-aware scheduling using reliable location, transit,
  opening-hours, and forecast data.
- Add genuine UI screenshots, accessibility review, and deployment operations
  guidance after target-environment verification.
- Add live-provider integration checks as opt-in jobs with explicit usage and
  credential safeguards.

## License and attribution

This publication does not include a top-level `LICENSE` file. Confirm the
project's ownership and select an appropriate license before granting
redistribution rights. OpenStreetMap, Wikimedia Commons, and other provider
data remain subject to their own attribution and usage terms. The application
links to source information where available.
