"use client";

import { useState } from "react";
import { useInfiniteQuery, useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Download,
  ExternalLink,
  FileCode2,
  Folder,
  GitBranch,
  Globe,
  Lock,
  Rocket,
  Search,
  Unlink,
} from "lucide-react";
import {
  autoAnalyzeRepo,
  deployRepoLocal,
  disconnectGitHubOAuth,
  getGitHubStatus,
  listUserRepoBranches,
  listUserRepos,
  previewRepoFile,
  startGitHubOAuth,
  type AutoAnalyzeResult,
  type LocalDeployResult,
  type UserRepo,
} from "@/lib/github-oauth";
import { Button } from "./ui/button";

function slugifyRepo(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 63);
  return slug || "app";
}

function downloadText(filename: string, content: string) {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function DeployWizard({
  callbackFailed = false,
  orgId,
  csrf,
  canDeploy,
  onDeployed,
}: {
  orgId: string;
  callbackFailed?: boolean;
  csrf: string;
  canDeploy: boolean;
  onDeployed: (projectId: string, previewUrl: string | null) => void;
}) {
  const [search, setSearch] = useState("");
  const [selectedRepo, setSelectedRepo] = useState<UserRepo | null>(null);
  const [selectedBranch, setSelectedBranch] = useState("");
  const [analysis, setAnalysis] = useState<AutoAnalyzeResult | null>(null);
  const [dockerfile, setDockerfile] = useState("");
  const [projectSlug, setProjectSlug] = useState("");
  const [previewPath, setPreviewPath] = useState<string | null>(null);
  const [deployResult, setDeployResult] = useState<LocalDeployResult | null>(
    null,
  );

  const status = useQuery({
    queryKey: ["github-oauth-status", orgId],
    queryFn: () => getGitHubStatus(orgId),
    retry: false,
    gcTime: 0,
  });

  const repos = useInfiniteQuery({
    queryKey: ["github-user-repos", orgId],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => listUserRepos(orgId, pageParam),
    getNextPageParam: (last, pages) =>
      last.length === 50 && pages.length < 20 ? pages.length + 1 : undefined,
    enabled: Boolean(status.data?.connected),
    retry: false,
    gcTime: 0,
  });

  const branches = useQuery({
    queryKey: [
      "github-user-branches",
      orgId,
      selectedRepo?.owner,
      selectedRepo?.name,
    ],
    queryFn: () =>
      listUserRepoBranches(orgId, selectedRepo!.owner, selectedRepo!.name),
    enabled: Boolean(selectedRepo),
    retry: false,
    gcTime: 0,
  });

  const filePreview = useQuery({
    queryKey: [
      "github-file",
      orgId,
      analysis?.commit_sha,
      selectedRepo?.owner,
      selectedRepo?.name,
      selectedBranch,
      previewPath,
    ],
    queryFn: () =>
      previewRepoFile(
        orgId,
        selectedRepo!.owner,
        selectedRepo!.name,
        analysis!.commit_sha,
        previewPath!,
      ),
    enabled: Boolean(selectedRepo && previewPath),
    retry: false,
    gcTime: 0,
  });

  const connectMut = useMutation({
    mutationFn: () => startGitHubOAuth(orgId, csrf),
    onSuccess: (url) => {
      sessionStorage.setItem("githubWorkspace", orgId);
      window.location.assign(url);
    },
  });

  const disconnectMut = useMutation({
    mutationFn: () => disconnectGitHubOAuth(orgId, csrf),
    onSuccess: async () => {
      setSelectedRepo(null);
      setAnalysis(null);
      setDockerfile("");
      setPreviewPath(null);
      setDeployResult(null);
      await status.refetch();
      toast.success("GitHub disconnected");
    },
  });

  const analyzeMut = useMutation({
    mutationFn: (input: { repo: UserRepo; ref: string }) =>
      autoAnalyzeRepo(orgId, input.repo.owner, input.repo.name, input.ref),
  });

  const deployMut = useMutation({
    mutationFn: () =>
      deployRepoLocal(
        orgId,
        selectedRepo!.owner,
        selectedRepo!.name,
        {
          project_slug: projectSlug,
          rehearsal: !status.data?.builder_enabled,
          reviewed_sha: analysis!.commit_sha,
          ref: selectedBranch || selectedRepo!.default_branch,
          dockerfile,
        },
        csrf,
      ),
    onSuccess: (res) => {
      setDeployResult(res);
      if (res.status === "failed") {
        toast.error("Local build failed");
        return;
      }
      onDeployed(res.project_id, res.preview_url);
      toast.success(
        res.status === "successful"
          ? "Local deployment succeeded"
          : "Project imported and rehearsal queued",
      );
    },
  });

  function pickRepo(repo: UserRepo, ref = repo.default_branch) {
    setSelectedRepo(repo);
    setSelectedBranch(ref);
    setProjectSlug(slugifyRepo(repo.name));
    setAnalysis(null);
    setDockerfile("");
    setPreviewPath(null);
    setDeployResult(null);
    deployMut.reset();
    // Per-call callbacks only apply to the latest selection.
    analyzeMut.mutate(
      { repo, ref },
      {
        onSuccess: (data) => {
          setAnalysis(data);
          setDockerfile(data.plan?.dockerfile ?? "");
        },
      },
    );
  }

  const [owner, setOwner] = useState("");
  const allRepos = repos.data?.pages.flat() ?? [];
  const filteredRepos = allRepos
    .filter((r) => !owner || r.owner === owner)
    .filter((r) => r.full_name.toLowerCase().includes(search.toLowerCase()));

  const step = !status.data?.connected ? 0 : selectedRepo ? 2 : 1;
  const empty = branches.data?.length === 0;
  return (
    <section
      className="panel min-w-0 space-y-5 p-4 sm:p-7"
      aria-label="Deploy from GitHub"
    >
      <ol className="grid grid-cols-3 gap-2" aria-label="Import progress">
        {["Connect GitHub", "Select repository", "Configure and deploy"].map(
          (label, index) => (
            <li
              key={label}
              aria-current={index === step ? "step" : undefined}
              className={`border-t-4 pt-3 text-xs sm:text-sm ${index <= step ? "border-primary font-semibold" : "text-muted-foreground"}`}
            >
              {index + 1}. {label}
            </li>
          ),
        )}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="section-title">
            {
              [
                "Import from GitHub",
                "Choose a repository",
                "Configure your project",
              ][step]
            }
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {
              [
                "Authorize CloudPilot to browse repositories you select on GitHub.",
                "Choose a repository to detect its framework and build settings.",
                "Review the branch, project name and build settings.",
              ][step]
            }
          </p>
        </div>
        {status.data?.connected && (
          <div className="flex items-center gap-2 text-sm">
            <span className="rounded-full border px-3 py-1 font-medium">
              @{status.data.github_login}
            </span>
            <Button
              variant="ghost"
              disabled={disconnectMut.isPending}
              onClick={() => disconnectMut.mutate()}
            >
              <Unlink />
              Disconnect
            </Button>
          </div>
        )}
      </div>

      {status.isPending && <p role="status">Checking GitHub connection…</p>}
      {status.isError && (
        <p role="alert" className="text-sm text-bad">
          {status.error.message}
        </p>
      )}

      {status.data?.installation_url && (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant={
              status.data.connected || status.data.configured
                ? "outline"
                : "default"
            }
            asChild
          >
            <a
              href={status.data.installation_url}
              target="_blank"
              rel="noopener noreferrer"
            >
              <GitBranch />
              {status.data.connected
                ? "Manage repository access"
                : "Choose repositories on GitHub"}{" "}
              <ExternalLink />
            </a>
          </Button>
          <Button
            variant="ghost"
            onClick={() => {
              void status.refetch();
              if (status.data?.connected) void repos.refetch();
            }}
          >
            Refresh access
          </Button>
        </div>
      )}
      {status.data && !status.data.configured && !status.data.connected && (
        <p role="status" className="text-sm text-muted-foreground">
          GitHub sign-in is unavailable for this workspace. Contact your
          CloudPilot administrator.
        </p>
      )}
      {callbackFailed &&
        status.isSuccess &&
        !status.data.connected &&
        !disconnectMut.isSuccess && (
          <p role="alert">
            GitHub authorization didn’t finish. Try connecting again.
          </p>
        )}
      {status.data && status.data.configured && !status.data.connected && (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            disabled={connectMut.isPending}
            onClick={() => connectMut.mutate()}
          >
            <GitBranch />
            {connectMut.isPending ? "Redirecting to GitHub…" : "Connect GitHub"}
          </Button>
          {connectMut.error && (
            <p role="alert" className="text-sm text-bad">
              {connectMut.error.message}
            </p>
          )}
        </div>
      )}

      {status.data?.connected && (
        <div className="space-y-5">
          {/* Step 2: Searchable Repository Picker */}
          {!selectedRepo && (
            <div className="space-y-3">
              <select
                className="field max-w-full"
                aria-label="GitHub account"
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
              >
                <option value="">All accounts</option>
                {[...new Set(allRepos.map((repo) => repo.owner))].map(
                  (login) => (
                    <option key={login}>{login}</option>
                  ),
                )}
              </select>
              <div className="relative">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-3 left-3 text-muted-foreground"
                />
                <input
                  aria-label="Search GitHub repositories"
                  className="field w-full pl-9"
                  placeholder="Search your repositories (public & private)…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>

              {repos.isPending && <p role="status">Loading repositories…</p>}
              {repos.isError && (
                <p role="alert" className="text-sm text-bad">
                  {repos.error.message}
                </p>
              )}
              {repos.data && (
                <div className="max-h-96 divide-y overflow-y-auto">
                  {filteredRepos.map((repo) => {
                    return (
                      <button
                        key={repo.id}
                        disabled={repo.archived || deployMut.isPending}
                        type="button"
                        onClick={() => pickRepo(repo)}
                        className="flex w-full cursor-pointer items-center justify-between gap-2 p-4 text-left text-sm transition-colors hover:bg-muted disabled:opacity-60"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium">
                            {repo.full_name}
                          </div>
                          <div className="text-xs text-muted-foreground">
                            {repo.language ?? "Unknown"} · {repo.default_branch}
                          </div>
                        </div>
                        <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                          {repo.archived
                            ? "Archived"
                            : repo.private
                              ? "Private"
                              : "Public"}
                          {repo.private ? (
                            <Lock size={14} aria-label="Private" />
                          ) : (
                            <Globe size={14} aria-label="Public" />
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
              {repos.data && !filteredRepos.length && (
                <p role="status">
                  {allRepos.length
                    ? "No matching repositories."
                    : "No repositories available. Choose repositories on GitHub and refresh access."}
                </p>
              )}
              {repos.hasNextPage && (
                <Button
                  variant="outline"
                  disabled={repos.isFetchingNextPage}
                  onClick={() => void repos.fetchNextPage()}
                >
                  Load more repositories
                </Button>
              )}
            </div>
          )}

          {selectedRepo && (
            <div className="min-w-0 space-y-4 border-t pt-5">
              <Button
                variant="ghost"
                disabled={deployMut.isPending}
                onClick={() => {
                  setSelectedRepo(null);
                  setAnalysis(null);
                  setPreviewPath(null);
                  analyzeMut.reset();
                }}
              >
                ← Change repository
              </Button>
              <div className="flex flex-wrap items-center gap-2">
                <strong className="mr-auto break-all font-mono text-sm">
                  {selectedRepo.full_name}
                </strong>
                {!empty && (
                  <select
                    aria-label="Repository branch"
                    className="field"
                    value={selectedBranch}
                    disabled={deployMut.isPending}
                    onChange={(e) => pickRepo(selectedRepo, e.target.value)}
                  >
                    {(
                      branches.data ?? [{ name: selectedRepo.default_branch }]
                    ).map((b) => (
                      <option key={b.name} value={b.name}>
                        {b.name}
                      </option>
                    ))}
                  </select>
                )}
                {!empty && (
                  <Button asChild variant="outline">
                    <a
                      href={`/api/auth/github/repos/${orgId}/${selectedRepo.owner}/${selectedRepo.name}/download?ref=${encodeURIComponent(
                        analysis?.commit_sha ?? selectedBranch,
                      )}`}
                    >
                      <Download />
                      Download ZIP
                    </a>
                  </Button>
                )}
              </div>
              {branches.isError && (
                <p role="alert" className="text-sm text-bad">
                  Could not load branches.{" "}
                  <button
                    type="button"
                    className="underline"
                    onClick={() => void branches.refetch()}
                  >
                    Retry
                  </button>
                </p>
              )}

              {empty ? (
                <p
                  role="alert"
                  className="rounded-lg border p-4 text-sm text-bad"
                >
                  This repository is empty. Push your first commit to GitHub,
                  then select the repository again.
                </p>
              ) : (
                <>
                  {analyzeMut.isPending && (
                    <p role="status">
                      Scanning repository files and detecting framework…
                    </p>
                  )}
                  {analyzeMut.error && (
                    <p role="alert" className="text-sm text-bad">
                      {analyzeMut.error.message}
                    </p>
                  )}

                  {analysis && (
                    <p className="break-all text-xs">
                      Reviewed commit <code>{analysis.commit_sha}</code>
                    </p>
                  )}
                  {analysis && (
                    <div className="grid gap-4 md:grid-cols-2">
                      <div className="space-y-2">
                        <h3 className="text-sm font-medium">
                          Repository files
                        </h3>
                        <ul className="max-h-56 space-y-1 overflow-y-auto rounded-lg border p-2 text-xs">
                          {analysis.file_tree.map((entry) => (
                            <li key={entry.path}>
                              {entry.type === "file" ? (
                                <button
                                  type="button"
                                  onClick={() => setPreviewPath(entry.path)}
                                  className="flex w-full cursor-pointer items-center gap-2 rounded px-2 py-1 text-left hover:bg-muted"
                                >
                                  <FileCode2 size={14} />
                                  <span className="truncate">{entry.name}</span>
                                </button>
                              ) : (
                                <span className="flex items-center gap-2 px-2 py-1 text-muted-foreground">
                                  <Folder size={14} />
                                  <span className="truncate">{entry.name}</span>
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>

                      <div className="space-y-2">
                        <h3 className="text-sm font-medium">
                          {previewPath
                            ? `Preview: ${previewPath}`
                            : "Stack summary"}
                        </h3>
                        {previewPath ? (
                          filePreview.isPending ? (
                            <p role="status" className="text-xs">
                              Loading file…
                            </p>
                          ) : filePreview.isError ? (
                            <p role="alert" className="text-xs text-bad">
                              {filePreview.error.message}
                            </p>
                          ) : (
                            <pre className="max-h-56 overflow-auto rounded-lg border bg-muted p-3 font-mono text-xs">
                              {filePreview.data.content}
                            </pre>
                          )
                        ) : analysis.plan ? (
                          <div className="space-y-1 rounded-lg border bg-muted/40 p-3 text-xs">
                            <div className="font-medium">
                              {analysis.plan.framework} ·{" "}
                              {analysis.plan.runtime} · port{" "}
                              {analysis.plan.port}
                            </div>
                            <div>
                              Detected via{" "}
                              <code className="font-mono">
                                {analysis.detected_file}
                              </code>
                            </div>
                            <div>
                              Recommended: {analysis.plan.cpu} vCPU ·{" "}
                              {analysis.plan.memory_mib} MiB
                            </div>
                            <div>
                              Build command <code>{analysis.plan.build}</code>
                            </div>
                            <div>
                              Start command <code>{analysis.plan.start}</code>
                            </div>
                            {analysis.plan.notes.map((note) => (
                              <p key={note}>{note}</p>
                            ))}
                          </div>
                        ) : (
                          <p className="rounded-lg border p-3 text-xs text-muted-foreground">
                            No Dockerfile, package.json, or requirements.txt
                            found at root. Click any file to inspect it or write
                            a custom Dockerfile below.
                          </p>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Step 4: Editable Dockerfile & Local Deploy */}
                  <div className="space-y-3 border-t pt-4">
                    <details
                      open={!analysis?.plan?.dockerfile}
                      className="rounded-lg border p-3"
                    >
                      <summary className="cursor-pointer text-sm font-medium">
                        Advanced build settings
                      </summary>
                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                        <label
                          htmlFor="wizard-dockerfile"
                          className="text-sm font-medium"
                        >
                          Dockerfile (review or edit before building)
                        </label>
                        {dockerfile && (
                          <Button
                            variant="outline"
                            onClick={() =>
                              downloadText("Dockerfile", dockerfile)
                            }
                          >
                            <Download />
                            Download Dockerfile
                          </Button>
                        )}
                      </div>
                      <textarea
                        id="wizard-dockerfile"
                        rows={10}
                        className="field w-full font-mono text-xs"
                        value={dockerfile}
                        onChange={(e) => setDockerfile(e.target.value)}
                        placeholder='FROM node:22-bookworm-slim&#10;WORKDIR /app&#10;COPY . .&#10;USER node&#10;EXPOSE 3000&#10;CMD ["npm", "start"]'
                      />
                    </details>
                    {analysis?.policy &&
                      !analysis.policy.passed &&
                      dockerfile === analysis.plan?.dockerfile && (
                        <ul
                          role="alert"
                          className="list-disc space-y-1 pl-5 text-xs text-bad"
                        >
                          {analysis.policy.issues.map((issue) => (
                            <li key={issue}>{issue}</li>
                          ))}
                        </ul>
                      )}
                    <label
                      className="text-sm font-medium"
                      htmlFor="import-name"
                    >
                      Project name
                    </label>
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        id="import-name"
                        aria-label="Project slug"
                        className="field min-w-0 flex-1"
                        value={projectSlug}
                        onChange={(e) => setProjectSlug(e.target.value)}
                        placeholder="my-app"
                      />
                      {canDeploy && (
                        <Button
                          disabled={
                            branches.isPending ||
                            !analysis ||
                            !dockerfile.trim() ||
                            !projectSlug.trim() ||
                            deployMut.isPending
                          }
                          onClick={() => deployMut.mutate()}
                        >
                          <Rocket />
                          {deployMut.isPending
                            ? "Building & deploying…"
                            : status.data.builder_enabled
                              ? "Deploy locally"
                              : "Import and run rehearsal"}
                        </Button>
                      )}
                    </div>
                    {!status.data.builder_enabled && (
                      <p className="text-xs text-muted-foreground">
                        This workspace runs local rehearsals. Importing creates
                        a project and simulates deployment without publishing
                        it.
                      </p>
                    )}
                    {deployMut.error && (
                      <p role="alert" className="text-sm text-bad">
                        {deployMut.error.message}
                      </p>
                    )}
                    {deployResult && (
                      <div className="space-y-2 rounded-lg border bg-muted/40 p-4 text-sm">
                        <div className="flex flex-wrap items-center justify-between gap-2 font-medium">
                          <span className="capitalize">
                            Build {deployResult.status}
                          </span>
                          {deployResult.preview_url && (
                            <a
                              href={deployResult.preview_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-primary underline"
                            >
                              {deployResult.preview_url}
                              <ExternalLink size={14} />
                            </a>
                          )}
                        </div>
                        {deployResult.image_digest && (
                          <p className="break-all font-mono text-xs text-muted-foreground">
                            {deployResult.image_digest}
                          </p>
                        )}
                        {deployResult.logs && (
                          <pre className="max-h-48 overflow-auto rounded border bg-muted p-3 font-mono text-xs">
                            {deployResult.logs}
                          </pre>
                        )}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
