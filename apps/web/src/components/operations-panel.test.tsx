import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OperationsPanel } from "./operations-panel";

function renderOps() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <OperationsPanel />
    </QueryClientProvider>,
  );
}

describe("OperationsPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders summary, notifications, and audit events for an owner", async () => {
    const orgId = "11111111-1111-4111-8111-111111111111";
    const depId = "22222222-2222-4222-8222-222222222222";
    const evId = "33333333-3333-4333-8333-333333333333";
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
                csrf: "csrf",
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
        if (url.endsWith("/summary")) {
          return Promise.resolve(
            Response.json({
              organization_id: orgId,
              github_connected: true,
              projects_active: 2,
              projects_archived: 1,
              environments_production: 1,
              environments_preview: 1,
              previews_expired: 0,
              deployments_by_status: { successful: 1 },
            }),
          );
        }
        if (url.endsWith("/notifications")) {
          return Promise.resolve(
            Response.json([
              {
                dedupe_key: `deployment:${depId}:successful`,
                deployment_id: depId,
                project_slug: "web-app",
                environment_name: "prod",
                environment_kind: "production",
                operation: "promote",
                status: "successful",
                commit_sha: "abcdef1234567890",
                rehearsal: true,
                timestamp: now,
              },
            ]),
          );
        }
        if (url.endsWith("/audit")) {
          return Promise.resolve(
            Response.json([
              {
                id: evId,
                actor_id: null,
                action: "project.created",
                target_id: null,
                request_id: "req123",
                created_at: now,
              },
            ]),
          );
        }
        return Promise.resolve(Response.json([], { status: 404 }));
      }),
    );

    renderOps();
    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeVisible();
      expect(screen.getByText("web-app")).toBeVisible();
      expect(screen.getByText("project.created")).toBeVisible();
    });
  });
});
