"""Run one real Groq-backed trip request with local simulated travel providers."""

import sys
from datetime import date, timedelta

from ai_agent.workflow import build_travel_planner_graph

REQUEST = (
    "Plan a trip departing from Bengaluru to Goa from 2026-12-20 to 2026-12-23 "
    "for 2 travellers. The budget is 20000 INR. Interests: beaches, sightseeing, "
    "and local food."
)
START_DATE = date(2026, 12, 20)
END_DATE = date(2026, 12, 23)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    graph = build_travel_planner_graph()
    result = graph.invoke({"user_request": REQUEST})

    print("Request status:", result.get("status"))
    print("Message:", result.get("message"))
    print("\nExtracted trip details:")
    print(result.get("updated_trip_context"))

    itinerary = result.get("itinerary") or []
    actual_dates = [day.get("date") for day in itinerary]
    expected_dates = [
        (START_DATE + timedelta(days=offset)).isoformat()
        for offset in range((END_DATE - START_DATE).days + 1)
    ]

    print("\nGroq-generated itinerary suggestions:")
    for day in itinerary:
        print(f"{day['date']}:")
        for activity in day.get("activities", []):
            print(f"  - {activity}")

    print("\nDate coverage:")
    print("Expected:", expected_dates)
    print("Returned:", actual_dates)
    print("All requested dates covered:", actual_dates == expected_dates)

    print("\nTravel provider information (local simulated providers only):")
    travel_data = result.get("travel_data", {})
    for category, label in (
        ("transport", "Transport"),
        ("lodging", "Accommodation"),
        ("weather", "Weather"),
    ):
        provider_result = travel_data.get(category)
        print(f"{label}:")
        if provider_result is None:
            print("  Unavailable")
            continue
        print(f"  Source: {'SIMULATED' if provider_result.get('simulated') else 'unknown'}")
        print(f"  Summary: {provider_result.get('summary', 'No summary returned.')}")
        if provider_result.get("estimated_cost") is not None:
            print(
                "  Provider estimate: "
                f"{provider_result['estimated_cost']} "
                f"{provider_result.get('currency') or ''}"
            )

    print("\nEstimated trip costs (based on simulated provider results):")
    print(result.get("cost_estimate"))

    print("\nWarnings:")
    warnings = result.get("warnings") or []
    if warnings:
        for warning in warnings:
            print(f"  - {warning}")
    else:
        print("  None")

    print("\nErrors:")
    print(result.get("error") or "None")
    if result.get("validation_errors"):
        for error in result["validation_errors"]:
            print(f"  - {error}")

    return 0 if result.get("status") == "complete" and actual_dates == expected_dates else 1


if __name__ == "__main__":
    raise SystemExit(main())
