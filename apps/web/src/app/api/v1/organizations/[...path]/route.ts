import type { NextRequest } from "next/server";

const UUID = "[a-f0-9-]{36}";
const VAR_NAME = "[A-Z][A-Z0-9_]{0,127}";

const routes: Record<string, RegExp[]> = {
  GET: [
    new RegExp(`^${UUID}/access$`),
    new RegExp(`^${UUID}/summary$`),
    new RegExp(`^${UUID}/notifications$`),
    new RegExp(`^${UUID}/audit$`),
    new RegExp(`^${UUID}/projects$`),
    new RegExp(`^${UUID}/projects/${UUID}/environments$`),
    new RegExp(`^${UUID}/projects/${UUID}/environments/${UUID}/deployments$`),
    new RegExp(
      `^${UUID}/projects/${UUID}/environments/${UUID}/deployments/${UUID}/events$`,
    ),
    new RegExp(`^${UUID}/projects/${UUID}/environments/${UUID}/variables$`),
  ],
  POST: [
    new RegExp(`^${UUID}/previews/cleanup$`),
    new RegExp(`^${UUID}/projects$`),
    new RegExp(`^${UUID}/projects/${UUID}/archive$`),
    new RegExp(`^${UUID}/projects/${UUID}/environments$`),
    new RegExp(`^${UUID}/projects/${UUID}/environments/${UUID}/deployments$`),
    new RegExp(
      `^${UUID}/projects/${UUID}/environments/${UUID}/deployments/${UUID}/cancel$`,
    ),
    new RegExp(
      `^${UUID}/projects/${UUID}/environments/${UUID}/deployments/${UUID}/rollback$`,
    ),
    new RegExp(`^${UUID}/projects/${UUID}/builds/validate$`),
  ],
  PATCH: [new RegExp(`^${UUID}/projects/${UUID}$`)],
  PUT: [
    new RegExp(`^${UUID}/projects/${UUID}/repository$`),
    new RegExp(
      `^${UUID}/projects/${UUID}/environments/${UUID}/variables/${VAR_NAME}$`,
    ),
  ],
  DELETE: [
    new RegExp(
      `^${UUID}/projects/${UUID}/environments/${UUID}/variables/${VAR_NAME}$`,
    ),
  ],
};

const MAX_BYTES = 16_384;
const safeHeaders = {
  "Cache-Control": "private, no-store",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};

async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const path = (await context.params).path.join("/");
  const allowed = routes[request.method];
  if (!allowed || !allowed.some((re) => re.test(path))) {
    return new Response(null, { status: 404, headers: safeHeaders });
  }
  const target = new URL(
    "/api/v1/organizations/" + path,
    process.env.API_ORIGIN ?? "http://127.0.0.1:8100",
  );
  if (request.method === "GET" && path.endsWith("/deployments")) {
    const limit = request.nextUrl.searchParams.get("limit");
    if (limit && /^[0-9]{1,2}$/.test(limit)) {
      target.searchParams.set("limit", limit);
    }
  }
  const headers = new Headers();
  for (const key of ["origin", "x-csrf-token"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  const session = request.cookies.get("__Host-cloudpilot")?.value;
  if (session && /^[a-zA-Z0-9_-]{43}$/.test(session)) {
    headers.set("cookie", "__Host-cloudpilot=" + session);
  }
  let body: string | undefined;
  if (
    request.method === "POST" ||
    request.method === "PATCH" ||
    request.method === "PUT"
  ) {
    const contentType = request.headers.get("content-type");
    if (contentType?.startsWith("application/json")) {
      const text = await request.text();
      if (new TextEncoder().encode(text).byteLength > MAX_BYTES) {
        return new Response(null, { status: 413, headers: safeHeaders });
      }
      body = text;
      headers.set("content-type", "application/json");
    } else if (request.method !== "POST") {
      return new Response(null, { status: 415, headers: safeHeaders });
    }
  }
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(16000),
    });
    const outgoing = new Headers(safeHeaders);
    for (const key of ["content-type", "x-request-id", "retry-after"]) {
      const value = upstream.headers.get(key);
      if (value) outgoing.set(key, value);
    }
    return new Response(upstream.body, {
      headers: outgoing,
      status: upstream.status,
    });
  } catch {
    return Response.json(
      { detail: "Control-plane service unavailable." },
      { status: 502, headers: safeHeaders },
    );
  }
}

export {
  proxy as GET,
  proxy as POST,
  proxy as PATCH,
  proxy as PUT,
  proxy as DELETE,
};
