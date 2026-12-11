import { FormEvent, lazy, Suspense, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, MapPin, Pencil, Save, Trash2 } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import PhotoCredit from "../components/PhotoCredit";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type {
  AccommodationSelection,
  AgentRoute,
  DestinationLocation,
  ItineraryDay,
  MapConfig,
  Photo,
  TripWorkspace,
} from "../types";

const MapView = lazy(() => import("../components/MapView"));

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isAccommodationSelection(
  value: unknown,
): value is AccommodationSelection {
  if (!isRecord(value)) return false;
  const photo = value.photo;
  const validPhoto =
    photo === undefined ||
    (isRecord(photo) &&
      typeof photo.thumbnail_url === "string" &&
      typeof photo.title === "string" &&
      typeof photo.source_page_url === "string");
  return (
    typeof value.property_id === "string" &&
    typeof value.name === "string" &&
    typeof value.property_type === "string" &&
    typeof value.latitude === "number" &&
    Number.isFinite(value.latitude) &&
    typeof value.longitude === "number" &&
    Number.isFinite(value.longitude) &&
    typeof value.check_in === "string" &&
    typeof value.check_out === "string" &&
    Number.isInteger(value.guests) &&
    Number.isInteger(value.rooms) &&
    Array.isArray(value.amenities) &&
    value.amenities.every((amenity) => typeof amenity === "string") &&
    typeof value.provider === "string" &&
    typeof value.source === "string" &&
    typeof value.source_url === "string" &&
    typeof value.retrieved_at === "string" &&
    typeof value.cache_status === "string" &&
    typeof value.saved_at === "string" &&
    validPhoto
  );
}

function formatRouteStatus(status: string): string {
  return status.replace(/_/g, " ");
}

function photoSupportsPlaceIdentity(photo: Photo, placeName: string): boolean {
  const normalize = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const normalizedName = normalize(placeName);
  return normalizedName.length >= 5 && normalize(photo.title).includes(normalizedName);
}

export default function ItineraryPage() {
  const { tripId } = useParams();
  const id = Number(tripId);
  const [workspace, setWorkspace] = useState<TripWorkspace | null>(null);
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [activityPhotos, setActivityPhotos] = useState<Record<string, Photo | null>>({});
  const [mapConfig, setMapConfig] = useState<MapConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editingItem, setEditingItem] = useState<number | null>(null);
  const [editedTitle, setEditedTitle] = useState("");
  const [editedTripTitle, setEditedTripTitle] = useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const result = await api.trip(id);
      setWorkspace(result);
      setEditedTripTitle(result.trip.title);
      api.mapConfig().then(setMapConfig).catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "Map provider settings are unavailable.");
      });
      const photos = await api.destinationPhotos(result.trip.destination, 1).catch(() => null);
      setPhoto(photos?.photos[0] ?? null);
      const mappedItems = new Map<string, { title: string; placeId: string }>();
      for (const day of result.trip.days) {
        for (const item of day.items) {
          const placeId = item.metadata?.place_id;
          if (typeof placeId === "string" && !mappedItems.has(placeId)) {
            mappedItems.set(placeId, { title: item.title, placeId });
          }
        }
      }
      const photoEntries = await Promise.all(
        [...mappedItems.values()].slice(0, 6).map(async ({ title, placeId }) => {
          const result = await api.destinationPhotos(title, 1).catch(() => null);
          const matched = result?.photos.find((candidate) =>
            photoSupportsPlaceIdentity(candidate, title),
          );
          return [placeId, matched ?? null] as const;
        }),
      );
      setActivityPhotos(Object.fromEntries(photoEntries));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The saved itinerary could not be loaded.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (Number.isInteger(id) && id > 0) void load();
    else {
      setError("A valid saved trip is required to open an itinerary.");
      setLoading(false);
    }
  }, [id]);

  const mappedPlaces = useMemo(() => {
    const records: Array<{ day: ItineraryDay; item: ItineraryDay["items"][number] }> = [];
    for (const day of workspace?.trip.days ?? []) {
      for (const item of day.items) {
        if (
          typeof item.metadata?.latitude === "number" &&
          typeof item.metadata?.longitude === "number"
        ) {
          records.push({ day, item });
        }
      }
    }
    return records;
  }, [workspace]);

  const mapCenter: DestinationLocation | null = useMemo(() => {
    const first = mappedPlaces[0]?.item;
    if (!first?.metadata) return null;
    return {
      place_id: String(first.metadata.place_id ?? `activity-${first.id}`),
      name: first.title,
      display_name: first.location ?? first.title,
      latitude: first.metadata.latitude as number,
      longitude: first.metadata.longitude as number,
      source: String(first.metadata.source ?? "Saved mapped place"),
    };
  }, [mappedPlaces]);

  const routeLines = useMemo(() => {
    const routes = workspace?.agent_state?.optimization?.routes_by_date ?? {};
    return Object.values(routes).flatMap((route: AgentRoute) => {
      const coordinates = route.geometry?.coordinates;
      if (!Array.isArray(coordinates)) return [];
      const line = coordinates.flatMap((coordinate) => {
        if (
          coordinate.length < 2 ||
          !Number.isFinite(coordinate[0]) ||
          !Number.isFinite(coordinate[1])
        ) return [];
        return [[coordinate[1], coordinate[0]] as [number, number]];
      });
      return line.length > 1 ? [line] : [];
    });
  }, [workspace]);

  const mapPlaces = useMemo(
    () => mappedPlaces.map(({ day, item }) => ({
      place_id: String(item.metadata?.place_id ?? `activity-${item.id}`),
      name: item.title,
      category: item.category ?? "Itinerary activity",
      latitude: item.metadata?.latitude as number,
      longitude: item.metadata?.longitude as number,
      address: item.location ?? undefined,
      source: String(item.metadata?.source ?? "Saved itinerary"),
      source_url: typeof item.metadata?.source_url === "string" ? item.metadata.source_url : undefined,
      retrieved_at: day.date ?? undefined,
    })),
    [mappedPlaces],
  );

  const saveTripTitle = async (event: FormEvent) => {
    event.preventDefault();
    if (!workspace) return;
    setBusy(true);
    setError("");
    try {
      setWorkspace(await api.updateTrip(workspace.trip.id, { title: editedTripTitle }));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Trip title could not be updated.");
    } finally {
      setBusy(false);
    }
  };

  const saveActivity = async (event: FormEvent, itemId: number) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.updateActivity(itemId, { title: editedTitle });
      setEditingItem(null);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Activity could not be updated.");
    } finally {
      setBusy(false);
    }
  };

  const deleteActivity = async (itemId?: number) => {
    if (!itemId) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteActivity(itemId);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Activity could not be deleted.");
    } finally {
      setBusy(false);
    }
  };

  const moveActivity = async (dayIndex: number, itemIndex: number, offset: -1 | 1) => {
    if (!workspace) return;
    const days = structuredClone(workspace.trip.days);
    const items = days[dayIndex].items;
    const nextIndex = itemIndex + offset;
    if (nextIndex < 0 || nextIndex >= items.length) return;
    [items[itemIndex], items[nextIndex]] = [items[nextIndex], items[itemIndex]];
    items.forEach((item, index) => { item.order_index = index + 1; });
    setBusy(true);
    setError("");
    try {
      await api.replaceItinerary(workspace.trip.id, days);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Activity order could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <Loading label="Loading your saved itinerary…" />;
  if (error && !workspace) return <ErrorState message={error} />;
  if (!workspace) return <EmptyState title="Trip unavailable" message="This itinerary could not be found." />;

  const { trip } = workspace;
  const travelData = workspace.agent_state?.travel_data ?? {};
  const estimate = workspace.agent_state?.cost_estimate;
  const weather = travelData.weather;
  const optimization = workspace.agent_state?.optimization;
  const planningWarnings = workspace.agent_state?.warnings ?? [];
  const savedAccommodationValue = trip.preferences.selected_accommodation;
  const savedAccommodation = isAccommodationSelection(savedAccommodationValue)
    ? savedAccommodationValue
    : null;

  return (
    <div>
      <div className="itinerary-topline">
        <div>
          <span className="eyebrow">Saved itinerary · {trip.num_days} days</span>
          <h1 className="page-title">{trip.destination}</h1>
          <p className="page-intro">
            {trip.origin ? `${trip.origin} → ` : ""}{trip.destination}
            {trip.start_date ? ` · ${trip.start_date}` : ""}
            {trip.end_date ? ` — ${trip.end_date}` : ""}
            {` · ${trip.num_travellers} travellers`}
          </p>
        </div>
        <div className="itinerary-links">
          <Link className="button button-outline" to={`/budget/${trip.id}`}>View budget</Link>
          <Link className="button" to={`/assistant/${trip.id}`}>Ask the assistant</Link>
        </div>
      </div>
      {error && <ErrorState message={error} />}
      <form className="trip-title-form" onSubmit={(event) => void saveTripTitle(event)}>
        <label className="form-field">
          Trip name
          <input value={editedTripTitle} onChange={(event) => setEditedTripTitle(event.target.value)} />
        </label>
        <button className="button button-outline button-small" disabled={busy}><Save size={14} /> Save title</button>
      </form>

      <div className="itinerary-summary-grid">
        {photo ? <PhotoCredit photo={photo} compact /> : <div className="photo-placeholder">No licensed destination photo found</div>}
        <div className="card">
          <span className="eyebrow">Plan notes</span>
          <h3>Trip overview</h3>
          <p>{trip.summary ?? "No trip summary has been saved."}</p>
          <p className="muted">Interests: {trip.interests.length ? trip.interests.join(", ") : "Not specified"}</p>
          {estimate?.total_amount != null && (
            <div className="metric">
              <span>Known trip total · {estimate.currency ?? "currency unavailable"}</span>
              <strong>{estimate.total_amount.toLocaleString()}</strong>
            </div>
          )}
          {estimate?.total_amount == null && estimate?.subtotal_amount != null && (
            <div className="metric">
              <span>Known-cost subtotal · {estimate.currency ?? "currency unavailable"}</span>
              <strong>{estimate.subtotal_amount.toLocaleString()}</strong>
            </div>
          )}
          {estimate?.within_budget == null && (
            <p className="notice warning">
              Budget feasibility is unverified
              {estimate?.missing_categories?.length
                ? ` · missing: ${estimate.missing_categories.join(", ")}`
                : ""}
              .
            </p>
          )}
          {estimate?.is_simulated && <p className="notice warning">Estimate includes simulated provider data; this is not a live quote.</p>}
          {weather?.summary && (
            <p className="notice">
              {weather.summary}
              {weather.simulated ? " (simulated)" : ""}
            </p>
          )}
          {optimization && (
            <p className="notice">
              Route planning: {formatRouteStatus(optimization.status ?? "unavailable")}.
              {" "}Driving routes are not activity opening-hour confirmations.
            </p>
          )}
          {planningWarnings.length > 0 && (
            <ul className="planning-warning-list">
              {planningWarnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}
            </ul>
          )}
        </div>
      </div>

      {savedAccommodation && (
        <section className="accommodation-saved-card">
          <div>
            <span className="eyebrow">Saved accommodation · mapped data</span>
            <h2>{savedAccommodation.name}</h2>
            <p>
              {savedAccommodation.property_type.replace(/_/g, " ")}
              {savedAccommodation.property_type === "resort"
                ? " · luxury classification not verified"
                : ""}
            </p>
            {(savedAccommodation.address || savedAccommodation.locality) && (
              <p>{savedAccommodation.address ?? savedAccommodation.locality}</p>
            )}
            <p>
              {savedAccommodation.check_in} → {savedAccommodation.check_out}
              {" · "}{savedAccommodation.guests} guests
              {" · "}{savedAccommodation.rooms} room
              {savedAccommodation.rooms === 1 ? "" : "s"}
            </p>
            {savedAccommodation.amenities.length > 0 && (
              <p>Mapped amenities: {savedAccommodation.amenities.join(", ")}</p>
            )}
            <p className="muted">
              Price and room availability unavailable – visit property website to check.
            </p>
            <div className="stays-property-links">
              {savedAccommodation.website && (
                <a href={savedAccommodation.website} target="_blank" rel="noreferrer">
                  Property website
                </a>
              )}
              <a href={savedAccommodation.source_url} target="_blank" rel="noreferrer">
                OpenStreetMap record
              </a>
            </div>
          </div>
          <PhotoCredit photo={savedAccommodation.photo} compact />
        </section>
      )}

      <section className="section-heading">
        <div><span className="eyebrow">The days ahead</span><h2>Your itinerary</h2></div>
        <Link className="text-link" to="/explore">Discover mapped places <MapPin size={14} /></Link>
      </section>
      {!trip.days.length && <EmptyState title="No itinerary days yet" message="Add or generate itinerary days to begin." />}
      <div className="itinerary-days">
        {trip.days.map((day, dayIndex) => {
          const dailyNote = day.date
            ? workspace.agent_state?.daily_notes?.[day.date]
            : undefined;
          const dayRoute = day.date
            ? optimization?.routes_by_date?.[day.date]
            : undefined;
          return (
          <section className="day-section" key={day.id ?? day.day_number}>
            <header className="day-heading">
              <span className="day-number">{String(day.day_number).padStart(2, "0")}</span>
              <div><h3>Day {day.day_number}{day.theme ? ` — ${day.theme}` : ""}</h3><span>{day.date ?? "Date not set"}</span></div>
            </header>
            {dailyNote?.weather_note && (
              <p className="notice warning">
                Weather alternative suggestion · unconfirmed: {dailyNote.weather_note}
              </p>
            )}
            {dailyNote?.warnings?.length ? (
              <ul className="planning-warning-list">
                {dailyNote.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            ) : null}
            {!day.items.length && <p className="muted">No activities saved for this day.</p>}
            {dayRoute && (
              <div className="day-route-summary">
                <strong>Route · {formatRouteStatus(dayRoute.status)}</strong>
                {dayRoute.distance_km != null && (
                  <span>{dayRoute.distance_km} km</span>
                )}
                {dayRoute.duration_seconds != null && (
                  <span>{Math.round(dayRoute.duration_seconds / 60)} min estimated driving</span>
                )}
                {dayRoute.warnings?.map((warning) => (
                  <small key={warning}>{warning}</small>
                ))}
                {typeof dayRoute.source_url === "string" && (
                  <a href={dayRoute.source_url} target="_blank" rel="noreferrer">
                    Route source
                  </a>
                )}
              </div>
            )}
            {(["morning", "afternoon", "evening", "unscheduled"] as const).map((slot) => {
              const items = day.items
                .map((item, itemIndex) => ({ item, itemIndex }))
                .filter(({ item }) => {
                  const itemSlot = item.time_slot?.toLowerCase();
                  const isScheduled = itemSlot === "morning" || itemSlot === "afternoon" || itemSlot === "evening";
                  return slot === "unscheduled"
                    ? !isScheduled
                    : itemSlot === slot;
                });
              if (!items.length) return null;
              return (
                <section className="activity-slot" key={`${day.id ?? day.day_number}-${slot}`}>
                  <h4>{slot === "unscheduled" ? "Flexible / unscheduled" : slot}</h4>
                  <div className="activity-list">
                    {items.map(({ item, itemIndex }) => (
                      <article className="activity-card" key={item.id ?? `${day.day_number}-${item.order_index}`}>
                        <div className="activity-card-header">
                          <div className="activity-order">{String(item.order_index).padStart(2, "0")}</div>
                          <div className="activity-body">
                            {editingItem === item.id ? (
                              <form className="activity-edit" onSubmit={(event) => item.id && void saveActivity(event, item.id)}>
                                <label className="form-field">Activity title<input value={editedTitle} onChange={(event) => setEditedTitle(event.target.value)} autoFocus /></label>
                                <button className="button button-small" disabled={busy}>Save</button>
                              </form>
                            ) : (
                              <>
                                <h4>{item.title}</h4>
                                <div className="activity-meta">
                                  {[item.time_slot, item.category, item.location].filter(Boolean).join(" · ") || "No additional details saved"}
                                </div>
                                {item.description && <p>{item.description}</p>}
                                {typeof item.estimated_cost === "number" && (
                                  <span className="muted">Estimated activity cost: {item.estimated_cost.toLocaleString()} {estimate?.currency ?? ""}</span>
                                )}
                                {typeof item.metadata?.duration_minutes === "number" && (
                                  <span className="muted">AI-estimated visit length: {item.metadata.duration_minutes} min</span>
                                )}
                                {item.metadata?.activity_status === "suggestion" && (
                                  <span className="pill">AI suggestion · place not verified</span>
                                )}
                                {item.metadata?.place_id && (
                                  <span className="pill">Mapped location · {String(item.metadata.source ?? "Provider source")}</span>
                                )}
                                {typeof item.metadata?.place_id === "string" && (
                                  <div className="activity-photo">
                                    <PhotoCredit photo={activityPhotos[item.metadata.place_id] ?? null} compact />
                                    {activityPhotos[item.metadata.place_id] && (
                                      <small>Photograph matched to the mapped place name · Wikimedia Commons</small>
                                    )}
                                  </div>
                                )}
                                {item.metadata?.schedule_status === "unverified" && (
                                  <span className="pill">Schedule unverified</span>
                                )}
                                {item.metadata?.schedule_status === "mapped_hours_unverified" && (
                                  <span className="pill">
                                    Mapped hours unverified
                                    {typeof item.metadata.opening_hours === "string"
                                      ? ` · ${item.metadata.opening_hours}`
                                      : ""}
                                  </span>
                                )}
                                {typeof item.metadata?.source_url === "string" && (
                                  <a className="text-link" href={item.metadata.source_url} target="_blank" rel="noreferrer">
                                    View place source
                                  </a>
                                )}
                              </>
                            )}
                          </div>
                          <div className="activity-actions">
                            {itemIndex > 0 && <button className="icon-button" aria-label={`Move ${item.title} up`} onClick={() => void moveActivity(dayIndex, itemIndex, -1)} disabled={busy}><ArrowUp size={15} /></button>}
                            {itemIndex < day.items.length - 1 && <button className="icon-button" aria-label={`Move ${item.title} down`} onClick={() => void moveActivity(dayIndex, itemIndex, 1)} disabled={busy}><ArrowDown size={15} /></button>}
                            {item.id && <button className="icon-button" aria-label={`Edit ${item.title}`} onClick={() => { setEditingItem(item.id ?? null); setEditedTitle(item.title); }}><Pencil size={15} /></button>}
                            {item.id && <button className="icon-button danger-icon" aria-label={`Remove ${item.title}`} onClick={() => void deleteActivity(item.id)} disabled={busy}><Trash2 size={15} /></button>}
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                </section>
              );
            })}
          </section>
          );
        })}
      </div>

      {mappedPlaces.length > 0 && mapCenter && mapConfig && (
        <section>
          <div className="section-heading"><div><span className="eyebrow">Saved coordinates</span><h2>Places on your map</h2></div></div>
          <Suspense fallback={<Loading label="Loading saved locations…" />}>
            <MapView
              center={mapCenter}
              places={mapPlaces}
              routeLines={routeLines}
              config={mapConfig}
            />
          </Suspense>
        </section>
      )}
    </div>
  );
}
