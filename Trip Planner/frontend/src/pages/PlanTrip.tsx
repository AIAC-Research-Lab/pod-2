import { FormEvent, useState } from "react";
import { ArrowRight, Sparkles } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api";
import { Loading } from "../components/Status";
import type { TripWorkspace } from "../types";

const interests = [
  "Beaches",
  "Sightseeing",
  "Food & Culinary",
  "Adventure",
  "Culture & History",
  "Nature & Wildlife",
  "Shopping",
  "Relaxation",
];
const currencies = ["INR", "USD", "EUR"];

function dateOffset(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.toISOString().slice(0, 10);
}

export default function PlanTripPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const prefill = (location.state ?? {}) as Partial<{
    origin: string;
    destination: string;
    start_date: string;
    end_date: string;
    num_travellers: number;
  }>;
  const [origin, setOrigin] = useState(prefill.origin ?? "");
  const [destination, setDestination] = useState(prefill.destination ?? "");
  const [startDate, setStartDate] = useState(prefill.start_date ?? dateOffset(7));
  const [endDate, setEndDate] = useState(prefill.end_date ?? dateOffset(10));
  const [travellers, setTravellers] = useState(prefill.num_travellers ?? 2);
  const [budget, setBudget] = useState(25000);
  const [currency, setCurrency] = useState("INR");
  const [selectedInterests, setSelectedInterests] = useState<string[]>(["Sightseeing"]);
  const [customInterests, setCustomInterests] = useState("");
  const [pace, setPace] = useState("Balanced");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const toggleInterest = (interest: string) => {
    setSelectedInterests((current) =>
      current.includes(interest)
        ? current.filter((value) => value !== interest)
        : [...current, interest],
    );
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const extras = customInterests.split(",").map((value) => value.trim()).filter(Boolean);
    const combined = [...new Set([...selectedInterests, ...extras])];
    if (!combined.length) {
      setError("Choose or enter at least one interest.");
      return;
    }
    if (endDate <= startDate) {
      setError("End date must be after the start date.");
      return;
    }
    if ((new Date(`${endDate}T00:00:00`).getTime() - new Date(`${startDate}T00:00:00`).getTime()) / 86_400_000 + 1 > 30) {
      setError("Trip duration must be between 2 and 30 days.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const workspace: TripWorkspace = await api.planTrip({
        origin,
        destination,
        start_date: startDate,
        end_date: endDate,
        num_travellers: travellers,
        budget_amount: budget,
        currency,
        interests: combined,
        preferences: { pace },
      });
      navigate(`/itinerary/${workspace.trip.id}`);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "The AI planner is unavailable.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="content-narrow">
      <span className="eyebrow">A trip with your name on it</span>
      <h1 className="page-title">Plan your next escape</h1>
      <p className="page-intro">
        Share the essentials. The existing AI planner will create and save an
        itinerary; it won’t invent live fares or hotel availability.
      </p>
      <form className="card planner-form" onSubmit={(event) => void submit(event)}>
        <div className="field-grid">
          <label className="form-field">
            Departure city
            <input value={origin} onChange={(event) => setOrigin(event.target.value)} placeholder="e.g. Bengaluru" required />
          </label>
          <label className="form-field">
            Destination
            <input value={destination} onChange={(event) => setDestination(event.target.value)} placeholder="e.g. Goa" required />
          </label>
          <label className="form-field">
            Start date
            <input type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} required />
          </label>
          <label className="form-field">
            End date
            <input type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} required />
          </label>
          <label className="form-field">
            Travellers
            <input type="number" min={1} max={20} value={travellers} onChange={(event) => setTravellers(Number(event.target.value))} required />
          </label>
          <label className="form-field">
            Total budget
            <input type="number" min={1} step="any" value={budget} onChange={(event) => setBudget(Number(event.target.value))} required />
          </label>
          <label className="form-field">
            Currency
            <select value={currency} onChange={(event) => setCurrency(event.target.value)}>
              {currencies.map((option) => <option key={option}>{option}</option>)}
            </select>
          </label>
          <label className="form-field">
            Travel pace
            <select value={pace} onChange={(event) => setPace(event.target.value)}>
              {["Relaxed", "Balanced", "Full days"].map((option) => <option key={option}>{option}</option>)}
            </select>
          </label>
          <div className="form-field full">
            <span className="field-label">What are you drawn to?</span>
            <div className="checkbox-grid">
              {interests.map((interest) => (
                <label key={interest} className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={selectedInterests.includes(interest)}
                    onChange={() => toggleInterest(interest)}
                  />
                  {interest}
                </label>
              ))}
            </div>
          </div>
          <label className="form-field full">
            Other interests
            <input value={customInterests} onChange={(event) => setCustomInterests(event.target.value)} placeholder="Photography, bookstores, local food…" />
          </label>
        </div>
        {error && <div className="notice error" role="alert">{error}</div>}
        <div className="form-footer">
          <span className="muted"><Sparkles size={14} /> AI suggestions are not verified bookings.</span>
          <button type="submit" className="button" disabled={busy}>
            {busy ? "Planning…" : "Generate itinerary"}
            {!busy && <ArrowRight size={15} />}
          </button>
        </div>
      </form>
      {busy && <Loading label="The AI planner is preparing your itinerary…" />}
    </div>
  );
}
