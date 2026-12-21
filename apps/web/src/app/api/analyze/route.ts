import type { NextRequest } from "next/server";

const MAX_BYTES = 262_144;
const safeHeaders = {
  "Cache-Control": "no-store",
  "X-Content-Type-Options": "nosniff",
};

export async function POST(request: NextRequest) {
  if (!request.headers.get("content-type")?.startsWith("application/json")) {
    return Response.json(
      { detail: "Use application/json." },
      { status: 415, headers: safeHeaders },
    );
  }
  const body = await request.text();
  if (new TextEncoder().encode(body).byteLength > MAX_BYTES) {
    return Response.json(
      { detail: "Inspection payload too large." },
      { status: 413, headers: safeHeaders },
    );
  }
  const target = new URL(
    "/api/analyze",
    process.env.API_ORIGIN ?? "http://127.0.0.1:8100",
  );
  try {
    const upstream = await fetch(target, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    const outgoing = new Headers(safeHeaders);
    const contentType = upstream.headers.get("content-type");
    if (contentType) outgoing.set("content-type", contentType);
    return new Response(upstream.body, {
      status: upstream.status,
      headers: outgoing,
    });
  } catch {
    return Response.json(
      { detail: "Analysis service unavailable." },
      { status: 502, headers: safeHeaders },
    );
  }
}
