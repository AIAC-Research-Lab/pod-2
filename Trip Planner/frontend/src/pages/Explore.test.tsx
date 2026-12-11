import type { ReactNode } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import MapView from "../components/MapView";
import ExplorePage from "./Explore";
import type {
  DestinationLocation,
  MapConfig,
  Photo,
  Place,
  TripSummary,
  TripWorkspace,
} from "../types";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: ReactNode }) => (
    <div data-testid="map">{children}</div>
  ),
  Marker: ({
    children,
    eventHandlers,
    position,
  }: {
    children: ReactNode;
    eventHandlers?: { click?: () => void };
    position: [number, number];
  }) => (
    <div data-testid="map-marker">
      <button
        type="button"
        aria-label={`Select mapped marker ${position.join(",")}`}
        onClick={() => eventHandlers?.click?.()}
      >
        Select marker
      </button>
      {children}
    </div>
  ),
  Popup: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  TileLayer: ({ url, attribution }: { url: string; attribution: string }) => (
    <div data-testid="tile-layer" data-url={url} data-attribution={attribution} />
  ),
  useMap: () => ({ fitBounds: () => undefined }),
}));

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

const center: DestinationLocation = {
  place_id: "relation/1",
  name: "Kyoto",
  display_name: "Kyoto, Japan",
  latitude: 35.01,
  longitude: 135.76,
  source: "OpenStreetMap Nominatim",
};

const mappedPlace: Place = {
  place_id: "node/42",
  name: "Nishiki Market",
  category: "Restaurants",
  latitude: 35.005,
  longitude: 135.766,
  address: "Nakagyo Ward",
  description: "Mapped market with local food stalls.",
  website: "https://example.test/market",
  opening_hours: "10:00-17:00",
  source: "OpenStreetMap mapped data",
  source_url: "https://www.openstreetmap.org/node/42",
  provider: "OpenStreetMap Overpass",
  retrieved_at: "2027-04-01T10:00:00+00:00",
  cache_status: "provider_data",
};

const photo: Photo = {
  title: "File:Nishiki.jpg",
  thumbnail_url: "https://upload.wikimedia.org/nishiki.jpg",
  image_url: "https://upload.wikimedia.org/nishiki-full.jpg",
  source_page_url: "https://commons.wikimedia.org/wiki/File:Nishiki.jpg",
  author: "A. Photographer",
  license: "CC BY-SA 4.0",
  license_url: "https://creativecommons.org/licenses/by-sa/4.0/",
  attribution: "A. Photographer / Wikimedia Commons",
  source: "Wikimedia Commons",
  retrieved_at: "2027-04-01T10:00:00+00:00",
};

const mapConfig: MapConfig = {
  url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
};

const tripSummary: TripSummary = {
  id: 5,
  title: "Kyoto weekend",
  destination: "Kyoto",
  num_days: 2,
  num_travellers: 2,
  start_date: "2027-05-01",
  end_date: "2027-05-02",
  created_at: "",
  updated_at: "",
};

const tripWorkspace: TripWorkspace = {
  trip: {
    ...tripSummary,
    origin: "Tokyo",
    interests: [],
    preferences: {},
    days: [{
      id: 701,
      day_number: 1,
      date: "2027-05-01",
      items: [],
    }],
  },
  thread_id: "trip-5",
};

describe("destination map and discovery", () => {
  it("renders OSM tiles and calls the selected place callback from its marker", async () => {
    const user = userEvent.setup();
    const onSelectPlace = vi.fn();
    const onAddPlace = vi.fn();

    render(
      <MapView
        center={center}
        places={[mappedPlace]}
        config={mapConfig}
        onSelectPlace={onSelectPlace}
        onAddPlace={onAddPlace}
      />,
    );

    expect(screen.getByTestId("map")).toBeInTheDocument();
    expect(screen.getAllByTestId("map-marker")).toHaveLength(2);
    expect(screen.getByTestId("tile-layer")).toHaveAttribute("data-url", mapConfig.url);
    expect(screen.getByTestId("tile-layer")).toHaveAttribute(
      "data-attribution",
      mapConfig.attribution,
    );
    await user.click(screen.getByRole("button", { name: /Select mapped marker 35.005/ }));
    expect(onSelectPlace).toHaveBeenCalledWith(mappedPlace);
    await user.click(screen.getByRole("button", { name: "Add to a trip" }));
    expect(onAddPlace).toHaveBeenCalledWith(mappedPlace);
  });

  it("filters provider categories, loads licensed photos, selects markers, and saves places by day ID", async () => {
    let placeAdded = false;
    const updatedWorkspace: TripWorkspace = {
      ...tripWorkspace,
      trip: {
        ...tripWorkspace.trip,
        days: [{
          ...tripWorkspace.trip.days[0],
          items: [{
            id: 900,
            day_id: 701,
            order_index: 1,
            title: mappedPlace.name,
            category: mappedPlace.category,
            location: mappedPlace.address,
            metadata: {
              place_id: mappedPlace.place_id,
              latitude: mappedPlace.latitude,
              longitude: mappedPlace.longitude,
              source_url: mappedPlace.source_url,
              photo,
            },
          }],
        }],
      },
    };
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        const url = String(input);
        if (url === "/api/destinations/map-config") return response(mapConfig);
        if (url.startsWith("/api/destinations/search?")) {
          return response({ status: "found", locations: [center] });
        }
        if (url.startsWith("/api/destinations/places?")) {
          return response({ status: "found", count: 1, places: [mappedPlace] });
        }
        if (url.startsWith("/api/destinations/photos?")) {
          return response({ status: "found", count: 1, photos: [photo] });
        }
        if (url === "/api/destinations/places/node%2F42") return response(mappedPlace);
        if (url === "/api/trips") return response({ trips: [tripSummary] });
        if (url === "/api/trips/5") {
          return response(placeAdded ? updatedWorkspace : tripWorkspace);
        }
        if (url === "/api/trips/5/days/701/places" && init?.method === "POST") {
          placeAdded = true;
          return response({ item_id: 900, trip_id: 5, days: updatedWorkspace.trip.days }, 201);
        }
        return response({ error: { code: "not_found", message: "Not found." } }, 404);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<MemoryRouter><ExplorePage /></MemoryRouter>);

    await user.type(screen.getByRole("textbox", { name: "City or destination" }), "Kyoto");
    await user.click(screen.getByRole("button", { name: "Search destination" }));
    expect(await screen.findByRole("combobox", { name: "Matching locations" })).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Cafes" }));
    await user.click(screen.getByRole("button", { name: "Discover mapped places" }));

    expect(await screen.findAllByText("Nishiki Market")).toHaveLength(3);
    const discoveryRequest = fetchMock.mock.calls.find(([input]) =>
      String(input).startsWith("/api/destinations/places?"),
    );
    expect(discoveryRequest).toBeDefined();
    const query = new URL(String(discoveryRequest?.[0]), "http://localhost").searchParams;
    expect(query.getAll("categories")).toContain("Restaurants");
    expect(query.getAll("categories")).not.toContain("Cafes");

    await user.click(screen.getByRole("button", { name: /Select mapped marker 35.005/ }));
    const details = await screen.findByRole("complementary");
    expect(within(details).getByText("Mapped market with local food stalls.")).toBeInTheDocument();
    expect(within(details).getByText(/35\.00500, 135\.76600/)).toBeInTheDocument();
    await user.click(within(details).getByRole("button", { name: "Find licensed photo" }));
    expect(await within(details).findByRole("link", { name: "CC BY-SA 4.0" })).toHaveAttribute(
      "href",
      photo.license_url,
    );

    await user.click(within(details).getByRole("button", { name: "Add to a trip" }));
    expect(await screen.findByRole("heading", { name: "Add Nishiki Market to a trip" })).toBeInTheDocument();
    expect(screen.getByLabelText("Itinerary day")).toHaveValue("701");
    await user.click(screen.getByRole("button", { name: "Add place to itinerary" }));
    expect(await screen.findByText(/Nishiki Market was added to Day 1/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View updated itinerary" })).toHaveAttribute(
      "href",
      "/itinerary/5",
    );

    const addRequest = fetchMock.mock.calls.find(([input]) =>
      String(input) === "/api/trips/5/days/701/places",
    );
    expect(addRequest?.[1]?.method).toBe("POST");
    const body = JSON.parse(String(addRequest?.[1]?.body)) as {
      place_id: string;
      photo: Photo;
    };
    expect(body.place_id).toBe(mappedPlace.place_id);
    expect(body.photo.attribution).toBe(photo.attribution);
    expect(placeAdded).toBe(true);
  });
});
