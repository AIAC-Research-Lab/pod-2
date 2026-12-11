"""Tests for homepage SQLite, destination, and validation services."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from backend import create_saved_trip, initialize_backend, trip_create_from_dict
from travel_tools.destination_discovery import DestinationDiscoveryError


class TestHomepageServices(unittest.TestCase):
    def test_recent_saved_trips_are_loaded_from_sqlite(self) -> None:
        from backend.home_services import get_recent_saved_trips

        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "homepage.sqlite"
            with patch.dict(os.environ, {"DB_PATH": str(database_path)}):
                initialize_backend()
                for destination in ("Goa, India", "Kyoto, Japan"):
                    create_saved_trip(
                        trip_create_from_dict(
                            {
                                "title": f"Trip to {destination}",
                                "destination": destination,
                                "num_days": 3,
                                "num_travellers": 2,
                                "interests": ["culture"],
                            }
                        )
                    )

                trips = get_recent_saved_trips(limit=1)

        self.assertEqual(len(trips), 1)
        self.assertEqual(trips[0]["destination"], "Kyoto, Japan")

    def test_destination_suggestions_use_saved_counts_and_retain_photo_credits(self) -> None:
        from backend.home_services import get_popular_destination_suggestions

        saved_trips = [
            {"destination": "Goa, India"},
            {"destination": "Kyoto, Japan"},
            {"destination": "goa, india"},
        ]
        photo = {
            "thumbnail_url": "https://commons.wikimedia.org/example.jpg",
            "source_page_url": "https://commons.wikimedia.org/wiki/File:Example.jpg",
            "author": "Photographer",
            "license": "CC BY-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
            "attribution": "Photographer / Wikimedia Commons",
        }
        with patch(
            "backend.home_services.search_destination_photos",
            return_value={"status": "found", "photos": [photo]},
        ) as photo_search:
            suggestions = get_popular_destination_suggestions(
                limit=3,
                saved_trips=saved_trips,
            )

        self.assertEqual(suggestions[0]["destination"], "Goa, India")
        self.assertEqual(suggestions[0]["saved_trip_count"], 2)
        self.assertEqual(suggestions[0]["basis"], "saved_trips")
        self.assertEqual(suggestions[0]["photo"]["author"], "Photographer")
        self.assertEqual(
            suggestions[0]["photo"]["license_url"],
            "https://creativecommons.org/licenses/by-sa/4.0/",
        )
        self.assertEqual(suggestions[2]["basis"], "curated_inspiration")
        self.assertEqual(photo_search.call_count, 3)

    def test_photo_provider_failure_keeps_destination_and_reports_unavailable(self) -> None:
        from backend.home_services import get_popular_destination_suggestions

        with patch(
            "backend.home_services.search_destination_photos",
            side_effect=DestinationDiscoveryError("Commons unavailable"),
        ):
            suggestions = get_popular_destination_suggestions(
                limit=1,
                saved_trips=[{"destination": "Mysuru"}],
            )

        self.assertEqual(suggestions[0]["destination"], "Mysuru")
        self.assertIsNone(suggestions[0]["photo"])
        self.assertEqual(suggestions[0]["photo_status"], "unavailable")

    def test_home_destination_search_reuses_discovery_provider(self) -> None:
        from backend.home_services import search_home_destination

        expected = {"query": "Jaipur", "status": "found", "locations": []}
        with patch("backend.home_services.search_destination", return_value=expected) as search:
            self.assertEqual(search_home_destination("Jaipur"), expected)
        search.assert_called_once_with("Jaipur")

    def test_trip_search_validation_checks_required_fields_dates_and_travellers(self) -> None:
        from backend.home_services import validate_home_trip

        start = date.today() + timedelta(days=10)
        self.assertEqual(
            validate_home_trip("Bengaluru", "Goa", start, start + timedelta(days=2), 2),
            [],
        )

        errors = validate_home_trip(
            "Goa",
            " goa ",
            start,
            start + timedelta(days=30),
            0,
        )
        self.assertTrue(any("different" in error for error in errors))
        self.assertTrue(any("30 days" in error for error in errors))
        self.assertTrue(any("between 1 and 20" in error for error in errors))

    def test_saved_trip_limit_must_be_positive(self) -> None:
        from backend.home_services import get_recent_saved_trips

        with self.assertRaises(ValueError):
            get_recent_saved_trips(limit=0, saved_trips=[])


if __name__ == "__main__":
    unittest.main()
