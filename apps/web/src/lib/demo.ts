export const workspaces = ["Orbit Studio", "Northwind"];
const projects = [
  ["orbit-web", "payments-api", "docs-site"],
  ["northwind", "inventory-api"],
];
const releases = [
  [
    "main",
    "Production",
    "Successful",
    "1m 24s",
    "2 min ago",
    "5af04de",
    "Update navigation",
  ],
  [
    "feat/checkout",
    "Preview",
    "Successful",
    "58s",
    "18 min ago",
    "b6028e1",
    "Adjust checkout validation",
  ],
  [
    "main",
    "Production",
    "Failed",
    "42s",
    "1 hr ago",
    "cb17a43",
    "Refresh dependencies",
  ],
  [
    "fix/header",
    "Preview",
    "Successful",
    "1m 12s",
    "3 hr ago",
    "30c9c86",
    "Fix mobile header",
  ],
  [
    "main",
    "Production",
    "Successful",
    "2m 03s",
    "5 hr ago",
    "34e11ab",
    "Add retry handling",
  ],
];
export function sample(workspace: number) {
  const names = projects[workspace];
  return releases.map(
    ([branch, env, status, duration, time, sha, message], i) => ({
      project: names[i % names.length],
      branch,
      env,
      status,
      duration,
      time,
      sha,
      message,
    }),
  );
}
export type Release = ReturnType<typeof sample>[number];
export function activity(workspace: number, days: number) {
  return [
    4, 9, 6, 7, 4, 10, 8, 14, 6, 4, 8, 12, 7, 5, 8, 11, 4, 6, 12, 9, 6, 14, 7,
    6, 10, 7, 12, 9, 16, 13,
  ]
    .slice(-days)
    .map((count, i) => ({
      day: i === days - 1 ? "Today" : days - 1 - i + "d ago",
      deployments: count - 2 * workspace,
      failed: i === days - 1 || i % 5 === 1 ? 1 : 0,
    }));
}
