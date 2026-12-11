import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { EmptyState, ErrorState, Loading } from "../components/Status";
import type { Budget as BudgetData, TripWorkspace } from "../types";

function amount(value: number | null | undefined, currency?: string | null): string {
  if (value == null) return "Unavailable";
  return `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}${currency ? ` ${currency}` : ""}`;
}

export default function BudgetPage() {
  const { tripId } = useParams();
  const id = Number(tripId);
  const [budget, setBudget] = useState<BudgetData | null>(null);
  const [workspace, setWorkspace] = useState<TripWorkspace | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.budget(id), api.trip(id)])
      .then(([budgetResult, tripResult]) => {
        if (!active) return;
        setBudget(budgetResult);
        setWorkspace(tripResult);
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Budget details are unavailable.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id]);

  if (loading) return <Loading label="Loading the saved cost summary…" />;
  if (error) return <ErrorState message={error} />;
  if (!budget || !workspace) return <EmptyState title="Budget unavailable" message="No saved budget details were found for this trip." />;

  const categories = Object.entries(budget.categories);
  const currency = budget.currency;
  return (
    <div>
      <span className="eyebrow">{workspace.trip.title}</span>
      <h1 className="page-title">Budget overview</h1>
      <p className="page-intro">Unavailable cost fields stay unavailable; the app does not treat them as zero.</p>
      <div className="metric-row">
        <div className="metric"><span>Target budget</span><strong>{amount(budget.target_budget, currency)}</strong></div>
        <div className="metric"><span>Estimated total</span><strong>{amount(budget.estimated_total, currency)}</strong></div>
        <div className="metric"><span>{budget.over_budget_by ? "Over budget by" : "Remaining budget"}</span><strong>{budget.over_budget_by ? amount(budget.over_budget_by, currency) : amount(budget.remaining_budget, currency)}</strong></div>
      </div>
      <section className="section-heading"><div><span className="eyebrow">Available categories</span><h2>Cost breakdown</h2></div></section>
      {categories.length ? (
        <div className="grid grid-3">
          {categories.map(([name, value]) => (
            <article className="card cost-card" key={name}>
              <span className="eyebrow">{name.replace(/_/g, " ")}</span>
              <strong>{amount(value, currency)}</strong>
              {budget.is_simulated && <span className="pill simulated">Estimate</span>}
            </article>
          ))}
        </div>
      ) : (
        <EmptyState title="No cost categories yet" message="The planner did not provide a usable breakdown for this trip." />
      )}
      {budget.is_simulated && <p className="notice warning">Some values use simulated travel-tool data. They are planning estimates, not quotes or bookable offers.</p>}
      {budget.disclaimer && <p className="muted">{budget.disclaimer}</p>}
      <div className="card-actions">
        <Link className="button button-outline" to={`/itinerary/${id}`}>Back to itinerary</Link>
        <Link className="button" to={`/assistant/${id}`}>Discuss budget with AI</Link>
      </div>
    </div>
  );
}
