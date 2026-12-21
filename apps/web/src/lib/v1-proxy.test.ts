// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, expect, it, vi } from "vitest";
import {
  DELETE,
  GET,
  POST,
  PUT,
} from "@/app/api/v1/organizations/[...path]/route";

afterEach(() => vi.unstubAllGlobals());

const ORG = "11111111-1111-1111-1111-111111111111";
const PROJ = "22222222-2222-2222-2222-222222222222";
const ENV = "33333333-3333-3333-3333-333333333333";

it("rejects unknown paths and disallowed methods", async () => {
  const api = vi.fn();
  vi.stubGlobal("fetch", api);
  const bad = await GET(
    new NextRequest(`http://localhost/api/v1/organizations/${ORG}/unknown`),
    { params: Promise.resolve({ path: [ORG, "unknown"] }) },
  );
  expect(bad.status).toBe(404);
  const badMethod = await DELETE(
    new NextRequest(`http://localhost/api/v1/organizations/${ORG}/projects`, {
      method: "DELETE",
    }),
    { params: Promise.resolve({ path: [ORG, "projects"] }) },
  );
  expect(badMethod.status).toBe(404);
  expect(api).not.toHaveBeenCalled();
});

it("forwards allowed project, deployment, and variable requests with safe cookie filtering", async () => {
  const handle = "b".repeat(43);
  const api = vi.fn().mockResolvedValue(Response.json([], { status: 200 }));
  vi.stubGlobal("fetch", api);

  const getResp = await GET(
    new NextRequest(
      `http://localhost/api/v1/organizations/${ORG}/projects/${PROJ}/environments/${ENV}/deployments?limit=10&extra=drop`,
      { headers: { cookie: `unrelated=1; __Host-cloudpilot=${handle}` } },
    ),
    {
      params: Promise.resolve({
        path: [ORG, "projects", PROJ, "environments", ENV, "deployments"],
      }),
    },
  );
  expect(getResp.status).toBe(200);
  expect(api.mock.calls[0][0].search).toBe("?limit=10");
  expect(api.mock.calls[0][1].headers.get("cookie")).toBe(
    `__Host-cloudpilot=${handle}`,
  );

  const putResp = await PUT(
    new NextRequest(
      `http://localhost/api/v1/organizations/${ORG}/projects/${PROJ}/environments/${ENV}/variables/API_KEY`,
      {
        method: "PUT",
        headers: { "content-type": "application/json", "x-csrf-token": "t" },
        body: JSON.stringify({ value: "secret" }),
      },
    ),
    {
      params: Promise.resolve({
        path: [
          ORG,
          "projects",
          PROJ,
          "environments",
          ENV,
          "variables",
          "API_KEY",
        ],
      }),
    },
  );
  expect(putResp.status).toBe(200);

  const postNoBody = await POST(
    new NextRequest(
      `http://localhost/api/v1/organizations/${ORG}/projects/${PROJ}/archive`,
      { method: "POST" },
    ),
    { params: Promise.resolve({ path: [ORG, "projects", PROJ, "archive"] }) },
  );
  expect(postNoBody.status).toBe(200);
});
