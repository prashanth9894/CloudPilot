import { z } from "zod";
export const readiness = z
  .object({
    status: z.enum(["ready", "unavailable"]),
    postgres: z.boolean(),
    redis: z.boolean(),
  })
  .refine(
    (value) => (value.status === "ready") === (value.postgres && value.redis),
  );
export async function fetchReadiness() {
  const response = await fetch("/api/ready", {
    cache: "no-store",
    signal: AbortSignal.timeout(9000),
  });
  if (![200, 503].includes(response.status))
    throw new Error("Service check failed");
  return readiness.parse(await response.json());
}
