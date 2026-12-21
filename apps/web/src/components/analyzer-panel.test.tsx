import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnalyzerPanel } from "./analyzer-panel";

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AnalyzerPanel />
    </QueryClientProvider>,
  );
}

describe("AnalyzerPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("submits manifest and displays plan, dockerfile, and cost warning", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          framework: "Next.js",
          runtime: "Node 22",
          manager: "npm",
          port: 3000,
          build: "npm run build",
          start: "npm run start",
          dependencies: 2,
          dockerfile: "FROM node:22-bookworm-slim\nUSER node\n",
          notes: ["Review only."],
          cpu: 0.5,
          memory_mib: 1024,
          reason: "SSR baseline.",
          cost_inr: 1500,
          over_budget: true,
        }),
      ),
    );

    renderPanel();
    await user.click(screen.getByRole("button", { name: /analyze manifest/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Next.js" })).toBeVisible();
    });
    expect(screen.getByText(/INR 1500\.00 \(over budget\)/i)).toBeVisible();
    expect(screen.getByText(/FROM node:22-bookworm-slim/i)).toBeVisible();
  });

  it("shows API failure message cleanly", async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(
            { detail: "Use a valid package.json object." },
            { status: 422 },
          ),
        ),
    );

    renderPanel();
    await user.click(screen.getByRole("button", { name: /analyze manifest/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Use a valid package.json object.",
      );
    });
  });

  it("validates empty manifest client-side without calling fetch", async () => {
    const user = userEvent.setup();
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);

    renderPanel();
    await user.clear(screen.getByLabelText("File contents"));
    await user.click(screen.getByRole("button", { name: /analyze manifest/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Paste a manifest or Dockerfile.",
    );
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
