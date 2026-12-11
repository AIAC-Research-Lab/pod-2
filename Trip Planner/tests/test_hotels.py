"""Compatibility tests that keep unavailable hotel rates explicit."""

import unittest

from travel_tools.hotels import HotelSearchError, lodging_estimate, search_hotels


class TestHotelSearch(unittest.TestCase):
    def test_legacy_search_returns_no_fabricated_inventory_or_prices(self) -> None:
        result = search_hotels("Jaipur", budget=3000.0, nights=3)

        self.assertFalse(result["hotels_found"])
        self.assertFalse(result["is_simulated"])
        self.assertEqual(result["options"], [])
        self.assertNotIn("price_per_night", result)
        self.assertNotIn("rating", result)
        self.assertIn("Price and room availability unavailable", result["message"])

    def test_invalid_inputs_raise_error(self) -> None:
        with self.assertRaises(HotelSearchError):
            search_hotels("")
        with self.assertRaises(HotelSearchError):
            search_hotels("Jaipur", budget=-500.0)
        with self.assertRaises(HotelSearchError):
            search_hotels("Jaipur", nights=0)

    def test_lodging_provider_preserves_agent_contract_without_estimate(self) -> None:
        result = lodging_estimate(
            {
                "destination": "Jaipur",
                "start_date": "2026-12-15",
                "end_date": "2026-12-18",
                "traveller_count": 3,
                "budget_currency": "INR",
            }
        )

        self.assertEqual(result["provider"], "OpenStreetMap accommodation discovery")
        self.assertFalse(result["simulated"])
        self.assertIsNone(result["estimated_cost"])
        self.assertEqual(result["currency"], "INR")
        self.assertIn("unavailable", result["summary"].casefold())

    def test_lodging_estimate_rejects_invalid_dates_or_missing_city(self) -> None:
        for trip in (
            {
                "destination": "Jaipur",
                "start_date": "2026-12-18",
                "end_date": "2026-12-15",
                "traveller_count": 1,
            },
            {
                "destination": " ",
                "start_date": "2026-12-15",
                "end_date": "2026-12-18",
                "traveller_count": 1,
            },
        ):
            with self.subTest(trip=trip), self.assertRaises(HotelSearchError):
                lodging_estimate(trip)


if __name__ == "__main__":
    unittest.main()
