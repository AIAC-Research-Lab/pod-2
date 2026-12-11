"""Schedule mapped activities and report route-quality limits explicitly."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from travel_tools.road_route import RoadRouteError, route_waypoints

_DAILY_SLOTS = ("morning", "afternoon", "evening")
_MAX_ROUTE_REQUESTS = 3


def _coordinates(activity: dict[str, Any]) -> tuple[float, float] | None:
    latitude = activity.get("latitude")
    longitude = activity.get("longitude")
    if (
        isinstance(latitude, bool)
        or isinstance(longitude, bool)
        or not isinstance(latitude, (int, float))
        or not isinstance(longitude, (int, float))
        or not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None
    return float(latitude), float(longitude)


def _distance_km(
    first: tuple[float, float],
    second: tuple[float, float],
) -> float:
    first_latitude, first_longitude = map(math.radians, first)
    second_latitude, second_longitude = map(math.radians, second)
    latitude_delta = second_latitude - first_latitude
    longitude_delta = second_longitude - first_longitude
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(first_latitude)
        * math.cos(second_latitude)
        * math.sin(longitude_delta / 2) ** 2
    )
    haversine = min(1.0, max(0.0, haversine))
    return 6371 * 2 * math.atan2(math.sqrt(haversine), math.sqrt(1 - haversine))


def _nearest_neighbor_order(
    activities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    mapped = [activity for activity in activities if _coordinates(activity)]
    unlocated = [activity for activity in activities if not _coordinates(activity)]
    if len(mapped) < 2:
        return activities

    center = (
        sum(_coordinates(activity)[0] for activity in mapped) / len(mapped),
        sum(_coordinates(activity)[1] for activity in mapped) / len(mapped),
    )
    first = min(
        mapped,
        key=lambda activity: _distance_km(center, _coordinates(activity)),
    )
    ordered = [first]
    remaining = [activity for activity in mapped if activity is not first]
    while remaining:
        current = _coordinates(ordered[-1])
        next_activity = min(
            remaining,
            key=lambda activity: _distance_km(current, _coordinates(activity)),
        )
        ordered.append(next_activity)
        remaining.remove(next_activity)
    return [*ordered, *unlocated]


def optimize_itinerary(
    itinerary: list[dict[str, Any]],
    *,
    route_calculator: Callable[
        [list[tuple[float, float]]], dict[str, Any]
    ] = route_waypoints,
    max_route_requests: int = _MAX_ROUTE_REQUESTS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Reorder mapped stops, use OSRM where bounded, and label fallbacks."""
    optimized = [dict(day) for day in itinerary]
    route_summaries: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    route_requests = 0

    for day in optimized:
        activities = [
            dict(activity)
            for activity in day.get("activity_details", [])
            if isinstance(activity, dict)
        ]
        if not activities:
            day["route"] = {"status": "unavailable"}
            warnings.append(
                f"{day.get('date', 'A trip day')}: no coordinate-backed activities are available for route optimization."
            )
            continue

        ordered = _nearest_neighbor_order(activities)
        if [item.get("title") for item in ordered] != [
            item.get("title") for item in activities
        ]:
            day_warnings = list(day.get("warnings") or [])
            day_warnings.append(
                "Mapped activities were reordered using a nearest-neighbour distance heuristic."
            )
            day["warnings"] = day_warnings

        for index, activity in enumerate(ordered):
            slot = _DAILY_SLOTS[index] if index < len(_DAILY_SLOTS) else "unscheduled"
            activity["time_slot"] = slot
            if activity.get("opening_hours"):
                activity["schedule_status"] = "mapped_hours_unverified"
            else:
                activity["schedule_status"] = "unverified"
        day["activity_details"] = ordered
        day["activities"] = [
            str(activity.get("title") or "Unspecified activity")
            for activity in ordered
        ]

        located = [
            point for activity in ordered if (point := _coordinates(activity)) is not None
        ]
        has_unlocated = len(located) != len(ordered)
        day_route: dict[str, Any] = {
            "status": "unavailable",
            "provider": None,
            "distance_km": None,
            "duration_seconds": None,
            "geometry": None,
            "warnings": [],
        }
        if len(located) >= 2:
            route_result = None
            if route_requests < max_route_requests:
                route_requests += 1
                try:
                    route_result = route_calculator(located)
                except RoadRouteError as exc:
                    day_route["warnings"].append(
                        f"OSRM route unavailable ({exc.code}); straight-line distance is approximate."
                    )
            else:
                day_route["warnings"].append(
                    "OSRM request limit reached; straight-line distance is approximate."
                )

            if route_result:
                day_route.update(
                    {
                        "status": "provider_route",
                        "provider": route_result.get("provider"),
                        "distance_km": route_result.get("distance_km"),
                        "duration_seconds": route_result.get("duration_seconds"),
                        "geometry": route_result.get("geometry"),
                        "source_url": route_result.get("source_url"),
                        "retrieved_at": route_result.get("retrieved_at"),
                        "cache_status": route_result.get("cache_status"),
                    }
                )
            else:
                distance = sum(
                    _distance_km(located[index], located[index + 1])
                    for index in range(len(located) - 1)
                )
                day_route.update(
                    {
                        "status": "approximate_straight_line",
                        "distance_km": round(distance, 2),
                    }
                )
                day_route["warnings"].append(
                    "Distance is an approximate straight-line sum; travel time is unavailable."
                )
        elif len(located) == 1:
            day_route.update(
                {
                    "status": "partial",
                    "warnings": [
                        "Only one mapped activity has coordinates; a daily route cannot be calculated."
                    ],
                }
            )
        else:
            day_route["warnings"].append(
                "No mapped activity coordinates are available; geographic optimization is unavailable."
            )

        if has_unlocated:
            if day_route["status"] in {
                "provider_route",
                "approximate_straight_line",
            }:
                day_route["status"] = "partial"
            day_route["warnings"].append(
                "Some suggested activities have no verified coordinates and were not geographically routed."
            )
        day["route"] = day_route
        day_warnings = list(day.get("warnings") or [])
        day_warnings.extend(day_route["warnings"])
        if len(ordered) > len(_DAILY_SLOTS):
            day_warnings.append(
                "More than three activities were retained; later activities remain unscheduled."
            )
        day["warnings"] = day_warnings
        route_summaries[str(day.get("date", ""))] = day_route
        warnings.extend(day_route["warnings"])

    route_statuses = {
        str(route.get("status")) for route in route_summaries.values()
    }
    if not route_summaries:
        status = "unavailable"
    elif "provider_route" in route_statuses and len(route_statuses) > 1:
        status = "partial"
    elif "partial" in route_statuses:
        status = "partial"
    elif any(route.get("status") == "provider_route" for route in route_summaries.values()):
        status = "provider_route"
    elif any(route.get("status") == "approximate_straight_line" for route in route_summaries.values()):
        status = "approximate"
    else:
        status = "unavailable"
    return optimized, {
        "status": status,
        "routes_by_date": route_summaries,
        "warnings": list(dict.fromkeys(warnings)),
    }
