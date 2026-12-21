"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { GitBranch, Lock, Globe } from "lucide-react";
import {
  analyzeRepository,
  bindProjectRepository,
  listCatalogBranches,
  listCatalogRepos,
  type CatalogRepo,
} from "@/lib/github";
import type { AnalysisPlan } from "@/lib/analyze";
import type { Project } from "@/lib/projects";
import { Button } from "./ui/button";

export function GitHubPicker({
  orgId,
  project,
  csrf,
  canManage,
  onBound,
}: {
  orgId: string;
  project: Project;
  csrf: string;
  canManage: boolean;
  onBound: () => void;
}) {
  const [selectedRepo, setSelectedRepo] = useState<CatalogRepo | null>(null);
  const [selectedBranch, setSelectedBranch] = useState("");
  const [filename, setFilename] = useState<
    "package.json" | "requirements.txt" | "Dockerfile"
  >("package.json");
  const [plan, setPlan] = useState<AnalysisPlan | null>(null);
  const archived = project.archived_at !== null;
  const boundRepo = project.config.github_repository_full_name;
  const boundBranch = project.config.github_default_branch;

  const catalog = useQuery({
    queryKey: ["github-catalog", orgId],
    queryFn: () => listCatalogRepos(orgId),
    retry: false,
    gcTime: 0,
  });

  const branches = useQuery({
    queryKey: ["github-branches", orgId, selectedRepo?.id],
    queryFn: () => listCatalogBranches(orgId, selectedRepo!.id),
    enabled: Boolean(selectedRepo),
    retry: false,
    gcTime: 0,
  });

  const bindMut = useMutation({
    mutationFn: () =>
      bindProjectRepository(
        orgId,
        project.id,
        {
          repository_id: selectedRepo!.id,
          full_name: selectedRepo!.full_name,
          default_branch:
            selectedBranch || selectedRepo!.default_branch || "main",
        },
        csrf,
      ),
    onSuccess: () => {
      onBound();
      toast.success("Repository bound to project");
    },
  });

  const analyzeMut = useMutation({
    mutationFn: () =>
      analyzeRepository(orgId, {
        repository_id: selectedRepo!.id,
        ref: selectedBranch || selectedRepo!.default_branch || "main",
        filename,
      }),
    onSuccess: (res) => {
      if (res.status === "ok") {
        setPlan(res.data);
      } else {
        setPlan(null);
      }
    },
  });

  return (
    <div className="space-y-3 border-t pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-medium">
          <GitBranch size={16} />
          GitHub repository
        </h3>
        {boundRepo && (
          <span className="text-xs text-muted-foreground">
            Bound: <code className="font-mono">{boundRepo}</code>
            {boundBranch && ` (${boundBranch})`}
          </span>
        )}
      </div>

      {catalog.isPending && <p role="status">Checking GitHub connection…</p>}
      {(catalog.data?.status === "unconfigured" ||
        catalog.data?.status === "no_installation") &&
        !boundRepo && (
          <p className="text-sm text-muted-foreground">
            Use Add new project to import a GitHub repository.
          </p>
        )}
      {catalog.data?.status === "error" && (
        <p role="alert" className="text-sm text-bad">
          {catalog.data.message}
        </p>
      )}

      {catalog.data?.status === "ok" && (
        <div className="space-y-3">
          {catalog.data.data.repositories.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No repositories granted to this installation.
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              <select
                aria-label="Repository"
                className="field min-w-0 flex-1"
                value={selectedRepo?.id ?? ""}
                onChange={(e) => {
                  const repos =
                    catalog.data?.status === "ok"
                      ? catalog.data.data.repositories
                      : [];
                  const found =
                    repos.find((r) => String(r.id) === e.target.value) ?? null;
                  setSelectedRepo(found);
                  setSelectedBranch(found?.default_branch ?? "main");
                  setPlan(null);
                }}
              >
                <option value="">Select a repository…</option>
                {catalog.data.data.repositories.map((repo) => (
                  <option key={repo.id} value={repo.id}>
                    {repo.full_name} ({repo.private ? "private" : "public"})
                  </option>
                ))}
              </select>
              {selectedRepo && (
                <span className="inline-flex items-center gap-1 self-center text-xs text-muted-foreground">
                  {selectedRepo.private ? (
                    <Lock size={14} />
                  ) : (
                    <Globe size={14} />
                  )}
                  {selectedRepo.private ? "Private" : "Public"}
                </span>
              )}
            </div>
          )}

          {selectedRepo && (
            <div className="flex flex-wrap gap-2">
              <select
                aria-label="Branch"
                className="field min-w-0"
                value={selectedBranch}
                onChange={(e) => setSelectedBranch(e.target.value)}
              >
                {branches.data?.status === "ok" ? (
                  branches.data.data.branches.map((b) => (
                    <option key={b.name} value={b.name}>
                      {b.name}
                    </option>
                  ))
                ) : (
                  <option value={selectedRepo.default_branch ?? "main"}>
                    {selectedRepo.default_branch ?? "main"}
                  </option>
                )}
              </select>
              <select
                aria-label="Manifest to analyze"
                className="field"
                value={filename}
                onChange={(e) =>
                  setFilename(
                    e.target.value as
                      "package.json" | "requirements.txt" | "Dockerfile",
                  )
                }
              >
                <option value="package.json">package.json</option>
                <option value="requirements.txt">requirements.txt</option>
                <option value="Dockerfile">Dockerfile</option>
              </select>
              <Button
                variant="outline"
                disabled={analyzeMut.isPending}
                onClick={() => analyzeMut.mutate()}
              >
                {analyzeMut.isPending ? "Analyzing…" : "Analyze repo"}
              </Button>
              {canManage && !archived && (
                <Button
                  disabled={bindMut.isPending}
                  onClick={() => bindMut.mutate()}
                >
                  Bind repository
                </Button>
              )}
            </div>
          )}

          {bindMut.error && (
            <p role="alert" className="text-sm text-bad">
              {bindMut.error.message}
            </p>
          )}
          {analyzeMut.data && analyzeMut.data.status !== "ok" && (
            <p role="alert" className="text-sm text-bad">
              {analyzeMut.data.message}
            </p>
          )}

          {plan && (
            <div className="space-y-2 rounded-lg border bg-muted/40 p-4 text-sm">
              <div className="font-medium">
                {plan.framework} · {plan.runtime} · port {plan.port} ·{" "}
                {plan.cpu} vCPU / {plan.memory_mib} MiB
              </div>
              {plan.dockerfile && (
                <pre className="overflow-x-auto rounded border bg-muted p-3 font-mono text-xs">
                  {plan.dockerfile}
                </pre>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
