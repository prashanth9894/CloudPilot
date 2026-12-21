import { z } from "zod";

const identity = z.object({
  id: z.uuid(),
  email: z.email(),
  current: z.boolean(),
});
const session = z.object({
  id: z.uuid(),
  created_at: z.string(),
  last_seen: z.string(),
  current: z.boolean(),
});
const account = z.object({
  display_name: z.string(),
  email: z.string(),
  csrf: z.string(),
  fresh: z.boolean(),
  identities: z.array(identity),
  sessions: z.array(session),
});
export type Account = z.infer<typeof account>;
export const profile = z.object({
  display_name: z
    .string()
    .trim()
    .min(1, "Enter a name.")
    .max(120, "Use 120 characters or fewer."),
});
const state = z.object({
  google_enabled: z.boolean(),
  account: account.nullable(),
});
export async function loadAccount() {
  const response = await fetch("/api/auth/session", { cache: "no-store" });
  if (!response.ok) throw new Error("Could not load your account.");
  return state.parse(await response.json());
}
export type Change = {
  path: string;
  method?: "POST" | "PATCH" | "DELETE";
  profile?: z.infer<typeof profile>;
};
export async function updateAccount(change: Change, csrf?: string) {
  const response = await fetch("/api/auth/" + change.path, {
    method: change.method ?? "POST",
    headers: {
      "Content-Type": "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body: change.profile ? JSON.stringify(change.profile) : undefined,
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new Error(
      typeof problem?.detail === "string"
        ? problem.detail
        : "Could not save changes. Please try again.",
    );
  }
  if (change.path === "start" || change.path === "link") {
    const redirect = new URL(
      z.object({ url: z.url() }).parse(await response.json()).url,
    );
    if (
      redirect.origin !== "https://accounts.google.com" ||
      redirect.pathname !== "/o/oauth2/v2/auth"
    )
      throw new Error("Sign-in is unavailable.");
    window.location.assign(redirect.href);
  }
}
