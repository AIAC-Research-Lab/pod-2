# API reference

FastAPI base path is `/api`. Interactive Swagger UI and generated OpenAPI are
available at `/docs` and `/openapi.json` on the running backend. All request
bodies use JSON. Pydantic models reject unknown fields for strict request
models.

## Error format

Service and HTTP errors use:

```json
{
  "error": {
    "code": "provider_unavailable",
    "message": "A concise explanation."
  }
}
```

Validation errors return HTTP 422 and include `details`, each with `field` and
`message`. Provider/discovery failures are surfaced with the endpoint's
documented 4xx/5xx status; they are not converted into successful fabricated
results. Delete operations documented as `204` return no JSON body.

## Health and home

| Method and path | Inputs | Success |
|---|---|---|
| `GET /api/health` | None | `200 {"status":"ok","database":"ok"}` after SQLite initialization/check |
| `GET /api/home` | None | `200` with `recent_trips` and `popular_destinations` |
| `GET /api/home/destinations/search?query=...` | `query`: 1–160 characters | Homepage destination search payload |

## Destination discovery

| Method and path | Inputs | Success |
|---|---|---|
| `GET /api/destinations/search?query=...` | Required query, 1–160 characters | Geocoded candidate locations and provider/cache metadata |
| `GET /api/destinations/places` | `latitude` [-90,90], `longitude` [-180,180]; repeated `categories` optional; `radius_m` default 2500, range 100–10000 | Mapped places, source links, retrieval/cache data, warnings |
| `GET /api/destinations/places/{place_id}` | OSM identifier, e.g. `node/12345`; path is URL-encoded as needed | Mapped place detail previously returned by discovery |
| `GET /api/destinations/photos?query=...&limit=6` | Query 1–200 chars; `limit` 1–10 | Commons image metadata, source page, and available license/author/attribution |
| `GET /api/destinations/map-config` | None | Tile URL template and attribution |

`categories` defaults to the server's supported category list. Results reflect
OpenStreetMap tagging and may be incomplete. Commons search does not by itself
prove that a photograph depicts the named location.

## Accommodation and stays

| Method and path | Inputs | Success |
|---|---|---|
| `GET /api/stays/search` | `destination`; `check_in`, `check_out` ISO dates; `guests` default 2, 1–20; `rooms` default 1, 1–10; repeated `property_types` optional; `radius_m` default 5000, 100–10000 | Mapped properties, destination, type, amenities, source, photo metadata, provider/cache state |
| `GET /api/stays/{property_id}` | Property ID returned by a previous search | Property detail, photo status, warnings |
| `GET /api/stays/providers` | None | Nominatim, Overpass, and Commons role/status; price and availability are `unavailable` |
| `POST /api/trips/{trip_id}/accommodation` | Body below | Updated trip workspace with saved property selection |

Search dates must be valid, check-in cannot be in the past, check-out must be
later than check-in, and rooms cannot exceed guests. Property types include
`hotel`, `luxury_resort`, `budget_hotel`, `hostel`, `homestay`, `guest_house`,
`serviced_apartment`, `motel`, `chalet`, and `camp_site`.

Save-selection request:

```json
{
  "property_id": "way/123456",
  "check_in": "2027-05-10",
  "check_out": "2027-05-13",
  "guests": 2,
  "rooms": 1
}
```

Only mapped property information and source/photo attribution are saved. No
price or room availability is supplied by the configured providers.

## Transport and weather

| Method and path | Inputs | Success |
|---|---|---|
| `POST /api/transport/search` | Body below | Comparison envelope with origin, destination, dates, traveller count, mode, results, warnings |
| `POST /api/transport/road-route` | Body below | Road result with route/distance/duration and optional fuel estimate |
| `GET /api/transport/providers` | None | Non-secret readiness/status for flight, train, bus, and road providers |
| `GET /api/transport/search` | Legacy query: `source`, `destination`, `travel_date`, optional `traveller_count` and `currency` | Compatibility transport payload |
| `GET /api/accommodation/search` | Legacy query: `destination`, optional `budget`, `currency`, `nights` | Compatibility shape with no fabricated accommodation offers |
| `GET /api/weather?city=...&date=YYYY-MM-DD` | City 1–120 chars and ISO date string | Weather-provider result or explicitly labeled fallback/unavailability |

Transport search request:

```json
{
  "origin": "Bengaluru",
  "destination": "Goa",
  "departure_date": "2027-05-10",
  "return_date": null,
  "traveller_count": 2,
  "mode": "all",
  "currency": "INR"
}
```

Allowed `mode`: `all`, `flight`, `train`, `bus`, `road`. Traveller count is
1–20; Amadeus flight search is limited to 9 passengers. Origin and destination
must differ, departure cannot be in the past, return date must be later than
departure, and currency is a three-letter code.

Response results share `mode`, `provider`, `origin`, `destination`, `departure`,
`arrival`, `duration`, `duration_seconds`, `distance`, `price`, `currency`,
`stops`, `availability_status`, `data_status`, `source_url`, `external_url`,
`retrieved_at`, `cache_status`, and `warnings`. Provider-specific fields may
include airline/flight numbers, route geometry, directions, or fuel estimate.
Fields with no supplied value are `null`; price is never replaced with zero.

Road request:

```json
{
  "origin": "Bengaluru",
  "destination": "Mysuru",
  "mileage_km_per_litre": 15,
  "fuel_price_per_litre": 102,
  "currency": "INR"
}
```

Fuel inputs are optional but must be provided together and greater than zero.
The estimated fuel cost is based only on user assumptions and route distance;
it is not a toll/taxi quote.

Provider capability: configured Amadeus credentials search the test API;
train and bus results are external search links only; road uses OSRM public
routing. No booking or payment API is exposed.

## Trips and itinerary

### Create a planned trip

`POST /api/trips` accepts:

```json
{
  "origin": "Bengaluru",
  "destination": "Goa",
  "start_date": "2027-05-10",
  "end_date": "2027-05-13",
  "num_travellers": 2,
  "budget_amount": 40000,
  "currency": "INR",
  "interests": ["beaches", "local food"],
  "preferences": {
    "pace": "relaxed",
    "selected_transport": null,
    "selected_accommodation": null
  }
}
```

Dates are inclusive for itinerary-day coverage; end date must be after start
date, and the trip is limited to 2–30 days. Traveller count is 1–20, budget
must be positive, interests require 1–20 non-empty strings, and selected
transport/accommodation values in `preferences` must be objects when present.
Success returns `TripWorkspaceResponse`: `trip`, `thread_id`, `agent_state`,
and `agent_context`.

### Trip workspace operations

| Method and path | Input | Success |
|---|---|---|
| `GET /api/trips` | None | `{"trips":[...]}` summary list |
| `GET /api/trips/{trip_id}` | Trip ID | Full trip workspace |
| `PATCH /api/trips/{trip_id}` | Partial trip metadata: title, destination, origin, dates, day/traveller counts, budget, interests, preferences, summary | Updated workspace |
| `DELETE /api/trips/{trip_id}` | Trip ID | `204`; dependent days/items/state cascade |
| `GET /api/trips/{trip_id}/itinerary` | Trip ID | `{"trip_id":...,"days":[...]}` |
| `PUT /api/trips/{trip_id}/itinerary` | `{"days":[...]}`; replaces itinerary | Updated itinerary response |
| `POST /api/trips/{trip_id}/itinerary/days/{day_number}/items` | One itinerary item | Appended activity result |
| `POST /api/trips/{trip_id}/days/{day_id}/places` | OSM `place_id` and optional validated Commons photo | `201`; appended discovered-place activity |
| `PATCH /api/itinerary/days/{day_id}` | Partial `day_number`, `date`, or `theme` | `204` |
| `DELETE /api/itinerary/days/{day_id}` | Day ID | `204` |
| `PATCH /api/itinerary/items/{item_id}` | Partial activity fields | `204` |
| `DELETE /api/itinerary/items/{item_id}` | Activity ID | `204` |
| `GET /api/trips/{trip_id}/budget` | Trip ID | Currency, target/total/remaining, known categories, estimate/disclaimer flags |
| `POST /api/trips/{trip_id}/transport-selection` | `{"result": <TransportResult>}` | Updated workspace; only eligible priced flight/road data can be selected |

An itinerary item may contain `order_index`, `title`, `time_slot`, `category`,
`location`, `description`, `estimated_cost`, `notes`, and `metadata`.
Estimated cost may be omitted; omitted costs are not interpreted as zero.

### AI replan preview and confirmation

`POST /api/trips/{trip_id}/chat` previews a change. It does not update the saved
itinerary:

```json
{
  "message": "Make the second day less busy and keep the beach visit.",
  "conversation_history": [
    {"role": "user", "content": "Earlier request"},
    {"role": "assistant", "content": "Earlier response"}
  ]
}
```

`conversation_history` is optional and limited to 40 messages; each message is
either `user` or `assistant`. The response contains `status`, `message`,
optional `proposal_id`, and `proposal`.

After review, confirm with `POST /api/trips/{trip_id}/replan`:

```json
{"proposal_id": "proposal-id-returned-by-chat"}
```

The server validates that the proposal is pending and belongs to the trip, then
persists the revised itinerary and agent state together. Proposal IDs are
temporary, in-memory, and expire after one hour; `409 proposal_expired` means
request a new proposal. The implementation does not have a separate
`/plan`, `/optimize`, or `/replan/confirm` endpoint.

## Status and source semantics

Transport/stay results carry provider/status/source/timestamp data where
available. Typical transport statuses include `test_offer`, `route_found`,
`external_search`, and `unavailable`; data status distinguishes
`cached_test_provider_data`, `provider_offer`, `user_estimate`,
`external_search`, and `unavailable`. Treat absent optional data as unknown.
Provider readiness endpoints do not include credentials.

For exact validation rules, response models, and future changes, use the
generated OpenAPI document from the same running checkout.
