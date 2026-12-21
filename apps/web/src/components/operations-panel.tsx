"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";
import { Activity, Bell, ShieldCheck } from "lucide-react";
import { loadAccount } from "@/lib/account";
import { loadSpaces } from "@/lib/workspaces";
import { Button } from "./ui/button";

const summarySchema = z.object({
  organization_id: z.uuid(),
  github_connected: z.boolean(),
  projects_active: z.number().int(),
  projects_archived: z.number().int(),
  environments_production: z.number().int(),
  environments_preview: z.number().int(),
  previews_expired: z.number().int(),
  deployments_by_status: z.record(z.string(), z.number().int()),
});

const notificationSchema = z.object({
  dedupe_key: z.string(),
  deployment_id: z.uuid(),
  project_slug: z.string(),
  environment_name: z.string(),
  environment_kind: z.string(),
  operation: z.string(),
  status: z.string(),
  commit_sha: z.string(),
  rehearsal: z.boolean(),
  timestamp: z.string(),
});

const auditSchema = z.object({
  id: z.uuid(),
  actor_id: z.uuid().nullable(),
  action: z.string(),
  target_id: z.uuid().nullable(),
  request_id: z.string(),
  created_at: z.string(),
});

async function getJson<T>(url: string, schema: z.ZodType<T>): Promise<T> {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error("Could not load operations data.");
  return schema.parse(await res.json());
}

export function OperationsPanel() {
  const account = useQuery({
    queryKey: ["account"],
    queryFn: loadAccount,
    retry: false,
    gcTime: 0,
  });
  if (account.isPending) return <p role="status">Checking account…</p>;
  if (account.isError)
    return (
      <Button onClick={() => account.refetch()}>Retry account check</Button>
    );
  if (!account.data.account) {
    return (
      <div className="panel space-y-4 p-6">
        <h2 className="section-title">Sign in to inspect operations</h2>
        <p className="text-muted-foreground">
          Workspace metrics, notifications, and audit history are strictly
          isolated from the public demo dashboard.
        </p>
        <Button asChild>
          <Link href="/account">Go to account</Link>
        </Button>
      </div>
    );
  }
  return <OrgOperations csrf={account.data.account.csrf} />;
}

function OrgOperations({ csrf }: { csrf: string }) {
  const [selectedOrg, setSelectedOrg] = useState("");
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
  const canAudit =
    activeSpace?.role === "owner" || activeSpace?.role === "admin";

  const summary = useQuery({
    queryKey: ["org-summary", orgId],
    queryFn: () =>
      getJson(`/api/v1/organizations/${orgId}/summary`, summarySchema),
    enabled: Boolean(orgId),
    retry: false,
    gcTime: 0,
  });
  const notifications = useQuery({
    queryKey: ["org-notifications", orgId],
    queryFn: () =>
      getJson(
        `/api/v1/organizations/${orgId}/notifications`,
        z.array(notificationSchema),
      ),
    enabled: Boolean(orgId),
    retry: false,
    gcTime: 0,
  });
  const audit = useQuery({
    queryKey: ["org-audit", orgId],
    queryFn: () =>
      getJson(`/api/v1/organizations/${orgId}/audit`, z.array(auditSchema)),
    enabled: Boolean(orgId) && canAudit,
    retry: false,
    gcTime: 0,
  });

  const cleanupMut = useMutation({
    mutationFn: () =>
      fetch(`/api/v1/organizations/${orgId}/previews/cleanup`, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      }).then(async (res) => {
        if (!res.ok) throw new Error("Could not check expired previews.");
        return z
          .object({
            expired_count: z.number().int(),
            expired_environment_ids: z.array(z.uuid()),
          })
          .parse(await res.json());
      }),
    onSuccess: async (data) => {
      await summary.refetch();
      toast.success(`Preview check complete (${data.expired_count} expired).`);
    },
  });

  if (spaces.isPending) return <p role="status">Loading workspaces…</p>;
  if (spaces.isError || !activeSpace)
    return (
      <div role="alert" className="panel space-y-3 p-6">
        <p>Could not load workspaces.</p>
        <Button onClick={() => spaces.refetch()}>Retry</Button>
      </div>
    );

  return (
    <div className="space-y-6">
      <select
        aria-label="Workspace"
        className="field w-full"
        value={orgId}
        onChange={(e) => setSelectedOrg(e.target.value)}
      >
        {spaces.data.spaces.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name} · {s.role}
          </option>
        ))}
      </select>

      {summary.data && (
        <section className="panel space-y-4 p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="section-title flex items-center gap-2">
              <Activity size={18} />
              Workspace summary
            </h2>
            {canAudit && (
              <Button
                variant="outline"
                disabled={cleanupMut.isPending}
                onClick={() => cleanupMut.mutate()}
              >
                {cleanupMut.isPending ? "Checking…" : "Check expired previews"}
              </Button>
            )}
          </div>
          {cleanupMut.error && (
            <p role="alert" className="text-sm text-bad">
              {cleanupMut.error.message}
            </p>
          )}
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">GitHub App</dt>
              <dd className="font-medium">
                {summary.data.github_connected ? "Connected" : "Not connected"}
              </dd>
            </div>
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">Projects</dt>
              <dd className="font-medium">
                {summary.data.projects_active} active ·{" "}
                {summary.data.projects_archived} archived
              </dd>
            </div>
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">Environments</dt>
              <dd className="font-medium">
                {summary.data.environments_production} prod ·{" "}
                {summary.data.environments_preview} preview
                {summary.data.previews_expired > 0 &&
                  ` (${summary.data.previews_expired} expired)`}
              </dd>
            </div>
          </dl>
        </section>
      )}

      {notifications.data && (
        <section className="panel space-y-3 p-6">
          <h2 className="section-title flex items-center gap-2">
            <Bell size={18} />
            Recent notifications
          </h2>
          {notifications.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No completed, failed, or cancelled releases yet.
            </p>
          ) : (
            <ul className="space-y-2 text-sm">
              {notifications.data.map((n) => (
                <li
                  key={n.dedupe_key}
                  className="flex flex-wrap justify-between gap-2 rounded-lg border p-3"
                >
                  <span>
                    <strong>{n.project_slug}</strong> / {n.environment_name} ·{" "}
                    {n.operation} ·{" "}
                    <span className="capitalize">{n.status}</span>
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {n.commit_sha.slice(0, 12)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {canAudit && audit.data && (
        <section className="panel space-y-3 p-6">
          <h2 className="section-title flex items-center gap-2">
            <ShieldCheck size={18} />
            Audit trail
          </h2>
          {audit.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No audit events yet.
            </p>
          ) : (
            <ul className="space-y-2 text-xs">
              {audit.data.map((ev) => (
                <li
                  key={ev.id}
                  className="flex flex-wrap justify-between gap-2 rounded-lg border p-3"
                >
                  <span className="font-mono font-medium">{ev.action}</span>
                  <span className="text-muted-foreground">
                    {new Date(ev.created_at).toLocaleString()}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
