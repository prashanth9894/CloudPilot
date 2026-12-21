import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { StaticPreview, staticDocument } from "./static-preview";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("keeps headings and inline styles in an inert document", () => {
  const html = staticDocument(
    '<style>h1{color:blue}</style><h1>Ocean</h1><script>run()</script><img src="photo.png"><a href="/page">Read</a>',
  );
  expect(html).toContain("<h1>Ocean</h1>");
  expect(html).toContain("color:blue");
  expect(html).toContain("default-src 'none'");
  expect(html).not.toMatch(/script|photo.png|href=/);
});

it("loads the exact commit on keyboard request, retries and closes", async () => {
  const sha = "a".repeat(40);
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(Response.json({}, { status: 404 }))
    .mockResolvedValueOnce(
      Response.json({
        path: "index.html",
        ref: sha,
        size: 12,
        content: "<p>Ocean</p>",
      }),
    );
  vi.stubGlobal("fetch", fetcher);
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StaticPreview orgId="org" repository="owner/site" sha={sha} />
    </QueryClientProvider>,
  );
  expect(fetcher).not.toHaveBeenCalled();
  await user.tab();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("alert")).toBeVisible();
  await user.click(screen.getByText("Retry"));
  const frame = await screen.findByTitle(/^Static HTML/);
  expect(frame).toHaveAttribute("sandbox", "");
  expect(frame.getAttribute("srcdoc")).toContain("Ocean");
  expect(fetcher.mock.calls[0][0]).toBe(
    `/api/auth/github/repos/org/owner/site/file?ref=${sha}&path=index.html`,
  );
  await user.click(screen.getByText("Close preview"));
  expect(frame).not.toBeInTheDocument();
});
