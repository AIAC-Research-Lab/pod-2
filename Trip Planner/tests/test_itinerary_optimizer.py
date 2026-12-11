"""Tests for route-aware itinerary scheduling."""

import unittest

from ai_agent.itinerary_optimizer import optimize_itinerary
from travel_tools.road_route import RoadRouteError


class ItineraryOptimizerTests(unittest.TestCase):
    def test_orders_nearby_activities_and_uses_provider_route(self) -> None:
        received_points = []

        def route_calculator(points):
            received_points.extend(points)
            return {
                "provider": "OSRM",
                "distance_km": 14.2,
                "duration_seconds": 1800,
                "geometry": {"type": "LineString", "coordinates": []},
                "source_url": "https://router.project-osrm.org/",
            }

        itinerary, result = optimize_itinerary(
            [
                {
                    "date": "2027-05-01",
                    "activities": ["Far", "Near", "Middle"],
                    "activity_details": [
                        {"title": "Far", "latitude": 0.0, "longitude": 10.0},
                        {"title": "Near", "latitude": 0.0, "longitude": 0.0},
                        {"title": "Middle", "latitude": 0.0, "longitude": 1.0},
                    ],
                }
            ],
            route_calculator=route_calculator,
        )

        day = itinerary[0]
        self.assertEqual(
            [activity["title"] for activity in day["activity_details"]],
            ["Middle", "Near", "Far"],
        )
        self.assertEqual(
            [activity["time_slot"] for activity in day["activity_details"]],
            ["morning", "afternoon", "evening"],
        )
        self.assertEqual(day["route"]["status"], "provider_route")
        self.assertEqual(day["route"]["distance_km"], 14.2)
        self.assertEqual(result["status"], "provider_route")
        self.assertEqual(len(received_points), 3)

    def test_route_failure_uses_explicit_approximate_distance(self) -> None:
        def unavailable_route(_points):
            raise RoadRouteError("not available", code="timeout")

        itinerary, result = optimize_itinerary(
            [
                {
                    "date": "2027-05-01",
                    "activities": ["A", "B"],
                    "activity_details": [
                        {"title": "A", "latitude": 0.0, "longitude": 0.0},
                        {"title": "B", "latitude": 0.0, "longitude": 1.0},
                    ],
                }
            ],
            route_calculator=unavailable_route,
        )

        route = itinerary[0]["route"]
        self.assertEqual(route["status"], "approximate_straight_line")
        self.assertGreater(route["distance_km"], 100)
        self.assertIsNone(route["duration_seconds"])
        self.assertEqual(result["status"], "approximate")
        self.assertTrue(any("approximate" in warning for warning in result["warnings"]))

    def test_missing_coordinates_and_excess_activities_are_reported_not_dropped(self) -> None:
        activities = [
            {"title": f"Activity {index}", "latitude": 35.0, "longitude": 135.0}
            for index in range(4)
        ]
        activities.append({"title": "Unmapped place"})

        itinerary, result = optimize_itinerary(
            [
                {
                    "date": "2027-05-01",
                    "activities": [item["title"] for item in activities],
                    "activity_details": activities,
                }
            ],
            route_calculator=lambda _points: None,
        )

        day = itinerary[0]
        self.assertEqual(len(day["activity_details"]), 5)
        self.assertEqual(day["activity_details"][3]["time_slot"], "unscheduled")
        self.assertEqual(day["route"]["status"], "partial")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(any("no verified coordinates" in warning for warning in result["warnings"]))
        self.assertTrue(any("remain unscheduled" in warning for warning in day["warnings"]))

    def test_missing_activity_details_does_not_claim_optimization(self) -> None:
        itinerary, result = optimize_itinerary(
            [{"date": "2027-05-01", "activities": ["Suggested activity"]}]
        )

        self.assertEqual(itinerary[0]["route"]["status"], "unavailable")
        self.assertEqual(result["status"], "unavailable")
        self.assertTrue(any("no coordinate-backed" in warning for warning in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
