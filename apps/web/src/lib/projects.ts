import { z } from "zod";

export const projectSchema = z.object({
  id: z.uuid(),
  organization_id: z.uuid(),
  slug: z.string(),
  config: z.record(z.string(), z.string()),
  created_at: z.string(),
  archived_at: z.string().nullable(),
});
export type Project = z.infer<typeof projectSchema>;

export const environmentSchema = z.object({
  id: z.uuid(),
  project_id: z.uuid(),
  name: z.string(),
  kind: z.enum(["production", "preview"]),
  created_at: z.string(),
  expires_at: z.string().nullable(),
});
export type Environment = z.infer<typeof environmentSchema>;

export const deploymentSchema = z.object({
  id: z.uuid(),
  environment_id: z.uuid(),
  source_id: z.uuid().nullable(),
  request_key: z.uuid(),
  operation: z.string(),
  commit_sha: z.string(),
  branch: z.string(),
  image_digest: z.string().nullable(),
  status: z.string(),
  rehearsal: z.boolean(),
  created_at: z.string(),
  finished_at: z.string().nullable(),
});
export type Deployment = z.infer<typeof deploymentSchema>;

export const releaseEventSchema = z.object({
  id: z.uuid(),
  deployment_id: z.uuid(),
  message: z.string(),
  created_at: z.string(),
});
export type ReleaseEvent = z.infer<typeof releaseEventSchema>;

export const variableSchema = z.object({
  name: z.string(),
  masked: z.string(),
  created_at: z.string(),
});
export type Variable = z.infer<typeof variableSchema>;

async function expectJson<T>(res: Response, schema: z.ZodType<T>): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Request failed. Check your inputs and try again.",
    );
  }
  return schema.parse(await res.json());
}

const orgBase = (orgId: string) => `/api/v1/organizations/${orgId}/projects`;

export async function listProjects(orgId: string): Promise<Project[]> {
  return expectJson(
    await fetch(orgBase(orgId), { cache: "no-store" }),
    z.array(projectSchema),
  );
}

export async function createProject(
  orgId: string,
  slug: string,
  csrf: string,
): Promise<Project> {
  return expectJson(
    await fetch(orgBase(orgId), {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ slug, config: {} }),
    }),
    projectSchema,
  );
}

export async function archiveProject(
  orgId: string,
  projectId: string,
  csrf: string,
): Promise<Project> {
  return expectJson(
    await fetch(`${orgBase(orgId)}/${projectId}/archive`, {
      method: "POST",
      headers: { "X-CSRF-Token": csrf },
    }),
    projectSchema,
  );
}

export async function listEnvironments(
  orgId: string,
  projectId: string,
): Promise<Environment[]> {
  return expectJson(
    await fetch(`${orgBase(orgId)}/${projectId}/environments`, {
      cache: "no-store",
    }),
    z.array(environmentSchema),
  );
}

export async function createEnvironment(
  orgId: string,
  projectId: string,
  input: { name: string; kind: "production" | "preview" },
  csrf: string,
): Promise<Environment> {
  return expectJson(
    await fetch(`${orgBase(orgId)}/${projectId}/environments`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(input),
    }),
    environmentSchema,
  );
}

export async function listDeployments(
  orgId: string,
  projectId: string,
  envId: string,
): Promise<Deployment[]> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/deployments?limit=25`,
      { cache: "no-store" },
    ),
    z.array(deploymentSchema),
  );
}

export async function queueDeployment(
  orgId: string,
  projectId: string,
  envId: string,
  input: { commit_sha: string; branch: string; request_key: string },
  csrf: string,
): Promise<Deployment> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/deployments`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(input),
      },
    ),
    deploymentSchema,
  );
}

export async function cancelDeployment(
  orgId: string,
  projectId: string,
  envId: string,
  deploymentId: string,
  csrf: string,
): Promise<Deployment> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/deployments/${deploymentId}/cancel`,
      {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      },
    ),
    deploymentSchema,
  );
}

export async function rollbackDeployment(
  orgId: string,
  projectId: string,
  envId: string,
  deploymentId: string,
  requestKey: string,
  csrf: string,
): Promise<Deployment> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/deployments/${deploymentId}/rollback`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ request_key: requestKey }),
      },
    ),
    deploymentSchema,
  );
}

export async function listReleaseEvents(
  orgId: string,
  projectId: string,
  envId: string,
  deploymentId: string,
): Promise<ReleaseEvent[]> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/deployments/${deploymentId}/events`,
      { cache: "no-store" },
    ),
    z.array(releaseEventSchema),
  );
}

export async function listVariables(
  orgId: string,
  projectId: string,
  envId: string,
): Promise<Variable[]> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/variables`,
      { cache: "no-store" },
    ),
    z.array(variableSchema),
  );
}

export async function putVariable(
  orgId: string,
  projectId: string,
  envId: string,
  name: string,
  value: string,
  csrf: string,
): Promise<Variable> {
  return expectJson(
    await fetch(
      `${orgBase(orgId)}/${projectId}/environments/${envId}/variables/${encodeURIComponent(name)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ value }),
      },
    ),
    variableSchema,
  );
}

export async function deleteVariable(
  orgId: string,
  projectId: string,
  envId: string,
  name: string,
  csrf: string,
): Promise<void> {
  const res = await fetch(
    `${orgBase(orgId)}/${projectId}/environments/${envId}/variables/${encodeURIComponent(name)}`,
    {
      method: "DELETE",
      headers: { "X-CSRF-Token": csrf },
    },
  );
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Could not delete variable.",
    );
  }
}
