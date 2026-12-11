"""Unit tests for Phase 3 weather API integration."""

import os
import unittest
from unittest.mock import MagicMock, patch

import requests

from travel_tools.weather import WeatherLookupError, get_weather, weather_summary


class TestWeatherIntegration(unittest.TestCase):
    def test_missing_api_key_returns_mock_weather(self) -> None:
        with patch.dict(os.environ, {"WEATHER_API_KEY": ""}, clear=False):
            result = get_weather("Jaipur", "2026-05-01")
        self.assertTrue(result["simulated"])
        self.assertEqual(result["provider"], "mock_weather")
        self.assertEqual(result["city"], "Jaipur")
        self.assertEqual(result["date"], "2026-05-01")
        self.assertIn("temperature", result)
        self.assertIn("temperature_range", result)
        self.assertIn("condition", result)
        self.assertIn("rain_probability", result)
        self.assertIn("tip", result)

    def test_live_openweathermap_response_parsed(self) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "list": [
                {
                    "dt_txt": "2026-05-01 12:00:00",
                    "main": {"temp": 31.4},
                    "weather": [{"description": "clear sky"}],
                    "pop": 0.1,
                }
            ]
        }
        with (
            patch.dict(os.environ, {"WEATHER_API_KEY": "test-key-123"}, clear=False),
            patch("travel_tools.weather.requests.get", return_value=mock_resp) as mock_get,
        ):
            result = get_weather("Jaipur", "2026-05-01")

        mock_get.assert_called_once()
        self.assertFalse(result["simulated"])
        self.assertEqual(result["provider"], "openweathermap")
        self.assertEqual(result["temperature"], "31.4°C")
        self.assertEqual(result["temperature_range"], "31.4°C")
        self.assertEqual(result["condition"], "Clear sky")
        self.assertEqual(result["rain_probability"], 10)

    def test_api_failure_falls_back_to_mock_weather(self) -> None:
        with (
            patch.dict(os.environ, {"WEATHER_API_KEY": "test-key-123"}, clear=False),
            patch(
                "travel_tools.weather.requests.get",
                side_effect=requests.RequestException("network error"),
            ),
        ):
            result = get_weather("Jaipur", "2026-05-01")

        self.assertTrue(result["simulated"])
        self.assertEqual(result["provider"], "mock_weather")

    def test_invalid_inputs_raise_error(self) -> None:
        with self.assertRaises(WeatherLookupError):
            get_weather("", "2026-05-01")
        with self.assertRaises(WeatherLookupError):
            get_weather("Jaipur", "01-05-2026")

    def test_weather_summary_matches_member1_provider_result(self) -> None:
        trip = {"destination": "Jaipur", "start_date": "2026-05-01"}
        with patch.dict(os.environ, {"WEATHER_API_KEY": ""}, clear=False):
            summary = weather_summary(trip)
        self.assertEqual(summary["provider"], "mock_weather")
        self.assertTrue(summary["simulated"])
        self.assertIsNone(summary["estimated_cost"])
        self.assertIsNone(summary["currency"])
        self.assertIn("Jaipur", summary["summary"])


if __name__ == "__main__":
    unittest.main()
