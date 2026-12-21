import { test, expect } from "@playwright/test";

test("preview renders the selected commit in a sandbox", async ({ page }) => {
  const id = "11111111-1111-4111-8111-111111111111";
  const sha = "b".repeat(40);
  const now = "2026-12-21T12:00:00Z";
  const base = `/api/v1/organizations/${id}/projects`;
  const env = `${base}/${id}/environments`;
  const fixtures: Record<string, unknown> = {
    "/api/auth/session": {
      google_enabled: false,
      account: {
        display_name: "Ada",
        email: "ada@example.org",
        csrf: "csrf-token",
        fresh: true,
        identities: [],
        sessions: [],
      },
    },
    "/api/auth/workspaces": {
      spaces: [
        {
          id,
          name: "Test",
          personal: false,
          role: "owner",
          members: [],
          pending: [],
        },
      ],
      invitations: [],
    },
    [base]: [
      {
        id,
        organization_id: id,
        slug: "ocean",
        config: { github_repository_full_name: "fixture/ocean" },
        created_at: now,
        archived_at: null,
      },
    ],
    [env]: [
      {
        id,
        project_id: id,
        name: "local",
        kind: "preview",
        created_at: now,
        expires_at: null,
      },
    ],
    [`${env}/${id}/deployments`]: [
      {
        id,
        environment_id: id,
        source_id: null,
        request_key: id,
        operation: "preview",
        commit_sha: sha,
        branch: "main",
        image_digest: null,
        status: "successful",
        rehearsal: true,
        created_at: now,
        finished_at: now,
      },
    ],
  };
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    if (
      url.pathname.endsWith("/fixture/ocean/file") &&
      url.searchParams.get("ref") === sha &&
      url.searchParams.get("path") === "index.html"
    )
      return route.fulfill({
        json: {
          ref: sha,
          path: "index.html",
          size: 32,
          content: "<h1>Ocean</h1><style>h1{color:blue}</style>",
        },
      });
    return route.fulfill({ json: fixtures[url.pathname] ?? [] });
  });
  await page.goto("/projects");
  await page.getByRole("button", { name: "Preview HTML" }).press("Enter");
  const heading = page
    .frameLocator("iframe[sandbox]")
    .getByRole("heading", { name: "Ocean" });
  await expect(heading).toBeVisible();
  await expect(heading).toHaveCSS("color", "rgb(0, 0, 255)");
  expect(
    await page
      .locator("iframe")
      .evaluate((el) => el.getBoundingClientRect().right),
  ).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.getByRole("button", { name: "Close preview" }).click();
  await expect(page.locator("iframe")).toHaveCount(0);
});
