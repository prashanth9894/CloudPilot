"use client";
import { useState } from "react";
import { GitBranch, ChevronRight } from "lucide-react";
import { Button } from "./ui/button";
import type { Release } from "@/lib/demo";
import { Modal } from "./modal";

export function Releases({
  rows,
  project,
  reset,
}: {
  rows: Release[];
  project: string;
  reset: () => void;
}) {
  const [selected, setSelected] = useState<Release>();
  const [status, setStatus] = useState("");
  const shown = rows.filter(
    (r) =>
      (!project || project === r.project) && (!status || status === r.status),
  );
  return (
    <section id="deployments" className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-5">
        <h2 className="section-title">Recent deployments</h2>
        <select
          className="field"
          aria-label="Deployment status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">All statuses</option>
          <option>Successful</option>
          <option>Failed</option>
        </select>
      </div>
      {shown.length ? (
        <div className="overflow-x-auto">
          <table>
            <thead>
              <tr>
                {[
                  "Project",
                  "Status",
                  "Environment",
                  "Branch",
                  "Duration",
                  "Started",
                ].map((col) => (
                  <th key={col} scope="col">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.sha} className="hover:bg-muted/60">
                  <td>
                    <button
                      className="flex items-center gap-2 font-medium hover:text-primary"
                      onClick={() => setSelected(row)}
                      aria-label={"View " + row.project + " " + row.sha}
                    >
                      {row.project}
                      <ChevronRight size={14} />
                    </button>
                  </td>
                  <td>
                    <span
                      className={
                        "inline-flex items-center gap-2 rounded-full px-2.5 py-1 text-xs font-medium " +
                        (row.status === "Failed"
                          ? "bg-bad/10 text-bad"
                          : "bg-ok/10 text-ok")
                      }
                    >
                      <span className="size-1.5 rounded-full bg-current" />
                      {row.status}
                    </span>
                  </td>
                  <td>{row.env}</td>
                  <td>
                    <span className="flex items-center gap-1.5 font-mono text-xs">
                      <GitBranch size={14} />
                      {row.branch}
                    </span>
                  </td>
                  <td>{row.duration}</td>
                  <td className="text-muted-foreground">{row.time}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="border-t py-10 text-center">
          <p className="mb-3">No deployments match these filters.</p>
          <Button
            variant="outline"
            onClick={() => {
              reset();
              setStatus("");
            }}
          >
            Clear filters
          </Button>
        </div>
      )}
      {selected && (
        <Modal title={selected.project} close={() => setSelected(undefined)}>
          <p className="mb-3 text-sm text-muted-foreground">
            Sample deployment · {selected.time}
          </p>
          <h3 className="mb-4 font-medium">{selected.message}</h3>
          <dl>
            {Object.entries({
              Status: selected.status,
              Commit: selected.sha,
              Branch: selected.branch,
              Environment: selected.env,
              Duration: selected.duration,
            }).map(([key, value]) => (
              <div
                key={key}
                className="flex justify-between border-t py-3 text-sm"
              >
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </Modal>
      )}
    </section>
  );
}
