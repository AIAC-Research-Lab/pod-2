import { FormEvent, useEffect, useState } from "react";
import { ArrowRight, Pencil, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type { TripSummary } from "../types";

export default function MyTripsPage() {
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);

  const loadTrips = async () => {
    setLoading(true);
    setError("");
    try {
      setTrips(await api.trips());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Saved trips could not be loaded.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { void loadTrips(); }, []);

  const saveTitle = async (event: FormEvent, tripId: number) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.updateTrip(tripId, { title });
      setEditingId(null);
      await loadTrips();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Trip details could not be updated.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (trip: TripSummary) => {
    if (!window.confirm(`Delete “${trip.title}” and its saved itinerary?`)) return;
    setError("");
    try {
      await api.deleteTrip(trip.id);
      setTrips((current) => current.filter((item) => item.id !== trip.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Trip could not be deleted.");
    }
  };

  return (
    <div>
      <span className="eyebrow">Your travel library</span>
      <h1 className="page-title">My trips</h1>
      <p className="page-intro">Saved plans from your SQLite library, with their dates, traveller count, and budget when available.</p>
      {error && <ErrorState message={error} retry={() => void loadTrips()} />}
      {loading && <Loading label="Loading saved trips…" />}
      {!loading && !error && !trips.length && (
        <EmptyState title="Nothing saved yet" message="Plan your first trip and it will appear here." />
      )}
      {!loading && trips.length > 0 && (
        <div className="grid grid-2">
          {trips.map((trip) => (
            <article className="card trip-card" key={trip.id}>
              <div className="trip-card-top">
                <span className="pill">Saved</span>
                <button className="icon-button danger-icon" aria-label={`Delete ${trip.title}`} onClick={() => void remove(trip)}>
                  <Trash2 size={16} />
                </button>
              </div>
              {editingId === trip.id ? (
                <form onSubmit={(event) => void saveTitle(event, trip.id)}>
                  <label className="form-field">Trip title<input value={title} onChange={(event) => setTitle(event.target.value)} required /></label>
                  <div className="card-actions">
                    <button className="button button-small" disabled={busy}>Save title</button>
                    <button type="button" className="button button-outline button-small" onClick={() => setEditingId(null)}>Cancel</button>
                  </div>
                </form>
              ) : (
                <>
                  <h3>{trip.title}</h3>
                  <p>{trip.destination}</p>
                  <div className="trip-meta">
                    <span>{trip.start_date ?? "Dates not set"}{trip.end_date ? ` — ${trip.end_date}` : ""}</span>
                    <span>{trip.num_travellers} travellers · {trip.num_days} days</span>
                    {trip.budget && <span>Target: {trip.budget}</span>}
                  </div>
                  <div className="card-actions">
                    <Link className="button button-small" to={`/itinerary/${trip.id}`}>Open trip <ArrowRight size={14} /></Link>
                    <button className="button button-outline button-small" onClick={() => { setEditingId(trip.id); setTitle(trip.title); }}>
                      <Pencil size={14} /> Edit title
                    </button>
                    <Link className="button button-outline button-small" to={`/budget/${trip.id}`}>Budget</Link>
                  </div>
                </>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
