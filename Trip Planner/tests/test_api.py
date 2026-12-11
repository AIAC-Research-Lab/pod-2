"""HTTP API tests using isolated SQLite and mocked external providers."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, timedelta
from importlib import reload
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from travel_tools.destination_discovery import DestinationDiscoveryError
from travel_tools.amadeus import AmadeusProviderError
from travel_tools.road_route import RoadRouteError

from backend import (
    ItineraryDayInput,
    ItineraryItemInput,
    TripCreateInput,
    create_saved_trip,
    get_trip_workspace,
    initialize_backend,
)


class TestApiEnvironmentLoading(unittest.TestCase):
    def test_api_loads_environment_from_repository_root(self) -> None:
        with patch("dotenv.load_dotenv") as load_dotenv:
            import api.main as api_main

            reload(api_main)

        self.assertEqual(
            load_dotenv.call_args_list[-1].kwargs["dotenv_path"],
            Path(api_main.__file__).resolve().parents[1] / ".env",
        )


class TestTravelPlannerApi(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "api.sqlite"
        self.env_patch = patch.dict(os.environ, {"DB_PATH": str(self.db_path)})
        self.env_patch.start()
        from api.main import create_app

        self.client_context = TestClient(create_app())
        self.client = self.client_context.__enter__()

    def tearDown(self) -> None:
        self.client_context.__exit__(None, None, None)
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def _create_trip(self) -> int:
        initialize_backend()
        return create_saved_trip(
            TripCreateInput(
                title="Kyoto visit",
                destination="Kyoto",
                origin="Tokyo",
                start_date="2027-05-01",
                end_date="2027-05-02",
                num_days=2,
                num_travellers=2,
                budget="20000 JPY",
                interests=["culture"],
                preferences={"budget_amount": 20000, "budget_currency": "JPY"},
                days=[
                    ItineraryDayInput(
                        day_number=1,
                        date="2027-05-01",
                        theme="Old town",
                        items=[
                            ItineraryItemInput(
                                order_index=1,
                                title="Temple visit",
                                metadata={
                                    "place_id": "node/88",
                                    "latitude": 35.01,
                                    "longitude": 135.76,
                                    "source_url": "https://www.openstreetmap.org/node/88",
                                },
                            )
                        ],
                    ),
                    ItineraryDayInput(day_number=2, date="2027-05-02"),
                ],
            ),
            thread_id="trip-1",
            agent_state={"status": "complete"},
        )

    def _accommodation_property(self) -> dict:
        return {
            "property_id": "node/77",
            "name": "Mapped Kyoto Inn",
            "property_type": "hotel",
            "latitude": 35.01,
            "longitude": 135.76,
            "distance_km": 0.4,
            "address": "Market Street, Kyoto",
            "locality": "Kyoto",
            "website": "https://inn.example/",
            "phone": "+81 123",
            "amenities": ["Wi-Fi", "Parking"],
            "source": "OpenStreetMap mapped data",
            "source_url": "https://www.openstreetmap.org/node/77",
            "provider": "Overpass API",
            "retrieved_at": "2026-12-11T12:00:00+00:00",
            "cache_status": "provider_data",
            "photo_status": "property_specific",
            "photo": {
                "thumbnail_url": "https://upload.wikimedia.org/inn-thumb.jpg",
                "title": "File:Mapped Kyoto Inn.jpg",
                "author": "Local photographer",
                "license": "CC BY 4.0",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "attribution": "Local photographer",
                "source_page_url": "https://commons.wikimedia.org/wiki/File:Mapped_Kyoto_Inn.jpg",
                "source": "Wikimedia Commons",
            },
        }

    def _accommodation_search_result(self) -> dict:
        return {
            "status": "found",
            "destination": {
                "place_id": "relation/1",
                "name": "Kyoto",
                "display_name": "Kyoto, Japan",
                "latitude": 35.0,
                "longitude": 135.0,
                "source": "OpenStreetMap Nominatim",
                "provider": "nominatim",
            },
            "properties": [self._accommodation_property()],
            "count": 1,
            "property_types": ["hotel"],
            "radius_m": 5000,
            "provider": "Overpass API",
            "source": "OpenStreetMap mapped data",
            "retrieved_at": "2026-12-11T12:00:00+00:00",
            "cache_status": "provider_data",
            "illustrative_photos": [],
            "photo_status": "not_found",
            "price_status": "unavailable",
            "availability_status": "unavailable",
            "message": "Price and room availability unavailable – visit property website to check.",
            "warnings": [],
        }

    def test_health_and_validation_error_shapes(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok", "database": "ok"})

        response = self.client.post(
            "/api/trips",
            json={
                "origin": "Kyoto",
                "destination": " kyoto ",
                "start_date": "2027-05-01",
                "end_date": "2027-05-03",
                "num_travellers": 2,
                "budget_amount": 20000,
                "currency": "JPY",
                "interests": ["culture"],
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "validation_error")

        invalid_selection = self.client.post(
            "/api/trips",
            json={
                "origin": "Tokyo",
                "destination": "Kyoto",
                "start_date": "2027-05-01",
                "end_date": "2027-05-03",
                "num_travellers": 2,
                "budget_amount": 20000,
                "currency": "JPY",
                "interests": ["culture"],
                "preferences": {"selected_transport": "not-an-object"},
            },
        )
        self.assertEqual(invalid_selection.status_code, 422)
        self.assertEqual(
            invalid_selection.json()["error"]["code"],
            "validation_error",
        )

    def test_trip_plan_forwards_structured_inputs_and_persists_selected_options(self) -> None:
        from ai_agent.database_service import (
            create_trip_with_agent as create_trip_with_agent_service,
        )

        selected_transport = {"mode": "train", "price": 12000, "currency": "JPY"}
        selected_accommodation = {"property_id": "node/77", "name": "Mapped Inn"}
        graph_calls: list[dict] = []

        class StructuredGraph:
            def invoke(self, graph_input: dict) -> dict:
                graph_calls.append(graph_input)
                trip = graph_input["structured_trip_request"]
                current = date.fromisoformat(trip["start_date"])
                end = date.fromisoformat(trip["end_date"])
                days = []
                while current <= end:
                    days.append(
                        {
                            "date": current.isoformat(),
                            "activities": ["Mapped place suggestion"],
                            "activity_details": [
                                {
                                    "title": "Mapped place suggestion",
                                    "activity_status": "suggestion",
                                    "time_slot": "morning",
                                }
                            ],
                        }
                    )
                    current += timedelta(days=1)
                updated_context = dict(trip)
                updated_context["selected_transport"] = selected_transport
                updated_context["selected_accommodation"] = selected_accommodation
                return {
                    "status": "complete",
                    "message": "Draft generated.",
                    "updated_trip_context": updated_context,
                    "itinerary": days,
                    "travel_data": {},
                    "warnings": [],
                    "error": None,
                }

        def create_using_fake_graph(
            user_request: str,
            *,
            interests: list[str],
            structured_trip_request: dict,
        ) -> dict:
            return create_trip_with_agent_service(
                user_request,
                graph=StructuredGraph(),
                interests=interests,
                structured_trip_request=structured_trip_request,
            )

        with patch(
            "api.services.trips.create_trip_with_agent",
            side_effect=create_using_fake_graph,
        ):
            response = self.client.post(
                "/api/trips",
                json={
                    "origin": "Tokyo",
                    "destination": "Kyoto",
                    "start_date": "2027-05-01",
                    "end_date": "2027-05-02",
                    "num_travellers": 2,
                    "budget_amount": 20000,
                    "currency": "JPY",
                    "interests": ["culture"],
                    "preferences": {
                        "pace": "relaxed",
                        "selected_transport": selected_transport,
                        "selected_accommodation": selected_accommodation,
                    },
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        trip_id = response.json()["trip"]["id"]
        loaded = self.client.get(f"/api/trips/{trip_id}").json()
        self.assertEqual(loaded["trip"]["preferences"]["pace"], "relaxed")
        self.assertEqual(
            loaded["trip"]["preferences"]["selected_transport"],
            selected_transport,
        )
        self.assertEqual(
            loaded["agent_context"]["selected_accommodation"],
            selected_accommodation,
        )
        self.assertEqual(
            graph_calls[0]["structured_trip_request"]["duration_days"],
            2,
        )

    def test_saved_trip_crud_and_itinerary_metadata_round_trip(self) -> None:
        trip_id = self._create_trip()
        summary = self.client.get("/api/trips")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(summary.json()["trips"][0]["id"], trip_id)

        detail = self.client.get(f"/api/trips/{trip_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(
            detail.json()["trip"]["days"][0]["items"][0]["metadata"]["place_id"],
            "node/88",
        )

        appended = self.client.post(
            f"/api/trips/{trip_id}/itinerary/days/2/items",
            json={
                "order_index": 0,
                "title": "Nishiki Market",
                "category": "Restaurants",
                "location": "Nakagyo Ward",
                "metadata": {
                    "place_id": "node/99",
                    "latitude": 35.005,
                    "longitude": 135.766,
                    "source": "OpenStreetMap mapped data",
                },
            },
        )
        self.assertEqual(appended.status_code, 200)
        self.assertEqual(
            appended.json()["days"][1]["items"][0]["metadata"]["place_id"],
            "node/99",
        )

        updated = self.client.patch(
            f"/api/trips/{trip_id}",
            json={"title": "Kyoto and food"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["trip"]["title"], "Kyoto and food")

        deleted = self.client.delete(f"/api/trips/{trip_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/api/trips/{trip_id}").status_code, 404)

    def test_destination_and_transport_routes_adapt_existing_providers(self) -> None:
        places = {
            "status": "found",
            "count": 1,
            "places": [{"place_id": "node/10", "name": "Mapped Cafe"}],
        }
        with patch("api.routers.destinations.discover_places", return_value=places) as search:
            response = self.client.get(
                "/api/destinations/places",
                params={
                    "latitude": 35.01,
                    "longitude": 135.76,
                    "categories": ["Cafes"],
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), places)
        self.assertEqual(search.call_args.kwargs["categories"], ["Cafes"])

        with patch(
            "api.routers.destinations.discover_places",
            side_effect=DestinationDiscoveryError(
                "Overpass timed out.",
                provider="Overpass API",
                code="timeout",
                retryable=True,
            ),
        ):
            failure = self.client.get(
                "/api/destinations/places",
                params={"latitude": 35.01, "longitude": 135.76},
            )
        self.assertEqual(failure.status_code, 503)
        self.assertEqual(failure.json()["error"]["code"], "timeout")

        location = {
            "status": "found",
            "locations": [{"place_id": "relation/1", "display_name": "Kyoto"}],
        }
        photo = {
            "title": "File:Kyoto.jpg",
            "thumbnail_url": "https://upload.wikimedia.org/kyoto.jpg",
            "source_page_url": "https://commons.wikimedia.org/wiki/File:Kyoto.jpg",
            "author": "Photographer",
            "license": "CC BY-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "attribution": "Photographer / Wikimedia Commons",
        }
        with (
            patch("api.routers.destinations.search_destination", return_value=location),
            patch(
                "api.routers.destinations.search_destination_photos",
                return_value={"status": "found", "photos": [photo], "count": 1},
            ),
            patch(
                "api.routers.destinations.get_place_details",
                return_value={"place_id": "node/22", "name": "Mapped cafe"},
            ),
        ):
            found = self.client.get("/api/destinations/search", params={"query": "Kyoto"})
            photos = self.client.get("/api/destinations/photos", params={"query": "Kyoto"})
            details = self.client.get("/api/destinations/places/node%2F22")

        self.assertEqual(found.json(), location)
        self.assertEqual(photos.json()["photos"][0]["attribution"], photo["attribution"])
        self.assertEqual(details.status_code, 200)
        self.assertEqual(details.json()["place_id"], "node/22")

        invalid = self.client.get("/api/destinations/places/not-an-osm-id")
        self.assertEqual(invalid.status_code, 404)
        self.assertEqual(invalid.json()["error"]["code"], "place_not_found")

    def test_add_discovered_place_by_day_id_persists_provider_and_photo_metadata(self) -> None:
        trip_id = self._create_trip()
        workspace = self.client.get(f"/api/trips/{trip_id}").json()["trip"]
        day_id = workspace["days"][0]["id"]
        place = {
            "place_id": "node/42",
            "name": "Nishiki Market",
            "category": "Restaurants",
            "latitude": 35.005,
            "longitude": 135.766,
            "address": "Nakagyo Ward",
            "website": "https://example.test/market",
            "opening_hours": "10:00-17:00",
            "source": "OpenStreetMap mapped data",
            "source_url": "https://www.openstreetmap.org/node/42",
            "provider": "OpenStreetMap Overpass",
            "retrieved_at": "2027-04-01T10:00:00+00:00",
            "cache_status": "provider_data",
        }
        photo = {
            "title": "File:Nishiki.jpg",
            "thumbnail_url": "https://upload.wikimedia.org/nishiki.jpg",
            "source_page_url": "https://commons.wikimedia.org/wiki/File:Nishiki.jpg",
            "author": "Photographer",
            "license": "CC BY-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "attribution": "Photographer / Wikimedia Commons",
        }
        with patch("api.services.trips.get_place_details", return_value=place):
            added = self.client.post(
                f"/api/trips/{trip_id}/days/{day_id}/places",
                json={"place_id": "node/42", "photo": photo},
            )

        self.assertEqual(added.status_code, 201)
        saved = self.client.get(f"/api/trips/{trip_id}").json()["trip"]
        item = next(
            item
            for day in saved["days"]
            for item in day["items"]
            if item["title"] == "Nishiki Market"
        )
        self.assertEqual(item["metadata"]["latitude"], 35.005)
        self.assertEqual(item["metadata"]["provider"], "OpenStreetMap Overpass")
        self.assertEqual(item["metadata"]["source_url"], place["source_url"])
        self.assertEqual(item["metadata"]["photo"]["author"], photo["author"])
        self.assertEqual(
            item["metadata"]["photo"]["source_page_url"],
            photo["source_page_url"],
        )

        wrong_day = self.client.post(
            f"/api/trips/{trip_id}/days/999999/places",
            json={"place_id": "node/42"},
        )
        self.assertEqual(wrong_day.status_code, 404)
        self.assertEqual(wrong_day.json()["error"]["code"], "day_not_found")

        invalid_place = self.client.post(
            f"/api/trips/{trip_id}/days/{day_id}/places",
            json={"place_id": "../other/42"},
        )
        self.assertEqual(invalid_place.status_code, 422)

        with patch(
            "travel_tools.transport.search_flight_offers",
            side_effect=AmadeusProviderError(
                "Configure Amadeus test credentials.", code="missing_credentials"
            ),
        ):
            transport = self.client.get(
                "/api/transport/search",
                params={
                    "source": "Delhi",
                    "destination": "Jaipur",
                    "travel_date": "2027-05-01",
                    "traveller_count": 2,
                },
            )
        self.assertEqual(transport.status_code, 200)
        self.assertFalse(transport.json()["route_found"])
        self.assertEqual(transport.json()["options"], [])

    def test_transport_comparison_validates_inputs_and_surfaces_provider_status(self) -> None:
        comparison = {
            "origin": "Tokyo",
            "destination": "Kyoto",
            "departure_date": "2027-05-01",
            "return_date": None,
            "traveller_count": 2,
            "currency": "JPY",
            "mode": "all",
            "results": [{
                "mode": "flight",
                "provider": "Amadeus Self-Service Test API",
                "origin": "Tokyo",
                "destination": "Kyoto",
                "departure": None,
                "arrival": None,
                "duration": None,
                "distance": None,
                "price": None,
                "currency": None,
                "stops": None,
                "availability_status": "unavailable",
                "data_status": "unavailable",
                "source_url": "https://developers.amadeus.com/",
                "warnings": ["Configure Amadeus test credentials."],
                "error_code": "missing_credentials",
            }],
            "warnings": [],
        }
        with patch(
            "api.routers.travel.search_transport_comparison",
            return_value=comparison,
        ) as search:
            response = self.client.post(
                "/api/transport/search",
                json={
                    "origin": "Tokyo",
                    "destination": "Kyoto",
                    "departure_date": "2027-05-01",
                    "traveller_count": 2,
                    "mode": "all",
                    "currency": "JPY",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["error_code"], "missing_credentials")
        self.assertEqual(search.call_args.args[0], "Tokyo")
        self.assertEqual(search.call_args.kwargs["traveller_count"], 2)

        invalid = self.client.post(
            "/api/transport/search",
            json={
                "origin": "Tokyo",
                "destination": "Tokyo",
                "departure_date": "2027-05-01",
                "traveller_count": 1,
                "mode": "flight",
                "currency": "JPY",
            },
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "validation_error")

    def test_road_route_provider_and_credentials_are_server_side(self) -> None:
        route = {
            "mode": "road",
            "provider": "OSRM public routing service",
            "origin": "Tokyo",
            "destination": "Kyoto",
            "departure": None,
            "arrival": None,
            "duration": "5h 10m",
            "duration_seconds": 18600,
            "distance": 455.0,
            "distance_unit": "km",
            "price": 3033.33,
            "currency": "JPY",
            "stops": None,
            "availability_status": "route_found",
            "data_status": "user_estimate",
            "source_url": "https://router.project-osrm.org/route/v1/driving/1,2;3,4",
            "external_url": None,
            "retrieved_at": "2027-04-01T12:00:00+00:00",
            "cache_status": "provider_data",
            "warnings": ["Fuel cost is based on user assumptions."],
            "route_geometry": {"type": "LineString", "coordinates": [[1, 2], [3, 4]]},
            "directions": [],
            "fuel_estimate": {
                "cost": 3033.33,
                "currency": "JPY",
                "distance_km": 455.0,
                "vehicle_mileage_km_per_litre": 15,
                "fuel_price_per_litre": 100,
                "basis": "User-provided assumptions.",
            },
        }
        with patch("api.routers.travel.search_road_route", return_value=route) as search:
            response = self.client.post(
                "/api/transport/road-route",
                json={
                    "origin": "Tokyo",
                    "destination": "Kyoto",
                    "mileage_km_per_litre": 15,
                    "fuel_price_per_litre": 100,
                    "currency": "JPY",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["price"], 3033.33)
        self.assertEqual(search.call_args.kwargs["mileage_km_per_litre"], 15)

        with patch(
            "api.routers.travel.search_road_route",
            side_effect=RoadRouteError(
                "OSRM configuration is invalid.", code="invalid_configuration"
            ),
        ):
            failure = self.client.post(
                "/api/transport/road-route",
                json={
                    "origin": "Tokyo",
                    "destination": "Kyoto",
                    "currency": "JPY",
                },
            )
        self.assertEqual(failure.status_code, 503)
        self.assertEqual(
            failure.json()["error"]["code"], "road_route_invalid_configuration"
        )

        with patch.dict(
            os.environ,
            {
                "AMADEUS_CLIENT_ID": "public-test-id",
                "AMADEUS_CLIENT_SECRET": "must-not-be-returned",
                "AMADEUS_BASE_URL": "https://test.api.amadeus.com",
            },
        ):
            providers = self.client.get("/api/transport/providers")
        self.assertEqual(providers.status_code, 200)
        self.assertIn("configured", providers.text)
        self.assertNotIn("public-test-id", providers.text)
        self.assertNotIn("must-not-be-returned", providers.text)
        self.assertTrue(any(
            provider["mode"] == "train" and provider["status"] == "external_search"
            for provider in providers.json()["providers"]
        ))

    def test_stay_search_validates_dates_and_returns_only_mapped_data(self) -> None:
        check_in = date.today() + timedelta(days=5)
        check_out = check_in + timedelta(days=3)
        with patch(
            "api.routers.stays.discover_accommodations",
            return_value=self._accommodation_search_result(),
        ) as search:
            response = self.client.get(
                "/api/stays/search",
                params={
                    "destination": "Kyoto",
                    "check_in": check_in.isoformat(),
                    "check_out": check_out.isoformat(),
                    "guests": 2,
                    "rooms": 1,
                    "property_types": ["hotel"],
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["properties"][0]["property_id"], "node/77")
        self.assertEqual(response.json()["properties"][0]["amenities"], ["Wi-Fi", "Parking"])
        self.assertNotIn("price", response.json()["properties"][0])
        self.assertNotIn("rating", response.json()["properties"][0])
        self.assertEqual(response.json()["price_status"], "unavailable")
        self.assertEqual(search.call_args.kwargs["property_types"], ["hotel"])

        invalid = self.client.get(
            "/api/stays/search",
            params={
                "destination": "Kyoto",
                "check_in": check_in.isoformat(),
                "check_out": check_in.isoformat(),
                "guests": 1,
                "rooms": 2,
            },
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "invalid_stay_dates")

        invalid_guests = self.client.get(
            "/api/stays/search",
            params={
                "destination": "Kyoto",
                "check_in": check_in.isoformat(),
                "check_out": check_out.isoformat(),
                "guests": 1,
                "rooms": 2,
            },
        )
        self.assertEqual(invalid_guests.status_code, 422)
        self.assertEqual(
            invalid_guests.json()["error"]["code"], "invalid_guest_room_count"
        )

    def test_stay_provider_failures_are_reported_and_details_are_validated(self) -> None:
        with patch(
            "api.routers.stays.discover_accommodations",
            side_effect=DestinationDiscoveryError(
                "Overpass timed out.",
                provider="Overpass API",
                code="timeout",
                retryable=True,
            ),
        ):
            failure = self.client.get(
                "/api/stays/search",
                params={
                    "destination": "Kyoto",
                    "check_in": (date.today() + timedelta(days=1)).isoformat(),
                    "check_out": (date.today() + timedelta(days=2)).isoformat(),
                },
            )
        self.assertEqual(failure.status_code, 503)
        self.assertEqual(failure.json()["error"]["code"], "timeout")

        with patch(
            "api.routers.stays.get_accommodation_details",
            return_value=self._accommodation_property(),
        ):
            detail = self.client.get("/api/stays/node%2F77")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["photo"]["author"], "Local photographer")
        self.assertEqual(detail.json()["photo"]["license"], "CC BY 4.0")

        invalid = self.client.get("/api/stays/not-an-osm-id")
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "invalid_property_id")

        providers = self.client.get("/api/stays/providers")
        self.assertEqual(providers.status_code, 200)
        self.assertEqual(
            providers.json()["availability_status"],
            "unavailable",
        )
        self.assertTrue(
            any(provider["provider"] == "Wikimedia Commons"
                for provider in providers.json()["providers"])
        )

    def test_accommodation_selection_persists_metadata_without_dynamic_prices(self) -> None:
        trip_id = self._create_trip()
        check_in = date.today() + timedelta(days=10)
        check_out = check_in + timedelta(days=2)
        with patch(
            "api.services.accommodation.get_accommodation_details",
            return_value=self._accommodation_property(),
        ):
            response = self.client.post(
                f"/api/trips/{trip_id}/accommodation",
                json={
                    "property_id": "node/77",
                    "check_in": check_in.isoformat(),
                    "check_out": check_out.isoformat(),
                    "guests": 2,
                    "rooms": 1,
                },
            )
        self.assertEqual(response.status_code, 200)
        selection = response.json()["trip"]["preferences"]["selected_accommodation"]
        self.assertEqual(selection["property_id"], "node/77")
        self.assertEqual(selection["check_in"], check_in.isoformat())
        self.assertEqual(selection["check_out"], check_out.isoformat())
        self.assertEqual(selection["guests"], 2)
        self.assertEqual(selection["rooms"], 1)
        self.assertEqual(selection["latitude"], 35.01)
        self.assertEqual(selection["provider"], "Overpass API")
        self.assertEqual(selection["photo"]["license"], "CC BY 4.0")
        self.assertNotIn("price", selection)
        self.assertNotIn("availability", selection)

        persisted = self.client.get(f"/api/trips/{trip_id}").json()
        self.assertEqual(
            persisted["trip"]["preferences"]["selected_accommodation"]["name"],
            "Mapped Kyoto Inn",
        )

    def test_selected_transport_updates_only_transport_budget_category(self) -> None:
        trip_id = self._create_trip()
        before_selection = self.client.get(f"/api/trips/{trip_id}/budget").json()
        self.assertNotIn("transport", before_selection["categories"])
        selected = {
            "mode": "flight",
            "provider": "Amadeus Self-Service Test API",
            "origin": "Tokyo",
            "destination": "Kyoto",
            "departure": "2027-05-01T10:00:00",
            "arrival": "2027-05-01T12:00:00",
            "duration": "PT2H",
            "duration_seconds": 7200,
            "distance": None,
            "price": 12000,
            "currency": "JPY",
            "stops": 0,
            "availability_status": "test_offer",
            "data_status": "cached_test_provider_data",
            "source_url": "https://test.api.amadeus.com/v2/shopping/flight-offers",
            "retrieved_at": "2027-04-01T12:00:00+00:00",
            "cache_status": "provider_data",
            "warnings": ["Test fare; availability is not guaranteed."],
            "airline": "Example Airways",
        }
        saved = self.client.post(
            f"/api/trips/{trip_id}/transport-selection",
            json={"result": selected},
        )
        self.assertEqual(saved.status_code, 200)
        preferences = saved.json()["trip"]["preferences"]
        self.assertEqual(preferences["budget_amount"], 20000)
        self.assertEqual(preferences["budget_currency"], "JPY")
        self.assertEqual(preferences["selected_transport"]["price"], 12000)

        budget = self.client.get(f"/api/trips/{trip_id}/budget")
        self.assertEqual(budget.status_code, 200)
        self.assertEqual(budget.json()["categories"], {"transport": 12000})
        self.assertEqual(budget.json()["estimated_total"], 12000)
        self.assertEqual(budget.json()["remaining_budget"], 8000)
        self.assertTrue(budget.json()["is_simulated"])

        mismatch = dict(selected, currency="EUR")
        rejected = self.client.post(
            f"/api/trips/{trip_id}/transport-selection",
            json={"result": mismatch},
        )
        self.assertEqual(rejected.status_code, 422)
        self.assertEqual(rejected.json()["error"]["code"], "transport_currency_mismatch")
        unchanged = self.client.get(f"/api/trips/{trip_id}/budget").json()
        self.assertEqual(unchanged["categories"]["transport"], 12000)

    def test_weather_endpoint_marks_provider_fallback_as_simulated(self) -> None:
        with patch(
            "api.routers.travel.get_weather",
            return_value={
                "city": "Kyoto",
                "date": "2027-05-01",
                "provider": "mock_weather",
                "simulated": True,
            },
        ):
            response = self.client.get(
                "/api/weather",
                params={"city": "Kyoto", "date": "2027-05-01"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["simulated"])


class TestConfirmedReplanService(unittest.TestCase):
    def test_proposal_confirmation_persists_atomically_and_keeps_mapped_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "replan.sqlite"
            initialize_backend(db_path)
            trip_id = create_saved_trip(
                TripCreateInput(
                    title="Kyoto visit",
                    destination="Kyoto",
                    origin="Tokyo",
                    start_date="2027-05-01",
                    end_date="2027-05-02",
                    num_days=2,
                    num_travellers=2,
                    budget="20000 JPY",
                    interests=["culture"],
                    preferences={"budget_amount": 20000, "budget_currency": "JPY"},
                    days=[
                        ItineraryDayInput(
                            day_number=1,
                            date="2027-05-01",
                            items=[
                                ItineraryItemInput(
                                    order_index=1,
                                    title="Nishiki Market",
                                    category="Restaurants",
                                    metadata={
                                        "place_id": "node/99",
                                        "latitude": 35.005,
                                        "longitude": 135.766,
                                        "source_url": "https://www.openstreetmap.org/node/99",
                                    },
                                )
                            ],
                        ),
                        ItineraryDayInput(day_number=2, date="2027-05-02"),
                    ],
                ),
                thread_id="trip-1",
                agent_state={"status": "complete"},
                db_path=db_path,
            )
            workspace = get_trip_workspace(trip_id, f"trip-{trip_id}", db_path)
            assert workspace is not None
            start = date(2027, 5, 1)
            end = date(2027, 5, 2)
            agent_result = {
                "status": "complete",
                "message": "A calmer cultural itinerary.",
                "updated_trip_context": {
                    "departure_city": "Tokyo",
                    "destination": "Kyoto",
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "traveller_count": 2,
                    "budget_amount": 22000.0,
                    "budget_currency": "JPY",
                    "interests": ["culture"],
                },
                "itinerary": [
                    {"date": "2027-05-01", "activities": ["Visit Kiyomizu-dera"]},
                    {"date": "2027-05-02", "activities": ["Explore Gion"]},
                ],
                "travel_data": {},
                "cost_estimate": {
                    "total_amount": 18000.0,
                    "currency": "JPY",
                    "breakdown": {"transport": 6000.0, "lodging": 12000.0},
                    "is_simulated": True,
                },
                "warnings": [],
                "error": None,
            }
            from api.services import agent as agent_service

            with patch(
                "api.services.agent.preview_saved_trip_replanning",
                return_value={
                    "status": "complete",
                    "agent_result": agent_result,
                    "workspace": workspace,
                },
            ):
                preview = agent_service.preview_trip_change(
                    trip_id,
                    "Make the trip calmer",
                    [{"role": "user", "content": "I like museums."}],
                )

            self.assertIsNotNone(preview["proposal_id"])
            with patch.dict(os.environ, {"DB_PATH": str(db_path)}):
                saved = agent_service.confirm_trip_change(
                    trip_id,
                    preview["proposal_id"],
                )
            self.assertEqual(saved["trip"]["summary"], "A calmer cultural itinerary.")
            all_items = [
                item
                for day in saved["trip"]["days"]
                for item in day["items"]
            ]
            retained = next(item for item in all_items if item["title"] == "Nishiki Market")
            self.assertEqual(retained["metadata"]["place_id"], "node/99")
            self.assertEqual(saved["agent_state"]["messages"][-1]["role"], "assistant")
