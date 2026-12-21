import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  GitPullRequest,
  Boxes,
  Activity,
  ArrowUpRight,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Header, Brand } from "@/components/brand";
import { Stack } from "@/components/stack";

const features = [
  {
    Icon: Boxes,
    title: "Project overview",
    body: "See each project’s latest release, source branch and target environment in one place.",
    href: "/dashboard#projects",
  },
  {
    Icon: GitPullRequest,
    title: "Deployment history",
    body: "Trace a release back to its commit and compare preview builds with production.",
    href: "/dashboard#deployments",
  },
  {
    Icon: Activity,
    title: "Service health",
    body: "Check the local API, database and Redis connection directly from your workspace.",
    href: "/dashboard#health",
  },
];

export default function Home() {
  return (
    <>
      <Header />
      <main>
        <section className="hero wrap">
          <div className="relative z-10">
            <div className="eyebrow">
              <span className="size-2 rounded-full bg-primary ring-4 ring-primary/10" />
              Developer preview
            </div>
            <h1 className="mt-6">
              From commit
              <br />
              <span className="text-primary">to cloud.</span>
            </h1>
            <p className="mt-6 max-w-[470px] text-base sm:text-lg leading-relaxed text-muted-foreground">
              Explore a single workspace for GitHub projects, branch previews,
              and production releases on AWS.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button asChild size="lg">
                <Link href="/dashboard">
                  Explore dashboard <ArrowRight />
                </Link>
              </Button>
              <Button asChild variant="outline" size="lg">
                <Link href="/docs">
                  <BookOpen />
                  Read docs
                </Link>
              </Button>
            </div>
            <p className="mt-5 text-xs sm:text-sm text-muted-foreground">
              Sample deployments · No cloud account required
            </p>
          </div>
          <Stack />
        </section>
        <section id="features" className="border-y bg-muted/50">
          <div className="wrap grid gap-5 py-12 md:grid-cols-3">
            {features.map(({ Icon, title, body, href }) => (
              <Link
                key={title}
                href={href}
                className="panel group p-7 transition-colors hover:border-primary/60"
              >
                <div className="flex items-center justify-between">
                  <span className="rounded-xl bg-primary/10 p-3 text-primary">
                    <Icon size={22} />
                  </span>
                  <ArrowUpRight
                    className="text-muted-foreground group-hover:text-primary"
                    size={18}
                  />
                </div>
                <h2 className="mt-6 text-xl font-semibold tracking-tight">
                  {title}
                </h2>
                <p className="mt-2 text-[15px] leading-relaxed text-muted-foreground">
                  {body}
                </p>
              </Link>
            ))}
          </div>
        </section>
        <section className="wrap py-20" id="workflow">
          <div className="eyebrow">How it works</div>
          <h2 className="mt-4 text-4xl font-semibold tracking-tight">
            Follow a sample release
          </h2>
          <ol className="my-9 grid gap-8 md:grid-cols-3">
            {[
              "Choose a demo workspace and select a project.",
              "Find its latest commit in the deployment history.",
              "Open the release to review its status and duration.",
            ].map((item, i) => (
              <li key={item} className="flex gap-4 text-muted-foreground">
                <span className="font-mono text-primary">0{i + 1}</span>
                {item}
              </li>
            ))}
          </ol>
          <Link className="font-medium text-primary" href="/docs">
            See what’s available today →
          </Link>
        </section>
      </main>
      <footer className="border-t">
        <div className="wrap flex items-center justify-between py-8">
          <Brand />
          <Link href="/docs">Documentation</Link>
        </div>
      </footer>
    </>
  );
}
