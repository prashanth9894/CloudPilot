"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Archive, Lock, Plus, RefreshCw, Rocket } from "lucide-react";
import { loadAccount } from "@/lib/account";
import { loadSpaces } from "@/lib/workspaces";
import {
  archiveProject,
  cancelDeployment,
  createEnvironment,
  createProject,
  deleteVariable,
  listDeployments,
  listEnvironments,
  listProjects,
  listReleaseEvents,
  listVariables,
  putVariable,
  queueDeployment,
  rollbackDeployment,
  type Deployment,
  type Environment,
  type Project,
} from "@/lib/projects";
import { Button } from "./ui/button";
import { Modal } from "./modal";
import { GitHubPicker } from "./github-picker";
import { DeployWizard } from "./deploy-wizard";
import { StaticPreview } from "./static-preview";

const TERMINAL = new Set(["successful", "failed", "cancelled"]);

export function ProjectsManager() {
  const query = useQuery({
    queryKey: ["account"],
    queryFn: loadAccount,
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: "always",
  });
  if (query.isPending) return <p role="status">Checking account…</p>;
  if (query.isError) {
    return (
      <div role="alert" className="panel space-y-3 p-6">
        <p>Could not verify your account session.</p>
        <Button onClick={() => query.refetch()}>Retry account check</Button>
      </div>
    );
  }
  const account = query.data.account;
  if (!account) {
    return (
      <div className="panel space-y-4 p-6">
        <h2 className="section-title">Sign in to manage projects</h2>
        <p className="text-muted-foreground">
          Customer projects, environments, deployments, and encrypted variables
          are isolated from the public demo dashboard.
        </p>
        <Button asChild>
          <Link href="/account">Go to account</Link>
        </Button>
      </div>
    );
  }
  return <WorkspaceProjects key={account.csrf} csrf={account.csrf} />;
}

function WorkspaceProjects({ csrf }: { csrf: string }) {
  const [returning, setReturning] = useState(() =>
    new URLSearchParams(window.location.search).get("github"),
  );
  const [selectedOrg, setSelectedOrg] = useState(() =>
    returning ? (sessionStorage.getItem("githubWorkspace") ?? "") : "",
  );
  const [importing, setImporting] = useState(Boolean(returning));
  const [search, setSearch] = useState("");
  const [preview, setPreview] = useState<{ id: string; url: string } | null>(
    null,
  );
  const [selectedProject, setSelectedProject] = useState("");
  const [creating, setCreating] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState<Project | null>(null);

  const spaces = useQuery({
    queryKey: ["workspaces"],
    queryFn: loadSpaces,
    retry: false,
    gcTime: 0,
  });

  const activeSpace =
    spaces.data?.spaces.find((s) => s.id === selectedOrg) ??
    spaces.data?.spaces[0];
  const orgId = activeSpace?.id ?? "";
  const role = activeSpace?.role ?? "viewer";
  const canManage = role === "owner" || role === "admin";
  const canDeployPreview = canManage || role === "developer";
  function closeImport() {
    setImporting(false);
    setReturning(null);
    sessionStorage.removeItem("githubWorkspace");
    if (returning) window.history.replaceState(null, "", "/projects");
  }

  const projects = useQuery({
    queryKey: ["projects", orgId],
    queryFn: () => listProjects(orgId),
    enabled: Boolean(orgId),
    retry: false,
    gcTime: 0,
  });

  const visibleProjects = (projects.data ?? []).filter((p) =>
    [p.slug, p.config.github_repository_full_name]
      .join(" ")
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const activeProject =
    visibleProjects.find((p) => p.id === selectedProject) ??
    (visibleProjects.length === 1 ? visibleProjects[0] : undefined);

  const createMut = useMutation({
    mutationFn: (slug: string) => createProject(orgId, slug, csrf),
    onSuccess: async (proj) => {
      setCreating(false);
      setSearch("");
      setSelectedProject(proj.id);
      await projects.refetch();
      toast.success("Project created");
    },
  });

  const archiveMut = useMutation({
    mutationFn: (projectId: string) => archiveProject(orgId, projectId, csrf),
    onSuccess: async () => {
      setConfirmArchive(null);
      await projects.refetch();
      toast.success("Project archived");
    },
  });

  if (spaces.isPending) {
    return (
      <div className="panel animate-pulse p-6" role="status">
        Loading workspaces…
      </div>
    );
  }
  if (spaces.isError || !activeSpace) {
    return (
      <div role="alert" className="panel space-y-3 p-6">
        <p>Could not load workspaces.</p>
        <Button onClick={() => spaces.refetch()}>Retry</Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Workspace"
          className="field min-w-0 flex-1"
          value={orgId}
          onChange={(e) => {
            closeImport();
            setSearch("");
            setSelectedOrg(e.target.value);
            setSelectedProject("");
          }}
        >
          {spaces.data.spaces.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.role}
            </option>
          ))}
        </select>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh projects"
          onClick={() => void projects.refetch()}
        >
          <RefreshCw />
        </Button>
        {!importing && (
          <input
            className="field min-w-0 flex-1"
            aria-label="Search projects"
            placeholder="Search projects"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        )}
        {canDeployPreview && !importing && (
          <Button
            onClick={() => {
              createMut.reset();
              setImporting(true);
            }}
          >
            <Plus />
            Add new project
          </Button>
        )}
      </div>

      {importing && (
        <>
          <div className="flex flex-wrap justify-between gap-2">
            <Button variant="ghost" onClick={closeImport}>
              ← All projects
            </Button>
            {canManage && (
              <Button
                variant="outline"
                onClick={() => {
                  closeImport();
                  setCreating(true);
                }}
              >
                Create empty project
              </Button>
            )}
          </div>
          <DeployWizard
            key={orgId}
            callbackFailed={returning === "error"}
            orgId={orgId}
            csrf={csrf}
            canDeploy={canDeployPreview}
            onDeployed={(projectId, url) => {
              setPreview(url ? { id: projectId, url } : null);
              closeImport();
              setSearch("");
              setSelectedProject(projectId);
              void projects.refetch();
            }}
          />
        </>
      )}

      {!importing && (
        <>
          {projects.isPending && (
            <div className="panel animate-pulse p-6" role="status">
              Loading projects…
            </div>
          )}
          {projects.isError && (
            <div role="alert" className="panel space-y-3 p-6">
              <p>{projects.error.message}</p>
              <Button onClick={() => projects.refetch()}>Retry</Button>
            </div>
          )}
          {projects.data && projects.data.length === 0 && (
            <div className="panel space-y-2 p-6 text-sm text-muted-foreground">
              <p>No projects in this workspace yet.</p>
              {!canManage && <p>Ask an owner or admin to create a project.</p>}
            </div>
          )}

          {projects.data &&
            projects.data.length > 0 &&
            !visibleProjects.length && (
              <p role="status">No projects match your search.</p>
            )}
          {visibleProjects.length > 0 && (
            <div
              className="panel divide-y overflow-hidden"
              role="tablist"
              aria-label="Projects"
            >
              {visibleProjects.map((p) => {
                const active = activeProject?.id === p.id;
                return (
                  <Button
                    key={p.id}
                    role="tab"
                    aria-selected={active}
                    variant="ghost"
                    className={`flex h-auto w-full justify-between gap-4 rounded-none px-5 py-4 text-left ${active ? "bg-primary/5" : ""}`}
                    onClick={() => setSelectedProject(p.id)}
                  >
                    <span
                      aria-hidden
                      className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary/10 font-mono font-semibold uppercase text-primary"
                    >
                      {p.slug.slice(0, 2)}
                    </span>
                    <span className="mr-auto min-w-0 truncate">
                      {p.slug}
                      {p.archived_at && " (archived)"}
                      <span className="mt-1 block truncate text-xs text-muted-foreground">
                        {p.config.github_repository_full_name ??
                          "No repository connected"}
                      </span>
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {p.config.github_default_branch ?? "Open"} →
                    </span>
                  </Button>
                );
              })}
            </div>
          )}

          {preview && activeProject?.id === preview.id && (
            <Button asChild>
              <a href={preview.url} target="_blank" rel="noopener noreferrer">
                Open local preview
              </a>
            </Button>
          )}
          {activeProject && (
            <ProjectDetail
              key={activeProject.id}
              orgId={orgId}
              project={activeProject}
              csrf={csrf}
              canManage={canManage}
              canDeployPreview={canDeployPreview}
              onBound={() => void projects.refetch()}
              onArchive={() => {
                archiveMut.reset();
                setConfirmArchive(activeProject);
              }}
            />
          )}
        </>
      )}

      {creating && (
        <Modal title="New project" close={() => setCreating(false)}>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              const slug = String(new FormData(e.currentTarget).get("slug"));
              createMut.mutate(slug);
            }}
          >
            <label htmlFor="project-slug" className="text-sm font-medium">
              Project slug (lowercase letters, digits, hyphens)
            </label>
            <input
              id="project-slug"
              name="slug"
              className="field"
              required
              maxLength={63}
              pattern="[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
              placeholder="web-app"
            />
            {createMut.error && (
              <p role="alert" className="text-sm text-bad">
                {createMut.error.message}
              </p>
            )}
            <Button type="submit" disabled={createMut.isPending}>
              {createMut.isPending ? "Creating…" : "Create project"}
            </Button>
          </form>
        </Modal>
      )}

      {confirmArchive && (
        <Modal title="Archive project" close={() => setConfirmArchive(null)}>
          <p className="break-words text-sm">
            Archive <strong>{confirmArchive.slug}</strong>? Archived projects
            reject new environments, deployments, and variable updates.
          </p>
          {archiveMut.error && (
            <p role="alert" className="mt-3 text-sm text-bad">
              {archiveMut.error.message}
            </p>
          )}
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmArchive(null)}>
              Cancel
            </Button>
            <Button
              disabled={archiveMut.isPending}
              onClick={() => archiveMut.mutate(confirmArchive.id)}
            >
              Confirm archive
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function ProjectDetail({
  orgId,
  project,
  csrf,
  canManage,
  canDeployPreview,
  onBound,
  onArchive,
}: {
  orgId: string;
  project: Project;
  csrf: string;
  canManage: boolean;
  canDeployPreview: boolean;
  onBound: () => void;
  onArchive: () => void;
}) {
  const [selectedEnvId, setSelectedEnvId] = useState("");
  const archived = project.archived_at !== null;

  const envs = useQuery({
    queryKey: ["environments", orgId, project.id],
    queryFn: () => listEnvironments(orgId, project.id),
    retry: false,
    gcTime: 0,
  });

  const activeEnv =
    envs.data?.find((e) => e.id === selectedEnvId) ?? envs.data?.[0];

  const createEnvMut = useMutation({
    mutationFn: (input: { name: string; kind: "production" | "preview" }) =>
      createEnvironment(orgId, project.id, input, csrf),
    onSuccess: async (created) => {
      setSelectedEnvId(created.id);
      await envs.refetch();
      toast.success("Environment created");
    },
  });

  return (
    <section className="panel space-y-6 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
        <div>
          <h2 className="section-title break-all">{project.slug}</h2>
          <p className="text-xs text-muted-foreground">
            {archived
              ? `Archived ${new Date(project.archived_at!).toLocaleString()}`
              : "Active project · local rehearsal mode"}
          </p>
        </div>
        {canManage && !archived && (
          <Button variant="outline" onClick={onArchive}>
            <Archive />
            Archive
          </Button>
        )}
      </div>

      <GitHubPicker
        orgId={orgId}
        project={project}
        csrf={csrf}
        canManage={canManage}
        onBound={onBound}
      />

      <div className="space-y-3 border-t pt-5">
        <h3 className="font-medium">Environments</h3>
        {envs.isPending && <p role="status">Loading environments…</p>}
        {envs.isError && (
          <p role="alert" className="text-sm text-bad">
            {envs.error.message}
          </p>
        )}
        {envs.data && (
          <div className="flex flex-wrap gap-2">
            {envs.data.map((env) => (
              <Button
                key={env.id}
                variant={activeEnv?.id === env.id ? "default" : "outline"}
                onClick={() => setSelectedEnvId(env.id)}
              >
                {env.name} · {env.kind}
              </Button>
            ))}
          </div>
        )}
        {canManage && !archived && (
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const f = new FormData(form);
              createEnvMut.mutate(
                {
                  name: String(f.get("name")),
                  kind: f.get("kind") as "production" | "preview",
                },
                { onSuccess: () => form.reset() },
              );
            }}
          >
            <input
              aria-label="Environment name"
              name="name"
              className="field min-w-0 flex-1"
              required
              maxLength={63}
              placeholder="prod or pr-1"
            />
            <select aria-label="Environment kind" name="kind" className="field">
              <option value="preview">Preview</option>
              <option value="production">Production</option>
            </select>
            <Button type="submit" disabled={createEnvMut.isPending}>
              Add environment
            </Button>
          </form>
        )}
        {createEnvMut.error && (
          <p role="alert" className="text-sm text-bad">
            {createEnvMut.error.message}
          </p>
        )}
      </div>

      {activeEnv && (
        <EnvironmentDetail
          key={activeEnv.id}
          orgId={orgId}
          project={project}
          env={activeEnv}
          csrf={csrf}
          canManage={canManage}
          canDeploy={
            activeEnv.kind === "production" ? canManage : canDeployPreview
          }
        />
      )}
    </section>
  );
}

function EnvironmentDetail({
  orgId,
  project,
  env,
  csrf,
  canManage,
  canDeploy,
}: {
  orgId: string;
  project: Project;
  env: Environment;
  csrf: string;
  canManage: boolean;
  canDeploy: boolean;
}) {
  const archived = project.archived_at !== null;
  const [eventsFor, setEventsFor] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState<Deployment | null>(null);
  const [confirmDeleteVar, setConfirmDeleteVar] = useState<string | null>(null);

  const deployments = useQuery({
    queryKey: ["deployments", orgId, project.id, env.id],
    queryFn: () => listDeployments(orgId, project.id, env.id),
    refetchInterval: ({ state }) =>
      state.data?.some((job) => job.rehearsal && !TERMINAL.has(job.status))
        ? 2000
        : false,
    retry: false,
    gcTime: 0,
  });

  const events = useQuery({
    queryKey: [
      "events",
      orgId,
      project.id,
      env.id,
      eventsFor,
      deployments.data?.find((job) => job.id === eventsFor)?.status,
    ],
    queryFn: () => listReleaseEvents(orgId, project.id, env.id, eventsFor!),
    enabled: Boolean(eventsFor),
    retry: false,
    gcTime: 0,
  });

  const variables = useQuery({
    queryKey: ["variables", orgId, project.id, env.id],
    queryFn: () => listVariables(orgId, project.id, env.id),
    enabled: canManage,
    retry: false,
    gcTime: 0,
  });

  const deployMut = useMutation({
    mutationFn: (input: { commit_sha: string; branch: string }) =>
      queueDeployment(
        orgId,
        project.id,
        env.id,
        { ...input, request_key: crypto.randomUUID() },
        csrf,
      ),
    onSuccess: async () => {
      await deployments.refetch();
      toast.success("Rehearsal deployment queued");
    },
  });

  const cancelMut = useMutation({
    mutationFn: (deploymentId: string) =>
      cancelDeployment(orgId, project.id, env.id, deploymentId, csrf),
    onSuccess: async () => {
      setConfirmCancel(null);
      await deployments.refetch();
      toast.success("Deployment cancelled");
    },
  });

  const rollbackMut = useMutation({
    mutationFn: (deploymentId: string) =>
      rollbackDeployment(
        orgId,
        project.id,
        env.id,
        deploymentId,
        crypto.randomUUID(),
        csrf,
      ),
    onSuccess: async () => {
      await deployments.refetch();
      toast.success("Rollback queued");
    },
  });

  const putVarMut = useMutation({
    mutationFn: (input: { name: string; value: string }) =>
      putVariable(orgId, project.id, env.id, input.name, input.value, csrf),
    onSuccess: async () => {
      await variables.refetch();
      toast.success("Secret saved");
    },
  });

  const deleteVarMut = useMutation({
    mutationFn: (name: string) =>
      deleteVariable(orgId, project.id, env.id, name, csrf),
    onSuccess: async () => {
      setConfirmDeleteVar(null);
      await variables.refetch();
      toast.success("Secret deleted");
    },
  });

  return (
    <div className="space-y-6 border-t pt-5">
      <div className="space-y-3">
        <h3 className="flex items-center gap-2 font-medium">
          <Rocket size={16} />
          Deployments · {env.name}
        </h3>
        {canDeploy && !archived && (
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const f = new FormData(form);
              deployMut.mutate(
                {
                  commit_sha: String(f.get("commit_sha")),
                  branch: String(f.get("branch")),
                },
                { onSuccess: () => form.reset() },
              );
            }}
          >
            <input
              aria-label="Commit SHA"
              name="commit_sha"
              className="field min-w-0 flex-1 font-mono text-xs"
              required
              minLength={7}
              maxLength={64}
              placeholder="abcdef1"
            />
            <input
              aria-label="Branch"
              name="branch"
              className="field min-w-0"
              defaultValue="main"
              required
              maxLength={255}
            />
            <Button type="submit" disabled={deployMut.isPending}>
              Queue rehearsal
            </Button>
          </form>
        )}
        {(deployMut.error || cancelMut.error || rollbackMut.error) && (
          <p role="alert" className="text-sm text-bad">
            {deployMut.error?.message ??
              cancelMut.error?.message ??
              rollbackMut.error?.message}
          </p>
        )}
        {deployments.isPending && <p role="status">Loading deployments…</p>}
        {deployments.data && deployments.data.length === 0 && (
          <p className="text-sm text-muted-foreground">No deployments yet.</p>
        )}
        {deployments.data && deployments.data.length > 0 && (
          <div className="space-y-2">
            {deployments.data.map((dep) => (
              <div
                key={dep.id}
                className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm"
              >
                <div className="mr-auto min-w-0">
                  <span className="font-mono text-xs">
                    {dep.commit_sha.slice(0, 12)}
                  </span>{" "}
                  · {dep.branch} · {dep.operation} ·{" "}
                  <strong className="capitalize">{dep.status}</strong>
                  {dep.rehearsal && (
                    <span className="ml-2 text-xs text-muted-foreground">
                      (rehearsal)
                    </span>
                  )}
                </div>
                {dep.status === "successful" &&
                  /^[a-f0-9]{40}$/.test(dep.commit_sha) &&
                  /^[a-zA-Z0-9-]+\/[a-zA-Z0-9_.-]+$/.test(
                    project.config.github_repository_full_name ?? "",
                  ) && (
                    <StaticPreview
                      orgId={orgId}
                      repository={project.config.github_repository_full_name}
                      sha={dep.commit_sha}
                    />
                  )}
                <Button
                  variant="ghost"
                  onClick={() =>
                    setEventsFor(eventsFor === dep.id ? null : dep.id)
                  }
                >
                  Events
                </Button>
                {canDeploy && !archived && !TERMINAL.has(dep.status) && (
                  <Button
                    variant="outline"
                    onClick={() => setConfirmCancel(dep)}
                  >
                    Cancel
                  </Button>
                )}
                {canDeploy &&
                  dep.rehearsal &&
                  !archived &&
                  dep.status === "successful" &&
                  dep.image_digest && (
                    <Button
                      variant="outline"
                      disabled={rollbackMut.isPending}
                      onClick={() => rollbackMut.mutate(dep.id)}
                    >
                      Rollback
                    </Button>
                  )}
                {eventsFor === dep.id && events.data && (
                  <ul className="w-full list-disc space-y-1 border-t pt-2 pl-5 text-xs text-muted-foreground">
                    {events.data.map((ev) => (
                      <li key={ev.id}>
                        {new Date(ev.created_at).toLocaleString()} —{" "}
                        {ev.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {canManage && (
        <div className="space-y-3 border-t pt-5">
          <h3 className="flex items-center gap-2 font-medium">
            <Lock size={16} />
            Encrypted variables · {env.name}
          </h3>
          <p className="text-xs text-muted-foreground">
            Stored encrypted with AES-GCM. Plaintext is never returned after
            saving.
          </p>
          {!archived && (
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const f = new FormData(form);
                putVarMut.mutate(
                  {
                    name: String(f.get("name")),
                    value: String(f.get("value")),
                  },
                  { onSuccess: () => form.reset() },
                );
              }}
            >
              <input
                aria-label="Variable name"
                name="name"
                className="field min-w-0 font-mono text-xs"
                required
                pattern="[A-Z][A-Z0-9_]{0,127}"
                placeholder="DATABASE_URL"
              />
              <input
                aria-label="Variable value"
                name="value"
                type="password"
                autoComplete="off"
                className="field min-w-0 flex-1"
                required
                maxLength={4096}
                placeholder="Secret value"
              />
              <Button type="submit" disabled={putVarMut.isPending}>
                Save secret
              </Button>
            </form>
          )}
          {putVarMut.error && (
            <p role="alert" className="text-sm text-bad">
              {putVarMut.error.message}
            </p>
          )}
          {variables.data && variables.data.length > 0 && (
            <div className="space-y-2">
              {variables.data.map((v) => (
                <div
                  key={v.name}
                  className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm"
                >
                  <span className="font-mono text-xs font-medium">
                    {v.name}
                  </span>
                  <span className="mr-auto text-muted-foreground">
                    {v.masked}
                  </span>
                  {!archived && (
                    <Button
                      variant="ghost"
                      className="text-bad"
                      onClick={() => setConfirmDeleteVar(v.name)}
                    >
                      Delete
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {confirmCancel && (
        <Modal title="Cancel deployment" close={() => setConfirmCancel(null)}>
          <p className="text-sm">
            Cancel deployment{" "}
            <code className="font-mono">
              {confirmCancel.commit_sha.slice(0, 12)}
            </code>
            ?
          </p>
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmCancel(null)}>
              Keep running
            </Button>
            <Button
              disabled={cancelMut.isPending}
              onClick={() => cancelMut.mutate(confirmCancel.id)}
            >
              Confirm cancel
            </Button>
          </div>
        </Modal>
      )}

      {confirmDeleteVar && (
        <Modal title="Delete variable" close={() => setConfirmDeleteVar(null)}>
          <p className="text-sm">
            Delete encrypted variable{" "}
            <code className="font-mono">{confirmDeleteVar}</code> from{" "}
            {env.name}?
          </p>
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmDeleteVar(null)}>
              Cancel
            </Button>
            <Button
              disabled={deleteVarMut.isPending}
              onClick={() => deleteVarMut.mutate(confirmDeleteVar)}
            >
              Confirm delete
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
