import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import type { Page } from "@playwright/test";

test.use({ baseURL: "http://127.0.0.1:3310", trace: "off" });

async function verifyRepositoryReview(page: Page) {
  const sha = "a".repeat(40);
  await page.route("**/api/auth/github/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("/status/")) {
      return route.fulfill({
        json: {
          configured: true,
          connected: true,
          github_login: "fixture",
          builder_enabled: false,
        },
      });
    }
    if (url.pathname.endsWith("/branches")) {
      if (url.pathname.includes("/empty/")) return route.fulfill({ json: [] });
      return route.fulfill({
        json: ["main", "offline"].map((name) => ({ name, protected: false })),
      });
    }
    if (url.pathname.endsWith("/auto-analyze")) {
      if (url.searchParams.get("ref") === "offline") {
        return route.fulfill({
          status: 502,
          json: { detail: "Review temporarily unavailable" },
        });
      }
      return route.fulfill({
        json: {
          commit_sha: sha,
          detected_file: null,
          file_tree: [],
          plan: null,
          policy: null,
        },
      });
    }
    if (url.searchParams.has("page")) {
      return route.fulfill({
        json: [
          {
            id: 2,
            name: "empty",
            owner: "fixture",
            full_name: "fixture/empty",
            default_branch: "main",
            archived: false,
            private: false,
            language: null,
            updated_at: null,
          },
          {
            id: 1,
            name: "sample",
            owner: "fixture",
            full_name: "fixture/sample",
            default_branch: "main",
            archived: false,
            private: true,
            language: null,
            updated_at: null,
          },
        ],
      });
    }
    return route.abort();
  });
  await page.goto("/projects");
  await expect(page.getByLabel("GitHub installation ID")).toHaveCount(0);
  await expect(page.getByText(/GITHUB_CLIENT_SECRET/)).toHaveCount(0);
  await page.getByRole("button", { name: "Add new project" }).press("Enter");
  await page.getByRole("button", { name: /fixture\/empty/ }).click();
  await expect(page.getByText(/repository is empty/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Import and run/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: /Change repository/ }).click();
  await page.getByLabel("Search GitHub repositories").fill("sample");
  await expect(
    page.getByRole("button", { name: /fixture\/empty/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: /fixture\/sample/ }).press("Enter");
  await expect(page.getByText(sha)).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Download ZIP" }),
  ).toHaveAttribute("href", new RegExp(sha + "$"));
  await page.getByLabel(/Dockerfile \(review/).fill("FROM scratch");
  await expect(
    page.getByRole("button", { name: "Import and run rehearsal" }),
  ).toBeEnabled();
  await expect(page.getByText(/runs local rehearsals/)).toBeVisible();
  const panel = page.getByRole("region", { name: "Deploy from GitHub" });
  expect(
    await panel.evaluate((el) => el.scrollWidth - el.clientWidth),
  ).toBeLessThanOrEqual(1);
  await page.getByLabel("Repository branch").selectOption("offline");
  await expect(page.getByText("Review temporarily unavailable")).toBeVisible();
  await expect(page.getByText(sha)).toHaveCount(0);
  await page.unroute("**/api/auth/github/**");
}

function disposableWorker() {
  const project = process.env.CP_BROWSER_PROJECT ?? "";
  if (!/^cp-browser-[a-f0-9]{12}$/.test(project)) {
    throw new Error("Run scripts/test-rehearsals.ps1 in a disposable project");
  }
  const docker = (...args: string[]) =>
    execFileSync("docker", args, { encoding: "utf8", timeout: 15000 }).trim();
  const id = docker(
    "ps",
    "--quiet",
    "--no-trunc",
    "--filter",
    `label=com.docker.compose.project=${project}`,
    "--filter",
    "label=com.docker.compose.service=worker",
  );
  if (!/^[a-f0-9]{64}$/.test(id)) throw new Error("Expected one test worker");
  return {
    interrupt: () => docker("kill", id),
    restart: () => docker("start", id),
    status: () => docker("inspect", "--format", "{{.State.Status}}", id),
  };
}

test("signed-in rehearsal, worker recovery, cancellation and rollback", async ({
  page,
}) => {
  test.setTimeout(120000);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.route("https://accounts.google.com/**", async (route) => {
    const params = new URL(route.request().url()).searchParams;
    const callback = new URL("http://127.0.0.1:3310/api/auth/callback");
    expect(params.get("redirect_uri")).toBe(callback.href);
    callback.searchParams.set("state", params.get("state")!);
    callback.searchParams.set("code", params.get("code_challenge")!);
    await route.fulfill({ status: 302, headers: { location: callback.href } });
  });
  await page.goto("/account");
  await button("Continue with Google").click();
  await expect(page.getByText("Connected Google accounts")).toBeVisible();
  await verifyRepositoryReview(page);
  await page.goto("/projects");
  await button("Add new project").press("Enter");
  await button("Create empty project").click();
  await page.getByLabel(/Project slug/).fill("test-app");
  await button("Create project").click();
  await page.getByLabel("Environment name").fill("pr-1");
  await button("Add environment").click();
  const queue = async (sha: string) => {
    await page.getByLabel("Commit SHA").fill(sha);
    await button("Queue rehearsal").click();
  };
  await queue("1234567890ab");
  await button("Cancel").click();
  await button("Confirm cancel").click();
  const cancelled = page.getByText(/^cancelled$/i).and(page.locator("strong"));
  await expect(cancelled).toBeVisible();
  await queue("abcdef123456");
  await expect(button("Events")).toHaveCount(2);
  await button("Events").first().click();
  const history = page.getByRole("listitem").filter({
    hasText: /Queued local rehearsal|Local simulation:/,
  });
  if (test.info().project.name === "desktop") {
    const worker = disposableWorker();
    await expect(page.getByText(/Local simulation: analyzing/)).toBeVisible({
      timeout: 15000,
    });
    worker.interrupt();
    try {
      await expect.poll(worker.status).toBe("exited");
      await page.reload();
      await expect(button("Events")).toHaveCount(2);
      await button("Events").first().click();
      await expect(page.getByText(/Local simulation: analyzing/)).toBeVisible();
      const paused = await history.allTextContents();
      expect(paused.length).toBeLessThan(8);
      // Stay offline for more than a full three-second scheduler interval.
      await new Promise((resolve) => setTimeout(resolve, 4000));
      await page.reload();
      await expect(button("Events")).toHaveCount(2);
      await button("Events").first().click();
      await expect(history).toHaveText(paused);
      expect(worker.status()).toBe("exited");
    } finally {
      worker.restart();
    }
  }
  await expect(page.getByText(/Local simulation: successful/)).toBeVisible({
    timeout: 60000,
  });
  await expect(history).toHaveText([
    /Queued local rehearsal preview/,
    /Local simulation: analyzing$/,
    /Local simulation: building$/,
    /Local simulation: scanning$/,
    /Local simulation: pushing$/,
    /Local simulation: deploying$/,
    /Local simulation: verifying$/,
    /Local simulation: successful$/,
  ]);
  await button("Rollback").click();
  await expect(button("Rollback")).toHaveCount(2, { timeout: 25000 });
  await page.reload();
  await expect(button("Rollback")).toHaveCount(2);
  await expect(cancelled).toBeVisible();
});
