import { FormEvent, Suspense, lazy, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BusFront,
  Car,
  Clock3,
  ExternalLink,
  Plane,
  TrainFront,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type {
  MapConfig,
  TransportMode,
  TransportProvider,
  TransportResult,
  TransportSearchMode,
  TripSummary,
} from "../types";

const MODES: Array<{ value: TransportSearchMode; label: string }> = [
  { value: "all", label: "All modes" },
  { value: "flight", label: "Flights" },
  { value: "train", label: "Trains" },
  { value: "bus", label: "Buses" },
  { value: "road", label: "Road" },
];
const RouteMap = lazy(() => import("../components/RouteMap"));

const SECTION_MODES: TransportMode[] = ["flight", "train", "bus", "road"];

function dateOffset(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function modeLabel(mode: TransportMode): string {
  return {
    flight: "Flights",
    train: "Trains",
    bus: "Buses",
    road: "Road travel",
  }[mode];
}

function ModeIcon({ mode }: { mode: TransportMode }) {
  const Icon = {
    flight: Plane,
    train: TrainFront,
    bus: BusFront,
    road: Car,
  }[mode];
  return <Icon size={18} aria-hidden="true" />;
}

function statusLabel(result: TransportResult): string {
  if (result.data_status === "cached_test_provider_data") return "Test provider data";
  if (result.data_status === "user_estimate") return "User-assumption estimate";
  if (result.data_status === "external_search") return "External search";
  if (result.data_status === "unavailable") return "Unavailable";
  return "Provider data";
}

function statusClass(result: TransportResult): string {
  if (result.data_status === "unavailable") return "unavailable";
  if (result.data_status === "external_search") return "cached";
  if (result.data_status === "cached_test_provider_data" || result.data_status === "user_estimate") {
    return "simulated";
  }
  return "";
}

function formatPrice(value: number | null | undefined, currency?: string | null): string {
  if (value == null || !currency) return "Fare unavailable";
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${value.toLocaleString()} ${currency}`;
  }
}

function formatTimestamp(value?: string | null): string | null {
  if (!value) return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function selectable(result: TransportResult): boolean {
  return (
    (result.availability_status === "test_offer"
      || result.availability_status === "provider_offer"
      || result.availability_status === "route_found")
    && result.price != null
    && result.price > 0
  );
}

function TransportCard({
  result,
  onSelect,
  selected,
}: {
  result: TransportResult;
  onSelect: (result: TransportResult) => void;
  selected: boolean;
}) {
  const title = result.mode === "flight"
    ? result.airline || "Flight offer"
    : result.provider;
  const times = result.departure && result.arrival
    ? `${result.departure} → ${result.arrival}`
    : result.departure || null;
  const flightNumbers = result.flight_numbers?.join(" · ");

  return (
    <article className={`card transport-result ${selected ? "transport-result-selected" : ""}`}>
      <div className="transport-result-heading">
        <span className="stay-icon"><ModeIcon mode={result.mode} /></span>
        <span className={`pill ${statusClass(result)}`}>{statusLabel(result)}</span>
      </div>
      <h3>{title}</h3>
      <p className="transport-provider">{result.provider}</p>
      {flightNumbers && <p className="muted">{flightNumbers}</p>}
      <div className="transport-facts">
        {times && <span>{times}</span>}
        {result.duration && <span><Clock3 size={14} /> {result.duration}</span>}
        {result.distance != null && <span>{result.distance.toLocaleString()} {result.distance_unit ?? "km"}</span>}
        {result.stops != null && <span>{result.stops === 0 ? "Non-stop" : `${result.stops} stop${result.stops === 1 ? "" : "s"}`}</span>}
        {result.availability_status === "external_search" && <span>No schedules, fares, or availability retrieved.</span>}
      </div>
      <div className="transport-price">
        <strong>{formatPrice(result.price, result.currency)}</strong>
        {result.mode === "flight" && result.traveller_count_included != null && (
          <span>Total for {result.traveller_count_included} selected traveller{result.traveller_count_included === 1 ? "" : "s"}</span>
        )}
        {result.data_status === "user_estimate" && (
          <span>Based on your vehicle and fuel assumptions</span>
        )}
      </div>
      <div className="transport-result-meta">
        {result.cache_status && (
          <span>{result.cache_status === "cached" ? "Cached result" : "Retrieved from provider"}</span>
        )}
        {formatTimestamp(result.retrieved_at) && <span>Retrieved {formatTimestamp(result.retrieved_at)}</span>}
      </div>
      {result.warnings.map((warning) => (
        <p className="transport-warning" key={warning}>{warning}</p>
      ))}
      <div className="card-actions">
        {result.external_url && (
          <a
            className="button button-outline button-small"
            href={result.external_url}
            target="_blank"
            rel="noreferrer"
          >
            Open external search <ExternalLink size={14} />
          </a>
        )}
        {result.source_url && !result.external_url && (result.mode === "flight" || result.mode === "road") && (
          <a className="text-link" href={result.source_url} target="_blank" rel="noreferrer">
            {result.mode === "flight" ? "Amadeus source" : "OSRM route source"} <ExternalLink size={13} />
          </a>
        )}
        {selectable(result) && (
          <button
            className={selected ? "button button-outline button-small" : "button button-small"}
            type="button"
            onClick={() => onSelect(result)}
          >
            {selected ? "Selected for budget" : "Select for trip budget"}
          </button>
        )}
      </div>
    </article>
  );
}

function directionText(direction: NonNullable<TransportResult["directions"]>[number]): string {
  const maneuver = direction.maneuver ?? {};
  const parts = [
    typeof maneuver.type === "string" ? maneuver.type.replace(/_/g, " ") : "",
    typeof maneuver.modifier === "string" ? maneuver.modifier : "",
    direction.name ?? "",
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Continue along the route";
}

export default function TransportPage() {
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [departureDate, setDepartureDate] = useState(() => dateOffset(14));
  const [returnDate, setReturnDate] = useState("");
  const [travellers, setTravellers] = useState(1);
  const [searchMode, setSearchMode] = useState<TransportSearchMode>("all");
  const [currency, setCurrency] = useState("INR");
  const [mileage, setMileage] = useState("");
  const [fuelPrice, setFuelPrice] = useState("");
  const [results, setResults] = useState<TransportResult[]>([]);
  const [roadResult, setRoadResult] = useState<TransportResult | null>(null);
  const [roadError, setRoadError] = useState("");
  const [providers, setProviders] = useState<TransportProvider[]>([]);
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [mapConfig, setMapConfig] = useState<MapConfig | null>(null);
  const [activeFilter, setActiveFilter] = useState<TransportSearchMode>("all");
  const [sortBy, setSortBy] = useState<"price" | "duration" | "departure">("price");
  const [pricedOnly, setPricedOnly] = useState(false);
  const [selectedResult, setSelectedResult] = useState<TransportResult | null>(null);
  const [selectedTrip, setSelectedTrip] = useState("");
  const [savedTripId, setSavedTripId] = useState<number | null>(null);
  const [searchError, setSearchError] = useState("");
  const [providersError, setProvidersError] = useState("");
  const [tripsError, setTripsError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);

  useEffect(() => {
    let active = true;
    api.transportProviders()
      .then((response) => { if (active) setProviders(response.providers); })
      .catch((cause: unknown) => {
        if (active) setProvidersError(cause instanceof Error ? cause.message : "Provider information is unavailable.");
      });
    api.trips()
      .then((response) => { if (active) setTrips(response); })
      .catch((cause: unknown) => {
        if (active) setTripsError(cause instanceof Error ? cause.message : "Saved trips are unavailable.");
      });
    api.mapConfig()
      .then((config) => { if (active) setMapConfig(config); })
      .catch(() => { if (active) setMapConfig(null); });
    return () => { active = false; };
  }, []);

  const filteredResults = useMemo(() => {
    const filtered = results.filter((result) => {
      if (activeFilter !== "all" && result.mode !== activeFilter) return false;
      return !pricedOnly || result.price != null;
    });
    return [...filtered].sort((a, b) => {
      if (sortBy === "price") {
        return (a.price ?? Number.POSITIVE_INFINITY) - (b.price ?? Number.POSITIVE_INFINITY);
      }
      if (sortBy === "duration") {
        return (a.duration_seconds ?? Number.POSITIVE_INFINITY) - (b.duration_seconds ?? Number.POSITIVE_INFINITY);
      }
      return (a.departure ?? "").localeCompare(b.departure ?? "");
    });
  }, [activeFilter, pricedOnly, results, sortBy]);

  const resultsByMode = useMemo(() => {
    const grouped = new Map<TransportMode, TransportResult[]>(
      SECTION_MODES.map((mode) => [mode, []]),
    );
    for (const result of filteredResults) grouped.get(result.mode)?.push(result);
    if (roadResult && (activeFilter === "all" || activeFilter === "road")) {
      if (!pricedOnly || roadResult.price != null) {
        const roadResults = grouped.get("road");
        if (roadResults) roadResults.push(roadResult);
      }
    }
    return grouped;
  }, [activeFilter, filteredResults, pricedOnly, roadResult]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const cleanOrigin = origin.trim();
    const cleanDestination = destination.trim();
    if (!cleanOrigin || !cleanDestination) {
      setSearchError("Enter both an origin and a destination.");
      return;
    }
    if (cleanOrigin.toLocaleLowerCase() === cleanDestination.toLocaleLowerCase()) {
      setSearchError("Origin and destination must be different.");
      return;
    }
    if (!departureDate || departureDate < dateOffset(0)) {
      setSearchError("Choose a departure date that is today or later.");
      return;
    }
    if (returnDate && returnDate <= departureDate) {
      setSearchError("Return date must be after the departure date.");
      return;
    }
    if (!Number.isInteger(travellers) || travellers < 1 || travellers > 20) {
      setSearchError("Choose between 1 and 20 travellers.");
      return;
    }
    if ((mileage && !fuelPrice) || (!mileage && fuelPrice)) {
      setSearchError("Enter both vehicle mileage and fuel price, or leave both blank.");
      return;
    }
    if ((mileage && Number(mileage) <= 0) || (fuelPrice && Number(fuelPrice) <= 0)) {
      setSearchError("Mileage and fuel price must be greater than zero.");
      return;
    }

    setBusy(true);
    setSearchError("");
    setRoadError("");
    setSaveError("");
    setSuccessMessage("");
    setResults([]);
    setRoadResult(null);
    setSelectedResult(null);
    setSavedTripId(null);
    setHasSearched(true);
    setActiveFilter("all");
    try {
      const response = await api.transportSearch({
        origin: cleanOrigin,
        destination: cleanDestination,
        departure_date: departureDate,
        ...(returnDate ? { return_date: returnDate } : {}),
        traveller_count: travellers,
        mode: searchMode,
        currency,
      });
      setResults(response.results);
      if (searchMode === "all" || searchMode === "road") {
        try {
          const route = await api.roadRoute({
            origin: cleanOrigin,
            destination: cleanDestination,
            ...(mileage ? { mileage_km_per_litre: Number(mileage) } : {}),
            ...(fuelPrice ? { fuel_price_per_litre: Number(fuelPrice) } : {}),
            currency,
          });
          setRoadResult(route);
        } catch (cause) {
          setRoadError(cause instanceof ApiError ? cause.message : "Road routing is unavailable.");
        }
      }
    } catch (cause) {
      setSearchError(cause instanceof ApiError ? cause.message : "Transport search is unavailable.");
    } finally {
      setBusy(false);
    }
  };

  const saveSelection = async () => {
    if (!selectedResult || !selectedTrip) {
      setSaveError("Select a saved trip before applying this estimate.");
      return;
    }
    setSaving(true);
    setSaveError("");
    setSuccessMessage("");
    try {
      const workspace = await api.saveTransportSelection(Number(selectedTrip), selectedResult);
      setSavedTripId(workspace.trip.id);
      setSuccessMessage("Selected transport cost added to the trip budget.");
    } catch (cause) {
      setSaveError(cause instanceof ApiError ? cause.message : "The transport estimate could not be saved.");
    } finally {
      setSaving(false);
    }
  };

  const visibleModes = searchMode === "all" ? SECTION_MODES : [searchMode];
  const selectedTripSummary = trips.find((trip) => String(trip.id) === selectedTrip);

  return (
    <div className="transport-page">
      <span className="eyebrow">Getting there, with clarity</span>
      <h1 className="page-title">Compare your journey</h1>
      <p className="page-intro">
        See provider flight offers, official external searches for rail and bus,
        and an OpenStreetMap-based road route. Missing fares and availability stay unavailable.
      </p>

      <section className="transport-provider-grid" aria-label="Transport data providers">
        {providers.map((provider, index) => (
          <article className="transport-provider-card" key={`${provider.mode}-${provider.provider}-${index}`}>
            <span className={`pill ${provider.configured ? "" : provider.status === "external_search" ? "cached" : "unavailable"}`}>
              {provider.status === "configured" ? (provider.environment === "test" ? "Test API ready" : "API ready") : provider.status === "external_search" ? "External only" : provider.mode === "road" ? "Available" : "Not configured"}
            </span>
            <strong>{provider.provider}</strong>
            <span>{provider.description}</span>
          </article>
        ))}
        {providersError && <p className="notice warning">{providersError}</p>}
      </section>

      <form className="card search-form transport-search-form" noValidate onSubmit={(event) => void submit(event)}>
        <div className="field-grid transport-fields">
          <label className="form-field">
            Origin city
            <input value={origin} onChange={(event) => setOrigin(event.target.value)} placeholder="e.g. Bengaluru" autoComplete="address-level2" />
          </label>
          <label className="form-field">
            Destination city
            <input value={destination} onChange={(event) => setDestination(event.target.value)} placeholder="e.g. Kochi" autoComplete="address-level2" />
          </label>
          <label className="form-field">
            Departure date
            <input type="date" min={dateOffset(0)} value={departureDate} onChange={(event) => setDepartureDate(event.target.value)} />
          </label>
          <label className="form-field">
            Return date <span className="muted">(optional)</span>
            <input type="date" min={departureDate} value={returnDate} onChange={(event) => setReturnDate(event.target.value)} />
          </label>
          <label className="form-field">
            Travellers
            <input type="number" min={1} max={20} step={1} value={travellers} onChange={(event) => setTravellers(Number(event.target.value))} />
          </label>
          <label className="form-field">
            Travel mode
            <select value={searchMode} onChange={(event) => setSearchMode(event.target.value as TransportSearchMode)}>
              {MODES.map((mode) => <option value={mode.value} key={mode.value}>{mode.label}</option>)}
            </select>
          </label>
          <label className="form-field">
            Currency
            <select value={currency} onChange={(event) => setCurrency(event.target.value)}>
              <option value="INR">INR</option><option value="USD">USD</option><option value="EUR">EUR</option>
            </select>
          </label>
          <label className="form-field">
            Vehicle mileage <span className="muted">(optional, km/l)</span>
            <input type="number" min="0.1" step="any" value={mileage} onChange={(event) => setMileage(event.target.value)} placeholder="e.g. 15" />
          </label>
          <label className="form-field">
            Fuel price <span className="muted">(optional, per litre)</span>
            <input type="number" min="0.01" step="any" value={fuelPrice} onChange={(event) => setFuelPrice(event.target.value)} placeholder={`e.g. 105 ${currency}`} />
          </label>
        </div>
        <div className="form-footer transport-form-footer">
          <span className="muted">Fuel costs use your assumptions. Toll and taxi prices are not estimated.</span>
          <button className="button" type="submit" disabled={busy}>
            {busy ? "Searching…" : "Search transport"} <ArrowRight size={15} />
          </button>
        </div>
      </form>

      {searchError && <ErrorState message={searchError} />}
      {busy && (
        <div className="transport-loading" aria-label="Loading transport results">
          <Loading label="Comparing provider data and route options…" />
          <div className="transport-skeletons"><span /><span /><span /></div>
        </div>
      )}

      {hasSearched && !busy && !searchError && (
        <>
          <section className="transport-journey-summary">
            <div>
              <span className="eyebrow">Your journey</span>
              <h2>{origin.trim()} <ArrowRight size={17} /> {destination.trim()}</h2>
            </div>
            <div className="transport-journey-meta">
              <span>{departureDate}{returnDate ? ` – ${returnDate}` : ""}</span>
              <span>{travellers} traveller{travellers === 1 ? "" : "s"}</span>
              <span>{currency}</span>
            </div>
          </section>

          <div className="transport-controls">
            <div className="tabs" role="tablist" aria-label="Filter transport results">
              {MODES.map((mode) => (
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeFilter === mode.value}
                  className={activeFilter === mode.value ? "tab active" : "tab"}
                  onClick={() => setActiveFilter(mode.value)}
                  key={mode.value}
                >
                  {mode.label}
                </button>
              ))}
            </div>
            <div className="transport-sort-filter">
              <label className="form-field">
                Sort results
                <select aria-label="Sort results" value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)}>
                  <option value="price">Lowest price</option>
                  <option value="duration">Shortest duration</option>
                  <option value="departure">Departure time</option>
                </select>
              </label>
              <label className="checkbox-option">
                <input type="checkbox" checked={pricedOnly} onChange={(event) => setPricedOnly(event.target.checked)} />
                Priced results only
              </label>
            </div>
          </div>

          {visibleModes.map((mode) => {
            const modeResults = resultsByMode.get(mode) ?? [];
            const isRoad = mode === "road";
            return (
              <section className="transport-section" key={mode} aria-label={modeLabel(mode)}>
                <div className="section-heading">
                  <div className="transport-section-title">
                    <span className="stay-icon"><ModeIcon mode={mode} /></span>
                    <div><h2>{modeLabel(mode)}</h2><p>{mode === "flight" ? "Amadeus test-environment offers" : mode === "train" ? "Official railway search" : mode === "bus" ? "External booking searches" : "OSRM driving route and optional fuel estimate"}</p></div>
                  </div>
                </div>
                {isRoad && roadError && <ErrorState message={roadError} />}
                {modeResults.length ? (
                  <div className="grid grid-3">
                    {modeResults.map((result, index) => (
                      <TransportCard
                        key={`${result.provider}-${result.departure ?? "route"}-${index}`}
                        result={result}
                        selected={selectedResult === result}
                        onSelect={setSelectedResult}
                      />
                    ))}
                  </div>
                ) : !isRoad || !roadError ? (
                  <EmptyState
                    title={pricedOnly ? "No priced results" : "No results to show"}
                    message={pricedOnly ? "This mode has no provider price data to filter." : isRoad ? "Road routing is unavailable for this search." : "No provider result was returned for this mode."}
                  />
                ) : null}
                {isRoad && roadResult?.route_geometry && (
                  <div className="transport-road-detail">
                    <Suspense fallback={<Loading label="Loading the route map…" />}>
                      <RouteMap result={roadResult} config={mapConfig} />
                    </Suspense>
                    {!!roadResult.directions?.length && (
                      <details className="card transport-directions">
                        <summary>Route directions ({roadResult.directions.length} steps)</summary>
                        <ol>
                          {roadResult.directions.map((direction, index) => (
                            <li key={`${direction.name}-${index}`}>
                              <span>{directionText(direction)}</span>
                              {direction.distance_m != null && <small>{(direction.distance_m / 1000).toFixed(1)} km</small>}
                            </li>
                          ))}
                        </ol>
                      </details>
                    )}
                  </div>
                )}
              </section>
            );
          })}

          {!!providersError && <p className="notice warning">{providersError}</p>}
        </>
      )}

      {selectedResult && (
        <section className="card transport-budget-panel">
          <span className="eyebrow">Keep your plan in sync</span>
          <h2>Apply selected transport to a trip budget</h2>
          <p>
            This changes the saved transport category only after you confirm.
            Existing trip details and other budget categories are preserved.
          </p>
          {tripsError && <ErrorState message={tripsError} />}
          {trips.length ? (
            <div className="transport-budget-controls">
              <label className="form-field">
                Saved trip
                <select value={selectedTrip} onChange={(event) => { setSelectedTrip(event.target.value); setSavedTripId(null); }}>
                  <option value="">Choose a trip</option>
                  {trips.map((trip) => <option value={trip.id} key={trip.id}>{trip.title} · {trip.destination}</option>)}
                </select>
              </label>
              <button className="button" type="button" onClick={() => void saveSelection()} disabled={!selectedTrip || saving}>
                {saving ? "Saving…" : "Apply selected cost"}
              </button>
            </div>
          ) : !tripsError ? (
            <p className="muted">Save a trip first to connect this amount to a budget.</p>
          ) : null}
          {selectedTripSummary?.budget && <p className="muted">Trip budget: {selectedTripSummary.budget}</p>}
          {saveError && <ErrorState message={saveError} />}
          {successMessage && savedTripId && (
            <p className="notice" role="status">
              {successMessage} <Link className="text-link" to={`/budget/${savedTripId}`}>View updated budget</Link>
            </p>
          )}
        </section>
      )}

      {!hasSearched && (
        <EmptyState
          title="Start with a route"
          message="Search once to compare available flight test data, external train and bus services, and road routing."
        />
      )}
    </div>
  );
}
