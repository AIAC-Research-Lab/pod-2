import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import ItineraryPage from "./Itinerary";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function response(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => payload,
  } as Response;
}

describe("Saved itinerary accommodation", () => {
  it("shows persisted mapped details, source, image attribution, and availability limits", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/trips/4") {
        return Promise.resolve(response({
          trip: {
            id: 4,
            title: "Kyoto weekend",
            destination: "Kyoto",
            origin: "Tokyo",
            start_date: "2026-12-18",
            end_date: "2026-12-19",
            num_days: 2,
            num_travellers: 2,
            budget: null,
            interests: [],
            summary: null,
            created_at: "",
            updated_at: "",
            days: [],
            preferences: {
              selected_accommodation: {
                property_id: "node/77",
                name: "Mapped Kyoto Inn",
                property_type: "hotel",
                latitude: 35.01,
                longitude: 135.76,
                address: "Market Street, Kyoto",
                locality: "Kyoto",
                website: "https://inn.example/",
                amenities: ["Wi-Fi"],
                provider: "Overpass API",
                source: "OpenStreetMap mapped data",
                source_url: "https://www.openstreetmap.org/node/77",
                retrieved_at: "2026-12-11T12:00:00+00:00",
                cache_status: "provider_data",
                check_in: "2026-12-18",
                check_out: "2026-12-20",
                guests: 2,
                rooms: 1,
                saved_at: "2026-12-11T12:00:00+00:00",
                photo: {
                  title: "File:Mapped Kyoto Inn.jpg",
                  thumbnail_url: "https://upload.wikimedia.org/inn-thumb.jpg",
                  source_page_url: "https://commons.wikimedia.org/wiki/File:Mapped_Kyoto_Inn.jpg",
                  author: "A. Photographer",
                  license: "CC BY 4.0",
                  license_url: "https://creativecommons.org/licenses/by/4.0/",
                  attribution: "A. Photographer / Wikimedia Commons",
                },
              },
            },
          },
          thread_id: "trip-4",
          agent_state: null,
          agent_context: null,
        }));
      }
      if (url === "/api/destinations/map-config") {
        return Promise.resolve(response({
          url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
          attribution: "© OpenStreetMap contributors",
        }));
      }
      if (url.startsWith("/api/destinations/photos?")) {
        return Promise.resolve(response({ status: "not_found", photos: [] }));
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/itinerary/4"]}>
        <Routes>
          <Route path="/itinerary/:tripId" element={<ItineraryPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Mapped Kyoto Inn" })).toBeInTheDocument();
    expect(screen.getByText("Market Street, Kyoto")).toBeInTheDocument();
    expect(screen.getByText(/2026-12-18 → 2026-12-20 · 2 guests · 1 room/)).toBeInTheDocument();
    expect(screen.getByText("Mapped amenities: Wi-Fi")).toBeInTheDocument();
    expect(screen.getByText(/Price and room availability unavailable/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Property website" })).toHaveAttribute(
      "href",
      "https://inn.example/",
    );
    expect(screen.getByRole("link", { name: "OpenStreetMap record" })).toHaveAttribute(
      "href",
      "https://www.openstreetmap.org/node/77",
    );
    expect(screen.getByText("A. Photographer / Wikimedia Commons")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "CC BY 4.0" })).toHaveAttribute(
      "href",
      "https://creativecommons.org/licenses/by/4.0/",
    );
  });

  it("shows itinerary dayparts, route quality, and honest budget status", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/trips/4") {
        return Promise.resolve(response({
          trip: {
            id: 4,
            title: "Kyoto weekend",
            destination: "Kyoto",
            origin: "Osaka",
            start_date: "2027-05-01",
            end_date: "2027-05-01",
            num_days: 1,
            num_travellers: 2,
            interests: ["culture"],
            preferences: {},
            created_at: "",
            updated_at: "",
            days: [{
              id: 1,
              day_number: 1,
              date: "2027-05-01",
              items: [
                {
                  id: 1,
                  order_index: 1,
                  title: "Kyoto Museum",
                  time_slot: "morning",
                  category: "Museum",
                  metadata: {
                    place_id: "node/44",
                    activity_status: "mapped_place",
                    source: "OpenStreetMap",
                    source_url: "https://www.openstreetmap.org/node/44",
                  },
                },
                { id: 2, order_index: 2, title: "Evening walk", time_slot: "evening", category: "Walk" },
              ],
            }],
          },
          thread_id: "trip-4",
          agent_state: {
            cost_estimate: {
              total_amount: null,
              subtotal_amount: 300,
              currency: "JPY",
              missing_categories: ["food", "local_travel"],
              within_budget: null,
            },
            optimization: {
              status: "approximate",
              routes_by_date: {
                "2027-05-01": {
                  status: "approximate_straight_line",
                  distance_km: 4.2,
                  warnings: ["Distance is approximate; travel time is unavailable."],
                },
              },
            },
            warnings: ["Opening hours are unverified."],
          },
          agent_context: {},
        }));
      }
      if (url === "/api/destinations/map-config") {
        return Promise.resolve(response({
          url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
          attribution: "© OpenStreetMap contributors",
        }));
      }
      if (url.startsWith("/api/destinations/photos?")) {
        const query = new URL(url, "http://localhost").searchParams.get("query");
        if (query === "Kyoto Museum") {
          return Promise.resolve(response({
            status: "found",
            photos: [{
              title: "File:Kyoto Museum exterior.jpg",
              thumbnail_url: "https://upload.wikimedia.org/kyoto-museum.jpg",
              source_page_url: "https://commons.wikimedia.org/wiki/File:Kyoto_Museum_exterior.jpg",
              author: "A. Photographer",
              license: "CC BY 4.0",
              license_url: "https://creativecommons.org/licenses/by/4.0/",
              attribution: "A. Photographer / Wikimedia Commons",
            }],
          }));
        }
        return Promise.resolve(response({ status: "not_found", photos: [] }));
      }
      throw new Error(`Unexpected request: ${url}`);
    }));

    render(
      <MemoryRouter initialEntries={["/itinerary/4"]}>
        <Routes>
          <Route path="/itinerary/:tripId" element={<ItineraryPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Kyoto" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "morning" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "evening" })).toBeInTheDocument();
    expect(screen.getByText(/Route · approximate straight line/)).toBeInTheDocument();
    expect(screen.getByText("4.2 km")).toBeInTheDocument();
    expect(screen.getByText(/Budget feasibility is unverified · missing: food, local_travel/)).toBeInTheDocument();
    expect(screen.getByText("Opening hours are unverified.")).toBeInTheDocument();
    expect(await screen.findByText("A. Photographer / Wikimedia Commons")).toBeInTheDocument();
    expect(screen.getByText(/Photograph matched to the mapped place name/)).toBeInTheDocument();
  });
});
