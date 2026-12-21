import { test, expect } from "@playwright/test";

test("analyze page inspects sample manifest and runs recommender", async ({
  page,
}) => {
  await page.goto("/analyze");
  await expect(
    page.getByRole("heading", { name: "Manifest Analyzer" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize()!.width);

  await page.getByRole("button", { name: /analyze manifest/i }).click();
  await expect(page.getByRole("heading", { name: "Next.js" })).toBeVisible();
  await expect(page.getByText(/Suggested Dockerfile/i)).toBeVisible();

  await page.getByRole("button", { name: /recommend capacity/i }).click();
  const capacity = page.getByRole("region", { name: "Capacity recommender" });
  await expect(capacity.getByText(/vCPU · .* MiB · INR/i)).toBeVisible();
});

test("projects and operations isolate signed-out visitors", async ({
  page,
}) => {
  await page.goto("/projects");
  await expect(
    page.getByRole("heading", { name: /sign in to manage projects/i }),
  ).toBeVisible();

  await page.goto("/operations");
  await expect(
    page.getByRole("heading", { name: /sign in to inspect operations/i }),
  ).toBeVisible();
});
