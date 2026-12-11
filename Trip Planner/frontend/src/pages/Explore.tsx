import { FormEvent, lazy, Suspense, useEffect, useState } from "react";
import { ExternalLink, MapPin, Plus, Search } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api";
import PhotoCredit from "../components/PhotoCredit";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type { DestinationLocation, MapConfig, Photo, Place, TripSummary, TripWorkspace } from "../types";

const MapView = lazy(() => import("../components/MapView"));

const categories = [
  "Tourist attractions",
  "Beaches",
  "Restaurants",
  "Cafes",
  "Museums",
  "Historical places",
  "Parks",
  "Waterfalls",
  "Hotels",
  "Hostels",
  "Resorts",
  "Guest houses",
  "Homestays",
];

interface PlaceCardProps {
  place: Place;
  selected: boolean;
  photo?: Photo;
  photoBusy: boolean;
  photoMessage?: string;
  onSelect: () => void;
  onFindPhoto: () => void;
  onAdd: () => void;
}

function PlaceCard({
  place,
  selected,
  photo,
  photoBusy,
  photoMessage,
  onSelect,
  onFindPhoto,
  onAdd,
}: PlaceCardProps) {
  return (
    <article className={`place-card ${selected ? "place-card-selected" : ""}`}>
      {photo ? (
        <PhotoCredit photo={photo} compact />
      ) : (
        <div className="photo-placeholder place-photo-placeholder">
          <span>OpenStreetMap mapped place</span>
          <button className="button button-outline button-small" onClick={onFindPhoto} disabled={photoBusy}>
            {photoBusy ? "Searching…" : "Find licensed photo"}
          </button>
        </div>
      )}
      <button className="place-title-button" onClick={onSelect}>
        <span className="eyebrow">{place.category}</span>
        <strong>{place.name}</strong>
      </button>
      {place.address || place.locality ? <p>{place.address ?? place.locality}</p> : null}
      <p className="place-coordinates">
        {place.latitude.toFixed(5)}, {place.longitude.toFixed(5)}
      </p>
      {place.description ? <p>{place.description}</p> : null}
      {place.opening_hours ? <p><b>Opening hours:</b> {place.opening_hours}</p> : <p className="muted">Opening hours not available in mapped data.</p>}
      <div className="place-links">
        {place.website && <a href={place.website} target="_blank" rel="noreferrer">Website <ExternalLink size={12} /></a>}
        {place.source_url && <a href={place.source_url} target="_blank" rel="noreferrer">Map record <ExternalLink size={12} /></a>}
      </div>
      <div className="place-status">
        <span className="pill">{place.source}</span>
        <span className={`pill ${place.cache_status === "cached" ? "cached" : ""}`}>
          {place.cache_status ?? "provider data"}
        </span>
      </div>
      {photoMessage && <p className="notice">{photoMessage}</p>}
      <button className="button button-outline button-small" onClick={onAdd}>
        <Plus size={14} /> Add to a trip
      </button>
    </article>
  );
}

export default function ExplorePage() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("destination") ?? "");
  const [locations, setLocations] = useState<DestinationLocation[]>([]);
  const [selectedLocationId, setSelectedLocationId] = useState("");
  const [selectedPlace, setSelectedPlace] = useState<Place | null>(null);
  const [destinationPhoto, setDestinationPhoto] = useState<Photo | null>(null);
  const [mapConfig, setMapConfig] = useState<MapConfig | null>(null);
  const [places, setPlaces] = useState<Place[]>([]);
  const [selectedCategories, setSelectedCategories] = useState<string[]>(categories);
  const [radius, setRadius] = useState(2500);
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [selectedTripId, setSelectedTripId] = useState("");
  const [tripWorkspace, setTripWorkspace] = useState<TripWorkspace | null>(null);
  const [dayId, setDayId] = useState("");
  const [photosByPlaceId, setPhotosByPlaceId] = useState<Record<string, Photo>>({});
  const [photoMessages, setPhotoMessages] = useState<Record<string, string>>({});
  const [photoBusyPlaceId, setPhotoBusyPlaceId] = useState<string | null>(null);
  const [savedTripId, setSavedTripId] = useState<number | null>(null);
  const [searchBusy, setSearchBusy] = useState(false);
  const [discoverBusy, setDiscoverBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const selectedLocation = locations.find((location) => location.place_id === selectedLocationId);

  useEffect(() => {
    let active = true;
    api.mapConfig().then((config) => {
      if (active) setMapConfig(config);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "Map provider settings unavailable.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedTripId) {
      setTripWorkspace(null);
      return;
    }
    let active = true;
    api.trip(Number(selectedTripId)).then((workspace) => {
      if (!active) return;
      setTripWorkspace(workspace);
      setDayId(String(workspace.trip.days.find((day) => day.id != null)?.id ?? ""));
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "Could not load itinerary days.");
    });
    return () => { active = false; };
  }, [selectedTripId]);

  const search = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!query.trim()) {
      setError("Enter a destination to begin.");
      return;
    }
    setSearchBusy(true);
    setError("");
    setNotice("");
    setSavedTripId(null);
    setPlaces([]);
    setSelectedPlace(null);
    try {
      const result = await api.searchDestination(query.trim());
      setLocations(result.locations);
      setSelectedLocationId(result.locations[0]?.place_id ?? "");
      if (!result.locations.length) setNotice("No matching destination was found. Try adding a region or country.");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Destination search failed.");
    } finally {
      setSearchBusy(false);
    }
  };

  const discover = async () => {
    if (!selectedLocation) return;
    if (!selectedCategories.length) {
      setError("Select at least one place category.");
      return;
    }
    setDiscoverBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api.discoverPlaces(
        selectedLocation.latitude,
        selectedLocation.longitude,
        selectedCategories,
        radius,
      );
      setPlaces(result.places);
      setSelectedPlace(result.places[0] ?? null);
      if (!result.places.length) setNotice("No named mapped places were returned for these categories.");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Mapped place search failed.");
    } finally {
      setDiscoverBusy(false);
    }
  };

  const searchDestinationPhoto = async () => {
    setError("");
    try {
      const result = await api.destinationPhotos(query, 1);
      setDestinationPhoto(result.photos[0] ?? null);
      if (!result.photos.length) setNotice("No licensed Commons image was found.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Destination photo search failed.");
    }
  };

  const choosePlace = async (place: Place) => {
    setSelectedPlace(place);
    try {
      setSelectedPlace(await api.placeDetails(place.place_id));
    } catch (cause) {
      setSelectedPlace(place);
      setNotice(
        cause instanceof Error
          ? `Showing discovery details; refreshed place details are unavailable: ${cause.message}`
          : "Showing discovery details; refreshed place details are unavailable.",
      );
    }
  };

  const findPlacePhoto = async (place: Place) => {
    if (photosByPlaceId[place.place_id]) return;
    setPhotoBusyPlaceId(place.place_id);
    setPhotoMessages((current) => ({ ...current, [place.place_id]: "" }));
    try {
      const result = await api.destinationPhotos(
        `${place.name} ${selectedLocation?.name ?? selectedLocation?.display_name ?? query}`,
        1,
      );
      const photo = result.photos[0];
      if (photo) {
        setPhotosByPlaceId((current) => ({ ...current, [place.place_id]: photo }));
      } else {
        setPhotoMessages((current) => ({
          ...current,
          [place.place_id]: "No licensed Commons image was found.",
        }));
      }
    } catch (cause) {
      setPhotoMessages((current) => ({
        ...current,
        [place.place_id]: cause instanceof Error ? cause.message : "Photo search unavailable.",
      }));
    } finally {
      setPhotoBusyPlaceId(null);
    }
  };

  const beginAdd = async (place: Place) => {
    setSelectedPlace(place);
    setError("");
    setNotice("");
    setSavedTripId(null);
    try {
      const saved = await api.trips();
      setTrips(saved);
      if (!saved.length) {
        setNotice("Save a trip with itinerary days before adding a mapped place.");
        return;
      }
      setSelectedTripId(String(saved[0].id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load saved trips.");
    }
  };

  const addPlace = async () => {
    if (!selectedPlace || !tripWorkspace || !dayId) return;
    setError("");
    try {
      await api.addPlace(
        tripWorkspace.trip.id,
        Number(dayId),
        selectedPlace.place_id,
        photosByPlaceId[selectedPlace.place_id],
      );
      const selectedDay = tripWorkspace.trip.days.find((day) => day.id === Number(dayId));
      setNotice(
        `${selectedPlace.name} was added to Day ${selectedDay?.day_number ?? ""} of ${tripWorkspace.trip.title}.`,
      );
      setSavedTripId(tripWorkspace.trip.id);
      setTripWorkspace(await api.trip(tripWorkspace.trip.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not add this place to the itinerary.");
    }
  };

  return (
    <div>
      <span className="eyebrow">Real places. Open data.</span>
      <h1 className="page-title">Explore a destination</h1>
      <p className="page-intro">
        Search mapped places from OpenStreetMap and licensed image results from
        Wikimedia Commons. Every result keeps its source and retrieval status.
      </p>
      <form className="explore-search card" onSubmit={(event) => void search(event)}>
        <label className="form-field">
          City or destination
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="e.g. Kyoto, Japan" required />
        </label>
        <button className="button" type="submit" disabled={searchBusy}>
          <Search size={16} /> {searchBusy ? "Searching…" : "Search destination"}
        </button>
      </form>

      {error && <ErrorState message={error} />}
      {notice && (
        <div className="notice" role="status">
          {notice}
          {savedTripId !== null && (
            <Link className="text-link" to={`/itinerary/${savedTripId}`}>
              View updated itinerary
            </Link>
          )}
        </div>
      )}
      {locations.length > 0 && (
        <section className="card destination-results">
          <div className="location-select-row">
            <label className="form-field">
              Matching locations
              <select value={selectedLocationId} onChange={(event) => setSelectedLocationId(event.target.value)}>
                {locations.map((location) => (
                  <option key={location.place_id} value={location.place_id}>{location.display_name}</option>
                ))}
              </select>
            </label>
            <span className="pill">{selectedLocation?.cache_status ?? "provider data"}</span>
          </div>
          {selectedLocation?.source_url && (
            <a className="text-link" href={selectedLocation.source_url} target="_blank" rel="noreferrer">
              Open mapped destination <ExternalLink size={13} />
            </a>
          )}
          <div className="destination-photo-action">
            <button className="button button-outline button-small" onClick={() => void searchDestinationPhoto()}>
              Find destination photograph
            </button>
            {destinationPhoto && <PhotoCredit photo={destinationPhoto} compact />}
          </div>
        </section>
      )}

      {selectedLocation && (
        <>
          <section className="card discovery-controls">
            <div className="section-heading compact-heading">
              <div><h2>Places to explore</h2><p>Select categories and a search radius.</p></div>
              <span className="pill">OpenStreetMap mapped data</span>
            </div>
            <div className="checkbox-grid category-grid">
              {categories.map((category) => (
                <label key={category} className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={selectedCategories.includes(category)}
                    onChange={() => setSelectedCategories((current) =>
                      current.includes(category)
                        ? current.filter((value) => value !== category)
                        : [...current, category],
                    )}
                  />
                  {category}
                </label>
              ))}
            </div>
            <div className="discovery-action-row">
              <label className="form-field radius-field">
                Search radius <span>{radius.toLocaleString()} m</span>
                <input type="range" min={500} max={5000} step={500} value={radius} onChange={(event) => setRadius(Number(event.target.value))} />
              </label>
              <button className="button" onClick={() => void discover()} disabled={discoverBusy}>
                {discoverBusy ? "Discovering…" : "Discover mapped places"}
              </button>
            </div>
          </section>

          {discoverBusy && <Loading label="Searching nearby mapped places…" />}
          {places.length > 0 && (
            <>
              <div className="result-meta">
                <span>{places.length} mapped place{places.length === 1 ? "" : "s"}</span>
                <span>{places[0]?.cache_status} · retrieved {places[0]?.retrieved_at}</span>
              </div>
              {mapConfig ? (
                <div className="map-layout">
                  <Suspense fallback={<Loading label="Loading the interactive map…" />}>
                    <MapView
                      center={selectedLocation}
                      places={places}
                      config={mapConfig}
                      selectedPlaceId={selectedPlace?.place_id}
                      onSelectPlace={(place) => void choosePlace(place)}
                      onAddPlace={(place) => void beginAdd(place)}
                    />
                  </Suspense>
                  {selectedPlace ? (
                    <aside className="card selected-place">
                      <span className="eyebrow">Selected mapped place</span>
                      <h3>{selectedPlace.name}</h3>
                      <p>{selectedPlace.category}</p>
                      <p>{selectedPlace.description ?? "No description is supplied in the mapped data."}</p>
                      {selectedPlace.address && <p><b>Address:</b> {selectedPlace.address}</p>}
                      <p>
                        <b>Coordinates:</b> {selectedPlace.latitude.toFixed(5)}, {selectedPlace.longitude.toFixed(5)}
                      </p>
                      {selectedPlace.opening_hours && <p><b>Opening hours:</b> {selectedPlace.opening_hours}</p>}
                      {selectedPlace.website && (
                        <a className="text-link" href={selectedPlace.website} target="_blank" rel="noreferrer">
                          Website <ExternalLink size={13} />
                        </a>
                      )}
                      {selectedPlace.source_url && <a className="text-link" href={selectedPlace.source_url} target="_blank" rel="noreferrer">Open source record <ExternalLink size={13} /></a>}
                      {photosByPlaceId[selectedPlace.place_id] ? (
                        <PhotoCredit photo={photosByPlaceId[selectedPlace.place_id]} compact />
                      ) : (
                        <div className="photo-placeholder selected-place-photo">
                          <span>Licensed photograph not loaded</span>
                          <button
                            className="button button-outline button-small"
                            onClick={() => void findPlacePhoto(selectedPlace)}
                            disabled={photoBusyPlaceId === selectedPlace.place_id}
                          >
                            {photoBusyPlaceId === selectedPlace.place_id ? "Searching…" : "Find licensed photo"}
                          </button>
                        </div>
                      )}
                      {photoMessages[selectedPlace.place_id] && (
                        <p className="notice">{photoMessages[selectedPlace.place_id]}</p>
                      )}
                      <button className="button" onClick={() => void beginAdd(selectedPlace)}>
                        <Plus size={14} /> Add to a trip
                      </button>
                    </aside>
                  ) : null}
                </div>
              ) : <Loading label="Loading map configuration…" />}
              <div className="grid grid-3 place-grid">
                {places.slice(0, 30).map((place) => (
                  <PlaceCard
                    key={place.place_id}
                    place={place}
                    selected={selectedPlace?.place_id === place.place_id}
                    photo={photosByPlaceId[place.place_id]}
                    photoBusy={photoBusyPlaceId === place.place_id}
                    photoMessage={photoMessages[place.place_id]}
                    onSelect={() => void choosePlace(place)}
                    onFindPhoto={() => void findPlacePhoto(place)}
                    onAdd={() => void beginAdd(place)}
                  />
                ))}
              </div>
            </>
          )}
          {!discoverBusy && places.length === 0 && notice === "" && (
            <EmptyState title="Ready when you are" message="Choose categories and discover places near this destination." />
          )}
        </>
      )}

      {selectedTripId && selectedPlace && (
        <section className="card add-place-panel" aria-live="polite">
          <span className="eyebrow">Save a mapped place</span>
          <h2>Add {selectedPlace.name} to a trip</h2>
          <div className="field-grid">
            <label className="form-field">
              Saved trip
              <select value={selectedTripId} onChange={(event) => setSelectedTripId(event.target.value)}>
                {trips.map((trip) => <option key={trip.id} value={trip.id}>{trip.title} · {trip.destination}</option>)}
              </select>
            </label>
            <label className="form-field">
              Itinerary day
              <select value={dayId} onChange={(event) => setDayId(event.target.value)}>
                {(tripWorkspace?.trip.days ?? []).filter((day) => day.id != null).map((day) => (
                  <option key={day.id} value={day.id}>Day {day.day_number}{day.theme ? ` · ${day.theme}` : ""}</option>
                ))}
              </select>
            </label>
          </div>
          {!tripWorkspace?.trip.days.some((day) => day.id != null) && <p className="notice">This trip does not have saved itinerary days yet.</p>}
          <button className="button" onClick={() => void addPlace()} disabled={!dayId}>
            <Plus size={15} /> Add place to itinerary
          </button>
          <p className="muted">Coordinates and OpenStreetMap source metadata are saved with the activity.</p>
        </section>
      )}
      <p className="map-footnote"><MapPin size={14} /> Place data is mapped by OpenStreetMap contributors and may be incomplete or out of date.</p>
    </div>
  );
}
