"""OpenWeatherMap forecast integration with clearly labelled mock fallback."""

from __future__ import annotations

import os
from datetime import date as dt_date
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

try:
    from ai_agent.tools.mock_providers import (
        TravelDataProviderError as _BaseProviderError,
    )
except ImportError:
    _BaseProviderError = RuntimeError

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_OPENWEATHER_FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
_PLACEHOLDER_KEYS = {"", "replace_with_your_openweathermap_api_key", "your_weather_api_key_here"}


class WeatherLookupError(_BaseProviderError):
    """Raised when weather lookup inputs are invalid."""


def _validate_weather_inputs(city: str, date_str: str) -> str:
    if not isinstance(city, str) or not city.strip():
        raise WeatherLookupError("city must be a non-empty city name.")
    try:
        dt_date.fromisoformat(date_str)
    except (TypeError, ValueError) as exc:
        raise WeatherLookupError("date must be a valid ISO date (YYYY-MM-DD).") from exc
    return city.strip()


def _build_tip(condition: str, rain_probability: int) -> str:
    cond_lower = condition.casefold()
    if rain_probability >= 50 or "rain" in cond_lower or "drizzle" in cond_lower:
        return "Carry an umbrella or light rain jacket and plan indoor backups."
    if "clear" in cond_lower or "sun" in cond_lower:
        return "Pack sunglasses, sunscreen, and stay hydrated during midday."
    return "Dress in light layers and check local updates closer to departure."


def _mock_weather(city: str, date_str: str, reason: str) -> dict[str, Any]:
    return {
        "city": city,
        "date": date_str,
        "temperature": "26°C",
        "temperature_range": "24°C - 28°C",
        "condition": "Partly cloudy (SIMULATED)",
        "rain_probability": 20,
        "tip": f"SIMULATED weather fallback ({reason}); check live forecasts before travel.",
        "provider": "mock_weather",
        "simulated": True,
    }


def get_weather(city: str, date: str) -> dict[str, Any]:
    """Fetch forecast from OpenWeatherMap if WEATHER_API_KEY is set, else return mock data."""
    clean_city = _validate_weather_inputs(city, date)
    load_dotenv(dotenv_path=_PROJECT_ROOT / ".env")
    api_key = os.getenv("WEATHER_API_KEY", "").strip()

    if api_key in _PLACEHOLDER_KEYS:
        return _mock_weather(clean_city, date, "WEATHER_API_KEY not configured")

    try:
        response = requests.get(
            _OPENWEATHER_FORECAST_URL,
            params={"q": clean_city, "appid": api_key, "units": "metric"},
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        entries = payload.get("list") or []
        if not entries:
            return _mock_weather(clean_city, date, "empty forecast response")

        matched = next(
            (item for item in entries if str(item.get("dt_txt", "")).startswith(date)),
            None,
        )
        if matched is None:
            return _mock_weather(
                clean_city,
                date,
                "requested date is outside the available forecast range",
            )
        temp_c = matched["main"]["temp"]
        temp_min = matched["main"].get("temp_min", temp_c)
        temp_max = matched["main"].get("temp_max", temp_c)
        temp_str = f"{round(float(temp_c), 1)}°C"
        min_rounded = round(float(temp_min), 1)
        max_rounded = round(float(temp_max), 1)
        temp_range = (
            f"{min_rounded}°C - {max_rounded}°C"
            if min_rounded != max_rounded
            else temp_str
        )
        condition = matched["weather"][0]["description"].capitalize()
        rain_prob = int(round(float(matched.get("pop", 0.0)) * 100))
        return {
            "city": clean_city,
            "date": date,
            "temperature": temp_str,
            "temperature_range": temp_range,
            "condition": condition,
            "rain_probability": rain_prob,
            "tip": _build_tip(condition, rain_prob),
            "provider": "openweathermap",
            "simulated": False,
        }
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return _mock_weather(clean_city, date, "OpenWeatherMap request failed")


def weather_summary(trip: dict[str, Any]) -> dict[str, Any]:
    """Return a Member 1 ProviderResult-compatible weather summary."""
    destination = trip.get("destination") or ""
    start_date = trip.get("start_date") or ""
    weather = get_weather(destination, start_date)
    prefix = "SIMULATED " if weather["simulated"] else ""
    return {
        "provider": weather["provider"],
        "simulated": weather["simulated"],
        "forecast": {
            "date": weather["date"],
            "condition": weather["condition"],
            "rain_probability": weather["rain_probability"],
            "temperature": weather["temperature"],
            "provider": weather["provider"],
            "simulated": weather["simulated"],
            "available": not weather["simulated"],
        },
        "summary": (
            f"{prefix}Weather for {weather['city']} on {weather['date']}: "
            f"{weather['temperature']}, {weather['condition']}, "
            f"rain chance {weather['rain_probability']}%. {weather['tip']}"
        ),
        "estimated_cost": None,
        "currency": None,
    }
