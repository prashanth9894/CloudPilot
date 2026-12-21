import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GitHubPicker } from "./github-picker";

const ORG_ID = "11111111-1111-4111-8111-111111111111";
const PROJ_ID = "22222222-2222-4222-8222-222222222222";
const PROJECT = {
  id: PROJ_ID,
  organization_id: ORG_ID,
  slug: "web-app",
  config: {},
  created_at: "2026-12-21T10:00:00Z",
  archived_at: null,
};

function renderPicker(onBound = vi.fn()) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <GitHubPicker
        orgId={ORG_ID}
        project={PROJECT}
        csrf="csrf-123"
        canManage
        onBound={onBound}
      />
    </QueryClientProvider>,
  );
}

describe("GitHubPicker", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("explains setup clearly when GitHub App is not configured (503)", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json(
            { detail: "GitHub repository catalog is not configured." },
            { status: 503 },
          ),
        ),
    );
    renderPicker();
    await waitFor(() => {
      expect(screen.getByText(/Use Add new project/)).toBeVisible();
      expect(screen.queryByText(/GITHUB_APP_ID/)).toBeNull();
    });
  });

  it("selects a repo, analyzes it, and binds it to the project", async () => {
    const user = userEvent.setup();
    const onBound = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url === `/api/auth/catalog/${ORG_ID}`) {
          return Promise.resolve(
            Response.json({
              repositories: [
                {
                  id: 42,
                  name: "web",
                  full_name: "acme/web",
                  private: true,
                  archived: false,
                  default_branch: "main",
                },
              ],
              next_cursor: null,
            }),
          );
        }
        if (url.endsWith("/branches")) {
          return Promise.resolve(
            Response.json({
              branches: [{ name: "main", protected: true }],
              next_cursor: null,
            }),
          );
        }
        if (url.endsWith("/analyze")) {
          return Promise.resolve(
            Response.json({
              framework: "Next.js",
              runtime: "Node 22",
              manager: "npm",
              port: 3000,
              build: "npm run build",
              start: "npm run start",
              dependencies: 2,
              dockerfile: "FROM node:22-bookworm-slim\nUSER node\n",
              notes: [],
              cpu: 0.5,
              memory_mib: 1024,
              reason: "SSR",
              cost_inr: null,
              over_budget: false,
            }),
          );
        }
        if (url.endsWith("/repository")) {
          return Promise.resolve(Response.json(PROJECT));
        }
        return Promise.resolve(Response.json({}, { status: 404 }));
      }),
    );

    renderPicker(onBound);
    await waitFor(() => {
      expect(screen.getByLabelText("Repository")).toBeVisible();
    });
    await user.selectOptions(screen.getByLabelText("Repository"), "42");
    await user.click(screen.getByRole("button", { name: /analyze repo/i }));
    await waitFor(() => {
      expect(screen.getByText(/Next\.js · Node 22/i)).toBeVisible();
    });
    await user.click(screen.getByRole("button", { name: /bind repository/i }));
    await waitFor(() => {
      expect(onBound).toHaveBeenCalledTimes(1);
    });
  });
});
