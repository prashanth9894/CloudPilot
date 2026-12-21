"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  analyzeManifest,
  inspectionSchema,
  type AnalysisPlan,
  type InspectionInput,
} from "@/lib/analyze";
import { Button } from "./ui/button";

const SAMPLES: Record<InspectionInput["filename"], string> = {
  "package.json": JSON.stringify(
    {
      name: "sample-web",
      dependencies: { next: "16.5.3", react: "19.3.1" },
      scripts: { build: "next build", start: "next start" },
      engines: { node: "22" },
    },
    null,
    2,
  ),
  "requirements.txt":
    "fastapi>=0.119,<1\nuvicorn>=0.35,<1\npydantic>=2.12,<3\n",
  Dockerfile: "FROM python:3.12-slim\nUSER 10001\nEXPOSE 8000\n",
};

export function AnalyzerPanel() {
  const [filename, setFilename] =
    useState<InspectionInput["filename"]>("package.json");
  const [content, setContent] = useState(SAMPLES["package.json"]);
  const [hours, setHours] = useState("40");
  const [hourlyInr, setHourlyInr] = useState("0");
  const [budgetInr, setBudgetInr] = useState("1000");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [plan, setPlan] = useState<AnalysisPlan | null>(null);

  const mutation = useMutation({
    mutationFn: analyzeManifest,
    onSuccess: (result) => {
      setPlan(result);
    },
  });

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setValidationError(null);
    const parsed = inspectionSchema.safeParse({
      filename,
      content,
      hours,
      hourly_inr: hourlyInr,
      budget_inr: budgetInr,
    });
    if (!parsed.success) {
      setValidationError(
        parsed.error.issues[0]?.message ?? "Check your inputs and try again.",
      );
      return;
    }
    mutation.mutate(parsed.data);
  }

  return (
    <div className="space-y-6">
      <form onSubmit={handleSubmit} className="panel space-y-4 p-6">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="grid gap-1 text-sm font-medium">
            Manifest type
            <select
              aria-label="Manifest type"
              className="field"
              value={filename}
              onChange={(e) => {
                const next = e.target.value as InspectionInput["filename"];
                setFilename(next);
                setContent(SAMPLES[next]);
                setPlan(null);
                setValidationError(null);
                mutation.reset();
              }}
            >
              <option value="package.json">package.json</option>
              <option value="requirements.txt">requirements.txt</option>
              <option value="Dockerfile">Dockerfile</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Monthly hours (1–744)
            <input
              aria-label="Monthly hours"
              type="number"
              min={1}
              max={744}
              className="field"
              value={hours}
              onChange={(e) => setHours(e.target.value)}
            />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Hourly rate (INR, optional)
            <input
              aria-label="Hourly rate INR"
              type="number"
              min={0}
              max={100000}
              step="0.01"
              className="field"
              value={hourlyInr}
              onChange={(e) => setHourlyInr(e.target.value)}
            />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Monthly budget (INR)
            <input
              aria-label="Monthly budget INR"
              type="number"
              min={0}
              max={1000000}
              step="1"
              className="field"
              value={budgetInr}
              onChange={(e) => setBudgetInr(e.target.value)}
            />
          </label>
        </div>

        <label className="grid gap-1 text-sm font-medium">
          File contents
          <textarea
            aria-label="File contents"
            rows={10}
            className="field font-mono text-xs"
            value={content}
            onChange={(e) => setContent(e.target.value)}
          />
        </label>

        {(validationError || mutation.error) && (
          <p role="alert" className="text-sm text-bad">
            {validationError ?? mutation.error?.message}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Analyzing…" : "Analyze manifest"}
          </Button>
          <span className="text-xs text-muted-foreground">
            Static inspection only. Nothing is executed, stored, or deployed.
          </span>
        </div>
      </form>

      {plan && (
        <section className="panel space-y-4 p-6" aria-label="Analysis result">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="section-title">{plan.framework}</h2>
            <span className="text-sm text-muted-foreground">
              {plan.runtime} · {plan.manager} · port {plan.port}
            </span>
          </div>

          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">Capacity</dt>
              <dd className="font-medium">
                {plan.cpu} vCPU · {plan.memory_mib} MiB
              </dd>
            </div>
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">Dependencies</dt>
              <dd className="font-medium">{plan.dependencies}</dd>
            </div>
            <div className="rounded-lg border p-3">
              <dt className="text-xs text-muted-foreground">Estimated cost</dt>
              <dd
                className={
                  plan.over_budget ? "font-medium text-bad" : "font-medium"
                }
              >
                {plan.cost_inr === null
                  ? "No hourly rate set"
                  : `INR ${plan.cost_inr.toFixed(2)}${plan.over_budget ? " (over budget)" : ""}`}
              </dd>
            </div>
          </dl>

          <p className="text-sm text-muted-foreground">{plan.reason}</p>

          <ul className="list-disc space-y-1 pl-5 text-sm">
            {plan.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>

          {plan.dockerfile && (
            <div className="space-y-1">
              <h3 className="text-sm font-medium">Suggested Dockerfile</h3>
              <pre className="overflow-x-auto rounded-lg border bg-muted p-4 font-mono text-xs">
                {plan.dockerfile}
              </pre>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
