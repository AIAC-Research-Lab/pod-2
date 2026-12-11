"""Tests for the travel_tools workflow provider adapter."""

import unittest
from unittest.mock import patch

from ai_agent.tools.travel_tools_provider import TravelToolsProvider


class TravelToolsProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.provider = TravelToolsProvider()
        self.trip = {
            "departure_city": "Delhi",
            "destination": "Jaipur",
            "start_date": "2027-01-02",
            "end_date": "2027-01-04",
            "traveller_count": 2,
            "budget_amount": 1000.0,
            "budget_currency": "INR",
        }

    def test_transport_estimate_delegates_to_exported_function(self) -> None:
        expected = {"provider": "transport"}
        with patch(
            "ai_agent.tools.travel_tools_provider.travel_tools.transport_estimate",
            return_value=expected,
        ) as estimate:
            result = self.provider.transport_estimate(self.trip)

        estimate.assert_called_once_with(self.trip)
        self.assertIs(result, expected)

    def test_lodging_estimate_delegates_to_exported_function(self) -> None:
        expected = {"provider": "lodging"}
        with patch(
            "ai_agent.tools.travel_tools_provider.travel_tools.lodging_estimate",
            return_value=expected,
        ) as estimate:
            result = self.provider.lodging_estimate(self.trip)

        estimate.assert_called_once_with(self.trip)
        self.assertIs(result, expected)

    def test_weather_summary_delegates_to_exported_function(self) -> None:
        expected = {"provider": "weather"}
        with patch(
            "ai_agent.tools.travel_tools_provider.travel_tools.weather_summary",
            return_value=expected,
        ) as summary:
            result = self.provider.weather_summary(self.trip)

        summary.assert_called_once_with(self.trip)
        self.assertIs(result, expected)


if __name__ == "__main__":
    unittest.main()
