// @vitest-environment node
import { NextRequest } from "next/server";
import { it, expect, vi, afterEach } from "vitest";
import { GET } from "@/app/api/auth/[...path]/route";

afterEach(() => vi.unstubAllGlobals());
it("keeps both secure cookies and redirects only to the local account page", async () => {
  const handle = "a".repeat(43);
  const cookies = new Headers({ location: "https://example.org/account" });
  cookies.append(
    "set-cookie",
    "__Host-cloudpilot=" + handle + "; Secure; HttpOnly; Path=/; SameSite=Lax",
  );
  cookies.append(
    "set-cookie",
    "__Host-cloudpilot-login=; Secure; HttpOnly; Path=/; Max-Age=0",
  );
  cookies.append("set-cookie", "unrelated=1");
  const api = vi
    .fn()
    .mockResolvedValue(new Response(null, { status: 303, headers: cookies }));
  vi.stubGlobal("fetch", api);
  const request = new NextRequest(
    "http://localhost/api/auth/callback?state=x&extra=y",
    { headers: { cookie: "unrelated=1; __Host-cloudpilot-login=" + handle } },
  );
  const response = await GET(request, {
    params: Promise.resolve({ path: ["callback"] }),
  });
  expect(response.headers.getSetCookie()).toHaveLength(2);
  expect(response.headers.get("location")).toBe("/account");
  expect(api.mock.calls[0][1].headers.get("cookie")).toBe(
    "__Host-cloudpilot-login=" + handle,
  );
  expect(api.mock.calls[0][0].search).toBe("?state=x");
});
it("does not forward unknown actions", async () => {
  const api = vi.fn();
  vi.stubGlobal("fetch", api);
  const response = await GET(
    new NextRequest("http://localhost/api/auth/unknown"),
    { params: Promise.resolve({ path: ["unknown"] }) },
  );
  expect(response.status).toBe(404);
  expect(api).not.toHaveBeenCalled();
});
