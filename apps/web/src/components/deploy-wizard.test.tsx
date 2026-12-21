import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DeployWizard } from "./deploy-wizard";

const ORG_ID = "11111111-1111-4111-8111-111111111111";

function renderWizard(onDeployed = vi.fn(), callbackFailed = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <DeployWizard
        callbackFailed={callbackFailed}
        orgId={ORG_ID}
        csrf="csrf-123"
        canDeploy
        onDeployed={onDeployed}
      />
    </QueryClientProvider>,
  );
}

describe("DeployWizard", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("opens GitHub repository selection without asking for installation IDs", async () => {
    const installation =
      "https://github.com/apps/cloudpilot-test/installations/new";
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          configured: false,
          connected: false,
          github_login: null,
          builder_enabled: false,
          installation_url: installation,
        }),
      ),
    );
    renderWizard();
    expect(
      await screen.findByRole("link", {
        name: /choose repositories on github/i,
      }),
    ).toHaveAttribute("href", installation);
    expect(
      screen.queryByText(/GITHUB_CLIENT|VARIABLE_KEY|\.env|installation ID/i),
    ).toBeNull();
  });

  it("shows Connect GitHub button when OAuth is configured but not connected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json({
          configured: true,
          connected: false,
          github_login: null,
          builder_enabled: false,
        }),
      ),
    );
    renderWizard(vi.fn(), true);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /authorization didn/i,
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /connect github/i }),
      ).toBeVisible();
    });
  });

  it.each([true, false])(
    "reviews the selected commit with builder enabled=%s",
    async (enabled) => {
      const user = userEvent.setup();
      const onDeployed = vi.fn();
      vi.stubGlobal(
        "fetch",
        vi.fn().mockImplementation((url: string, options?: RequestInit) => {
          if (url.includes("/github/status/")) {
            return Promise.resolve(
              Response.json({
                configured: true,
                connected: true,
                github_login: "octocat",
                builder_enabled: enabled,
              }),
            );
          }
          if (url.includes("/github/repos/") && url.includes("?page=1")) {
            return Promise.resolve(
              Response.json([
                {
                  id: 99,
                  name: "portfolio",
                  full_name: "octocat/portfolio",
                  owner: "octocat",
                  private: true,
                  archived: false,
                  default_branch: "main",
                  language: "TypeScript",
                  updated_at: null,
                },
              ]),
            );
          }
          if (url.includes("/branches")) {
            return Promise.resolve(
              Response.json([
                { name: "main", protected: true },
                { name: "other", protected: false },
              ]),
            );
          }
          if (url.includes("/auto-analyze")) {
            if (url.includes("other"))
              return Promise.resolve(
                Response.json(
                  { detail: "Analysis unavailable" },
                  { status: 502 },
                ),
              );
            return Promise.resolve(
              Response.json({
                commit_sha: "c".repeat(40),
                detected_file: "package.json",
                file_tree: [
                  {
                    name: "package.json",
                    path: "package.json",
                    type: "file",
                    size: 120,
                  },
                ],
                plan: {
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
                },
                policy: { passed: true, issues: [], warnings: [] },
              }),
            );
          }
          if (url.includes("/deploy-local")) {
            expect(JSON.parse(String(options?.body)).reviewed_sha).toBe(
              "c".repeat(40),
            );
            return Promise.resolve(
              Response.json({
                project_id: "22222222-2222-4222-8222-222222222222",
                environment_id: "33333333-3333-4333-8333-333333333333",
                deployment_id: "44444444-4444-4444-8444-444444444444",
                status: "successful",
                image_digest: "sha256:" + "a".repeat(64),
                preview_url: "http://127.0.0.1:49152",
                logs: "Successfully built",
              }),
            );
          }
          return Promise.resolve(Response.json({}, { status: 404 }));
        }),
      );

      renderWizard(onDeployed, true);
      expect(screen.getByText(/checking github connection/i)).toBeVisible();
      await waitFor(() => {
        expect(screen.getByText("@octocat")).toBeVisible();
        expect(screen.getByText("octocat/portfolio")).toBeVisible();
      });
      expect(screen.queryByText(/authorization didn/i)).toBeNull();
      screen.getByRole("button", { name: /octocat\/portfolio/i }).focus();
      await user.keyboard("{Enter}");
      await waitFor(() => {
        expect(screen.getByText(/Next\.js · Node 22/i)).toBeVisible();
        expect(
          screen.getByRole("link", { name: /download zip/i }),
        ).toBeVisible();
      });
      expect(
        screen
          .getByRole("link", { name: /download zip/i })
          .getAttribute("href"),
      ).toContain("ref=" + "c".repeat(40));
      const deploy = screen.getByRole("button", {
        name: enabled ? /deploy locally/i : /import and run rehearsal/i,
      });
      if (!enabled) {
        expect(deploy).toBeEnabled();
        expect(screen.getByText(/runs local rehearsals/i)).toBeVisible();
        expect(onDeployed).not.toHaveBeenCalled();
        return;
      }
      await user.click(deploy);
      await waitFor(() => {
        expect(screen.getByText("http://127.0.0.1:49152")).toBeVisible();
        expect(onDeployed).toHaveBeenCalledTimes(1);
      });
      await user.selectOptions(
        screen.getByLabelText("Repository branch"),
        "other",
      );
      expect(await screen.findByText("Analysis unavailable")).toBeVisible();
      expect(screen.queryByText("http://127.0.0.1:49152")).toBeNull();
      expect(deploy).toBeDisabled();
    },
  );
});
