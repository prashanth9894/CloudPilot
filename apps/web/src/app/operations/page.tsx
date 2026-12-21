import { Header } from "@/components/brand";
import { OperationsPanel } from "@/components/operations-panel";

export const metadata = {
  title: "Operations | CloudPilot",
  robots: { index: false },
};

export default function OperationsPage() {
  return (
    <>
      <Header />
      <main className="min-h-screen bg-muted/50 px-4 py-12">
        <div className="mx-auto max-w-4xl space-y-5">
          <div className="eyebrow">Phase 12 · Local preview</div>
          <h1 className="text-4xl font-semibold tracking-tight">Operations</h1>
          <OperationsPanel />
        </div>
      </main>
    </>
  );
}
