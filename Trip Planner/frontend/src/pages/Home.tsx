import { FormEvent, useEffect, useState } from "react";
import { ArrowRight, CalendarDays, MapPin, Search, Users } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api";
import PhotoCredit from "../components/PhotoCredit";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type { HomeData } from "../types";

function futureDate(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

export default function HomePage() {
  const navigate = useNavigate();
  const [data, setData] = useState<HomeData | null>(null);
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [startDate, setStartDate] = useState(futureDate(7));
  const [endDate, setEndDate] = useState(futureDate(10));
  const [travellers, setTravellers] = useState(2);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [matches, setMatches] = useState<string[]>([]);

  const loadHome = async () => {
    setLoading(true);
    setLoadError("");
    try {
      setData(await api.home());
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "Homepage data is unavailable.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadHome();
  }, []);

  const searchDestination = async () => {
    if (!destination.trim()) {
      setSearchError("Enter a destination to search.");
      return;
    }
    setSearchBusy(true);
    setSearchError("");
    try {
      const result = await api.searchHome(destination.trim());
      setMatches(result.locations.map((location) => location.display_name));
      if (result.locations.length === 0) setSearchError("No matching mapped destinations were found.");
    } catch (error) {
      setSearchError(error instanceof ApiError ? error.message : "Destination search is unavailable.");
    } finally {
      setSearchBusy(false);
    }
  };

  const submitExplore = (event: FormEvent) => {
    event.preventDefault();
    if (endDate <= startDate) {
      setSearchError("Choose an end date after the start date.");
      return;
    }
    navigate(`/explore?destination=${encodeURIComponent(destination.trim())}`);
  };

  const openPlanner = () => {
    navigate("/plan", {
      state: {
        origin,
        destination,
        start_date: startDate,
        end_date: endDate,
        num_travellers: travellers,
      },
    });
  };

  const heroPhoto = data?.popular_destinations.find((item) => item.photo)?.photo;

  return (
    <div>
      <section
        className={`hero ${heroPhoto ? "has-image" : ""}`}
        style={heroPhoto ? { "--hero-image": `url("${heroPhoto.thumbnail_url}")` } as React.CSSProperties : undefined}
      >
        <div className="hero-content">
          <div className="hero-kicker">Slow down. Go further.</div>
          <h1>Your next adventure starts here.</h1>
          <p>
            Thoughtful itineraries, real mapped places, and a little help from your
            personal travel planner.
          </p>
          {heroPhoto && (
            <div className="hero-photo-credit">
              {heroPhoto.author ? `Photo: ${heroPhoto.author}` : "Wikimedia Commons image"}
              {heroPhoto.license ? ` · ${heroPhoto.license}` : ""}
              {" · "}
              <a href={heroPhoto.source_page_url} target="_blank" rel="noreferrer">Source</a>
            </div>
          )}
          <form className="search-panel" onSubmit={submitExplore}>
            <div className="search-field">
              <label htmlFor="home-origin">From</label>
              <div className="input-icon">
                <MapPin size={15} aria-hidden="true" />
                <input id="home-origin" value={origin} onChange={(event) => setOrigin(event.target.value)} placeholder="Departure city" />
              </div>
            </div>
            <div className="search-field">
              <label htmlFor="home-destination">Going to</label>
              <div className="input-icon">
                <MapPin size={15} aria-hidden="true" />
                <input
                  id="home-destination"
                  value={destination}
                  onChange={(event) => {
                    setDestination(event.target.value);
                    setMatches([]);
                  }}
                  placeholder="Where to?"
                  required
                />
              </div>
            </div>
            <div className="search-field">
              <label htmlFor="home-dates">Dates</label>
              <div className="input-icon">
                <CalendarDays size={15} aria-hidden="true" />
                <input
                  id="home-dates"
                  type="date"
                  value={startDate}
                  onChange={(event) => setStartDate(event.target.value)}
                  aria-label="Start date"
                  required
                />
              </div>
              <input
                className="home-end-date"
                type="date"
                value={endDate}
                onChange={(event) => setEndDate(event.target.value)}
                aria-label="End date"
                required
              />
            </div>
            <div className="search-field travellers-field">
              <label htmlFor="home-travellers">Travellers</label>
              <div className="input-icon">
                <Users size={15} aria-hidden="true" />
                <select
                  id="home-travellers"
                  value={travellers}
                  onChange={(event) => setTravellers(Number(event.target.value))}
                >
                  {Array.from({ length: 10 }, (_, index) => index + 1).map((count) => (
                    <option key={count} value={count}>{count} {count === 1 ? "traveller" : "travellers"}</option>
                  ))}
                </select>
              </div>
            </div>
            <button type="submit" className="button search-button">
              <Search size={16} aria-hidden="true" />
              Explore
            </button>
          </form>
          <div className="hero-actions">
            <button className="button button-light" onClick={openPlanner}>
              Plan Trip <ArrowRight size={15} aria-hidden="true" />
            </button>
            <button
              className="button button-ghost"
              onClick={() => void searchDestination()}
              disabled={searchBusy}
            >
              {searchBusy ? "Searching…" : "Search destination"}
            </button>
          </div>
          {searchError && <p className="hero-message" role="status">{searchError}</p>}
          {matches.length > 0 && (
            <div className="home-matches" aria-label="Mapped destination matches">
              {matches.slice(0, 4).map((match) => (
                <button key={match} onClick={() => setDestination(match)}>
                  {match}
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="section-heading">
        <div>
          <span className="eyebrow">Find your somewhere</span>
          <h2>Places worth wandering</h2>
          <p>Destination inspiration with source-linked photographs.</p>
        </div>
        <Link className="text-link" to="/explore">Explore all <ArrowRight size={15} /></Link>
      </section>
      {loading && <Loading label="Gathering destination inspiration…" />}
      {loadError && <ErrorState message={loadError} retry={() => void loadHome()} />}
      {!loading && !loadError && (
        <div className="grid grid-4">
          {(data?.popular_destinations ?? []).map((item) => (
            <article key={item.destination} className="card destination-card">
              {item.photo ? <PhotoCredit photo={item.photo} compact /> : <div className="photo-placeholder">No licensed photograph available</div>}
              <div className="destination-info">
                <span className="eyebrow">
                  {item.basis === "saved_trips" ? `${item.saved_trip_count} saved trips` : "Curated inspiration"}
                </span>
                <h3>{item.destination}</h3>
                <button className="button button-outline button-small" onClick={() => setDestination(item.destination)}>
                  Use destination
                </button>
              </div>
            </article>
          ))}
          {!data?.popular_destinations.length && (
            <EmptyState title="A fresh page" message="Destination inspiration will appear here when available." />
          )}
        </div>
      )}

      <section className="section-heading">
        <div>
          <span className="eyebrow">Pick up where you left off</span>
          <h2>Your recent trips</h2>
          <p>Saved itineraries stay in your SQLite travel library.</p>
        </div>
        <Link className="text-link" to="/trips">My trips <ArrowRight size={15} /></Link>
      </section>
      {loading ? <Loading label="Loading your saved trips…" /> : null}
      {!loading && !loadError && (
        <div className="grid grid-3">
          {(data?.recent_trips ?? []).map((trip) => (
            <article className="card recent-trip-card" key={trip.id}>
              <span className="pill">Saved itinerary</span>
              <h3>{trip.title}</h3>
              <p>{trip.destination}</p>
              <div className="muted">
                {trip.start_date ?? "Dates not set"}{trip.end_date ? ` — ${trip.end_date}` : ""}
                {" · "}{trip.num_travellers} travellers
              </div>
              <Link className="button button-outline button-small" to={`/itinerary/${trip.id}`}>
                Open trip <ArrowRight size={14} />
              </Link>
            </article>
          ))}
          {!data?.recent_trips.length && (
            <EmptyState title="No saved trips yet" message="Start a plan and your recent itineraries will live here." />
          )}
        </div>
      )}
    </div>
  );
}
