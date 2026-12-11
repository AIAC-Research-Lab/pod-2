import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { api, ApiError } from "../api";
import PhotoCredit from "../components/PhotoCredit";
import HomePage from "./Home";
import MyTripsPage from "./MyTrips";
import type { HomeData, Photo, TripSummary } from "../types";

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

const licensedPhoto: Photo = {
  title: "File:Kyoto street.jpg",
  thumbnail_url: "https://upload.wikimedia.org/kyoto-thumb.jpg",
  image_url: "https://upload.wikimedia.org/kyoto.jpg",
  source_page_url: "https://commons.wikimedia.org/wiki/File:Kyoto_street.jpg",
  author: "A. Photographer",
  license: "CC BY-SA 4.0",
  license_url: "https://creativecommons.org/licenses/by-sa/4.0/",
  attribution: "A. Photographer / Wikimedia Commons",
};

const homeData: HomeData = {
  recent_trips: [
    {
      id: 11,
      title: "Spring in Kyoto",
      destination: "Kyoto, Japan",
      num_days: 4,
      num_travellers: 2,
      start_date: "2027-04-04",
      end_date: "2027-04-07",
      budget: "50000 JPY",
      created_at: "",
      updated_at: "",
    },
  ],
  popular_destinations: [
    {
      destination: "Kyoto, Japan",
      basis: "saved_trips",
      saved_trip_count: 2,
      photo: licensedPhoto,
      photo_status: "found",
    },
  ],
};

describe("React travel pages", () => {
  it("loads saved trips and sourced destination inspiration on the homepage", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/home/destinations/search")) {
        return Promise.resolve(response({
          query: "Kyoto",
          status: "found",
          locations: [{
            place_id: "node/1",
            display_name: "Kyoto, Japan",
            latitude: 35.01,
            longitude: 135.76,
            source: "OpenStreetMap Nominatim",
          }],
        }));
      }
      return Promise.resolve(response(homeData));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<MemoryRouter><HomePage /></MemoryRouter>);

    expect(await screen.findByText("Spring in Kyoto")).toBeInTheDocument();
    expect(screen.getAllByText(/A\. Photographer/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/CC BY-SA 4\.0/).length).toBeGreaterThan(0);
    const destinationInput = screen.getByLabelText("Going to");
    await user.click(screen.getByRole("button", { name: "Use destination" }));
    expect(destinationInput).toHaveValue("Kyoto, Japan");
    await user.click(screen.getByRole("button", { name: /Search destination/ }));
    expect(await screen.findByRole("button", { name: "Kyoto, Japan" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/home/destinations/search"),
      expect.objectContaining({}),
    );
  });

  it("shows a recent trip in the React trip library", async () => {
    const trips: TripSummary[] = homeData.recent_trips;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({ trips })));

    render(<MemoryRouter><MyTripsPage /></MemoryRouter>);

    expect(await screen.findByRole("heading", { name: "My trips" })).toBeInTheDocument();
    expect(await screen.findByText("Spring in Kyoto")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open trip/ })).toHaveAttribute("href", "/itinerary/11");
  });

  it("retains photo license attribution and file-page source", () => {
    render(<PhotoCredit photo={licensedPhoto} />);

    expect(screen.getAllByText(/A\. Photographer/).length).toBeGreaterThan(0);
    expect(screen.getByText("A. Photographer / Wikimedia Commons")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Source and reuse terms" })).toHaveAttribute(
      "href",
      licensedPhoto.source_page_url,
    );
    expect(screen.getByRole("link", { name: "CC BY-SA 4.0" })).toHaveAttribute(
      "href",
      licensedPhoto.license_url,
    );
  });

  it("surfaces structured API errors instead of hiding provider failures", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({
      error: { code: "overpass_capacity", message: "The public instance is busy." },
    }, 503)));

    await expect(api.home()).rejects.toEqual(
      expect.objectContaining<ApiError>({
        name: "ApiError",
        message: "The public instance is busy.",
        code: "overpass_capacity",
        status: 503,
      }),
    );
  });
});
