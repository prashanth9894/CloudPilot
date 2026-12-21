import { Header } from "@/components/brand";
import { WorkspaceManager } from "@/components/workspace-manager";
export const metadata = {
  title: "Workspaces | CloudPilot",
  robots: { index: false },
};
export default function Workspaces() {
  return (
    <>
      <Header />
      <main className="min-h-screen bg-muted/50 px-4 py-12">
        <div className="mx-auto max-w-3xl space-y-5">
          <div className="eyebrow">Team settings</div>
          <h1 className="text-4xl font-semibold tracking-tight">Workspaces</h1>
          <WorkspaceManager />
        </div>
      </main>
    </>
  );
}
