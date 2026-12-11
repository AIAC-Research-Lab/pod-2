"""Mocked transport-provider, routing, and fuel-estimate tests."""

from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

import requests

from travel_tools import amadeus, road_route
from travel_tools.amadeus import AmadeusProviderError
from travel_tools.road_route import RoadRouteError, search_road_route
from travel_tools.transport import (
    TransportSearchError,
    search_transport,
    search_transport_comparison,
    transport_estimate,
)


def response(payload: object, status_code: int = 200) -> Mock:
    result = Mock()
    result.status_code = status_code
    result.json.return_value = payload
    return result


class TestAmadeusFlights(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "AMADEUS_CLIENT_ID": "test-client-id",
                "AMADEUS_CLIENT_SECRET": "test-client-secret",
                "AMADEUS_BASE_URL": "https://test.api.amadeus.com",
                "TRANSPORT_REQUEST_TIMEOUT_SECONDS": "3",
            },
        )
        self.environment.start()
        amadeus._clear_cache()

    def tearDown(self) -> None:
        amadeus._clear_cache()
        self.environment.stop()

    @staticmethod
    def _provider_responses() -> list[Mock]:
        return [
            response({"access_token": "private-token", "expires_in": 1800}),
            response({
                "data": [{
                    "name": "London",
                    "iataCode": "LON",
                    "subType": "CITY",
                    "address": {"cityName": "London"},
                }]
            }),
            response({
                "data": [{
                    "name": "Paris",
                    "iataCode": "PAR",
                    "subType": "CITY",
                    "address": {"cityName": "Paris"},
                }]
            }),
            response({
                "data": [{
                    "price": {"grandTotal": "225.50", "currency": "EUR"},
                    "itineraries": [{
                        "duration": "PT2H30M",
                        "segments": [
                            {
                                "departure": {"at": "2027-05-01T10:00:00"},
                                "arrival": {"at": "2027-05-01T11:00:00"},
                                "carrierCode": "BA",
                                "number": "123",
                            },
                            {
                                "departure": {"at": "2027-05-01T11:45:00"},
                                "arrival": {"at": "2027-05-01T12:30:00"},
                                "carrierCode": "BA",
                                "number": "456",
                            },
                        ],
                    }],
                    "travelerPricings": [{"travelerId": "1"}, {"travelerId": "2"}],
                }],
                "dictionaries": {"carriers": {"BA": "British Airways"}},
            }),
        ]

    def test_flight_offer_parsing_and_search_cache(self) -> None:
        with patch(
            "travel_tools.amadeus.requests.request",
            side_effect=self._provider_responses(),
        ) as request:
            result = amadeus.search_flight_offers(
                "London", "Paris", "2027-05-01", 2, "EUR"
            )
            cached = amadeus.search_flight_offers(
                "London", "Paris", "2027-05-01", 2, "EUR"
            )

        self.assertEqual(request.call_count, 4)
        offer = result["offers"][0]
        self.assertEqual(offer["airline"], "British Airways")
        self.assertEqual(offer["flight_numbers"], ["BA123", "BA456"])
        self.assertEqual(offer["departure"], "2027-05-01T10:00:00")
        self.assertEqual(offer["arrival"], "2027-05-01T12:30:00")
        self.assertEqual(offer["duration"], "2h 30m")
        self.assertEqual(offer["duration_seconds"], 9000)
        self.assertEqual(offer["stops"], 1)
        self.assertEqual(offer["price"], 225.5)
        self.assertEqual(offer["currency"], "EUR")
        self.assertEqual(offer["data_status"], "cached_test_provider_data")
        self.assertEqual(cached["cache_status"], "cached")
        self.assertNotIn("private-token", repr(result))
        self.assertNotIn("test-client-secret", repr(result))

    def test_token_is_reused_for_a_distinct_search(self) -> None:
        replies = self._provider_responses()
        replies.extend([response({"data": []}), response({"data": []})])
        with patch("travel_tools.amadeus.requests.request", side_effect=replies) as request:
            first = amadeus.search_flight_offers(
                "London", "Paris", "2027-05-01", 1, "EUR"
            )
            second = amadeus.search_flight_offers(
                "London", "Paris", "2027-05-02", 1, "EUR"
            )
        self.assertEqual(len(first["offers"]), 1)
        self.assertEqual(second["offers"], [])
        self.assertEqual(request.call_count, 5)
        self.assertEqual(request.call_args_list[0].args[0], "POST")

    def test_missing_credentials_and_iata_failure_are_explicit(self) -> None:
        with patch.dict(
            os.environ,
            {"AMADEUS_CLIENT_ID": "", "AMADEUS_CLIENT_SECRET": ""},
        ), patch("travel_tools.amadeus.requests.request") as request:
            with self.assertRaisesRegex(AmadeusProviderError, "AMADEUS_CLIENT_ID"):
                amadeus.search_flight_offers(
                    "London", "Paris", "2027-05-01", 1, "EUR"
                )
        request.assert_not_called()

        with patch(
            "travel_tools.amadeus.requests.request",
            side_effect=[
                response({"access_token": "private-token", "expires_in": 1800}),
                response({"data": []}),
            ],
        ):
            with self.assertRaises(AmadeusProviderError) as raised:
                amadeus.search_flight_offers(
                    "Unknown City", "Paris", "2027-05-01", 1, "EUR"
                )
        self.assertEqual(raised.exception.code, "location_not_found")

    def test_provider_rate_limit_is_not_retried_or_hidden(self) -> None:
        with patch(
            "travel_tools.amadeus.requests.request",
            return_value=response({"error": "quota"}, status_code=429),
        ) as request:
            with self.assertRaises(AmadeusProviderError) as raised:
                amadeus.search_flight_offers(
                    "London", "Paris", "2027-05-01", 1, "EUR"
                )
        self.assertEqual(raised.exception.code, "rate_limited")
        request.assert_called_once()

    def test_missing_flight_configuration_keeps_other_modes_transparent(self) -> None:
        with patch.dict(
            os.environ,
            {"AMADEUS_CLIENT_ID": "", "AMADEUS_CLIENT_SECRET": ""},
        ), patch("travel_tools.amadeus.requests.request") as request:
            result = search_transport_comparison(
                "London", "Paris", "2027-05-01", traveller_count=2
            )
        self.assertEqual(result["results"][0]["availability_status"], "unavailable")
        self.assertEqual(result["results"][0]["error_code"], "missing_credentials")
        self.assertEqual(
            [item["availability_status"] for item in result["results"][1:]],
            ["external_search", "external_search", "external_search"],
        )
        self.assertTrue(all(item["price"] is None for item in result["results"]))
        request.assert_not_called()

    def test_legacy_and_agent_adapters_do_not_return_sample_fares(self) -> None:
        with patch.dict(
            os.environ,
            {"AMADEUS_CLIENT_ID": "", "AMADEUS_CLIENT_SECRET": ""},
        ), patch("travel_tools.amadeus.requests.request"):
            result = search_transport("Delhi", "Jaipur", "2027-05-01", 2)
            self.assertFalse(result["route_found"])
            self.assertEqual(result["options"], [])
            with self.assertRaises(TransportSearchError):
                transport_estimate({
                    "departure_city": "Delhi",
                    "destination": "Jaipur",
                    "start_date": "2027-05-01",
                    "traveller_count": 2,
                    "budget_currency": "INR",
                })

    def test_agent_adapter_uses_real_provider_offer_without_repricing_party(self) -> None:
        offers = [
            {
                "mode": "flight",
                "provider": "Amadeus Self-Service Test API",
                "origin": "Delhi",
                "destination": "Jaipur",
                "price": 5400.0,
                "currency": "INR",
                "availability_status": "test_offer",
                "data_status": "cached_test_provider_data",
                "airline": "Test Air",
            },
            {
                "mode": "flight",
                "provider": "Amadeus Self-Service Test API",
                "origin": "Delhi",
                "destination": "Jaipur",
                "price": 7200.0,
                "currency": "INR",
                "availability_status": "test_offer",
                "data_status": "cached_test_provider_data",
            },
        ]
        with patch(
            "travel_tools.transport.search_flight_offers",
            return_value={"offers": offers},
        ) as search:
            result = transport_estimate({
                "departure_city": "Delhi",
                "destination": "Jaipur",
                "start_date": "2027-05-01",
                "traveller_count": 2,
                "budget_currency": "INR",
            })
        self.assertEqual(result["estimated_cost"], 5400)
        self.assertEqual(result["currency"], "INR")
        self.assertTrue(result["simulated"])
        self.assertIn("for 2 traveller(s)", result["summary"])
        self.assertEqual(search.call_args.args[3], 2)


class TestRoadRouting(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "OSRM_BASE_URL": "https://router.project-osrm.org",
                "TRANSPORT_REQUEST_TIMEOUT_SECONDS": "3",
            },
        )
        self.environment.start()
        road_route._clear_cache()
        self.locations = [
            {
                "status": "found",
                "locations": [{
                    "display_name": "Origin, Country",
                    "latitude": 51.5,
                    "longitude": -0.1,
                    "source_url": "https://www.openstreetmap.org/node/1",
                    "cache_status": "provider_data",
                }],
            },
            {
                "status": "found",
                "locations": [{
                    "display_name": "Destination, Country",
                    "latitude": 48.8,
                    "longitude": 2.3,
                    "source_url": "https://www.openstreetmap.org/node/2",
                    "cache_status": "provider_data",
                }],
            },
        ]
        self.route_response = response({
            "code": "Ok",
            "routes": [{
                "distance": 25000,
                "duration": 3600,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-0.1, 51.5], [2.3, 48.8]],
                },
                "legs": [{
                    "steps": [{
                        "name": "Example Road",
                        "distance": 25000,
                        "duration": 3600,
                        "maneuver": {"type": "turn", "modifier": "right"},
                    }]
                }],
            }],
        })

    def tearDown(self) -> None:
        road_route._clear_cache()
        self.environment.stop()

    def test_route_geometry_directions_fuel_math_and_cache(self) -> None:
        with (
            patch(
                "travel_tools.road_route.search_destination",
                side_effect=self.locations + self.locations,
            ),
            patch("travel_tools.road_route.requests.get", return_value=self.route_response) as request,
        ):
            result = search_road_route(
                "Origin", "Destination", mileage_km_per_litre=10, fuel_price_per_litre=100
            )
            cached = search_road_route(
                "Origin", "Destination", mileage_km_per_litre=10, fuel_price_per_litre=100
            )

        request.assert_called_once()
        self.assertEqual(result["distance"], 25)
        self.assertEqual(result["duration"], "1h 0m")
        self.assertEqual(result["price"], 250)
        self.assertEqual(result["currency"], "INR")
        self.assertEqual(result["data_status"], "user_estimate")
        self.assertEqual(result["route_geometry"]["coordinates"][0], [-0.1, 51.5])
        self.assertEqual(result["directions"][0]["name"], "Example Road")
        self.assertEqual(cached["cache_status"], "cached")

    def test_route_without_fuel_inputs_does_not_invent_a_price(self) -> None:
        with (
            patch("travel_tools.road_route.search_destination", side_effect=self.locations),
            patch("travel_tools.road_route.requests.get", return_value=self.route_response),
        ):
            result = search_road_route("Origin", "Destination")
        self.assertIsNone(result["price"])
        self.assertIsNone(result["currency"])
        self.assertIsNone(result["fuel_estimate"])
        self.assertTrue(any("Enter vehicle mileage" in warning for warning in result["warnings"]))

    def test_invalid_fuel_inputs_and_osrm_timeout_are_reported(self) -> None:
        with self.assertRaises(RoadRouteError) as raised:
            search_road_route(
                "Origin",
                "Destination",
                mileage_km_per_litre=10,
                fuel_price_per_litre=None,
            )
        self.assertEqual(raised.exception.code, "invalid_fuel_inputs")

        with (
            patch("travel_tools.road_route.search_destination", side_effect=self.locations),
            patch("travel_tools.road_route.requests.get", side_effect=requests.Timeout),
        ):
            with self.assertRaises(RoadRouteError) as timeout:
                search_road_route("Origin", "Destination")
        self.assertEqual(timeout.exception.code, "timeout")

    def test_osrm_public_rate_limit_waits_before_request(self) -> None:
        road_route._last_request_at = 100.0
        with (
            patch("travel_tools.road_route.time.monotonic", side_effect=[100.2, 100.2]),
            patch("travel_tools.road_route.time.sleep") as sleep,
        ):
            road_route._respect_rate_limit()
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.8)


if __name__ == "__main__":
    unittest.main()
