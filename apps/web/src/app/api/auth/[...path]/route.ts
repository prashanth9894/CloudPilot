import type { NextRequest } from "next/server";

const GH_OWNER = "[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})";
const GH_REPO = "[A-Za-z0-9._-]{1,100}";
const routes: Record<string, RegExp> = {
  GET: new RegExp(
    `^(session|callback|workspaces|catalog/[a-f0-9-]{36}(/repositories/[0-9]{1,19}/branches)?|github/status/[a-f0-9-]{36}|github/callback|github/repos/[a-f0-9-]{36}(/${GH_OWNER}/${GH_REPO}/(branches|tree|file|download))?)$`,
  ),
  POST: new RegExp(
    `^(start|logout|link|workspaces|catalog/[a-f0-9-]{36}/(analyze|install)|github/start|github/repos/[a-f0-9-]{36}/${GH_OWNER}/${GH_REPO}/(auto-analyze|deploy-local))$`,
  ),
  PATCH: /^profile$/,
  DELETE: /^(sessions|identities|github\/connection)\/[a-f0-9-]{36}$/,
};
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
  if (!routes[request.method]?.test(path))
    return new Response(null, { status: 404, headers: safeHeaders });
  const target = new URL(
    "/api/auth/" + path,
    process.env.API_ORIGIN ?? "http://127.0.0.1:8100",
  );
  if (path === "callback" || path === "github/callback") {
    for (const key of ["state", "code", "error"]) {
      const value = request.nextUrl.searchParams.get(key);
      if (value) target.searchParams.set(key, value);
    }
  }
  if (path.startsWith("github/repos/")) {
    for (const key of ["page", "ref", "path"]) {
      const value = request.nextUrl.searchParams.get(key);
      if (value && value.length <= 255) target.searchParams.set(key, value);
    }
  }
  if (path.startsWith("catalog/") && request.method === "GET") {
    const cursor = request.nextUrl.searchParams.get("cursor");
    if (cursor && cursor.length <= 512)
      target.searchParams.set("cursor", cursor);
  }
  const headers = new Headers();
  for (const key of ["origin", "x-csrf-token"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  const cookies = [
    "__Host-cloudpilot",
    "__Host-cloudpilot-login",
    "__Host-cloudpilot-gh",
  ].flatMap((name) => {
    const value = request.cookies.get(name)?.value;
    if (name === "__Host-cloudpilot-gh") {
      return value && /^[a-zA-Z0-9_-]{43}:[a-f0-9-]{36}$/.test(value)
        ? [name + "=" + value]
        : [];
    }
    return value && /^[a-zA-Z0-9_-]{43}$/.test(value)
      ? [name + "=" + value]
      : [];
  });
  if (cookies.length) headers.set("cookie", cookies.join("; "));
  let body: string | undefined;
  const maxBody = path.endsWith("/deploy-local") ? 40_000 : 2048;
  if (
    request.method === "PATCH" ||
    (request.method === "POST" &&
      (path === "workspaces" ||
        path === "github/start" ||
        path.endsWith("/analyze") ||
        path.endsWith("/install") ||
        path.endsWith("/deploy-local")))
  ) {
    if (!request.headers.get("content-type")?.startsWith("application/json"))
      return new Response(null, { status: 415 });
    const length = Number(request.headers.get("content-length"));
    if (!Number.isSafeInteger(length) || length < 1 || length > maxBody)
      return new Response(null, { status: 413 });
    body = await request.text();
    headers.set("content-type", "application/json");
  }
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(
        path.endsWith("/deploy-local") ? 185_000 : 25_000,
      ),
    });
    const outgoing = new Headers(safeHeaders);
    for (const key of [
      "content-type",
      "content-disposition",
      "x-request-id",
      "retry-after",
    ]) {
      const value = upstream.headers.get(key);
      if (value) outgoing.set(key, value);
    }
    for (const cookie of upstream.headers.getSetCookie()) {
      if (/^__Host-cloudpilot(-login|-gh)?=/.test(cookie))
        outgoing.append("set-cookie", cookie);
    }
    if (
      (path === "callback" || path === "github/callback") &&
      upstream.status === 303
    ) {
      const next = new URL(upstream.headers.get("location") ?? "");
      if (path === "github/callback") {
        outgoing.set(
          "location",
          next.searchParams.get("github") === "connected"
            ? "/projects?github=connected"
            : "/projects?github=error",
        );
      } else {
        outgoing.set(
          "location",
          next.searchParams.has("error") ? "/account?error=signin" : "/account",
        );
      }
    }
    return new Response(upstream.body, {
      headers: outgoing,
      status: upstream.status,
    });
  } catch {
    return Response.json(
      { detail: "Account service unavailable." },
      { status: 502, headers: safeHeaders },
    );
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
