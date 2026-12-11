export interface Photo {
  image_url?: string;
  thumbnail_url: string;
  title: string;
  author?: string;
  license?: string;
  license_url?: string;
  attribution?: string;
  source_page_url: string;
  source?: string;
  search_query?: string;
  retrieved_at?: string;
  cache_status?: string;
}

export interface DestinationLocation {
  place_id: string;
  name?: string;
  display_name: string;
  latitude: number;
  longitude: number;
  address?: string;
  source: string;
  source_url?: string;
  provider?: string;
  retrieved_at?: string;
  cache_status?: string;
}

export interface Place {
  place_id: string;
  name: string;
  category: string;
  latitude: number;
  longitude: number;
  address?: string;
  locality?: string;
  description?: string;
  website?: string;
  phone?: string;
  opening_hours?: string;
  source: string;
  source_url?: string;
  provider?: string;
  retrieved_at?: string;
  cache_status?: string;
}

export interface Activity {
  id?: number;
  day_id?: number;
  order_index: number;
  title: string;
  time_slot?: string | null;
  category?: string | null;
  location?: string | null;
  description?: string | null;
  estimated_cost?: number | null;
  notes?: string | null;
  metadata?: Record<string, unknown>;
}

export interface ItineraryDay {
  id?: number;
  day_number: number;
  date?: string | null;
  theme?: string | null;
  items: Activity[];
}

export interface Trip {
  id: number;
  title: string;
  destination: string;
  origin?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  num_days: number;
  num_travellers: number;
  budget?: string | null;
  interests: string[];
  preferences: Record<string, unknown>;
  summary?: string | null;
  created_at: string;
  updated_at: string;
  days: ItineraryDay[];
}

export interface AgentProviderResult {
  provider?: string;
  simulated?: boolean;
  summary?: string;
  estimated_cost?: number | null;
  currency?: string | null;
  forecast?: {
    available?: boolean;
    simulated?: boolean;
    date?: string;
    temperature_c?: number;
    condition?: string;
  };
}

export interface AgentRoute {
  status: string;
  provider?: string | null;
  distance_km?: number | null;
  duration_seconds?: number | null;
  source_url?: string | null;
  retrieved_at?: string | null;
  cache_status?: string | null;
  geometry?: {
    type: string;
    coordinates: number[][];
  } | null;
  warnings?: string[];
}

export interface AgentCostEstimate {
  total_amount?: number | null;
  subtotal_amount?: number | null;
  currency?: string | null;
  breakdown?: Record<string, number>;
  missing_categories?: string[];
  within_budget?: boolean | null;
  is_partial?: boolean;
  disclaimer?: string;
  is_simulated?: boolean;
}

export interface AgentOptimization {
  status?: string;
  routes_by_date?: Record<string, AgentRoute>;
  warnings?: string[];
}

export interface AgentDailyNote {
  weather_note?: string | null;
  warnings?: string[];
}

export interface AgentState {
  status?: string;
  message?: string;
  updated_trip_context?: Record<string, unknown>;
  travel_data?: Record<string, AgentProviderResult>;
  candidate_places?: Place[];
  candidate_status?: string;
  optimization?: AgentOptimization;
  daily_notes?: Record<string, AgentDailyNote>;
  cost_estimate?: AgentCostEstimate;
  warnings?: string[];
  messages?: ChatTurn[];
}

export interface TripSummary {
  id: number;
  title: string;
  destination: string;
  num_days: number;
  num_travellers: number;
  start_date?: string | null;
  end_date?: string | null;
  budget?: string | null;
  created_at: string;
  updated_at: string;
}

export interface TripWorkspace {
  trip: Trip;
  thread_id?: string | null;
  agent_state?: AgentState | null;
  agent_context?: Record<string, unknown> | null;
  agent_result?: Record<string, unknown> | null;
}

export interface TransportOption {
  mode: string;
  provider: string;
  route: string;
  travel_date: string;
  departure_time?: string;
  arrival_time?: string;
  duration?: string;
  price?: number;
  estimated_cost?: number;
  currency: string;
  is_simulated: boolean;
}

export type TransportMode = "flight" | "train" | "bus" | "road";
export type TransportSearchMode = "all" | TransportMode;

export interface TransportResult {
  mode: TransportMode;
  provider: string;
  origin: string;
  destination: string;
  departure?: string | null;
  arrival?: string | null;
  duration?: string | null;
  duration_seconds?: number | null;
  distance?: number | null;
  distance_unit?: string | null;
  price?: number | null;
  currency?: string | null;
  stops?: number | null;
  availability_status: string;
  data_status: string;
  source_url?: string | null;
  external_url?: string | null;
  retrieved_at?: string | null;
  cache_status?: string | null;
  warnings: string[];
  error_code?: string | null;
  airline?: string | null;
  airline_code?: string | null;
  flight_numbers?: string[] | null;
  route_geometry?: {
    type: string;
    coordinates: number[][];
  } | null;
  directions?: Array<{
    maneuver?: Record<string, unknown> | null;
    name?: string | null;
    distance_m?: number | null;
    duration_seconds?: number | null;
  }> | null;
  fuel_estimate?: {
    cost: number;
    currency: string;
    distance_km: number;
    vehicle_mileage_km_per_litre: number;
    fuel_price_per_litre: number;
    basis: string;
  } | null;
  traveller_count_included?: number;
}

export interface TransportSearchResponse {
  origin: string;
  destination: string;
  departure_date: string;
  return_date?: string | null;
  traveller_count: number;
  currency: string;
  mode: TransportSearchMode;
  results: TransportResult[];
  warnings: string[];
}

export interface TransportProvider {
  provider: string;
  mode: string;
  environment?: string | null;
  configured: boolean;
  status: string;
  source_url?: string | null;
  description?: string | null;
  docs_url?: string | null;
}

export interface TransportDirection {
  maneuver?: Record<string, unknown> | null;
  name?: string | null;
  distance_m?: number | null;
  duration_seconds?: number | null;
}

export interface AccommodationOption {
  name: string;
  location: string;
  price_per_night: number;
  total_cost?: number | null;
  highlights?: string;
  currency: string;
  is_simulated: boolean;
}

export type AccommodationType =
  | "hotel"
  | "luxury_resort"
  | "budget_hotel"
  | "hostel"
  | "homestay"
  | "guest_house"
  | "serviced_apartment"
  | "motel"
  | "chalet"
  | "camp_site";

export interface AccommodationProperty {
  property_id: string;
  name: string;
  property_type: string;
  latitude: number;
  longitude: number;
  distance_km?: number | null;
  address?: string | null;
  locality?: string | null;
  website?: string | null;
  phone?: string | null;
  amenities: string[];
  source: string;
  source_url: string;
  provider: string;
  retrieved_at: string;
  cache_status: string;
  photo?: Photo | null;
  photo_status: string;
  photo_message?: string | null;
  warnings?: string[];
}

export interface AccommodationSearchResponse {
  status: string;
  destination: DestinationLocation | null;
  properties: AccommodationProperty[];
  count: number;
  property_types: string[];
  radius_m?: number | null;
  provider: string;
  source?: string | null;
  retrieved_at?: string | null;
  cache_status: string;
  illustrative_photos: Photo[];
  photo_status: string;
  price_status: "unavailable";
  availability_status: "unavailable";
  message: string;
  warnings: string[];
}

export interface AccommodationProvider {
  provider: string;
  role: string;
  status: string;
  source_url: string;
  cache_ttl_seconds?: number | null;
  notes: string;
}

export interface AccommodationSelection {
  property_id: string;
  name: string;
  property_type: string;
  address?: string;
  locality?: string;
  latitude: number;
  longitude: number;
  website?: string;
  phone?: string;
  amenities: string[];
  provider: string;
  source: string;
  source_url: string;
  retrieved_at: string;
  cache_status: string;
  photo?: Photo;
  check_in: string;
  check_out: string;
  guests: number;
  rooms: number;
  saved_at: string;
}

export interface Budget {
  trip_id: number;
  currency?: string | null;
  target_budget?: number | null;
  estimated_total?: number | null;
  remaining_budget?: number | null;
  over_budget_by?: number | null;
  categories: Record<string, number>;
  is_simulated: boolean;
  disclaimer?: string | null;
}

export interface MapConfig {
  url: string;
  attribution: string;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatProposal {
  status: string;
  message: string;
  proposal_id?: string | null;
  proposal?: Record<string, unknown> | null;
}

export interface HomeData {
  recent_trips: TripSummary[];
  popular_destinations: Array<{
    destination: string;
    basis: string;
    saved_trip_count?: number;
    photo?: Photo | null;
    photo_status?: string;
  }>;
}
