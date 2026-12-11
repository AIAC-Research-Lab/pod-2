import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AIChatPage from "./AIChat";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function response(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => payload,
  } as Response;
}

describe("Itinerary replanning proposals", () => {
  it("offers planning controls and keeps optimization changes as an unconfirmed preview", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/trips/4") {
        return Promise.resolve(response({
          trip: {
            id: 4,
            title: "Kyoto weekend",
            destination: "Kyoto",
            origin: "Osaka",
            start_date: "2027-05-01",
            end_date: "2027-05-02",
            num_days: 2,
            num_travellers: 2,
            interests: ["culture"],
            preferences: {},
            created_at: "",
            updated_at: "",
            days: [
              {
                id: 1,
                day_number: 1,
                date: "2027-05-01",
                items: [{ id: 1, order_index: 1, title: "Old temple visit" }],
              },
            ],
          },
          thread_id: "trip-4",
          agent_state: {
            messages: [],
            cost_estimate: { total_amount: null, subtotal_amount: 300, currency: "JPY" },
          },
          agent_context: {},
        }));
      }
      if (url === "/api/trips/4/chat") {
        return Promise.resolve(response({
          status: "proposal",
          message: "A reordered draft is ready to review.",
          proposal_id: "proposal-token-123456",
          proposal: {
            message: "Mapped stops were reordered; route data is approximate.",
            itinerary: [
              { date: "2027-05-01", activities: ["New mapped museum"] },
              { date: "2027-05-02", activities: ["New evening walk"] },
            ],
            cost_estimate: { total_amount: null, subtotal_amount: 280, currency: "JPY" },
            warnings: ["Driving routes are approximate; opening hours are unverified."],
          },
        }));
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={["/assistant/4"]}>
        <Routes>
          <Route path="/assistant/:tripId" element={<AIChatPage />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(await screen.findByRole("button", { name: /Optimize the order of mapped activities/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Optimize the order of mapped activities/ }));

    expect(await screen.findByRole("heading", { name: "Proposed trip update" })).toBeInTheDocument();
    expect(screen.getByText("New mapped museum")).toBeInTheDocument();
    const diff = screen.getByRole("heading", { name: "What changes in this proposal" }).parentElement;
    expect(diff).toHaveTextContent("Added: New mapped museum");
    expect(diff).toHaveTextContent("Removed: Old temple visit");
    expect(screen.getByText(/opening hours are unverified/)).toBeInTheDocument();
    expect(screen.getByText(/Proposed known-cost subtotal: 280 JPY/)).toBeInTheDocument();
    expect(screen.getByText(/Known-subtotal change: -20 JPY/)).toBeInTheDocument();
    expect(screen.getByText(/Unknown categories are omitted from this subtotal/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/trips/4/chat",
      expect.objectContaining({ method: "POST" }),
    );
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/api/trips/4/replan",
      expect.anything(),
    );

    await user.click(screen.getByRole("button", { name: "Discard proposal" }));
    await waitFor(() => {
      expect(screen.getByText("Proposal discarded. Your saved itinerary is unchanged.")).toBeInTheDocument();
    });
  });
});
