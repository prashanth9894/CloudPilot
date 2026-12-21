// @vitest-environment node
import { it, expect, vi, afterEach } from "vitest";
import { GET } from "@/app/api/ready/route";
afterEach(() => {
  vi.unstubAllGlobals();
});
it.each([
  [true, true, 200],
  [false, true, 503],
  [true, false, 503],
] as const)(
  "forwards only validated public fields (%s, %s)",
  async (postgres, redis, status) => {
    const expected = {
      postgres,
      redis,
      status: status === 200 ? "ready" : "unavailable",
    };
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          Response.json({ ...expected, internal: "private" }, { status }),
        ),
    );
    const response = await GET();
    expect(response.status).toBe(status);
    expect(await response.json()).toEqual(expected);
  },
);
it("rejects malformed upstream health reports", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        Response.json({ status: "ready", postgres: false, redis: true }),
      ),
  );
  expect((await GET()).status).toBe(502);
});
