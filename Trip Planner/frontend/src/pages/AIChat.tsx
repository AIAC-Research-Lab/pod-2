import { FormEvent, useEffect, useState } from "react";
import { Check, MessageCircle, Send, X } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type { ChatProposal, ChatTurn, TripSummary, TripWorkspace } from "../types";

const suggestions = [
  "Regenerate the itinerary with my saved preferences",
  "Optimize the order of mapped activities and report route limitations",
  "Make this trip cheaper using only known costs",
  "Reduce the number of activities each day",
  "Add more sightseeing using verified mapped places where available",
  "Relax the schedule and leave more rest time",
];

function isChatTurn(value: unknown): value is ChatTurn {
  if (!value || typeof value !== "object") return false;
  const turn = value as Record<string, unknown>;
  return (turn.role === "user" || turn.role === "assistant") && typeof turn.content === "string";
}

function stringActivities(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((rawDay) => {
    if (!rawDay || typeof rawDay !== "object") return [];
    const activities = (rawDay as { activities?: unknown }).activities;
    return Array.isArray(activities)
      ? activities.filter((activity): activity is string => typeof activity === "string")
      : [];
  });
}

export default function AssistantPage() {
  const { tripId } = useParams();
  const id = Number(tripId);
  const [workspace, setWorkspace] = useState<TripWorkspace | null>(null);
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [proposal, setProposal] = useState<ChatProposal | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(Boolean(tripId));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    if (!tripId) {
      api.trips().then((items) => { if (active) setTrips(items); })
        .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "Saved trips could not be loaded."); });
      return () => { active = false; };
    }
    if (!Number.isInteger(id) || id < 1) {
      setError("A valid saved trip is required.");
      setLoading(false);
      return () => { active = false; };
    }
    api.trip(id).then((result) => {
      if (!active) return;
      setWorkspace(result);
      const savedMessages = result.agent_state?.messages ?? [];
      setMessages(savedMessages.filter(isChatTurn));
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "The saved trip could not be loaded.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id, tripId]);

  const send = async (event?: FormEvent, suggested?: string) => {
    event?.preventDefault();
    const text = (suggested ?? input).trim();
    if (!workspace || !text || busy) return;
    const userTurn: ChatTurn = { role: "user", content: text };
    const nextMessages = [...messages, userTurn];
    setMessages(nextMessages);
    setInput("");
    setProposal(null);
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const result = await api.chat(workspace.trip.id, text, messages);
      setMessages((current) => [...current, { role: "assistant", content: result.message }]);
      if (result.proposal_id && result.proposal) {
        setProposal(result);
      } else {
        setNotice(result.message);
      }
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "The assistant could not process this request.";
      setError(message);
      setMessages((current) => [...current, { role: "assistant", content: message }]);
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!workspace || !proposal?.proposal_id) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api.confirmReplan(workspace.trip.id, proposal.proposal_id);
      setWorkspace(updated);
      const confirmed: ChatTurn = { role: "assistant", content: "Confirmed. The revised itinerary and agent state are saved." };
      setMessages((current) => [...current, confirmed]);
      setProposal(null);
      setNotice(confirmed.content);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The proposed changes could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  const discard = () => {
    setProposal(null);
    setNotice("Proposal discarded. Your saved itinerary is unchanged.");
  };

  if (loading) return <Loading label="Loading your assistant workspace…" />;
  if (!tripId) {
    return (
      <div>
        <span className="eyebrow">Your travel copilot</span>
        <h1 className="page-title">AI assistant</h1>
        <p className="page-intro">Open a saved itinerary to discuss changes. Proposed changes are previews until you confirm them.</p>
        {!trips.length ? <EmptyState title="No saved trips" message="Plan a trip first, then return to your assistant." /> : (
          <div className="grid grid-2">
            {trips.map((trip) => (
              <article className="card" key={trip.id}>
                <h3>{trip.title}</h3>
                <p>{trip.destination} · {trip.num_days} days</p>
                <Link className="button" to={`/assistant/${trip.id}`}>Open assistant</Link>
              </article>
            ))}
          </div>
        )}
        {error && <ErrorState message={error} />}
      </div>
    );
  }
  if (error && !workspace) return <ErrorState message={error} />;
  if (!workspace) return <EmptyState title="Trip unavailable" message="Choose a saved trip to begin." />;

  const pendingResult = proposal?.proposal;
  const proposedSummary = typeof pendingResult?.message === "string" ? pendingResult.message : proposal?.message;
  const pendingItinerary = Array.isArray(pendingResult?.itinerary) ? pendingResult.itinerary : [];
  const currentActivities = workspace.trip.days.flatMap((day) => day.items.map((item) => item.title));
  const proposedActivities = stringActivities(pendingItinerary);
  const currentActivitySet = new Set(currentActivities);
  const proposedActivitySet = new Set(proposedActivities);
  const addedActivities = proposedActivities.filter((activity) => !currentActivitySet.has(activity));
  const removedActivities = currentActivities.filter((activity) => !proposedActivitySet.has(activity));
  const activityOrderChanged = currentActivities.join("\u0000") !== proposedActivities.join("\u0000");
  const proposalWarnings = Array.isArray(pendingResult?.warnings)
    ? pendingResult.warnings.filter((warning): warning is string => typeof warning === "string")
    : [];
  const oldTotal = workspace.agent_state?.cost_estimate?.total_amount;
  const newCost = pendingResult?.cost_estimate;
  const newTotal = newCost && typeof newCost === "object" && "total_amount" in newCost
    ? newCost.total_amount
    : null;
  const oldSubtotal = workspace.agent_state?.cost_estimate?.subtotal_amount;
  const newSubtotal = newCost && typeof newCost === "object" && "subtotal_amount" in newCost
    ? newCost.subtotal_amount
    : null;
  const currency = newCost && typeof newCost === "object" && "currency" in newCost && typeof newCost.currency === "string"
    ? newCost.currency
    : workspace.agent_state?.cost_estimate?.currency ?? "";
  const hasFullCostComparison = typeof oldTotal === "number" && typeof newTotal === "number";
  const currentComparable = hasFullCostComparison ? oldTotal : oldSubtotal;
  const proposedComparable = hasFullCostComparison ? newTotal : newSubtotal;
  const budgetDelta = typeof currentComparable === "number" && typeof proposedComparable === "number"
    ? proposedComparable - currentComparable
    : null;

  return (
    <div className="chat-page">
      <span className="eyebrow">Your travel copilot</span>
      <h1 className="page-title">Let’s tune the plan</h1>
      <p className="page-intro">
        {workspace.trip.title} · {workspace.trip.destination}. Ask for a change;
        review the preview before it updates your saved itinerary.
      </p>
      <div className="chat-panel card">
        <div className="chat-header">
          <div className="chat-avatar"><MessageCircle size={19} /></div>
          <div><strong>Fieldnotes assistant</strong><span>Changes are only saved after confirmation</span></div>
          <Link className="text-link" to={`/itinerary/${workspace.trip.id}`}>View itinerary</Link>
        </div>
        <div className="suggestion-row">
          {suggestions.map((suggestion) => (
            <button key={suggestion} className="suggestion-chip" onClick={() => void send(undefined, suggestion)} disabled={busy}>
              {suggestion}
            </button>
          ))}
        </div>
        <div className="chat-messages" aria-live="polite">
          {!messages.length && (
            <div className="chat-bubble assistant">
              Tell me what you would like to adjust. I’ll prepare a proposal and
              show the updated itinerary and available cost impact before saving.
            </div>
          )}
          {messages.map((message, index) => (
            <div className={`chat-bubble ${message.role}`} key={`${index}-${message.content.slice(0, 20)}`}>
              {message.content}
            </div>
          ))}
          {busy && <div className="chat-bubble assistant"><span className="loading-inline">Thinking…</span></div>}
        </div>
        {proposal && (
          <section className="proposal-card">
            <div className="proposal-heading">
              <div><span className="eyebrow">Review before saving</span><h2>Proposed trip update</h2></div>
              <span className="pill">Preview only</span>
            </div>
            <p>{proposedSummary}</p>
            <div className="proposal-cost">
              <span>
                Current {hasFullCostComparison ? "estimate" : "known-cost subtotal"}:{" "}
                {typeof currentComparable === "number"
                  ? `${currentComparable.toLocaleString()} ${currency}`
                  : "Unavailable"}
              </span>
              <span>
                Proposed {hasFullCostComparison ? "estimate" : "known-cost subtotal"}:{" "}
                {typeof proposedComparable === "number"
                  ? `${proposedComparable.toLocaleString()} ${currency}`
                  : "Unavailable"}
              </span>
              <strong>
                {hasFullCostComparison ? "Budget impact" : "Known-subtotal change"}:{" "}
                {budgetDelta === null
                  ? "Unavailable"
                  : `${budgetDelta > 0 ? "+" : ""}${budgetDelta.toLocaleString()} ${currency}`}
              </strong>
            </div>
            {pendingItinerary.length > 0 && (
              <div className="proposal-days">
                {pendingItinerary.map((rawDay, index) => {
                  if (!rawDay || typeof rawDay !== "object") return null;
                  const day = rawDay as {
                    date?: unknown;
                    activities?: unknown;
                    weather_note?: unknown;
                    warnings?: unknown;
                  };
                  const activities = Array.isArray(day.activities) ? day.activities.filter((value): value is string => typeof value === "string") : [];
                  return (
                    <div className="proposal-day" key={`${String(day.date)}-${index}`}>
                      <strong>Day {index + 1} · {typeof day.date === "string" ? day.date : "Date unavailable"}</strong>
                      <ul>{activities.map((activity) => <li key={activity}>{activity}</li>)}</ul>
                      {typeof day.weather_note === "string" && (
                        <p className="notice warning">Weather alternative suggestion · unconfirmed: {day.weather_note}</p>
                      )}
                      {Array.isArray(day.warnings) && day.warnings
                        .filter((warning): warning is string => typeof warning === "string")
                        .map((warning) => <p className="muted" key={warning}>{warning}</p>)}
                    </div>
                  );
                })}
              </div>
            )}
            {(addedActivities.length > 0 || removedActivities.length > 0 || activityOrderChanged) && (
              <div className="proposal-diff">
                <h3>What changes in this proposal</h3>
                {activityOrderChanged && (
                  <p>
                    <strong>Proposed sequence:</strong>{" "}
                    {proposedActivities.join(" → ") || "No activities"}
                  </p>
                )}
                {addedActivities.length > 0 && (
                  <p><strong>Added:</strong> {addedActivities.join(", ")}</p>
                )}
                {removedActivities.length > 0 && (
                  <p><strong>Removed:</strong> {removedActivities.join(", ")}</p>
                )}
              </div>
            )}
            {proposalWarnings.length > 0 && (
              <ul className="planning-warning-list">
                {proposalWarnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}
              </ul>
            )}
            {!hasFullCostComparison && (
              <p className="notice warning">
                Full trip cost is unverified. Unknown categories are omitted from this subtotal, not treated as zero.
              </p>
            )}
            <div className="card-actions">
              <button className="button" onClick={() => void confirm()} disabled={busy}><Check size={15} /> Confirm & apply</button>
              <button className="button button-outline" onClick={discard} disabled={busy}><X size={15} /> Discard proposal</button>
            </div>
          </section>
        )}
        {error && <div className="notice error" role="alert">{error}</div>}
        {notice && <div className="notice" role="status">{notice}</div>}
        <form className="chat-entry" onSubmit={(event) => void send(event)}>
          <label className="sr-only" htmlFor="assistant-message">Message the travel assistant</label>
          <textarea
            id="assistant-message"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Ask to adjust your trip…"
            maxLength={2000}
          />
          <button className="button" disabled={busy || !input.trim()} aria-label="Send message"><Send size={16} /></button>
        </form>
      </div>
    </div>
  );
}
