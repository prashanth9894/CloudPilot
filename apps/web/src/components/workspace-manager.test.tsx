import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, it, expect, vi } from "vitest";
import { WorkspaceManager } from "./workspace-manager";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function setup() {
  const csrf = crypto.randomUUID();
  const team = crypto.randomUUID();
  const guest = crypto.randomUUID();
  const api = vi.fn(async (path: string, options?: RequestInit) => {
    if (path.endsWith("session"))
      return Response.json({
        google_enabled: true,
        account: {
          csrf,
          fresh: true,
          email: "sam@example.org",
          display_name: "Sam",
          identities: [],
          sessions: [],
        },
      });
    if (options?.method === "POST") return new Response(null, { status: 204 });
    return Response.json({
      invitations: [],
      spaces: [
        {
          id: crypto.randomUUID(),
          name: "Personal",
          personal: true,
          role: "owner",
          members: [],
          pending: [],
        },
        {
          id: team,
          name: "Lab",
          personal: false,
          role: "owner",
          pending: [],
          members: [{ id: guest, name: "Lee", role: "viewer", me: false }],
        },
      ],
    });
  });
  vi.stubGlobal("fetch", api);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <WorkspaceManager />
    </QueryClientProvider>,
  );
  return { api, user: userEvent.setup(), csrf, team, guest };
}

it("switches workspaces and confirms owner changes", async () => {
  const { api, user, csrf, team, guest } = setup();
  const select = await screen.findByLabelText("Active workspace");
  expect(screen.queryByText("Invite a member")).toBeNull();
  await user.selectOptions(select, team);
  expect(screen.getByText("Invite a member")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Transfer ownership" }));
  await user.keyboard("{Escape}");
  expect(api).toHaveBeenCalledTimes(2);
  await user.selectOptions(screen.getByLabelText("Role for Lee"), "developer");
  await user.click(screen.getByRole("button", { name: "Confirm" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "/api/auth/workspaces",
      expect.objectContaining({
        headers: expect.objectContaining({ "X-CSRF-Token": csrf }),
        body: JSON.stringify({
          action: "role",
          space: team,
          target: guest,
          role: "developer",
        }),
      }),
    ),
  );
});

it("submits a team name", async () => {
  const { api, user } = setup();
  await user.click(await screen.findByText("New team"));
  await user.type(screen.getByLabelText("Team name"), "Studio");
  await user.click(screen.getByText("Create team"));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "/api/auth/workspaces",
      expect.objectContaining({
        body: JSON.stringify({ action: "create", name: "Studio" }),
      }),
    ),
  );
});
