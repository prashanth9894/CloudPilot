import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectsManager } from "./projects-manager";

function renderManager() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ProjectsManager />
    </QueryClientProvider>,
  );
}

describe("ProjectsManager", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("prompts signed-out visitors to sign in", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json({ google_enabled: false, account: null }),
        ),
    );
    renderManager();
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /sign in to manage projects/i }),
      ).toBeVisible();
    });
  });

  it("loads projects, environments, deployments, and masked variables for an owner", async () => {
    const orgId = "11111111-1111-4111-8111-111111111111";
    const projId = "22222222-2222-4222-8222-222222222222";
    const envId = "33333333-3333-4333-8333-333333333333";
    const depId = "44444444-4444-4444-8444-444444444444";
    const reqKey = "55555555-5555-4555-8555-555555555555";
    const now = "2026-12-21T10:00:00Z";

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url === "/api/auth/session") {
          return Promise.resolve(
            Response.json({
              google_enabled: false,
              account: {
                display_name: "Ada",
                email: "ada@example.org",
                csrf: "csrf-token",
                fresh: true,
                identities: [],
                sessions: [],
              },
            }),
          );
        }
        if (url === "/api/auth/workspaces") {
          return Promise.resolve(
            Response.json({
              spaces: [
                {
                  id: orgId,
                  name: "Studio",
                  personal: false,
                  role: "owner",
                  members: [],
                  pending: [],
                },
              ],
              invitations: [],
            }),
          );
        }
        if (url === `/api/v1/organizations/${orgId}/projects`) {
          return Promise.resolve(
            Response.json([
              {
                id: projId,
                organization_id: orgId,
                slug: "web-app",
                config: {},
                created_at: now,
                archived_at: null,
              },
            ]),
          );
        }
        if (url.endsWith("/environments")) {
          return Promise.resolve(
            Response.json([
              {
                id: envId,
                project_id: projId,
                name: "prod",
                kind: "production",
                created_at: now,
                expires_at: null,
              },
            ]),
          );
        }
        if (url.includes("/deployments?")) {
          return Promise.resolve(
            Response.json([
              {
                id: depId,
                environment_id: envId,
                source_id: null,
                request_key: reqKey,
                operation: "promote",
                commit_sha: "abcdef1234567890",
                branch: "main",
                image_digest: null,
                status: "queued",
                rehearsal: true,
                created_at: now,
                finished_at: null,
              },
            ]),
          );
        }
        if (url.endsWith("/variables")) {
          return Promise.resolve(
            Response.json([
              { name: "DATABASE_URL", masked: "••••••••", created_at: now },
            ]),
          );
        }
        if (url.startsWith("/api/auth/github/status/")) {
          return Promise.resolve(
            Response.json({
              configured: false,
              connected: false,
              github_login: null,
              builder_enabled: false,
            }),
          );
        }
        if (url.startsWith("/api/auth/catalog/")) {
          return Promise.resolve(
            Response.json(
              { detail: "GitHub repository catalog is not configured." },
              { status: 503 },
            ),
          );
        }
        return Promise.resolve(Response.json([], { status: 404 }));
      }),
    );

    renderManager();
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "web-app" })).toBeVisible();
      expect(screen.getByText(/abcdef123456/i)).toBeVisible();
      expect(screen.getByText("DATABASE_URL")).toBeVisible();
      expect(screen.getByText("••••••••")).toBeVisible();
    });
  });
});
