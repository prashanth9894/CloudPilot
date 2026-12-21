import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RecommenderPanel } from "./recommender-panel";

function renderRecommender() {
  const client = new QueryClient({
    defaultOptions: { mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <RecommenderPanel />
    </QueryClientProvider>,
  );
}

describe("RecommenderPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("requests a deterministic recommendation and displays warnings", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          rules_version: "2026-12-v1",
          workload: "api",
          region: "ap-south-1",
          cpu: 0.25,
          memory_mib: 512,
          estimated_hours: 720,
          hourly_inr: 1.25,
          estimated_cost_inr: 900,
          over_budget: false,
          rationale: "Base tier for 'api' workload.",
          assumptions: ["Planning estimate only."],
          warnings: [
            "Missing telemetry; recommendation uses baseline defaults only.",
          ],
        }),
      ),
    );

    renderRecommender();
    await user.click(
      screen.getByRole("button", { name: /recommend capacity/i }),
    );
    await waitFor(() => {
      expect(screen.getByText(/0\.25 vCPU · 512 MiB/i)).toBeVisible();
      expect(screen.getByText(/Missing telemetry/i)).toBeVisible();
    });
  });
});
