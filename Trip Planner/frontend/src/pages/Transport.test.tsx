import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import TransportPage from "./Transport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

const flight = (airline: string, price: number) => ({
  mode: "flight",
  provider: "Amadeus Self-Service Test API",
  origin: "Tokyo",
  destination: "Kyoto",
  departure: "2027-05-01T10:00:00",
  arrival: "2027-05-01T12:00:00",
  duration: "PT2H",
  duration_seconds: 7200,
  price,
  currency: "INR",
  stops: 0,
  availability_status: "test_offer",
  data_status: "cached_test_provider_data",
  source_url: "https://test.api.amadeus.com/v2/shopping/flight-offers",
  retrieved_at: "2027-04-01T12:00:00+00:00",
  cache_status: "provider_data",
  warnings: ["Test data; availability is not guaranteed."],
  airline,
  flight_numbers: ["AB123"],
  traveller_count_included: 1,
});

const externalTrain = {
  mode: "train",
  provider: "Official railway search (external)",
  origin: "Tokyo",
  destination: "Kyoto",
  departure: "2027-05-01",
  price: null,
  currency: null,
  availability_status: "external_search",
  data_status: "external_search",
  source_url: "https://www.irctc.co.in/nget/train-search",
  external_url: "https://www.irctc.co.in/nget/train-search",
  warnings: ["No authorized schedule, fare, or availability provider is configured."],
};

const searchResponse = {
  origin: "Tokyo",
  destination: "Kyoto",
  departure_date: "2027-05-01",
  return_date: null,
  traveller_count: 1,
  currency: "INR",
  mode: "all",
  results: [flight("Express Air", 300), flight("Budget Air", 120), externalTrain],
  warnings: [],
};

const roadResponse = {
  mode: "road",
  provider: "OSRM public routing service",
  origin: "Tokyo",
  destination: "Kyoto",
  duration: "5h 10m",
  duration_seconds: 18600,
  distance: 455,
  distance_unit: "km",
  price: 250,
  currency: "INR",
  availability_status: "route_found",
  data_status: "user_estimate",
  warnings: ["Based on user-provided mileage and fuel-price assumptions."],
};

function mockTransportApi() {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/api/transport/providers")) {
      return Promise.resolve(response({
        providers: [
          {
            provider: "Amadeus Self-Service Test API",
            mode: "flight",
            configured: false,
            status: "unavailable",
            description: "Test offers require server-side credentials.",
          },
          {
            provider: "Official railway search",
            mode: "train",
            configured: false,
            status: "external_search",
            description: "No authorized timetable feed is configured.",
          },
        ],
      }));
    }
    if (url.endsWith("/api/trips")) {
      return Promise.resolve(response({
        trips: [{
          id: 11,
          title: "Spring trip",
          destination: "Kyoto",
          num_days: 3,
          num_travellers: 1,
          budget: "50000 INR",
          created_at: "",
          updated_at: "",
        }],
      }));
    }
    if (url.endsWith("/api/destinations/map-config")) {
      return Promise.resolve(response({
        url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attribution: "© OpenStreetMap contributors",
      }));
    }
    if (url.endsWith("/api/transport/search")) {
      return Promise.resolve(response(searchResponse));
    }
    if (url.endsWith("/api/transport/road-route")) {
      return Promise.resolve(response(roadResponse));
    }
    if (url.endsWith("/api/trips/11/transport-selection")) {
      return Promise.resolve(response({
        trip: {
          id: 11,
          title: "Spring trip",
          destination: "Kyoto",
          preferences: {},
        },
      }));
    }
    throw new Error(`Unexpected request: ${url} ${init?.method ?? "GET"}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("Transport page", () => {
  it("validates the route before making a transport search", async () => {
    const fetchMock = mockTransportApi();
    const user = userEvent.setup();
    render(<MemoryRouter><TransportPage /></MemoryRouter>);

    await user.type(screen.getByLabelText("Origin city"), "Tokyo");
    await user.type(screen.getByLabelText("Destination city"), "Tokyo");
    await user.click(screen.getByRole("button", { name: /Search transport/ }));

    expect(await screen.findByText("Origin and destination must be different.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/api/transport/search"),
      expect.anything(),
    );
  });

  it("sorts priced offers, filters modes, labels external data, and saves a selected cost", async () => {
    const fetchMock = mockTransportApi();
    const user = userEvent.setup();
    render(<MemoryRouter><TransportPage /></MemoryRouter>);

    await user.type(screen.getByLabelText("Origin city"), "Tokyo");
    await user.type(screen.getByLabelText("Destination city"), "Kyoto");
    await user.click(screen.getByRole("button", { name: /Search transport/ }));

    const cheapest = await screen.findByRole("heading", { name: "Budget Air" });
    const expensive = screen.getByRole("heading", { name: "Express Air" });
    expect(
      cheapest.compareDocumentPosition(expensive) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.getAllByText("Test provider data").length).toBeGreaterThan(0);
    expect(screen.getByText("No schedules, fares, or availability retrieved.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open external search/ })).toHaveAttribute(
      "href",
      externalTrain.external_url,
    );

    await user.click(screen.getByRole("tab", { name: "Trains" }));
    expect(screen.queryByRole("heading", { name: "Budget Air" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Trains" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "All modes" }));

    const flightCard = screen.getByRole("heading", { name: "Budget Air" }).closest("article");
    expect(flightCard).not.toBeNull();
    await user.click(within(flightCard as HTMLElement).getByRole("button", { name: "Select for trip budget" }));
    await user.selectOptions(screen.getByLabelText("Saved trip"), "11");
    await user.click(screen.getByRole("button", { name: "Apply selected cost" }));

    expect(await screen.findByText("Selected transport cost added to the trip budget.")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/trips/11/transport-selection",
      expect.objectContaining({ method: "POST" }),
    );
    const selectionCall = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/api/trips/11/transport-selection"));
    expect(JSON.parse(String(selectionCall?.[1]?.body)).result.airline).toBe("Budget Air");
  });
});
