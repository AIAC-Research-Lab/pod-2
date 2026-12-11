import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import type {
  AccommodationProperty,
  AccommodationSearchResponse,
  Photo,
} from "../types";
import StaysPage from "./Stays";

vi.mock("react-leaflet", async () => {
  const React = await import("react");
  const Container = ({ children }: { children?: ReactNode }) =>
    React.createElement("div", { "data-testid": "map" }, children);
  return {
    MapContainer: Container,
    Popup: Container,
    TileLayer: ({ url, attribution }: { url: string; attribution: string }) =>
      React.createElement("div", {
        "data-testid": "tile-layer",
        "data-url": url,
        "data-attribution": attribution,
      }),
    Marker: ({
      children,
      eventHandlers,
      position,
    }: {
      children?: ReactNode;
      eventHandlers?: { click?: () => void };
      position: [number, number];
    }) =>
      React.createElement(
        "div",
        {
          role: "button",
          tabIndex: 0,
          "data-testid": "map-marker",
          "aria-label": `${eventHandlers?.click ? "Select property marker" : "Select destination marker"} ${position[0]}`,
          onClick: eventHandlers?.click,
        },
        children,
      ),
    useMap: () => ({ fitBounds: () => undefined }),
  };
});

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

const photo: Photo = {
  title: "File:Kyoto Inn.jpg",
  thumbnail_url: "https://upload.wikimedia.org/kyoto-inn-thumb.jpg",
  image_url: "https://upload.wikimedia.org/kyoto-inn.jpg",
  source_page_url: "https://commons.wikimedia.org/wiki/File:Kyoto_Inn.jpg",
  author: "A. Photographer",
  license: "CC BY 4.0",
  license_url: "https://creativecommons.org/licenses/by/4.0/",
  attribution: "A. Photographer / Wikimedia Commons",
};

const property: AccommodationProperty = {
  property_id: "node/77",
  name: "Kyoto Inn",
  property_type: "hotel",
  latitude: 35.01,
  longitude: 135.76,
  distance_km: 0.4,
  address: "Market Street, Kyoto",
  locality: "Central",
  website: "https://inn.example/",
  phone: "+81 123",
  amenities: ["Wi-Fi", "Parking"],
  source: "OpenStreetMap mapped data",
  source_url: "https://www.openstreetmap.org/node/77",
  provider: "Overpass API",
  retrieved_at: "2026-12-11T12:00:00+00:00",
  cache_status: "provider_data",
  photo,
  photo_status: "property_specific",
};

const resort: AccommodationProperty = {
  ...property,
  property_id: "way/123",
  name: "East Kyoto Resort",
  property_type: "resort",
  latitude: 35.02,
  longitude: 135.77,
  distance_km: 2,
  locality: "East",
  amenities: ["Pool"],
  website: undefined,
  photo: null,
  photo_status: "illustrative",
};

const searchResult: AccommodationSearchResponse = {
  status: "found",
  destination: {
    place_id: "node/1",
    name: "Kyoto",
    display_name: "Kyoto, Japan",
    latitude: 35.01,
    longitude: 135.76,
    source: "OpenStreetMap Nominatim",
  },
  properties: [property, resort],
  count: 2,
  property_types: ["hotel", "resort"],
  radius_m: 5000,
  provider: "Overpass API",
  source: "OpenStreetMap",
  retrieved_at: "2026-12-11T12:00:00+00:00",
  cache_status: "provider_data",
  illustrative_photos: [],
  photo_status: "found",
  price_status: "unavailable",
  availability_status: "unavailable",
  message: "Price and room availability unavailable – visit property website to check.",
  warnings: [],
};

function mockStaysApi() {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === "/api/stays/providers") {
      return Promise.resolve(response({
        providers: [{
          provider: "OpenStreetMap Overpass API",
          role: "Mapped property details",
          status: "available",
          source_url: "https://overpass-api.de/",
          cache_ttl_seconds: 900,
          notes: "Only mapped information.",
        }],
        price_status: "unavailable",
        availability_status: "unavailable",
      }));
    }
    if (url === "/api/destinations/map-config") {
      return Promise.resolve(response({
        url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attribution: "© OpenStreetMap contributors",
      }));
    }
    if (url.startsWith("/api/stays/search?")) {
      return Promise.resolve(response(searchResult));
    }
    if (url === "/api/stays/node%2F77") {
      return Promise.resolve(response(property));
    }
    if (url === "/api/trips") {
      return Promise.resolve(response({
        trips: [{
          id: 4,
          title: "Kyoto weekend",
          destination: "Kyoto",
          num_days: 2,
          num_travellers: 2,
          created_at: "",
          updated_at: "",
        }],
      }));
    }
    if (url === "/api/trips/4/accommodation" && init?.method === "POST") {
      return Promise.resolve(response({
        trip: { id: 4, title: "Kyoto weekend" },
      }));
    }
    throw new Error(`Unexpected request: ${url} ${init?.method ?? "GET"}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("Accommodation discovery page", () => {
  it("validates guests and dates before searching", async () => {
    const fetchMock = mockStaysApi();
    const user = userEvent.setup();
    render(<MemoryRouter><StaysPage /></MemoryRouter>);

    await user.type(screen.getByLabelText("Destination"), "Kyoto");
    await user.clear(screen.getByLabelText("Guests"));
    await user.type(screen.getByLabelText("Guests"), "1");
    await user.clear(screen.getByLabelText("Rooms"));
    await user.type(screen.getByLabelText("Rooms"), "2");
    await user.click(screen.getByRole("button", { name: "Find stays" }));

    expect(await screen.findByText("Enter a valid room count no greater than the guest count.")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/api/stays/search?"),
      expect.anything(),
    );
  });

  it("filters mapped properties, preserves photo attribution, selects a map marker, and saves to a trip", async () => {
    const fetchMock = mockStaysApi();
    const user = userEvent.setup();
    render(<MemoryRouter><StaysPage /></MemoryRouter>);

    await user.type(screen.getByLabelText("Destination"), "Kyoto");
    await user.click(screen.getByRole("button", { name: "Find stays" }));

    expect(await screen.findByRole("heading", { name: "Kyoto Inn" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "East Kyoto Resort" })).toBeInTheDocument();
    expect(screen.getAllByText("A. Photographer / Wikimedia Commons").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: "Source and reuse terms" })[0]).toHaveAttribute(
      "href",
      photo.source_page_url,
    );
    expect(screen.getByText(/no prices, ratings, or booking availability/)).toBeInTheDocument();

    await user.click(screen.getByRole("checkbox", { name: "Wi-Fi" }));
    expect(screen.queryByRole("heading", { name: "East Kyoto Resort" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Map" }));
    expect(await screen.findByTestId("tile-layer")).toHaveAttribute(
      "data-attribution",
      "© OpenStreetMap contributors",
    );
    const markers = screen.getAllByTestId("map-marker");
    expect(markers).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Select property marker 35.01" }));
    const details = await screen.findByRole("region", { name: "Selected property details" });
    expect(within(details).getByText("Phone: +81 123")).toBeInTheDocument();
    expect(within(details).getByText("A. Photographer / Wikimedia Commons")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "List" }));
    const card = screen.getByText("Kyoto Inn", { selector: "h3" }).closest("article");
    expect(card).not.toBeNull();
    await user.click(within(card as HTMLElement).getByRole("button", { name: "Save to trip" }));
    expect(await screen.findByRole("heading", { name: "Save Kyoto Inn" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save accommodation" }));
    expect(await screen.findByText("Kyoto Inn was saved to Kyoto weekend.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open saved trip" })).toHaveAttribute(
      "href",
      "/itinerary/4",
    );

    const saveRequest = fetchMock.mock.calls.find(([url]) =>
      String(url) === "/api/trips/4/accommodation",
    );
    expect(saveRequest?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(saveRequest?.[1]?.body))).toEqual(
      expect.objectContaining({
        property_id: "node/77",
        guests: 2,
        rooms: 1,
      }),
    );
  });
});
