# Development workflow

## Repository and branches

This published repository uses `main` as its shared branch. A recommended
contribution flow is:

1. Update local `main`.
2. Create a focused branch such as `feature/route-summary`,
   `fix/provider-timeout`, or `docs/api-setup`.
3. Keep the change scoped and add focused tests for changed behavior.
4. Run relevant backend/frontend checks.
5. Open a pull request against `main`, describe provider/data limitations, and
   wait for review and requested local checks.
6. Merge only after required checks and review pass.

The source integration work was organized by responsibility in branches named
`member-1/ai-agent`, `member-2/travel-tools`,
`member-3/backend-database`, `member-4/frontend`,
`agent-database-adapter`, and `feature/complete-travel-planner`. These are
source-project integration references; this repository's shared release
branch is `main`.

## Team responsibility map

| Role | Main areas |
|---|---|
| Member 1 — AI Agent | `ai_agent/`: LangGraph state/workflow, Groq, prompts, itinerary generation and replanning |
| Member 2 — Travel Tools | `travel_tools/`: destination discovery, travel providers, weather, routing, accommodation discovery, and budget |
| Member 3 — Backend & Database | `api/`, `backend/`: HTTP contracts, services, SQLite, migrations, persistence |
| Member 4 — Frontend | `frontend/`: React pages/components, API client, Fieldnotes experience |
| Shared integration | Cross-layer contracts, configuration, docs, automated tests, and verification |

These are role labels; no unverified personal names are attributed.

## Local setup

From the repository root:

```bash
cd "Trip Planner"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set only the provider keys needed for the feature being exercised. `.env` is
ignored. Never paste secrets into source files, commits, issues, or screenshots.

Start the backend and frontend in separate terminals:

```bash
cd "Trip Planner"
source .venv/bin/activate
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
cd "Trip Planner/frontend"
npm ci
npm run dev
```

## Quality checks

Run all deterministic checks before opening a PR:

```bash
cd "Trip Planner"
source .venv/bin/activate
python -m compileall -q api backend ai_agent travel_tools tests scripts
python -m pytest tests -v
python -m scripts.demo_backend
```

```bash
cd "Trip Planner/frontend"
npm ci
npm test
npm run build
```

`npm run build` performs `tsc -b` before the Vite bundle build. The optional
live Groq test is not part of routine validation and may use provider quota.

This repository intentionally keeps all project files under `Trip Planner/`.
GitHub Actions only discovers workflow files under the repository-root
`.github/workflows/`, so there is no automated Actions workflow in this
single-folder layout. Run the checks above locally. If automated CI is later
required, add a clearly documented repository-level workflow; do not place a
workflow under this project folder and claim GitHub will execute it.

## Review checklist

- [ ] Pydantic input/output schemas and frontend TypeScript types agree.
- [ ] Existing backend repository/service interfaces are reused.
- [ ] Provider failures are explicit; no synthetic price, inventory, route, or
  mapped-place facts were added.
- [ ] Test/API mocks cover the behavior changed.
- [ ] Unknown prices/cost categories remain absent rather than becoming zero.
- [ ] External links, photo license/author/attribution, and map attribution are
  retained where applicable.
- [ ] No user confirmation boundary was bypassed for an AI itinerary proposal.
- [ ] `.env`, local SQLite data, build output, and generated files are absent
  from the staged changes.
- [ ] Python tests, frontend tests, TypeScript, and production build pass.
- [ ] Documentation describes the actual provider capability and constraints.

## Data and migration changes

The backend uses `PRAGMA user_version` for idempotent SQLite migrations.
Before changing the schema:

1. Inspect `backend/database.py`, repository/service callers, and tests.
2. Make migration logic safe for both a fresh DB and an existing older schema.
3. Preserve existing trip, itinerary, and state data.
4. Add a migration test from the relevant prior schema version.
5. Never use a developer's local `data/travel_planner.db` as a fixture or
   commit it.

## Release and operations

Review the local checks and confirm the exact branch/remote before publishing.
Do not force-push shared history. Store production credentials in the
deployment platform's secret manager, set restrictive `CORS_ORIGINS`, confirm
provider usage/attribution policies, and deploy an authenticated/data-isolated
backend before serving multiple users.
