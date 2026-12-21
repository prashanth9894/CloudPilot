import "@testing-library/jest-dom/vitest";
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi, afterEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AccountPanel } from "./account-panel";

const identity = crypto.randomUUID(),
  session = crypto.randomUUID();
const account = {
  display_name: "Sam",
  email: "sam@example.org",
  csrf: crypto.randomUUID(),
  fresh: true,
  identities: [
    { id: identity, email: "sam@example.org", current: true },
    { id: crypto.randomUUID(), email: "other@example.org", current: false },
  ],
  sessions: [
    {
      id: session,
      current: false,
      created_at: "2026-01-01T01:00:00Z",
      last_seen: "2026-01-01T01:01:00Z",
    },
  ],
};
function setup() {
  const api = vi.fn(async (path: string, options?: RequestInit) => {
    if (path === "/api/auth/session")
      return Response.json({ google_enabled: true, account });
    return new Response(null, { status: options?.method ? 204 : 400 });
  });
  vi.stubGlobal("fetch", api);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AccountPanel />
    </QueryClientProvider>,
  );
  return { api, user: userEvent.setup() };
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("validates locally and sends a CSRF-bound profile change", async () => {
  const { user, api } = setup();
  const name = await screen.findByRole("textbox", { name: "Display name" });
  await user.clear(name);
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Enter a name.")).toBeVisible();
  await user.type(name, "Ada");
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "/api/auth/profile",
      expect.objectContaining({
        method: "PATCH",
        headers: expect.objectContaining({ "X-CSRF-Token": account.csrf }),
        body: JSON.stringify({ display_name: "Ada" }),
      }),
    ),
  );
});
it("confirms revocation and permits cancelling a disconnect", async () => {
  const { user, api } = setup();
  await user.click(await screen.findByRole("button", { name: "Disconnect" }));
  await user.keyboard("{Escape}");
  expect(api).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("button", { name: "Revoke session" }));
  const dialog = screen.getByRole("dialog");
  await user.click(
    within(dialog).getByRole("button", { name: "Revoke session" }),
  );
  await waitFor(() =>
    expect(api).toHaveBeenCalledWith(
      "/api/auth/sessions/" + session,
      expect.objectContaining({ method: "DELETE" }),
    ),
  );
});
