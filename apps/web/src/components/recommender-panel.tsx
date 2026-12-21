"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "./ui/button";

const responseSchema = z.object({
  rules_version: z.string(),
  workload: z.string(),
  region: z.string(),
  cpu: z.number(),
  memory_mib: z.number().int(),
  estimated_hours: z.number().int(),
  hourly_inr: z.number(),
  estimated_cost_inr: z.number(),
  over_budget: z.boolean(),
  rationale: z.string(),
  assumptions: z.array(z.string()),
  warnings: z.array(z.string()),
});

type RecResult = z.infer<typeof responseSchema>;

async function fetchRecommendation(input: {
  workload: string;
  monthly_hours: number;
  budget_inr: number;
  region: string;
  observed_cpu_pct: number | null;
  observed_memory_pct: number | null;
}): Promise<RecResult> {
  const res = await fetch("/api/v1/recommend", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    cache: "no-store",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(
      typeof err?.detail === "string"
        ? err.detail
        : "Could not compute recommendation.",
    );
  }
  return responseSchema.parse(await res.json());
}

export function RecommenderPanel() {
  const [workload, setWorkload] = useState("api");
  const [monthlyHours, setMonthlyHours] = useState("720");
  const [budgetInr, setBudgetInr] = useState("1000");
  const [cpuPct, setCpuPct] = useState("");
  const [memPct, setMemPct] = useState("");
  const [result, setResult] = useState<RecResult | null>(null);

  const mutation = useMutation({
    mutationFn: fetchRecommendation,
    onSuccess: (data) => setResult(data),
  });

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    mutation.mutate({
      workload,
      monthly_hours: Number(monthlyHours),
      budget_inr: Number(budgetInr),
      region: "ap-south-1",
      observed_cpu_pct: cpuPct.trim() === "" ? null : Number(cpuPct),
      observed_memory_pct: memPct.trim() === "" ? null : Number(memPct),
    });
  }

  return (
    <section className="panel space-y-4 p-6" aria-label="Capacity recommender">
      <div>
        <h2 className="section-title">Capacity &amp; Cost Recommender</h2>
        <p className="text-sm text-muted-foreground">
          Deterministic planning tiers (no paid AI). Estimates only — not a live
          AWS quote.
        </p>
      </div>
      <form onSubmit={handleSubmit} className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-1 text-sm font-medium">
          Workload profile
          <select
            aria-label="Workload profile"
            className="field"
            value={workload}
            onChange={(e) => setWorkload(e.target.value)}
          >
            <option value="static">Static site</option>
            <option value="api">API service</option>
            <option value="ssr">SSR app (Next.js)</option>
            <option value="worker">Background worker</option>
            <option value="custom">Custom container</option>
          </select>
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Monthly hours (1–744)
          <input
            aria-label="Recommender monthly hours"
            type="number"
            min={1}
            max={744}
            required
            className="field"
            value={monthlyHours}
            onChange={(e) => setMonthlyHours(e.target.value)}
          />
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Monthly budget (INR)
          <input
            aria-label="Recommender budget INR"
            type="number"
            min={0}
            max={1000000}
            required
            className="field"
            value={budgetInr}
            onChange={(e) => setBudgetInr(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="grid gap-1 text-sm font-medium">
            CPU % (opt.)
            <input
              aria-label="Observed CPU percent"
              type="number"
              min={0}
              max={100}
              className="field"
              value={cpuPct}
              onChange={(e) => setCpuPct(e.target.value)}
            />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Mem % (opt.)
            <input
              aria-label="Observed memory percent"
              type="number"
              min={0}
              max={100}
              className="field"
              value={memPct}
              onChange={(e) => setMemPct(e.target.value)}
            />
          </label>
        </div>
        <div className="sm:col-span-2">
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Calculating…" : "Recommend capacity"}
          </Button>
        </div>
      </form>
      {mutation.error && (
        <p role="alert" className="text-sm text-bad">
          {mutation.error.message}
        </p>
      )}
      {result && (
        <div className="space-y-2 rounded-lg border bg-muted/40 p-4 text-sm">
          <div className="font-medium">
            {result.cpu} vCPU · {result.memory_mib} MiB · INR{" "}
            <span className={result.over_budget ? "text-bad" : ""}>
              {result.estimated_cost_inr.toFixed(2)}
              {result.over_budget ? " (over budget)" : ""}
            </span>
          </div>
          <p className="text-muted-foreground">{result.rationale}</p>
          {result.warnings.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-bad">
              {result.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
