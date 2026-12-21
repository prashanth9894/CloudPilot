import { z } from "zod";
import { planSchema } from "./analyze";

export const oauthStatusSchema = z.object({
  installation_url: z
    .string()
    .regex(/^https:\/\/github\.com\/apps\/[a-zA-Z0-9-]+\/installations\/new$/)
    .nullish(),
  configured: z.boolean(),
  connected: z.boolean(),
  github_login: z.string().nullable(),
  builder_enabled: z.boolean(),
});
export type OAuthStatus = z.infer<typeof oauthStatusSchema>;

export const userRepoSchema = z.object({
  id: z.number().int(),
  name: z.string(),
  full_name: z.string(),
  owner: z.string(),
  private: z.boolean(),
  archived: z.boolean(),
  default_branch: z.string(),
  language: z.string().nullable(),
  updated_at: z.string().nullable(),
});
export type UserRepo = z.infer<typeof userRepoSchema>;

export const branchItemSchema = z.object({
  name: z.string(),
  protected: z.boolean(),
});

export const treeEntrySchema = z.object({
  name: z.string(),
  path: z.string(),
  type: z.enum(["file", "dir", "submodule", "symlink"]),
  size: z.number().int(),
});
export type TreeEntry = z.infer<typeof treeEntrySchema>;

export const filePreviewSchema = z.object({
  path: z.string(),
  ref: z.string(),
  size: z.number().int(),
  content: z.string(),
});
export type FilePreview = z.infer<typeof filePreviewSchema>;

export const policyReportSchema = z.object({
  passed: z.boolean(),
  issues: z.array(z.string()),
  warnings: z.array(z.string()),
});

export const autoAnalyzeSchema = z.object({
  commit_sha: z.string().regex(/^[a-f0-9]{40}$/),
  detected_file: z.string().nullable(),
  file_tree: z.array(treeEntrySchema),
  plan: planSchema.nullable(),
  policy: policyReportSchema.nullable(),
});
export type AutoAnalyzeResult = z.infer<typeof autoAnalyzeSchema>;

export const localDeploySchema = z.object({
  project_id: z.uuid(),
  environment_id: z.uuid(),
  deployment_id: z.uuid(),
  status: z.string(),
  image_digest: z.string().nullable(),
  preview_url: z.string().nullable(),
  logs: z.string(),
});
export type LocalDeployResult = z.infer<typeof localDeploySchema>;

async function parseOrThrow<T>(
  res: Response,
  schema: z.ZodType<T>,
): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "GitHub request failed. Try again.",
    );
  }
  return schema.parse(await res.json());
}

export async function getGitHubStatus(orgId: string): Promise<OAuthStatus> {
  return parseOrThrow(
    await fetch(`/api/auth/github/status/${orgId}`, { cache: "no-store" }),
    oauthStatusSchema,
  );
}

export async function startGitHubOAuth(
  orgId: string,
  csrf: string,
): Promise<string> {
  const data = await parseOrThrow(
    await fetch("/api/auth/github/start", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ organization_id: orgId }),
    }),
    z.object({ url: z.string().url() }),
  );
  return data.url;
}

export async function disconnectGitHubOAuth(
  orgId: string,
  csrf: string,
): Promise<void> {
  const res = await fetch(`/api/auth/github/connection/${orgId}`, {
    method: "DELETE",
    headers: { "X-CSRF-Token": csrf },
  });
  if (!res.ok) throw new Error("Could not disconnect GitHub.");
}

export async function listUserRepos(
  orgId: string,
  page = 1,
): Promise<UserRepo[]> {
  return parseOrThrow(
    await fetch(`/api/auth/github/repos/${orgId}?page=${page}`, {
      cache: "no-store",
    }),
    z.array(userRepoSchema),
  );
}

export async function listUserRepoBranches(
  orgId: string,
  owner: string,
  repo: string,
) {
  return parseOrThrow(
    await fetch(`/api/auth/github/repos/${orgId}/${owner}/${repo}/branches`, {
      cache: "no-store",
    }),
    z.array(branchItemSchema),
  );
}

export async function autoAnalyzeRepo(
  orgId: string,
  owner: string,
  repo: string,
  ref: string,
): Promise<AutoAnalyzeResult> {
  return parseOrThrow(
    await fetch(
      `/api/auth/github/repos/${orgId}/${owner}/${repo}/auto-analyze?ref=${encodeURIComponent(ref)}`,
      { method: "POST" },
    ),
    autoAnalyzeSchema,
  );
}

export async function previewRepoFile(
  orgId: string,
  owner: string,
  repo: string,
  ref: string,
  path: string,
): Promise<FilePreview> {
  return parseOrThrow(
    await fetch(
      `/api/auth/github/repos/${orgId}/${owner}/${repo}/file?ref=${encodeURIComponent(ref)}&path=${encodeURIComponent(path)}`,
      { cache: "no-store" },
    ),
    filePreviewSchema,
  );
}

export async function deployRepoLocal(
  orgId: string,
  owner: string,
  repo: string,
  input: {
    project_slug: string;
    ref: string;
    dockerfile: string;
    reviewed_sha: string;
    rehearsal: boolean;
  },
  csrf: string,
): Promise<LocalDeployResult> {
  return parseOrThrow(
    await fetch(
      `/api/auth/github/repos/${orgId}/${owner}/${repo}/deploy-local`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(input),
      },
    ),
    localDeploySchema,
  );
}
