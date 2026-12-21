"use client";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useState } from "react";
import { activity } from "@/lib/demo";
import { Boxes, Layers, CheckCircle2 } from "lucide-react";
import { HealthPanel } from "./health-panel";

export function Activity({
  workspace,
  projects,
}: {
  workspace: number;
  projects: number;
}) {
  const [days, setDays] = useState(7);
  const series = activity(workspace, days);
  const count = series.reduce((t, p) => t + p.deployments, 0);
  const failures = series.reduce((t, p) => t + p.failed, 0);
  return (
    <>
      <div className="grid grid-cols-3 gap-2 sm:gap-4">
        {(
          [
            [Boxes, "Active projects", projects],
            [Layers, "Deployments", count],
            [
              CheckCircle2,
              "Success rate",
              ((1 - failures / count) * 100).toFixed(1) + "%",
            ],
          ] as const
        ).map(([Icon, title, value]) => (
          <div key={title} className="panel px-2.5 py-4 sm:px-5">
            <div className="flex items-center justify-between text-[11px] sm:text-sm text-muted-foreground">
              {title}
              <Icon className="hidden sm:block" size={18} />
            </div>
            <div className="mt-2 text-xl sm:text-3xl font-semibold tracking-tight">
              {value}
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(270px,1fr)]">
        <section className="panel min-w-0 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="section-title">Deployment activity</h2>
            <select
              className="field"
              aria-label="Activity period"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            >
              <option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option>
            </select>
          </div>
          <p className="mb-4 text-xs text-muted-foreground">
            {count} deployments · {failures} failed
          </p>
          <div className="h-44 text-xs">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <AreaChart
                data={series}
                margin={{ left: -27, right: 15, top: 8 }}
              >
                <defs>
                  <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1">
                    <stop
                      offset="0%"
                      stopColor="var(--primary)"
                      stopOpacity=".23"
                    />
                    <stop
                      offset="100%"
                      stopColor="var(--primary)"
                      stopOpacity="0"
                    />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  vertical={false}
                  stroke="var(--border)"
                  strokeDasharray="4 4"
                />
                <XAxis
                  dataKey="day"
                  axisLine={false}
                  tickLine={false}
                  dy={9}
                  tick={{ fill: "var(--muted-foreground)" }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "var(--muted-foreground)" }}
                />
                <Tooltip
                  contentStyle={{
                    borderRadius: 10,
                    background: "var(--card)",
                    borderColor: "var(--border)",
                  }}
                />
                <Area
                  dataKey="deployments"
                  type="monotone"
                  stroke="var(--primary)"
                  strokeWidth={2.5}
                  fill="url(#fade)"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>
        <HealthPanel />
      </div>
    </>
  );
}
