import { Header } from "@/components/brand";
import { ProjectsManager } from "@/components/projects-manager";

export const metadata = {
  title: "Projects | CloudPilot",
  robots: { index: false },
};

export default function ProjectsPage() {
  return (
    <>
      <Header />
      <main className="min-h-screen bg-muted/50 px-4 py-12">
        <div className="mx-auto max-w-4xl space-y-5">
          <div className="eyebrow">Control plane · Local preview</div>
          <h1 className="text-4xl font-semibold tracking-tight">Projects</h1>
          <ProjectsManager />
        </div>
      </main>
    </>
  );
}
