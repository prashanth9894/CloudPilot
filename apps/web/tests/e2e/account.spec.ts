import { test, expect } from "@playwright/test";

test("account entry is separate from the public demo", async ({
  page,
}, info) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Account", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Sign-in and security" }),
  ).toBeVisible();
  const state = await page.request.get("/api/auth/session");
  expect(state.status()).toBe(200);
  expect(state.headers()["cache-control"]).toContain("no-store");
  const config = await state.json();
  expect(config.account).toBeNull();
  if (!config.google_enabled) {
    await expect(
      page.getByText("Google sign-in is not configured"),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Continue with Google" }),
    ).toHaveCount(0);
  }
  await page.screenshot({ path: info.outputPath("account.png") });
  await page.getByRole("link", { name: "Explore demo dashboard →" }).click();
  await expect(page.getByText("Demo workspace")).toBeVisible();
  await page.getByRole("link", { name: "Account", exact: true }).click();
  await page.getByRole("link", { name: "Account guide" }).click();
  await expect(page.locator("#accounts")).toBeVisible();
});

test("account loading and API failure recover", async ({ page }) => {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/auth/session", async (route) => {
    await wait;
    await route.fulfill({ status: 503, body: "{}" });
  });
  await page.goto("/account", { waitUntil: "domcontentloaded" });
  await expect(page.getByText("Loading account…")).toBeVisible();
  release();
  await expect(
    page.getByRole("alert").filter({ hasText: "Account service unavailable" }),
  ).toBeVisible();
  await page.unroute("**/api/auth/session");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: "Account guide" })).toBeVisible();
});

test("account edits require sign-in and callback failures remove query parameters", async ({
  page,
}) => {
  await page.goto("/account");
  const status = await page.evaluate(
    async () =>
      (
        await fetch("/api/auth/profile", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ display_name: "CloudPilot" }),
        })
      ).status,
  );
  expect(status).toBe(401);
  await page.goto("/api/auth/callback?error=access_denied");
  await expect(page).toHaveURL(/\/account\?error=signin$/);
  await expect(page.getByText(/could not be completed/)).toBeVisible();
});

test("private workspaces stay separate from public examples", async ({
  page,
}) => {
  await page.goto("/workspaces");
  await expect(
    page.getByRole("heading", { name: "Sign in to manage your workspaces" }),
  ).toBeVisible();
  expect((await page.request.get("/api/auth/workspaces")).status()).toBe(401);
  await page.getByRole("link", { name: "Go to account" }).click();
  await expect(page).toHaveURL(/\/account$/);
});
