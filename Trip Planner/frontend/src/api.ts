import type {
  Budget,
  ChatProposal,
  ChatTurn,
  DestinationLocation,
  HomeData,
  ItineraryDay,
  MapConfig,
  Photo,
  Place,
  AccommodationOption,
  AccommodationProperty,
  AccommodationProvider,
  AccommodationSearchResponse,
  AccommodationType,
  TransportProvider,
  TransportOption,
  TransportResult,
  TransportSearchMode,
  TransportSearchResponse,
  TripSummary,
  TripWorkspace,
} from "./types";

const API = "/api";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });
  if (response.status === 204) return undefined as T;

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const body = payload as { error?: { code?: string; message?: string } } | null;
    throw new ApiError(
      body?.error?.message ?? `Request failed with status ${response.status}.`,
      body?.error?.code ?? "request_failed",
      response.status,
    );
  }
  return payload as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  body: JSON.stringify(body),
});

export const api = {
  home: () => request<HomeData>("/home"),
  searchHome: (query: string) =>
    request<{ query: string; status: string; locations: DestinationLocation[] }>(
      `/home/destinations/search?${new URLSearchParams({ query })}`,
    ),
  searchDestination: (query: string) =>
    request<{ query: string; status: string; locations: DestinationLocation[] }>(
      `/destinations/search?${new URLSearchParams({ query })}`,
    ),
  discoverPlaces: (
    latitude: number,
    longitude: number,
    categories: string[],
    radius = 2500,
  ) => {
    const params = new URLSearchParams({
      latitude: String(latitude),
      longitude: String(longitude),
      radius_m: String(radius),
    });
    categories.forEach((category) => params.append("categories", category));
    return request<{ status: string; places: Place[]; count: number; retrieved_at?: string }>(
      `/destinations/places?${params}`,
    );
  },
  placeDetails: (placeId: string) =>
    request<Place>(`/destinations/places/${encodeURIComponent(placeId)}`),
  destinationPhotos: (query: string, limit = 6) =>
    request<{ status: string; photos: Photo[]; count: number }>(
      `/destinations/photos?${new URLSearchParams({ query, limit: String(limit) })}`,
    ),
  mapConfig: () => request<MapConfig>("/destinations/map-config"),
  trips: async () => (await request<{ trips: TripSummary[] }>("/trips")).trips,
  trip: (tripId: number) => request<TripWorkspace>(`/trips/${tripId}`),
  planTrip: (body: {
    origin: string;
    destination: string;
    start_date: string;
    end_date: string;
    num_travellers: number;
    budget_amount: number;
    currency: string;
    interests: string[];
    preferences?: Record<string, unknown>;
  }) => request<TripWorkspace>("/trips", json(body)),
  updateTrip: (tripId: number, body: Record<string, unknown>) =>
    request<TripWorkspace>(`/trips/${tripId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
    }),
  deleteTrip: (tripId: number) =>
    request<void>(`/trips/${tripId}`, { method: "DELETE" }),
  itinerary: (tripId: number) =>
    request<{ trip_id: number; days: ItineraryDay[] }>(
      `/trips/${tripId}/itinerary`,
    ),
  replaceItinerary: (tripId: number, days: ItineraryDay[]) =>
    request<{ trip_id: number; days: ItineraryDay[] }>(
      `/trips/${tripId}/itinerary`,
      {
        method: "PUT",
        body: JSON.stringify({
          days: days.map((day) => ({
            day_number: day.day_number,
            date: day.date ?? null,
            theme: day.theme ?? null,
            items: day.items.map((item) => ({
              order_index: item.order_index,
              title: item.title,
              time_slot: item.time_slot ?? null,
              category: item.category ?? null,
              location: item.location ?? null,
              description: item.description ?? null,
              estimated_cost: item.estimated_cost ?? null,
              notes: item.notes ?? null,
              metadata: item.metadata ?? {},
            })),
          })),
        }),
      },
    ),
  addActivity: (tripId: number, dayNumber: number, activity: Omit<import("./types").Activity, "id">) =>
    request<{ item_id: number; trip_id: number; days: ItineraryDay[] }>(
      `/trips/${tripId}/itinerary/days/${dayNumber}/items`,
      json(activity),
    ),
  addPlace: (tripId: number, dayId: number, placeId: string, photo?: Photo) =>
    request<{ item_id: number; trip_id: number; days: ItineraryDay[] }>(
      `/trips/${tripId}/days/${dayId}/places`,
      json({ place_id: placeId, photo }),
    ),
  updateActivity: (itemId: number, body: Record<string, unknown>) =>
    request<void>(`/itinerary/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteActivity: (itemId: number) =>
    request<void>(`/itinerary/items/${itemId}`, { method: "DELETE" }),
  deleteDay: (dayId: number) =>
    request<void>(`/itinerary/days/${dayId}`, { method: "DELETE" }),
  budget: (tripId: number) => request<Budget>(`/trips/${tripId}/budget`),
  chat: (tripId: number, message: string, conversation_history: ChatTurn[]) =>
    request<ChatProposal>(
      `/trips/${tripId}/chat`,
      json({ message, conversation_history }),
    ),
  confirmReplan: (tripId: number, proposalId: string) =>
    request<TripWorkspace>(
      `/trips/${tripId}/replan`,
      json({ proposal_id: proposalId }),
    ),
  transport: (source: string, destination: string, travelDate: string, travellers: number, currency: string) =>
    request<{ route_found: boolean; message: string; options: TransportOption[] }>(
      `/transport/search?${new URLSearchParams({
        source,
        destination,
        travel_date: travelDate,
        traveller_count: String(travellers),
        currency,
      })}`,
    ),
  transportSearch: (body: {
    origin: string;
    destination: string;
    departure_date: string;
    return_date?: string;
    traveller_count: number;
    mode: TransportSearchMode;
    currency: string;
  }) => request<TransportSearchResponse>("/transport/search", json(body)),
  roadRoute: (body: {
    origin: string;
    destination: string;
    mileage_km_per_litre?: number;
    fuel_price_per_litre?: number;
    currency: string;
  }) => request<TransportResult>("/transport/road-route", json(body)),
  transportProviders: () =>
    request<{ providers: TransportProvider[] }>("/transport/providers"),
  saveTransportSelection: (tripId: number, result: TransportResult) =>
    request<TripWorkspace>(
      `/trips/${tripId}/transport-selection`,
      json({ result }),
    ),
  accommodation: (destination: string, nights: number, currency: string) =>
    request<{ hotels_found: boolean; message: string; options: AccommodationOption[] }>(
      `/accommodation/search?${new URLSearchParams({
        destination,
        nights: String(nights),
        currency,
      })}`,
    ),
  staysSearch: (body: {
    destination: string;
    check_in: string;
    check_out: string;
    guests: number;
    rooms: number;
    property_types?: AccommodationType[];
    radius_m?: number;
  }) => {
    const params = new URLSearchParams({
      destination: body.destination,
      check_in: body.check_in,
      check_out: body.check_out,
      guests: String(body.guests),
      rooms: String(body.rooms),
      radius_m: String(body.radius_m ?? 5000),
    });
    body.property_types?.forEach((type) => params.append("property_types", type));
    return request<AccommodationSearchResponse>(`/stays/search?${params}`);
  },
  stayDetails: (propertyId: string) =>
    request<AccommodationProperty>(`/stays/${encodeURIComponent(propertyId)}`),
  stayProviders: () =>
    request<{ providers: AccommodationProvider[]; price_status: string; availability_status: string }>(
      "/stays/providers",
    ),
  saveAccommodation: (
    tripId: number,
    selection: {
      property_id: string;
      check_in: string;
      check_out: string;
      guests: number;
      rooms: number;
    },
  ) => request<TripWorkspace>(`/trips/${tripId}/accommodation`, json(selection)),
  weather: (city: string, date: string) =>
    request<Record<string, unknown>>(
      `/weather?${new URLSearchParams({ city, date })}`,
    ),
};
