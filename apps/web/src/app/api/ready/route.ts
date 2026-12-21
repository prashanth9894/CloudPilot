import { readiness } from "@/lib/readiness";

export async function GET() {
  const headers = { "Cache-Control": "no-store" };
  try {
    const result = await fetch(
      new URL("/ready", process.env.API_ORIGIN ?? "http://127.0.0.1:8100"),
      {
        cache: "no-store",
        signal: AbortSignal.timeout(7500),
        redirect: "error",
      },
    );
    const report = readiness.parse(await result.json());
    if (result.status !== (report.status === "ready" ? 200 : 503))
      throw new Error();
    return Response.json(report, { status: result.status, headers });
  } catch {
    return Response.json(
      { detail: "API unavailable" },
      { status: 502, headers },
    );
  }
}
