import { Header } from "@/components/brand";
import { AnalyzerPanel } from "@/components/analyzer-panel";
import { RecommenderPanel } from "@/components/recommender-panel";

export const metadata = {
  title: "Analyze | CloudPilot",
};

export default function AnalyzePage() {
  return (
    <>
      <Header />
      <main className="min-h-screen bg-muted/50 px-4 py-12">
        <div className="mx-auto max-w-3xl space-y-5">
          <div className="eyebrow">Phase 7 · Local inspection</div>
          <h1 className="text-4xl font-semibold tracking-tight">
            Manifest Analyzer
          </h1>
          <p className="text-muted-foreground">
            Inspect a <code>package.json</code>, <code>requirements.txt</code>,
            or <code>Dockerfile</code> statically and preview capacity and
            budget recommendations without executing source code.
          </p>
          <AnalyzerPanel />
          <RecommenderPanel />
        </div>
      </main>
    </>
  );
}
