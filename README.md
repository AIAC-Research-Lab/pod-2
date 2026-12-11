# AI Travel Planner

An AI-assisted travel planning application with a React interface, FastAPI
backend, LangGraph itinerary workflow, mapped destination and accommodation
discovery, transport comparison, and SQLite trip workspaces.

The complete application is kept in [`Trip Planner/`](Trip%20Planner/). Start
with its [setup guide](Trip%20Planner/README.md), browse the
[API reference](Trip%20Planner/docs/API_REFERENCE.md), or review the
[architecture](Trip%20Planner/docs/ARCHITECTURE.md).

## What it does

- Builds day-by-day trip proposals from a structured request and user interests.
- Finds mapped attractions and stays, with source links and attribution.
- Compares Amadeus test flight offers, links to external train/bus searches, and
  calculates OSRM road routes with optional user-assumption-based fuel estimates.
- Supports saved trips, itinerary editing, budget views, and preview/confirm AI
  replanning.
- Clearly labels unavailable data, estimates, cached test offers, and unverified
  suggestions rather than inventing prices or availability.

## Quick start

See [`Trip Planner/README.md`](Trip%20Planner/README.md) for environment setup,
provider configuration, development commands, testing, and known limitations.
The short version is: install `Trip Planner/requirements.txt`, run the API from
`Trip Planner/`, then run the Vite app from `Trip Planner/frontend/`.

## Application screenshots

No screenshot assets are included in this repository yet. The detailed project
README has a screenshot section ready for genuine application captures; no
mockups or fabricated screenshots are presented as running software.

## Project layout

```text
.
├── .github/workflows/          # Repository-level GitHub Actions
├── Trip Planner/
│   ├── ai_agent/               # LangGraph workflow and itinerary optimization
│   ├── api/                    # FastAPI app, schemas, routers, services
│   ├── backend/                # SQLite persistence and migrations
│   ├── frontend/               # React + TypeScript + Vite application
│   ├── travel_tools/           # Discovery and external provider adapters
│   ├── tests/                  # Backend, agent, provider, and API tests
│   ├── docs/                   # API, architecture, and contributor docs
│   └── README.md
└── README.md
```

GitHub Actions workflow files must live in the repository-root `.github`
directory; application source and documentation remain under `Trip Planner/`.
