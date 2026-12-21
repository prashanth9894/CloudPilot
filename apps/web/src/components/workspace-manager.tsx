"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import { Users, Plus, RefreshCw } from "lucide-react";
import { loadAccount } from "@/lib/account";
import { loadSpaces, changeSpace, type Command } from "@/lib/workspaces";
import { Button } from "./ui/button";
import { Modal } from "./modal";

export function WorkspaceManager() {
  const query = useQuery({
    queryKey: ["account"],
    queryFn: loadAccount,
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: "always",
  });
  if (query.isPending) return <p role="status">Checking account…</p>;
  if (query.isError)
    return <Button onClick={() => query.refetch()}>Retry account check</Button>;
  const account = query.data.account;
  if (!account)
    return (
      <div className="panel space-y-4 p-6">
        <h2 className="section-title">Sign in to manage your workspaces</h2>
        <p className="text-muted-foreground">
          Your teams are separate from the example projects in the demo
          dashboard.
        </p>
        <Button asChild>
          <Link href="/account">Go to account</Link>
        </Button>
      </div>
    );
  return <Teams key={account.csrf} csrf={account.csrf} />;
}

function Roles({ admin }: { admin: boolean }) {
  return (
    <>
      <option value="viewer">Viewer</option>
      <option value="developer">Developer</option>
      {admin && <option value="admin">Admin</option>}
    </>
  );
}

function Teams({ csrf }: { csrf: string }) {
  const [chosen, select] = useState("");
  const [creating, create] = useState(false);
  const [confirm, ask] = useState<{
    title: string;
    message: string;
    command: Command;
  }>();
  const { data, isError, refetch } = useQuery({
    queryKey: ["workspaces"],
    queryFn: loadSpaces,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: "always",
  });
  const mutation = useMutation({
    mutationFn: (command: Command) => changeSpace(command, csrf),
    onSuccess: async (_, command) => {
      const result = await refetch();
      if (command.action === "create")
        select(result.data?.spaces.at(-1)?.id ?? "");
      if (command.action === "accept") select(command.space);
      create(false);
      toast.success("Workspace updated");
    },
    onError: () => {
      void refetch();
    },
  });
  if (isError)
    return (
      <div role="alert">
        Could not load workspaces.{" "}
        <Button onClick={() => refetch()}>Retry</Button>
      </div>
    );
  if (!data)
    return (
      <div className="panel animate-pulse p-6" role="status">
        Loading workspaces…
      </div>
    );
  const team = data.spaces.find((s) => s.id === chosen) ?? data.spaces[0];
  const owner = team?.role === "owner";
  const manager = owner || team?.role === "admin";
  const busy = mutation.isPending;
  const error = mutation.error && (
    <p role="alert" className="text-sm text-bad">
      {mutation.error.message}
    </p>
  );
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <select
          className="field min-w-0 flex-1"
          value={team?.id ?? ""}
          aria-label="Active workspace"
          onChange={(e) => {
            select(e.target.value);
            mutation.reset();
          }}
        >
          {data.spaces.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.role}
            </option>
          ))}
        </select>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh workspaces"
          onClick={() => refetch()}
        >
          <RefreshCw />
        </Button>
        <Button
          onClick={() => {
            mutation.reset();
            create(true);
          }}
        >
          <Plus />
          New team
        </Button>
      </div>
      {!creating && error}
      {data.invitations.length > 0 && (
        <section className="panel p-6">
          <h2 className="section-title">Invitations</h2>
          {data.invitations.map((i) => (
            <div key={i.id} className="mt-3 flex flex-wrap items-center gap-2">
              <div className="mr-auto break-all">
                {i.name} · {i.role}
                <p className="text-xs text-muted-foreground">
                  Expires {new Date(i.expires_at).toLocaleString()}
                </p>
              </div>
              <Button
                disabled={busy}
                onClick={() =>
                  mutation.mutate({
                    action: "accept",
                    space: i.space,
                    target: i.id,
                  })
                }
              >
                Accept
              </Button>
              <Button
                disabled={busy}
                variant="outline"
                onClick={() =>
                  ask({
                    title: "Decline invitation",
                    message: i.name,
                    command: {
                      action: "decline",
                      space: i.space,
                      target: i.id,
                    },
                  })
                }
              >
                Decline
              </Button>
            </div>
          ))}
        </section>
      )}
      {team && (
        <section className="panel space-y-5 p-6" key={team.id}>
          <h2 className="section-title flex items-center gap-2 break-all">
            <Users size={20} />
            {team.name}
          </h2>
          {team.personal && (
            <p className="text-sm text-muted-foreground">
              Only you have access. Create a team to collaborate.
            </p>
          )}
          {team.members.map((m) => (
            <div
              className="flex flex-wrap items-center gap-2 border-t pt-4 text-sm"
              key={m.id}
            >
              <span className="mr-auto break-all font-medium">
                {m.name}
                {m.me && " (you)"}
              </span>
              {owner && m.role !== "owner" ? (
                <>
                  <select
                    aria-label={"Role for " + m.name}
                    className="field"
                    disabled={busy}
                    value={m.role}
                    onChange={(e) =>
                      ask({
                        title: "Change role",
                        message: m.name + " → " + e.target.value,
                        command: {
                          action: "role",
                          space: team.id,
                          target: m.id,
                          role: e.target.value,
                        },
                      })
                    }
                  >
                    <Roles admin />
                  </select>
                  <Button
                    disabled={busy}
                    variant="outline"
                    onClick={() =>
                      ask({
                        title: "Transfer ownership",
                        message:
                          "Make " +
                          m.name +
                          " the owner? Your role will change to admin.",
                        command: {
                          action: "transfer",
                          space: team.id,
                          target: m.id,
                        },
                      })
                    }
                  >
                    Transfer ownership
                  </Button>
                  <Button
                    disabled={busy}
                    variant="ghost"
                    className="text-bad"
                    onClick={() =>
                      ask({
                        title: "Remove member",
                        message:
                          "Remove " + m.name + " from " + team.name + "?",
                        command: {
                          action: "remove",
                          space: team.id,
                          target: m.id,
                        },
                      })
                    }
                  >
                    Remove
                  </Button>
                </>
              ) : (
                <span className="capitalize text-muted-foreground">
                  {m.role}
                </span>
              )}
            </div>
          ))}
          {manager && !team.personal && (
            <>
              <form
                className="space-y-3 border-t pt-5"
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const f = new FormData(form);
                  mutation.mutate(
                    {
                      action: "invite",
                      space: team.id,
                      email: String(f.get("email")),
                      role: String(f.get("role")),
                    },
                    { onSuccess: () => form.reset() },
                  );
                }}
              >
                <h3 className="font-medium">Invite a member</h3>
                <p className="text-sm text-muted-foreground">
                  Use a registered CloudPilot email. Invitations appear here for
                  recipients and expire in seven days. No email is sent.
                </p>
                <div className="flex flex-wrap gap-2">
                  <input
                    className="field min-w-0 grow"
                    aria-label="Member email"
                    name="email"
                    type="email"
                    required
                    placeholder="name@example.com"
                  />
                  <select
                    className="field"
                    aria-label="Invitation role"
                    name="role"
                  >
                    <Roles admin={owner} />
                  </select>
                  <Button disabled={busy}>Invite</Button>
                </div>
              </form>
              {team.pending.map((i) => (
                <div
                  key={i.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-sm"
                >
                  <span className="break-all">
                    {i.name} · {i.role} · Pending
                  </span>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      ask({
                        title: "Cancel invitation",
                        message: i.name,
                        command: {
                          action: "cancel",
                          space: team.id,
                          target: i.id,
                        },
                      })
                    }
                  >
                    Cancel invitation
                  </Button>
                </div>
              ))}
            </>
          )}
        </section>
      )}
      {creating && (
        <Modal title="New team" close={() => create(false)}>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              mutation.mutate({
                action: "create",
                name: String(new FormData(e.currentTarget).get("name")),
              });
            }}
          >
            <label htmlFor="team-name">Team name</label>
            <input
              id="team-name"
              name="name"
              className="field"
              required
              maxLength={80}
            />
            {error}
            <Button disabled={busy}>Create team</Button>
          </form>
        </Modal>
      )}
      {confirm && (
        <Modal title={confirm.title} close={() => ask(undefined)}>
          <p className="break-words">{confirm.message}</p>
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" onClick={() => ask(undefined)}>
              Cancel
            </Button>
            <Button
              disabled={busy}
              onClick={() => {
                mutation.mutate(confirm.command);
                ask(undefined);
              }}
            >
              Confirm
            </Button>
          </div>
        </Modal>
      )}
    </>
  );
}
