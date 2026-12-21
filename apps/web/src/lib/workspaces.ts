import { z } from "zod";
const pending = z.object({
  id: z.uuid(),
  space: z.uuid(),
  name: z.string(),
  role: z.string(),
  expires_at: z.string(),
});
const member = z.object({
  id: z.uuid(),
  name: z.string(),
  me: z.boolean(),
  role: z.string(),
});
const space = z.object({
  id: z.uuid(),
  name: z.string(),
  personal: z.boolean(),
  role: z.string(),
  members: z.array(member),
  pending: z.array(pending),
});
const directory = z.object({
  spaces: z.array(space),
  invitations: z.array(pending),
});
export type Command =
  | { action: "create"; name: string }
  | { action: "invite"; space: string; email: string; role: string }
  | { action: "role"; space: string; target: string; role: string }
  | {
      action: "cancel" | "accept" | "decline" | "remove" | "transfer";
      space: string;
      target: string;
    };
const url = "/api/auth/workspaces";
export async function loadSpaces() {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error("Could not load workspaces.");
  return directory.parse(await res.json());
}
export async function changeSpace(body: Command, csrf: string) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const error = await res.json().catch(() => null);
    throw new Error(
      typeof error?.detail === "string"
        ? error.detail
        : "Check your inputs and try again.",
    );
  }
}
