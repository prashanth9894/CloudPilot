import { z } from "zod";

export const inspectionSchema = z.object({
  filename: z.enum(["package.json", "requirements.txt", "Dockerfile"]),
  content: z.string().min(1, "Paste a manifest or Dockerfile.").max(32000),
  hours: z.coerce.number().int().min(1).max(744),
  hourly_inr: z.coerce.number().min(0).max(100000),
  budget_inr: z.coerce.number().min(0).max(1000000),
});

export type InspectionInput = z.infer<typeof inspectionSchema>;

export const planSchema = z.object({
  framework: z.string(),
  runtime: z.string(),
  manager: z.string(),
  port: z.number().int(),
  build: z.string(),
  start: z.string(),
  dependencies: z.number().int(),
  dockerfile: z.string(),
  notes: z.array(z.string()),
  cpu: z.number(),
  memory_mib: z.number().int(),
  reason: z.string(),
  cost_inr: z.number().nullable(),
  over_budget: z.boolean(),
});

export type AnalysisPlan = z.infer<typeof planSchema>;

export async function analyzeManifest(
  input: InspectionInput,
): Promise<AnalysisPlan> {
  const res = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    cache: "no-store",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Could not analyze manifest. Check your inputs and try again.",
    );
  }
  return planSchema.parse(await res.json());
}
