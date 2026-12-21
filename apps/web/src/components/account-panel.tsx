"use client";
import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import {
  ArrowRight,
  KeyRound,
  Monitor,
  LogOut,
  ShieldCheck,
} from "lucide-react";
import { toast } from "sonner";
import {
  type Account,
  type Change,
  profile,
  loadAccount,
  updateAccount,
} from "@/lib/account";
import { Button } from "./ui/button";
import { Modal } from "./modal";

type Action = { label: string; message: string; change: Change };
type Controls = { busy: boolean; submit: (change: Change) => void };

function SignedOut({ enabled, busy, submit }: Controls & { enabled: boolean }) {
  return (
    <section className="panel space-y-5 p-6 sm:p-8">
      <div className="inline-flex rounded-xl bg-primary/10 p-3 text-primary">
        <KeyRound size={24} />
      </div>
      <h2 className="text-xl font-semibold tracking-tight">
        {enabled ? "Sign in to CloudPilot" : "Google sign-in is not configured"}
      </h2>
      {enabled ? (
        <>
          <p className="text-sm leading-6 text-muted-foreground">
            Continue with a verified Google account to manage your profile and
            active sessions.
          </p>
          <Button disabled={busy} onClick={() => submit({ path: "start" })}>
            {busy ? "Connecting…" : "Continue with Google"}
            <ArrowRight />
          </Button>
        </>
      ) : (
        <p className="text-sm leading-6 text-muted-foreground">
          This local installation has no Google client configured. The public
          dashboard is available with sample projects and live service checks.
        </p>
      )}
      <div className="flex flex-wrap gap-5 border-t pt-5 text-sm font-medium text-primary">
        <Link href="/dashboard">Explore demo dashboard →</Link>
        <Link href="/docs#accounts">Account guide</Link>
      </div>
    </section>
  );
}

function Settings({
  account,
  enabled,
  busy,
  submit,
  confirm,
}: {
  account: Account;
  enabled: boolean;
  confirm: (action: Action) => void;
} & Controls) {
  const {
    register,
    handleSubmit,
    formState: { errors, isDirty },
  } = useForm({
    resolver: zodResolver(profile),
    defaultValues: { display_name: account.display_name },
  });
  return (
    <>
      <section className="panel space-y-5 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="section-title">Profile</h2>
            <p className="break-all text-sm text-muted-foreground">
              {account.email}
            </p>
          </div>
          <Button
            disabled={busy}
            variant="outline"
            onClick={() => submit({ path: "logout" })}
          >
            <LogOut />
            Sign out
          </Button>
        </div>
        <form
          className="space-y-2"
          onSubmit={handleSubmit((value) =>
            submit({ path: "profile", method: "PATCH", profile: value }),
          )}
        >
          <label htmlFor="name" className="text-sm font-medium">
            Display name
          </label>
          <div className="flex flex-wrap gap-3">
            <input
              id="name"
              autoComplete="name"
              maxLength={120}
              aria-invalid={!!errors.display_name}
              aria-describedby="name-error"
              className="field min-w-0 grow"
              {...register("display_name")}
            />
            <Button disabled={busy || !isDirty}>Save changes</Button>
          </div>
          <p role="alert" className="text-sm text-bad" id="name-error">
            {errors.display_name?.message}
          </p>
        </form>
      </section>
      <section className="panel p-6">
        <h2 className="section-title">Connected Google accounts</h2>
        <p className="my-2 text-sm text-muted-foreground">
          Each connected account can sign in to this profile.
        </p>
        {account.identities.map((identity) => (
          <div
            className="flex flex-wrap items-center gap-3 border-b py-4 text-sm"
            key={identity.id}
          >
            <ShieldCheck size={18} className="text-ok" />
            <span className="break-all">{identity.email}</span>
            {identity.current ? (
              <span className="ml-auto text-ok">In use</span>
            ) : (
              <Button
                disabled={busy || !account.fresh}
                variant="outline"
                className="ml-auto"
                onClick={() =>
                  confirm({
                    label: "Disconnect",
                    message:
                      "Remove " +
                      identity.email +
                      " and end all sessions started with it?",
                    change: {
                      method: "DELETE",
                      path: "identities/" + identity.id,
                    },
                  })
                }
              >
                Disconnect
              </Button>
            )}
          </div>
        ))}
        {enabled && account.fresh ? (
          <Button
            className="mt-5"
            variant="outline"
            disabled={busy}
            onClick={() =>
              confirm({
                label: "Link Google account",
                message:
                  "The Google account you choose next will gain access to this CloudPilot profile.",
                change: { path: "link" },
              })
            }
          >
            Link Google account
          </Button>
        ) : (
          <p className="mt-4 text-sm text-muted-foreground">
            {enabled
              ? "Sign out and sign back in to change your connected accounts."
              : "Linking is unavailable without Google configuration."}
          </p>
        )}
      </section>
      <section className="panel p-6">
        <h2 className="section-title">Active sessions</h2>
        {account.sessions.map((session) => (
          <div
            className="flex flex-wrap items-center gap-3 border-b py-4 text-sm last:border-0"
            key={session.id}
          >
            <Monitor size={18} />
            <div>
              <p>{session.current ? "This browser" : "Other session"}</p>
              <p className="text-xs text-muted-foreground">
                Started {new Date(session.created_at).toLocaleString()}
              </p>
              <p className="text-xs text-muted-foreground">
                Last active {new Date(session.last_seen).toLocaleString()}
              </p>
            </div>
            {!session.current && (
              <Button
                className="ml-auto"
                disabled={busy}
                variant="outline"
                onClick={() =>
                  confirm({
                    label: "Revoke session",
                    message:
                      "End this session? That browser will need to sign in again.",
                    change: {
                      method: "DELETE",
                      path: "sessions/" + session.id,
                    },
                  })
                }
              >
                Revoke session
              </Button>
            )}
          </div>
        ))}
      </section>
    </>
  );
}

export function AccountPanel() {
  const [action, setAction] = useState<Action>();
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["account"],
    queryFn: loadAccount,
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: "always",
  });
  const mutation = useMutation({
    mutationFn: (change: Change) => updateAccount(change, data?.account?.csrf),
    onSuccess: async (_, change) => {
      if (change.path === "start" || change.path === "link") return;
      await refetch();
      toast.success(
        change.path === "logout" ? "Signed out" : "Account updated",
      );
    },
    onError: () => {
      void refetch();
    },
  });
  if (isPending)
    return (
      <div role="status" className="panel animate-pulse p-8">
        Loading account…
      </div>
    );
  if (isError || !data)
    return (
      <div className="panel space-y-4 p-6">
        <p role="alert">
          Account service unavailable. Check the API and retry.
        </p>
        <Button onClick={() => refetch()}>Try again</Button>
      </div>
    );
  const controls = {
    enabled: data.google_enabled,
    busy: mutation.isPending,
    submit: mutation.mutate,
  };
  return (
    <>
      {mutation.error && (
        <p className="text-sm text-bad" role="alert">
          {mutation.error.message}
        </p>
      )}
      {data.account && (
        <Button asChild>
          <Link href="/workspaces">
            Manage workspaces <ArrowRight />
          </Link>
        </Button>
      )}
      {data.account ? (
        <Settings
          key={data.account.email + data.account.display_name}
          account={data.account}
          confirm={setAction}
          {...controls}
        />
      ) : (
        <SignedOut {...controls} />
      )}
      {action && data.account && (
        <Modal title={action.label} close={() => setAction(undefined)}>
          <p className="text-sm text-muted-foreground">{action.message}</p>
          <div className="mt-6 flex flex-wrap justify-end gap-3">
            <Button variant="outline" onClick={() => setAction(undefined)}>
              Cancel
            </Button>
            <Button
              onClick={() => {
                setAction(undefined);
                mutation.mutate(action.change);
              }}
            >
              {action.label}
            </Button>
          </div>
        </Modal>
      )}
    </>
  );
}
