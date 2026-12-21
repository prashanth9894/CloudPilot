"use client";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw, Database, Server, Layers } from "lucide-react";
import { fetchReadiness } from "@/lib/readiness";
import { Button } from "./ui/button";

export function HealthPanel() {
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ["readiness"],
    queryFn: fetchReadiness,
    retry: false,
    refetchInterval: 30000,
  });
  return (
    <section id="health" className="panel p-5">
      <div className="flex items-center justify-between">
        <h2 className="section-title">Service health</h2>
        <Button
          disabled={isFetching}
          size="icon"
          variant="ghost"
          aria-label="Refresh service health"
          onClick={() => refetch()}
        >
          <RefreshCw className={isFetching ? "animate-spin" : ""} />
        </Button>
      </div>
      <p className="mb-3 text-xs text-muted-foreground">
        Live local checks · Every 30s
      </p>
      <div aria-live="polite">
        {error ? (
          <p className="mt-6 text-sm text-bad">
            Cannot reach the API. Check Docker Compose, then refresh.
          </p>
        ) : !data ? (
          <div
            className="h-36 animate-pulse rounded-xl bg-muted"
            aria-label="Checking services"
          />
        ) : (
          [
            { label: "FastAPI", ok: true, Icon: Server },
            { label: "PostgreSQL", ok: data.postgres, Icon: Database },
            { label: "Redis", ok: data.redis, Icon: Layers },
          ].map(({ label, ok, Icon }) => (
            <div
              key={label}
              className="flex items-center gap-3 border-b py-4 text-sm last:border-0"
            >
              <Icon className="text-muted-foreground" size={18} />
              {label}
              <span
                className={
                  "ml-auto flex items-center gap-2 text-xs font-medium " +
                  (ok ? "text-ok" : "text-bad")
                }
              >
                <span className="size-2 rounded-full bg-current" />
                {ok ? "Online" : "Unavailable"}
              </span>
            </div>
          ))
        )}
      </div>
    </section>
  );
}
