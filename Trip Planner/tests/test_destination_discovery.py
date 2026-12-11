"""Mocked tests for destination geocoding, mapped places, and photo metadata."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

import requests

from travel_tools import destination_discovery as discovery


def _response(payload: object) -> MagicMock:
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


class DestinationDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        discovery._clear_cache()
        self.environment = patch.dict(
            os.environ,
            {
                "NOMINATIM_SEARCH_URL": "https://nominatim.test/search",
                "OVERPASS_API_URL": "https://overpass.test/interpreter",
                "WIKIMEDIA_COMMONS_API_URL": "https://commons.test/api.php",
                "DESTINATION_USER_AGENT": "AgentcaseTests/1.0",
            },
            clear=False,
        )
        self.environment.start()

    def tearDown(self) -> None:
        self.environment.stop()
        discovery._clear_cache()

    def test_geocoding_parses_and_labels_ambiguous_results(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response(
                [
                    {
                        "place_id": 1,
                        "osm_type": "relation",
                        "osm_id": 123,
                        "name": "Springfield",
                        "display_name": "Springfield, Illinois, United States",
                        "lat": "39.799",
                        "lon": "-89.644",
                    },
                    {
                        "place_id": 2,
                        "osm_type": "relation",
                        "osm_id": 456,
                        "display_name": "Springfield, Missouri, United States",
                        "lat": "37.209",
                        "lon": "-93.292",
                    },
                ]
            ),
        ) as request:
            result = discovery.search_destination("Springfield")

        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["locations"]), 2)
        self.assertEqual(result["locations"][0]["place_id"], "relation/123")
        self.assertEqual(result["locations"][0]["latitude"], 39.799)
        self.assertEqual(
            result["locations"][0]["source"],
            "OpenStreetMap Nominatim",
        )
        self.assertEqual(
            request.call_args.kwargs["headers"]["User-Agent"],
            "AgentcaseTests/1.0",
        )
        self.assertEqual(request.call_args.kwargs["params"]["limit"], 5)

    def test_empty_geocoding_results_are_not_found(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response([]),
        ):
            result = discovery.search_destination("No such place")

        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["locations"], [])

    def test_geocoding_caches_repeated_queries(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response(
                [
                    {
                        "osm_type": "node",
                        "osm_id": 45,
                        "display_name": "Jaipur, India",
                        "lat": "26.912",
                        "lon": "75.787",
                    }
                ]
            ),
        ) as request:
            first = discovery.search_destination("Jaipur")
            second = discovery.search_destination("Jaipur")

        self.assertEqual(request.call_count, 1)
        self.assertEqual(first["cache_status"], "provider_data")
        self.assertEqual(second["cache_status"], "cached")
        self.assertEqual(first["retrieved_at"], second["retrieved_at"])

    def test_nominatim_limits_distinct_requests_to_one_per_second(self) -> None:
        with (
            patch(
                "travel_tools.destination_discovery.requests.get",
                side_effect=[_response([]), _response([])],
            ),
            patch("travel_tools.destination_discovery.time.sleep") as sleep,
        ):
            discovery.search_destination("City one")
            discovery.search_destination("City two")

        sleep.assert_called_once()
        self.assertGreaterEqual(sleep.call_args.args[0], 0)

    def test_invalid_geocoding_payload_and_timeout_raise_provider_error(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response({"invalid": "shape"}),
        ):
            with self.assertRaisesRegex(discovery.DestinationDiscoveryError, "invalid response"):
                discovery.search_destination("Jaipur")

        discovery._clear_cache()
        with patch(
            "travel_tools.destination_discovery.requests.get",
            side_effect=requests.Timeout,
        ):
            with self.assertRaisesRegex(discovery.DestinationDiscoveryError, "timed out"):
                discovery.search_destination("Jaipur")

        discovery._clear_cache()
        with patch(
            "travel_tools.destination_discovery.requests.get",
            side_effect=requests.ConnectionError,
        ):
            with self.assertRaisesRegex(discovery.DestinationDiscoveryError, "request failed"):
                discovery.search_destination("Jaipur")

    def test_overpass_parses_categories_and_deduplicates_places(self) -> None:
        payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 11,
                    "lat": 26.91,
                    "lon": 75.78,
                    "tags": {
                        "name": "Cafe Example",
                        "amenity": "cafe",
                        "description": "Small mapped cafe beside the market.",
                        "addr:street": "Market Road",
                        "addr:city": "Jaipur",
                        "contact:phone": "+91 123",
                        "opening_hours": "Mo-Su 09:00-20:00",
                    },
                },
                {
                    "type": "node",
                    "id": 12,
                    "lat": 26.91,
                    "lon": 75.78,
                    "tags": {"name": "Cafe Example", "amenity": "cafe"},
                },
                {
                    "type": "way",
                    "id": 13,
                    "center": {"lat": 26.92, "lon": 75.79},
                    "tags": {"name": "Mapped Falls", "natural": "waterfall"},
                },
            ]
        }
        with patch(
            "travel_tools.destination_discovery.requests.post",
            return_value=_response(payload),
        ) as request:
            result = discovery.discover_places(
                26.912,
                75.787,
                categories=["Cafes", "Waterfalls"],
                radius_m=1500,
            )

        self.assertEqual(result["status"], "found")
        self.assertEqual(result["count"], 2)
        cafe = next(place for place in result["places"] if place["category"] == "Cafes")
        waterfall = next(
            place for place in result["places"] if place["category"] == "Waterfalls"
        )
        self.assertEqual(cafe["address"], "Market Road, Jaipur")
        self.assertEqual(
            cafe["description"],
            "Small mapped cafe beside the market.",
        )
        self.assertEqual(cafe["phone"], "+91 123")
        self.assertEqual(cafe["opening_hours"], "Mo-Su 09:00-20:00")
        self.assertNotIn("website", cafe)
        self.assertEqual(waterfall["latitude"], 26.92)
        self.assertEqual(waterfall["provider"], "Overpass API")
        self.assertIn("out center tags 100", request.call_args.kwargs["data"]["data"])
        self.assertEqual(
            discovery.get_place_details("way/13")["name"],
            "Mapped Falls",
        )

    def test_overpass_caches_identical_search_and_validates_payload(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.post",
            return_value=_response({"elements": []}),
        ) as request:
            first = discovery.discover_places(0, 0, categories=["Restaurants"])
            second = discovery.discover_places(0, 0, categories=["Restaurants"])

        self.assertEqual(request.call_count, 1)
        self.assertEqual(first["cache_status"], "provider_data")
        self.assertEqual(second["cache_status"], "cached")

        discovery._clear_cache()
        with patch(
            "travel_tools.destination_discovery.requests.post",
            return_value=_response({"elements": "invalid"}),
        ):
            with self.assertRaisesRegex(discovery.DestinationDiscoveryError, "invalid response"):
                discovery.discover_places(0, 0, categories=["Restaurants"])

    def test_overpass_retries_once_after_temporary_capacity_response(self) -> None:
        failure_response = MagicMock()
        failure_response.status_code = 502
        failure = requests.HTTPError(response=failure_response)
        with (
            patch(
                "travel_tools.destination_discovery.requests.post",
                side_effect=[failure, _response({"elements": []})],
            ) as request,
            patch("travel_tools.destination_discovery.time.sleep") as sleep,
        ):
            result = discovery.discover_places(0, 0, categories=["Restaurants"])

        self.assertEqual(result["status"], "not_found")
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_overpass_502_after_one_retry_is_structured(self) -> None:
        failure_response = MagicMock()
        failure_response.status_code = 502
        failure = requests.HTTPError(response=failure_response)
        with (
            patch(
                "travel_tools.destination_discovery.requests.post",
                side_effect=[failure, failure],
            ) as request,
            patch("travel_tools.destination_discovery.time.sleep") as sleep,
        ):
            with self.assertRaises(discovery.DestinationDiscoveryError) as error:
                discovery.discover_places(0, 0, categories=["Restaurants"])

        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1)
        self.assertEqual(error.exception.provider, "Overpass API")
        self.assertEqual(error.exception.code, "capacity")
        self.assertEqual(error.exception.status_code, 502)
        self.assertTrue(error.exception.retryable)

    def test_category_mapping_and_input_bounds(self) -> None:
        self.assertEqual(
            discovery._category_for_tags(
                {"tourism": "guest_house", "accommodation": "homestay"}
            ),
            "Homestays",
        )
        with self.assertRaises(discovery.DestinationDiscoveryError):
            discovery.discover_places(91, 0)
        with self.assertRaises(discovery.DestinationDiscoveryError):
            discovery.discover_places(0, 0, categories=[])
        with self.assertRaises(discovery.DestinationDiscoveryError):
            discovery.discover_places(0, 0, radius_m=20_000)

    def test_accommodation_search_parses_tags_deduplicates_and_caches(self) -> None:
        geocoded = [
            {
                "osm_type": "node",
                "osm_id": 1,
                "name": "Kyoto",
                "display_name": "Kyoto, Japan",
                "lat": "35.0",
                "lon": "135.0",
            }
        ]
        mapped = {
            "elements": [
                {
                    "type": "node",
                    "id": 11,
                    "lat": 35.001,
                    "lon": 135.001,
                    "tags": {
                        "name": "Hotel Sakura",
                        "tourism": "hotel",
                        "addr:street": "Market Road",
                        "addr:city": "Kyoto",
                        "contact:website": "https://sakura.example/",
                        "contact:phone": "+81 123",
                        "internet_access": "wlan",
                        "parking": "yes",
                        "breakfast": "included",
                    },
                },
                {
                    "type": "way",
                    "id": 12,
                    "center": {"lat": 35.002, "lon": 135.002},
                    "tags": {
                        "name": "Kyoto Guest House",
                        "tourism": "guest_house",
                        "wheelchair": "yes",
                    },
                },
                {
                    "type": "relation",
                    "id": 13,
                    "center": {"lat": 35.001, "lon": 135.001},
                    "tags": {"name": "Hotel Sakura", "tourism": "hotel"},
                },
            ]
        }
        commons_payload = {
            "query": {
                "pages": [
                    {
                        "title": "File:Kyoto accommodation illustration.jpg",
                        "imageinfo": [
                            {
                                "url": "https://upload.wikimedia.org/full.jpg",
                                "thumburl": "https://upload.wikimedia.org/thumb.jpg",
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Kyoto_accommodation_illustration.jpg",
                                "extmetadata": {
                                    "Artist": {"value": "Example artist"},
                                    "LicenseShortName": {"value": "CC BY 4.0"},
                                    "LicenseUrl": {
                                        "value": "https://creativecommons.org/licenses/by/4.0/"
                                    },
                                },
                            }
                        ],
                    }
                ]
            }
        }
        with (
            patch(
                "travel_tools.destination_discovery.requests.get",
                side_effect=[_response(geocoded), _response(commons_payload)],
            ) as get,
            patch(
                "travel_tools.destination_discovery.requests.post",
                return_value=_response(mapped),
            ) as post,
        ):
            result = discovery.discover_accommodations("Kyoto")
            cached = discovery.discover_accommodations("Kyoto")

        self.assertEqual(get.call_count, 2)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["count"], 2)
        hotel = next(
            item for item in result["properties"] if item["name"] == "Hotel Sakura"
        )
        self.assertEqual(hotel["property_type"], "hotel")
        self.assertEqual(hotel["address"], "Market Road, Kyoto")
        self.assertEqual(hotel["website"], "https://sakura.example/")
        self.assertEqual(hotel["phone"], "+81 123")
        self.assertEqual(hotel["amenities"], ["Wi-Fi", "Parking", "Breakfast"])
        self.assertEqual(hotel["provider"], "Overpass API")
        self.assertEqual(hotel["photo_status"], "illustrative_only")
        self.assertNotIn("photo", hotel)
        self.assertEqual(len(result["illustrative_photos"]), 1)
        self.assertEqual(result["price_status"], "unavailable")
        self.assertEqual(result["availability_status"], "unavailable")
        self.assertEqual(cached["cache_status"], "cached")
        self.assertIn("tourism", post.call_args.kwargs["data"]["data"])
        self.assertEqual(result["properties"][1]["property_type"], "guest_house")

    def test_accommodation_detail_only_accepts_identity_matched_commons_photo(self) -> None:
        geocoded = [
            {
                "osm_type": "node",
                "osm_id": 1,
                "display_name": "Kyoto, Japan",
                "lat": "35.0",
                "lon": "135.0",
            }
        ]
        hotel = {
            "elements": [
                {
                    "type": "node",
                    "id": 51,
                    "lat": 35.001,
                    "lon": 135.001,
                    "tags": {"name": "Hotel Sakura", "tourism": "hotel"},
                }
            ]
        }
        matching_photo = {
            "title": "File:Hotel Sakura exterior.jpg",
            "thumbnail_url": "https://upload.wikimedia.org/sakura-thumb.jpg",
            "image_url": "https://upload.wikimedia.org/sakura.jpg",
            "source_page_url": "https://commons.wikimedia.org/wiki/File:Hotel_Sakura_exterior.jpg",
            "author": "Photographer",
            "license": "CC BY-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "attribution": "Photographer",
            "source": "Wikimedia Commons",
        }
        with (
            patch(
                "travel_tools.destination_discovery.requests.get",
                return_value=_response(geocoded),
            ),
            patch(
                "travel_tools.destination_discovery.requests.post",
                return_value=_response(hotel),
            ),
            patch(
                "travel_tools.destination_discovery.search_destination_photos",
                side_effect=[
                    {"status": "not_found", "photos": [], "count": 0},
                    {"status": "found", "photos": [matching_photo], "count": 1},
                ],
            ) as photo_search,
        ):
            discovery.discover_accommodations("Kyoto")
            property_data = discovery.get_accommodation_details("node/51")

        self.assertEqual(photo_search.call_count, 2)
        self.assertEqual(photo_search.call_args.args[0], '"Hotel Sakura" Kyoto')
        self.assertEqual(property_data["photo_status"], "property_specific")
        self.assertEqual(property_data["photo"]["author"], "Photographer")
        self.assertEqual(property_data["photo"]["license"], "CC BY-SA 4.0")
        self.assertEqual(
            property_data["photo"]["source_page_url"],
            matching_photo["source_page_url"],
        )

    def test_accommodation_type_without_verified_mapping_and_invalid_property_id(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response(
                [
                    {
                        "osm_type": "node",
                        "osm_id": 1,
                        "display_name": "Kyoto, Japan",
                        "lat": "35.0",
                        "lon": "135.0",
                    }
                ]
            ),
        ), patch("travel_tools.destination_discovery.requests.post") as post:
            result = discovery.discover_accommodations(
                "Kyoto", property_types=["budget_hotel"]
            )

        post.assert_not_called()
        self.assertEqual(result["properties"], [])
        self.assertTrue(any("budget classification" in item for item in result["warnings"]))
        with self.assertRaises(discovery.DestinationDiscoveryError) as error:
            discovery.get_accommodation_details("../not-an-osm-id")
        self.assertEqual(error.exception.code, "invalid_property_id")

    def test_accommodation_overpass_timeout_is_structured(self) -> None:
        with (
            patch(
                "travel_tools.destination_discovery.requests.get",
                return_value=_response(
                    [
                        {
                            "osm_type": "node",
                            "osm_id": 1,
                            "display_name": "Kyoto, Japan",
                            "lat": "35.0",
                            "lon": "135.0",
                        }
                    ]
                ),
            ),
            patch(
                "travel_tools.destination_discovery.requests.post",
                side_effect=requests.Timeout,
            ),
        ):
            with self.assertRaises(discovery.DestinationDiscoveryError) as error:
                discovery.discover_accommodations("Kyoto")

        self.assertEqual(error.exception.provider, "Overpass API")
        self.assertEqual(error.exception.code, "timeout")
        self.assertTrue(error.exception.retryable)

    def test_wikimedia_photo_metadata_is_preserved_and_html_sanitized(self) -> None:
        payload = {
            "query": {
                "pages": [
                    {
                        "title": "File:Jaipur palace.jpg",
                        "imageinfo": [
                            {
                                "url": "https://upload.wikimedia.org/full.jpg",
                                "thumburl": "https://upload.wikimedia.org/thumb.jpg",
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Jaipur_palace.jpg",
                                "extmetadata": {
                                    "Artist": {"value": "<a>Example author</a>"},
                                    "Attribution": {
                                        "value": "Example author, <i>Jaipur palace</i>"
                                    },
                                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                    "LicenseUrl": {
                                        "value": "https://creativecommons.org/licenses/by-sa/4.0/"
                                    },
                                },
                            }
                        ],
                    }
                ]
            }
        }
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response(payload),
        ) as request:
            result = discovery.search_destination_photos("Jaipur palace")

        self.assertEqual(result["status"], "found")
        photo = result["photos"][0]
        self.assertEqual(photo["author"], "Example author")
        self.assertEqual(photo["license"], "CC BY-SA 4.0")
        self.assertEqual(
            photo["license_url"],
            "https://creativecommons.org/licenses/by-sa/4.0/",
        )
        self.assertEqual(photo["attribution"], "Example author, Jaipur palace")
        self.assertEqual(photo["source"], "Wikimedia Commons")
        self.assertIn("extmetadata", request.call_args.kwargs["params"]["iiprop"])

    def test_wikimedia_rejects_images_without_usable_license_metadata(self) -> None:
        with patch(
            "travel_tools.destination_discovery.requests.get",
            return_value=_response(
                {
                    "query": {
                        "pages": [
                            {
                                "title": "File:Unknown license.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://upload.wikimedia.org/image.jpg",
                                        "thumburl": "https://upload.wikimedia.org/thumb.jpg",
                                        "extmetadata": {},
                                    }
                                ],
                            }
                        ]
                    }
                }
            ),
        ):
            with self.assertRaisesRegex(discovery.DestinationDiscoveryError, "license"):
                discovery.search_destination_photos("Unknown")

    def test_destination_overview_retains_geocoding_if_photos_fail(self) -> None:
        location_result = {
            "status": "found",
            "locations": [{"place_id": "node/1"}],
        }
        with (
            patch(
                "travel_tools.destination_discovery.search_destination",
                return_value=location_result,
            ),
            patch(
                "travel_tools.destination_discovery.search_destination_photos",
                side_effect=discovery.DestinationDiscoveryError("Commons unavailable"),
            ),
        ):
            result = discovery.get_destination_overview("Jaipur")

        self.assertEqual(result["status"], "partial")
        self.assertIs(result["destination"], location_result)
        self.assertEqual(result["photos"]["status"], "unavailable")

    def test_custom_map_tiles_require_their_own_attribution(self) -> None:
        with patch.dict(
            os.environ,
            {
                "OSM_TILE_URL": "https://tiles.example/{z}/{x}/{y}.png",
                "OSM_TILE_ATTRIBUTION": "",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(
                discovery.DestinationDiscoveryError,
                "OSM_TILE_ATTRIBUTION is required",
            ):
                discovery.map_tile_settings()

        with patch.dict(
            os.environ,
            {
                "OSM_TILE_URL": "https://tiles.example/{z}/{x}/{y}.png",
                "OSM_TILE_ATTRIBUTION": "Example tiles",
            },
            clear=False,
        ):
            settings = discovery.map_tile_settings()
        self.assertEqual(settings["attribution"], "Example tiles")


if __name__ == "__main__":
    unittest.main()
