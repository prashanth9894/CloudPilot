import { test, expect } from "@playwright/test";
test("landing, documentation, theme and live stack", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "From commit",
  );
  await page.evaluate(() => document.fonts.ready);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.screenshot({ path: info.outputPath("home.png") });
  await page.getByRole("link", { name: "Read docs" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Explore CloudPilot locally",
  );
  await page.getByRole("link", { name: "CloudPilot home" }).click();
  await page.getByRole("link", { name: "Explore dashboard" }).click();
  await expect(page.getByText("Online", { exact: true })).toHaveCount(3);
  await expect(page.getByText("Demo workspace")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.screenshot({ path: info.outputPath("dashboard.png") });
  await page.getByLabel("Toggle color theme").click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByText("Online", { exact: true })).toHaveCount(3);
  await page.screenshot({ path: info.outputPath("dark.png") });
  expect(errors).toEqual([]);
});
test("navigate, filter, open a release and switch workspace", async ({
  page,
}) => {
  await page.goto("/dashboard");
  await expect(page.getByText("Online", { exact: true })).toHaveCount(3);
  if (page.viewportSize()!.width < 901)
    await page.getByRole("button", { name: "Navigation" }).click();
  else {
    await page.getByLabel("Toggle sidebar").click();
    await expect(page.getByLabel("Toggle sidebar")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await page.keyboard.press("Control+k");
  }
  await page.getByLabel("Search commands").fill("docs-site");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("row")).toHaveCount(2);
  await page.getByRole("button", { name: /View docs-site/ }).click();
  await expect(page.getByRole("dialog")).toContainText("Refresh dependencies");
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: /View docs-site/ }),
  ).toBeFocused();
  await page.getByLabel("Sample workspace").selectOption("1");
  await expect(
    page.getByText("inventory-api", { exact: true }).first(),
  ).toBeVisible();
  await page.getByLabel("Activity period").selectOption("30");
  await expect(page.getByLabel("Activity period")).toHaveValue("30");
});
test("service failure is visible and recoverable", async ({ page }) => {
  await page.route("**/api/ready", (route) =>
    route.fulfill({ status: 502, body: "{}" }),
  );
  await page.goto("/dashboard");
  await expect(page.getByText(/Cannot reach the API/)).toBeVisible();
  await page.unroute("**/api/ready");
  await page.getByLabel("Refresh service health").click();
  await expect(page.getByText("Online", { exact: true })).toHaveCount(3);
});
