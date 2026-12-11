import { FormEvent, lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  BedDouble,
  ExternalLink,
  List,
  Map as MapIcon,
  MapPin,
  Search,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import PhotoCredit from "../components/PhotoCredit";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type {
  AccommodationProperty,
  AccommodationProvider,
  AccommodationSearchResponse,
  AccommodationType,
  MapConfig,
  Photo,
  Place,
  TripSummary,
  TripWorkspace,
} from "../types";

const AccommodationMap = lazy(() => import("../components/AccommodationMap"));

const typeOptions: Array<{ value: AccommodationType; label: string }> = [
  { value: "hotel", label: "Hotels" },
  { value: "luxury_resort", label: "Luxury resorts · level unverified" },
  { value: "budget_hotel", label: "Budget hotels · rates unavailable" },
  { value: "hostel", label: "Hostels" },
  { value: "homestay", label: "Homestays" },
  { value: "guest_house", label: "Guest houses" },
  { value: "serviced_apartment", label: "Serviced apartments · service unverified" },
  { value: "motel", label: "Motels" },
  { value: "chalet", label: "Chalets" },
  { value: "camp_site", label: "Camp sites" },
];

const propertyTypeLabels: Record<string, string> = {
  hotel: "Hotel",
  resort: "Resort · luxury level not verified",
  hostel: "Hostel",
  homestay: "Homestay",
  guest_house: "Guest house",
  serviced_apartment: "Tourist apartment · service level not verified",
  motel: "Motel",
  chalet: "Chalet",
  camp_site: "Camp site",
};

function localDateOffset(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

function distanceKm(
  firstLatitude: number,
  firstLongitude: number,
  secondLatitude: number,
  secondLongitude: number,
): number {
  const toRadians = (degrees: number) => (degrees * Math.PI) / 180;
  const latitudeDelta = toRadians(secondLatitude - firstLatitude);
  const longitudeDelta = toRadians(secondLongitude - firstLongitude);
  const haversine =
    Math.sin(latitudeDelta / 2) ** 2 +
    Math.cos(toRadians(firstLatitude)) *
      Math.cos(toRadians(secondLatitude)) *
      Math.sin(longitudeDelta / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(haversine), Math.sqrt(1 - haversine));
}

function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof ApiError || cause instanceof Error
    ? cause.message
    : fallback;
}

export default function StaysPage() {
  const [destination, setDestination] = useState("");
  const [checkIn, setCheckIn] = useState(() => localDateOffset(7));
  const [checkOut, setCheckOut] = useState(() => localDateOffset(10));
  const [guests, setGuests] = useState(2);
  const [rooms, setRooms] = useState(1);
  const [typeFilter, setTypeFilter] = useState<"all" | AccommodationType>("all");
  const [areaFilter, setAreaFilter] = useState("all");
  const [amenityFilters, setAmenityFilters] = useState<string[]>([]);
  const [sortBy, setSortBy] = useState<"distance" | "name" | "type">("distance");
  const [view, setView] = useState<"list" | "map">("list");
  const [results, setResults] = useState<AccommodationSearchResponse | null>(null);
  const [providers, setProviders] = useState<AccommodationProvider[]>([]);
  const [mapConfig, setMapConfig] = useState<MapConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [providerWarning, setProviderWarning] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedProperty, setSelectedProperty] =
    useState<AccommodationProperty | null>(null);
  const [detailsById, setDetailsById] = useState<
    Record<string, AccommodationProperty>
  >({});
  const [detailsBusyId, setDetailsBusyId] = useState<string | null>(null);
  const [detailsError, setDetailsError] = useState("");
  const [attractionFilter, setAttractionFilter] = useState(false);
  const [attractions, setAttractions] = useState<Place[]>([]);
  const [selectedAttractionId, setSelectedAttractionId] = useState("");
  const [maxAttractionDistance, setMaxAttractionDistance] = useState(5);
  const [attractionBusy, setAttractionBusy] = useState(false);
  const [attractionError, setAttractionError] = useState("");
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [saveProperty, setSaveProperty] =
    useState<AccommodationProperty | null>(null);
  const [selectedTripId, setSelectedTripId] = useState("");
  const [tripsBusy, setTripsBusy] = useState(false);
  const [saveBusy, setSaveBusy] = useState(false);
  const [savedTripId, setSavedTripId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    api.stayProviders()
      .then((result) => {
        if (active) setProviders(result.providers);
      })
      .catch((cause: unknown) => {
        if (active) setProviderWarning(errorMessage(cause, "Provider status unavailable."));
      });
    api.mapConfig()
      .then((config) => {
        if (active) setMapConfig(config);
      })
      .catch((cause: unknown) => {
        if (active) setProviderWarning(errorMessage(cause, "Map settings unavailable."));
      });
    return () => {
      active = false;
    };
  }, []);

  const search = async (event: FormEvent) => {
    event.preventDefault();
    const cleanDestination = destination.trim();
    if (!cleanDestination) {
      setError("Enter a destination to search.");
      return;
    }
    if (checkIn < localDateOffset(0)) {
      setError("Check-in date must not be in the past.");
      return;
    }
    if (checkOut <= checkIn) {
      setError("Check-out date must be after check-in.");
      return;
    }
    if (!Number.isInteger(guests) || guests < 1 || guests > 20) {
      setError("Enter between 1 and 20 guests.");
      return;
    }
    if (!Number.isInteger(rooms) || rooms < 1 || rooms > 10 || rooms > guests) {
      setError("Enter a valid room count no greater than the guest count.");
      return;
    }

    setBusy(true);
    setError("");
    setNotice("");
    setResults(null);
    setSelectedProperty(null);
    setDetailsById({});
    setAreaFilter("all");
    setAmenityFilters([]);
    setAttractionFilter(false);
    setAttractions([]);
    setSelectedAttractionId("");
    setSavedTripId(null);
    try {
      const response = await api.staysSearch({
        destination: cleanDestination,
        check_in: checkIn,
        check_out: checkOut,
        guests,
        rooms,
        property_types: typeFilter === "all" ? undefined : [typeFilter],
      });
      setResults(response);
      if (response.status === "not_found") {
        setNotice(
          response.warnings.find((warning) => warning.includes("budget classification")) ??
            "No mapped accommodation properties were found. Try a larger place name or area.",
        );
      }
    } catch (cause) {
      setError(errorMessage(cause, "Accommodation discovery is unavailable."));
    } finally {
      setBusy(false);
    }
  };

  const areas = useMemo(
    () =>
      [...new Set(
        (results?.properties ?? [])
          .map((property) => property.locality)
          .filter((locality): locality is string => Boolean(locality)),
      )].sort((first, second) => first.localeCompare(second)),
    [results],
  );
  const amenities = useMemo(
    () =>
      [...new Set((results?.properties ?? []).flatMap((property) => property.amenities))]
        .sort((first, second) => first.localeCompare(second)),
    [results],
  );
  const selectedAttraction = attractions.find(
    (attraction) => attraction.place_id === selectedAttractionId,
  );

  const filteredProperties = useMemo(() => {
    const matching = (results?.properties ?? []).filter((property) => {
      if (typeFilter !== "all") {
        const typeMatches =
          typeFilter === "luxury_resort"
            ? property.property_type === "resort"
            : property.property_type === typeFilter;
        if (!typeMatches) return false;
      }
      if (areaFilter !== "all" && property.locality !== areaFilter) return false;
      if (
        amenityFilters.some((amenity) => !property.amenities.includes(amenity))
      ) {
        return false;
      }
      if (attractionFilter && selectedAttraction) {
        const distance = distanceKm(
          property.latitude,
          property.longitude,
          selectedAttraction.latitude,
          selectedAttraction.longitude,
        );
        if (distance > maxAttractionDistance) return false;
      }
      return true;
    });
    return [...matching].sort((first, second) => {
      if (sortBy === "name") return first.name.localeCompare(second.name);
      if (sortBy === "type") {
        return first.property_type.localeCompare(second.property_type);
      }
      return (first.distance_km ?? Number.POSITIVE_INFINITY) -
        (second.distance_km ?? Number.POSITIVE_INFINITY);
    });
  }, [
    results,
    typeFilter,
    areaFilter,
    amenityFilters,
    attractionFilter,
    selectedAttraction,
    maxAttractionDistance,
    sortBy,
  ]);

  const propertiesWithDetails = useMemo(
    () =>
      filteredProperties.map(
        (property) => detailsById[property.property_id] ?? property,
      ),
    [filteredProperties, detailsById],
  );

  const selectProperty = async (property: AccommodationProperty) => {
    setSelectedProperty(property);
    setDetailsError("");
    if (detailsById[property.property_id]) {
      setSelectedProperty(detailsById[property.property_id]);
      return;
    }
    setDetailsBusyId(property.property_id);
    try {
      const details = await api.stayDetails(property.property_id);
      setDetailsById((current) => ({
        ...current,
        [property.property_id]: details,
      }));
      setSelectedProperty(details);
    } catch (cause) {
      setDetailsError(
        errorMessage(cause, "Property details and photo search are unavailable."),
      );
    } finally {
      setDetailsBusyId(null);
    }
  };

  const toggleAttractionFilter = async () => {
    if (attractionFilter) {
      setAttractionFilter(false);
      setSelectedAttractionId("");
      return;
    }
    const center = results?.destination;
    if (!center) {
      setAttractionError("Destination coordinates are unavailable.");
      return;
    }
    setAttractionFilter(true);
    setAttractionBusy(true);
    setAttractionError("");
    try {
      const discovered = await api.discoverPlaces(
        center.latitude,
        center.longitude,
        ["Tourist attractions"],
        5000,
      );
      setAttractions(discovered.places);
      if (!discovered.places.length) {
        setAttractionError("No mapped attractions were found near this destination.");
      } else {
        setSelectedAttractionId(discovered.places[0].place_id);
      }
    } catch (cause) {
      setAttractionError(
        errorMessage(cause, "Mapped attraction search is unavailable."),
      );
    } finally {
      setAttractionBusy(false);
    }
  };

  const beginSave = async (property: AccommodationProperty) => {
    setSaveProperty(property);
    setNotice("");
    setError("");
    setTripsBusy(true);
    try {
      const savedTrips = await api.trips();
      setTrips(savedTrips);
      setSelectedTripId((current) =>
        savedTrips.some((trip) => String(trip.id) === current)
          ? current
          : String(savedTrips[0]?.id ?? ""),
      );
      if (!savedTrips.length) {
        setNotice("Create a saved trip before adding accommodation.");
      }
    } catch (cause) {
      setError(errorMessage(cause, "Saved trips could not be loaded."));
      setSaveProperty(null);
    } finally {
      setTripsBusy(false);
    }
  };

  const saveToTrip = async () => {
    if (!saveProperty || !selectedTripId) {
      setError("Choose a saved trip first.");
      return;
    }
    setSaveBusy(true);
    setError("");
    try {
      const workspace: TripWorkspace = await api.saveAccommodation(
        Number(selectedTripId),
        {
          property_id: saveProperty.property_id,
          check_in: checkIn,
          check_out: checkOut,
          guests,
          rooms,
        },
      );
      setSavedTripId(workspace.trip.id);
      setNotice(`${saveProperty.name} was saved to ${workspace.trip.title}.`);
      setSaveProperty(null);
    } catch (cause) {
      setError(errorMessage(cause, "Accommodation could not be saved to the trip."));
    } finally {
      setSaveBusy(false);
    }
  };

  const toggleAmenity = (amenity: string) => {
    setAmenityFilters((current) =>
      current.includes(amenity)
        ? current.filter((value) => value !== amenity)
        : [...current, amenity],
    );
  };

  const destinationLocation = results?.destination;
  const illustrativePhotos: Photo[] = results?.illustrative_photos ?? [];
  const photoFor = (
    property: AccommodationProperty,
    index: number,
  ): { photo?: Photo; label: string } => {
    if (property.photo && property.photo_status === "property_specific") {
      return { photo: property.photo, label: "Property photo · Wikimedia Commons" };
    }
    return {
      photo: illustrativePhotos[index % Math.max(illustrativePhotos.length, 1)],
      label: "Illustrative destination image · not this property",
    };
  };
  const detailPhoto =
    selectedProperty?.photo && selectedProperty.photo_status === "property_specific"
      ? selectedProperty.photo
      : illustrativePhotos[0];
  const detailPhotoLabel =
    selectedProperty?.photo && selectedProperty.photo_status === "property_specific"
      ? "Verified by Wikimedia file title"
      : "Illustrative destination/accommodation image";

  return (
    <div className="stays-page">
      <span className="eyebrow">Mapped places · open data</span>
      <h1 className="page-title">Find a place to stay</h1>
      <p className="page-intro stays-intro">
        Discover accommodation mapped in OpenStreetMap. Listings are not room
        inventory: no prices, ratings, or booking availability are supplied.
      </p>

      <section className="stays-provider-grid" aria-label="Accommodation providers">
        {providers.map((provider) => (
          <article className="stays-provider-card" key={provider.provider}>
            <span className="pill">{provider.status}</span>
            <strong>{provider.provider}</strong>
            <span>{provider.role}</span>
            <small>{provider.notes}</small>
          </article>
        ))}
      </section>
      {providerWarning && <p className="notice warning">{providerWarning}</p>}

      <form className="card stays-search" onSubmit={(event) => void search(event)}>
        <div className="stays-search-heading">
          <div>
            <span className="eyebrow">Plan the stay</span>
            <h2>Search mapped accommodation</h2>
          </div>
          <BedDouble size={22} aria-hidden="true" />
        </div>
        <div className="stays-search-grid">
          <label className="form-field">
            Destination
            <input
              value={destination}
              onChange={(event) => setDestination(event.target.value)}
              placeholder="e.g. Kyoto, Japan"
              maxLength={160}
              required
            />
          </label>
          <label className="form-field">
            Check-in
            <input
              type="date"
              value={checkIn}
              min={localDateOffset(0)}
              onChange={(event) => setCheckIn(event.target.value)}
              required
            />
          </label>
          <label className="form-field">
            Check-out
            <input
              type="date"
              value={checkOut}
              min={checkIn || localDateOffset(1)}
              onChange={(event) => setCheckOut(event.target.value)}
              required
            />
          </label>
          <label className="form-field">
            Guests
            <input
              type="number"
              min={1}
              max={20}
              step={1}
              value={guests}
              onChange={(event) => setGuests(Number(event.target.value))}
              required
            />
          </label>
          <label className="form-field">
            Rooms
            <input
              type="number"
              min={1}
              max={10}
              step={1}
              value={rooms}
              onChange={(event) => setRooms(Number(event.target.value))}
              required
            />
          </label>
          <label className="form-field">
            Accommodation type
            <select
              value={typeFilter}
              onChange={(event) =>
                setTypeFilter(event.target.value as "all" | AccommodationType)
              }
            >
              <option value="all">All mapped accommodation</option>
              {typeOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="stays-search-footer">
          <span>
            Price and room availability unavailable – visit property website to check.
          </span>
          <button className="button" type="submit" disabled={busy}>
            <Search size={16} /> {busy ? "Searching mapped properties…" : "Find stays"}
          </button>
        </div>
      </form>

      {error && <ErrorState message={error} />}
      {notice && (
        <div className="notice stays-notice">
          <span>{notice}</span>
          {savedTripId && (
            <Link className="text-link" to={`/itinerary/${savedTripId}`}>
              Open saved trip
            </Link>
          )}
        </div>
      )}
      {busy && (
        <div className="stays-skeleton-grid" aria-label="Loading accommodation">
          <span /><span /><span />
        </div>
      )}

      {results && !busy && (
        <>
          <section className="stays-destination-heading">
            <div>
              <span className="eyebrow">OpenStreetMap accommodation discovery</span>
              <h2>
                {destinationLocation?.name ??
                  destinationLocation?.display_name ??
                  destination}
              </h2>
              <p>{destinationLocation?.display_name ?? "Destination location unavailable"}</p>
            </div>
            <span className="pill">
              {results.cache_status === "cached" ? "Cached mapped data" : "Provider data"}
            </span>
          </section>
          {results.warnings.map((warning) => (
            <p className="notice warning" key={warning}>{warning}</p>
          ))}
          <p className="stays-price-disclaimer">{results.message}</p>

          {results.properties.length > 0 && (
            <>
              <section className="stays-controls card" aria-label="Filter accommodation">
                <label className="form-field">
                  Property type
                  <select
                    value={typeFilter}
                    onChange={(event) =>
                      setTypeFilter(event.target.value as "all" | AccommodationType)
                    }
                  >
                    <option value="all">All mapped types</option>
                    {typeOptions.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="form-field">
                  Destination area
                  <select
                    value={areaFilter}
                    onChange={(event) => setAreaFilter(event.target.value)}
                  >
                    <option value="all">All areas</option>
                    {areas.map((area) => <option key={area}>{area}</option>)}
                  </select>
                </label>
                <label className="form-field">
                  Sort by available data
                  <select
                    value={sortBy}
                    onChange={(event) =>
                      setSortBy(event.target.value as "distance" | "name" | "type")
                    }
                  >
                    <option value="distance">Closest to destination centre</option>
                    <option value="name">Property name</option>
                    <option value="type">Accommodation type</option>
                  </select>
                </label>
                <div className="stays-view-toggle" role="group" aria-label="Accommodation view">
                  <button
                    type="button"
                    className={view === "list" ? "active" : ""}
                    aria-pressed={view === "list"}
                    onClick={() => setView("list")}
                  >
                    <List size={15} /> List
                  </button>
                  <button
                    type="button"
                    className={view === "map" ? "active" : ""}
                    aria-pressed={view === "map"}
                    onClick={() => setView("map")}
                  >
                    <MapIcon size={15} /> Map
                  </button>
                </div>

                {amenities.length > 0 && (
                  <fieldset className="stays-amenity-filter">
                    <legend>Available amenities</legend>
                    {amenities.map((amenity) => (
                      <label key={amenity}>
                        <input
                          type="checkbox"
                          checked={amenityFilters.includes(amenity)}
                          onChange={() => toggleAmenity(amenity)}
                        />
                        {amenity}
                      </label>
                    ))}
                  </fieldset>
                )}
                <div className="stays-distance-filter">
                  <label>
                    <input
                      type="checkbox"
                      checked={attractionFilter}
                      onChange={() => void toggleAttractionFilter()}
                      disabled={attractionBusy || !destinationLocation}
                    />
                    Filter by distance from a mapped attraction
                  </label>
                  {attractionBusy && <span>Finding nearby mapped attractions…</span>}
                  {attractions.length > 0 && attractionFilter && (
                    <div className="stays-distance-controls">
                      <label className="form-field">
                        Attraction
                        <select
                          value={selectedAttractionId}
                          onChange={(event) => setSelectedAttractionId(event.target.value)}
                        >
                          {attractions.map((attraction) => (
                            <option key={attraction.place_id} value={attraction.place_id}>
                              {attraction.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Within
                        <select
                          value={maxAttractionDistance}
                          onChange={(event) =>
                            setMaxAttractionDistance(Number(event.target.value))
                          }
                        >
                          {[1, 2, 5, 10].map((distance) => (
                            <option key={distance} value={distance}>{distance} km</option>
                          ))}
                        </select>
                      </label>
                    </div>
                  )}
                  {attractionError && <span className="notice warning">{attractionError}</span>}
                </div>
              </section>

              {view === "map" && destinationLocation && mapConfig ? (
                <Suspense fallback={<Loading label="Loading accommodation map…" />}>
                  <AccommodationMap
                    center={destinationLocation}
                    properties={propertiesWithDetails}
                    config={mapConfig}
                    illustrativePhoto={illustrativePhotos[0]}
                    onSelectProperty={(property) => void selectProperty(property)}
                  />
                </Suspense>
              ) : view === "map" ? (
                <p className="notice warning">Map location or tile settings are unavailable.</p>
              ) : null}

              {view === "list" && filteredProperties.length > 0 && (
                <div className="stays-property-grid">
                  {filteredProperties.map((property, index) => {
                    const image = photoFor(property, index);
                    return (
                      <article
                        className={`stays-property-card ${selectedProperty?.property_id === property.property_id ? "selected" : ""}`}
                        key={property.property_id}
                      >
                        <div className="stays-card-photo">
                          <PhotoCredit photo={image.photo} compact />
                          <span>{image.label}</span>
                        </div>
                        <div className="stays-card-content">
                          <span className="eyebrow">
                            {propertyTypeLabels[property.property_type] ?? property.property_type}
                          </span>
                          <h3>{property.name}</h3>
                          {(property.address || property.locality) && (
                            <p className="stays-address">
                              <MapPin size={14} />
                              {property.address ?? property.locality}
                            </p>
                          )}
                          {property.distance_km != null && (
                            <span className="stays-distance">
                              {property.distance_km.toFixed(1)} km from destination centre
                            </span>
                          )}
                          {property.amenities.length > 0 ? (
                            <div className="stays-amenities">
                              {property.amenities.map((amenity) => (
                                <span key={amenity}>{amenity}</span>
                              ))}
                            </div>
                          ) : (
                            <p className="muted">Amenities are not listed in mapped data.</p>
                          )}
                          <p className="stays-price-disclaimer">
                            Price and room availability unavailable – visit property website to check.
                          </p>
                          <div className="stays-property-links">
                            {property.website && (
                              <a href={property.website} target="_blank" rel="noreferrer">
                                Property website <ExternalLink size={13} />
                              </a>
                            )}
                            <a href={property.source_url} target="_blank" rel="noreferrer">
                              Map record <ExternalLink size={13} />
                            </a>
                          </div>
                          <div className="stays-provider-meta">
                            <span>{property.provider}</span>
                            <span>{property.cache_status === "cached" ? "Cached" : "Provider data"}</span>
                          </div>
                          <div className="card-actions">
                            <button
                              className="button button-outline button-small"
                              type="button"
                              onClick={() => void selectProperty(property)}
                            >
                              {detailsBusyId === property.property_id
                                ? "Loading details…"
                                : "View details"}
                            </button>
                            <button
                              className="button button-small"
                              type="button"
                              onClick={() => void beginSave(property)}
                              disabled={tripsBusy}
                            >
                              Save to trip
                            </button>
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
              {view === "list" && !filteredProperties.length && (
                <EmptyState
                  title="No stays match these filters"
                  message="Try another mapped type, area, amenity, or distance from the selected attraction."
                />
              )}
            </>
          )}

          {results.properties.length === 0 && (
            <EmptyState
              title="No mapped accommodation found"
              message={results.message}
            />
          )}
          {results.properties.length > 0 && (
            <p className="stays-result-count">
              Showing {filteredProperties.length} of {results.count} mapped properties.
              No online inventory, price, or rating data was supplied.
            </p>
          )}
        </>
      )}

      {detailsError && <ErrorState message={detailsError} />}
      {selectedProperty && (
        <section className="card stays-detail-panel" aria-label="Selected property details">
          <div className="stays-detail-grid">
            <div>
              <span className="eyebrow">Mapped property details</span>
              <h2>{selectedProperty.name}</h2>
              <p>{propertyTypeLabels[selectedProperty.property_type] ?? selectedProperty.property_type}</p>
              {(selectedProperty.address || selectedProperty.locality) && (
                <p>{selectedProperty.address ?? selectedProperty.locality}</p>
              )}
              {selectedProperty.phone && <p>Phone: {selectedProperty.phone}</p>}
              <p className="stays-price-disclaimer">
                Price and room availability unavailable – visit property website to check.
              </p>
              <div className="stays-property-links">
                {selectedProperty.website && (
                  <a href={selectedProperty.website} target="_blank" rel="noreferrer">
                    Property website <ExternalLink size={13} />
                  </a>
                )}
                <a href={selectedProperty.source_url} target="_blank" rel="noreferrer">
                  OpenStreetMap record <ExternalLink size={13} />
                </a>
              </div>
            </div>
            <div className="stays-detail-photo">
              <span>{detailPhotoLabel}</span>
              <PhotoCredit photo={detailPhoto} compact />
            </div>
          </div>
          {selectedProperty.photo_message && (
            <p className="notice">{selectedProperty.photo_message}</p>
          )}
          {selectedProperty.warnings?.map((warning) => (
            <p className="notice warning" key={warning}>{warning}</p>
          ))}
          <div className="card-actions">
            <button
              className="button"
              type="button"
              onClick={() => void beginSave(selectedProperty)}
              disabled={tripsBusy}
            >
              Save this stay to a trip
            </button>
            <button
              className="button button-outline"
              type="button"
              onClick={() => setSelectedProperty(null)}
            >
              Close details
            </button>
          </div>
        </section>
      )}

      {saveProperty && (
        <section className="card stays-save-panel" aria-label="Save accommodation to a trip">
          <div>
            <span className="eyebrow">Keep it with your plans</span>
            <h2>Save {saveProperty.name}</h2>
            <p>
              {checkIn} to {checkOut} · {guests} guests · {rooms} room{rooms === 1 ? "" : "s"}
            </p>
          </div>
          {trips.length > 0 ? (
            <div className="stays-save-controls">
              <label className="form-field">
                Saved trip
                <select
                  value={selectedTripId}
                  onChange={(event) => setSelectedTripId(event.target.value)}
                >
                  {trips.map((trip) => (
                    <option key={trip.id} value={trip.id}>{trip.title} · {trip.destination}</option>
                  ))}
                </select>
              </label>
              <button
                className="button"
                type="button"
                onClick={() => void saveToTrip()}
                disabled={saveBusy || !selectedTripId}
              >
                {saveBusy ? "Saving…" : "Save accommodation"}
              </button>
            </div>
          ) : (
            <p className="muted">
              {tripsBusy ? "Loading saved trips…" : "No saved trips are available yet."}
            </p>
          )}
          <button
            className="icon-button"
            type="button"
            aria-label="Close save panel"
            onClick={() => setSaveProperty(null)}
          >
            ×
          </button>
        </section>
      )}

      {!results && !busy && (
        <EmptyState
          title="Start with a destination"
          message="Search mapped properties and compare only the location and amenities that have been contributed to OpenStreetMap."
        />
      )}
    </div>
  );
}
