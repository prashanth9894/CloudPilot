import { z } from "zod";
import { planSchema, type AnalysisPlan } from "./analyze";
import { projectSchema, type Project } from "./projects";

export const catalogRepoSchema = z.object({
  id: z.number().int().positive(),
  name: z.string(),
  full_name: z.string(),
  private: z.boolean(),
  archived: z.boolean(),
  default_branch: z.string().nullable(),
});
export type CatalogRepo = z.infer<typeof catalogRepoSchema>;

export const catalogPageSchema = z.object({
  repositories: z.array(catalogRepoSchema),
  next_cursor: z.string().nullable(),
});

export const catalogBranchSchema = z.object({
  name: z.string(),
  protected: z.boolean(),
});
export type CatalogBranch = z.infer<typeof catalogBranchSchema>;

export const catalogBranchesPageSchema = z.object({
  branches: z.array(catalogBranchSchema),
  next_cursor: z.string().nullable(),
});

export type CatalogResult<T> =
  | { status: "ok"; data: T }
  | { status: "unconfigured"; message: string }
  | { status: "no_installation"; message: string }
  | { status: "error"; message: string };

async function fetchCatalog<T>(
  url: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<CatalogResult<T>> {
  const res = await fetch(url, { cache: "no-store", ...init });
  if (res.status === 503) {
    const err = await res.json().catch(() => null);
    return {
      status: "unconfigured",
      message:
        typeof err?.detail === "string"
          ? err.detail
          : "GitHub App is not configured yet.",
    };
  }
  if (res.status === 409) {
    const err = await res.json().catch(() => null);
    return {
      status: "no_installation",
      message:
        typeof err?.detail === "string"
          ? err.detail
          : "GitHub installation is not active.",
    };
  }
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    return {
      status: "error",
      message:
        typeof err?.detail === "string"
          ? err.detail
          : "Could not load GitHub repositories.",
    };
  }
  return { status: "ok", data: schema.parse(await res.json()) };
}

export function listCatalogRepos(orgId: string, cursor?: string) {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return fetchCatalog(`/api/auth/catalog/${orgId}${qs}`, catalogPageSchema);
}

export function listCatalogBranches(
  orgId: string,
  repositoryId: number,
  cursor?: string,
) {
  const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
  return fetchCatalog(
    `/api/auth/catalog/${orgId}/repositories/${repositoryId}/branches${qs}`,
    catalogBranchesPageSchema,
  );
}

export function analyzeRepository(
  orgId: string,
  input: {
    repository_id: number;
    ref: string;
    filename: "package.json" | "requirements.txt" | "Dockerfile";
  },
): Promise<CatalogResult<AnalysisPlan>> {
  return fetchCatalog(`/api/auth/catalog/${orgId}/analyze`, planSchema, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

export async function bindProjectRepository(
  orgId: string,
  projectId: string,
  input: { repository_id: number; full_name: string; default_branch: string },
  csrf: string,
): Promise<Project> {
  const res = await fetch(
    `/api/v1/organizations/${orgId}/projects/${projectId}/repository`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(input),
    },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Could not bind repository.",
    );
  }
  return projectSchema.parse(await res.json());
}

export async function bindGitHubInstallation(
  orgId: string,
  installationId: number,
  csrf: string,
): Promise<void> {
  const res = await fetch(`/api/auth/catalog/${orgId}/install`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify({ installation_id: installationId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Could not bind GitHub installation.",
    );
  }
}
