"""Standalone V1 demonstration of the AI Travel Planner Agent backend.

Uses an isolated temporary SQLite database and clearly labeled sample data.
Run from the repository root with:
    python3 -m scripts.demo_backend
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from backend import (
    ItineraryDayInput,
    ItineraryItemInput,
    create_saved_trip,
    delete_saved_trip,
    get_schema_version,
    get_trip_workspace,
    initialize_backend,
    load_trip_progress,
    replace_trip_itinerary,
    save_agent_state,
    save_trip_progress,
    trip_create_from_dict,
)


def main() -> None:
    """Run the 10-step end-to-end backend V1 demonstration."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        demo_db = Path(tmp_dir) / "demo_v1_travel_planner.db"

        # 1. Initialize the backend
        resolved = initialize_backend(demo_db)
        version = get_schema_version(demo_db)
        print(f"[1] Initialized isolated demo DB at {resolved} (schema v{version})")

        # 2. Submit a sample trip request (dictionary -> validated dataclass)
        trip_input = trip_create_from_dict(
            {
                "title": "[SAMPLE DATA] Autumn in Kyoto",
                "origin": "Tokyo",
                "destination": "Kyoto",
                "start_date": "2026-11-10",
                "end_date": "2026-11-11",
                "num_days": 2,
                "num_travellers": 2,
                "budget": "medium",
                "interests": ["temples", "food"],
                "preferences": {"pace": "relaxed"},
                "summary": "[SAMPLE DATA] 2-day Kyoto trip for 2 travellers.",
            }
        )
        print("[2] Validated sample trip request.")

        # 3. Create a saved trip
        trip_id = create_saved_trip(trip_input, db_path=demo_db)
        print(f"[3] Created saved trip id={trip_id}")

        # 4. Save a generated sample itinerary
        replace_trip_itinerary(
            trip_id,
            [
                ItineraryDayInput(
                    day_number=1,
                    date="2026-11-10",
                    theme="[SAMPLE DATA] Eastern Kyoto",
                    items=[
                        ItineraryItemInput(
                            order_index=1,
                            time_slot="09:00",
                            title="[SAMPLE DATA] Fushimi Inari Taisha",
                            category="sightseeing",
                            estimated_cost=0.0,
                        )
                    ],
                ),
                ItineraryDayInput(
                    day_number=2,
                    date="2026-11-11",
                    theme="[SAMPLE DATA] Arashiyama",
                    items=[
                        ItineraryItemInput(
                            order_index=1,
                            time_slot="10:00",
                            title="[SAMPLE DATA] Bamboo Grove",
                            category="sightseeing",
                            estimated_cost=0.0,
                        )
                    ],
                ),
            ],
            db_path=demo_db,
        )
        print("[4] Saved initial 2-day sample itinerary.")

        # 5. Retrieve the trip workspace
        workspace = get_trip_workspace(trip_id, db_path=demo_db)
        assert workspace is not None
        print(
            f"[5] Retrieved workspace: '{workspace.trip.title}' "
            f"({workspace.trip.num_travellers} travellers, {len(workspace.trip.days)} days)"
        )

        # 6. Save initial agent state
        thread_id = "demo-v1-thread"
        save_agent_state(
            trip_id,
            thread_id,
            {"sample": True, "messages": [{"role": "assistant", "content": "[SAMPLE DATA] Initial plan ready."}]},
            db_path=demo_db,
        )
        print(f"[6] Saved initial agent state for thread '{thread_id}'.")

        # 7. Simulate a revised itinerary
        revised_days = [
            ItineraryDayInput(
                day_number=1,
                date="2026-11-10",
                theme="[SAMPLE DATA] Eastern Kyoto (Revised)",
                items=[
                    ItineraryItemInput(
                        order_index=1,
                        time_slot="08:30",
                        title="[SAMPLE DATA] Fushimi Inari Early Walk",
                        category="sightseeing",
                        estimated_cost=0.0,
                    ),
                    ItineraryItemInput(
                        order_index=2,
                        time_slot="12:30",
                        title="[SAMPLE DATA] Nishiki Market Lunch",
                        category="food",
                        estimated_cost=25.0,
                    ),
                ],
            )
        ]
        revised_state = {
            "sample": True,
            "messages": [
                {"role": "assistant", "content": "[SAMPLE DATA] Initial plan ready."},
                {"role": "user", "content": "[SAMPLE DATA] Add Nishiki Market lunch."},
            ],
        }
        print("[7] Prepared revised itinerary and updated agent state.")

        # 8. Atomically save the revised itinerary and state
        save_trip_progress(
            trip_id,
            days=revised_days,
            thread_id=thread_id,
            state=revised_state,
            summary="[SAMPLE DATA] Revised 2-day Kyoto plan.",
            db_path=demo_db,
        )
        print("[8] Atomically saved revised itinerary and agent state.")

        # 9. Retrieve the revised trip
        revised_workspace = load_trip_progress(trip_id, thread_id=thread_id, db_path=demo_db)
        assert revised_workspace is not None and revised_workspace.agent_state is not None
        print(
            f"[9] Retrieved revised trip: {len(revised_workspace.trip.days[0]['items'])} Day-1 items, "
            f"{len(revised_workspace.agent_state['messages'])} state messages."
        )

        # 10. Delete the sample trip
        deleted = delete_saved_trip(trip_id, db_path=demo_db)
        print(f"[10] Deleted sample trip id={trip_id}: {deleted}")


if __name__ == "__main__":
    main()
