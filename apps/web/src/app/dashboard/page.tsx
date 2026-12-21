"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  LayoutGrid,
  Layers,
  Boxes,
  Activity as Pulse,
  UserRound,
  PanelLeft,
  Search,
  BookOpen,
  ChevronRight,
  Menu,
} from "lucide-react";
import { toast } from "sonner";
import { Activity } from "@/components/activity";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { ThemeButton } from "@/components/providers";
import { Modal } from "@/components/modal";
import { Releases } from "@/components/releases";
import { sample, workspaces } from "@/lib/demo";

const sections = [
  ["Overview", "overview", LayoutGrid],
  ["Projects", "projects", Boxes],
  ["Deployments", "deployments", Layers],
  ["Service health", "health", Pulse],
] as const;

export default function Dashboard() {
  const [workspace, setWorkspace] = useState(0);
  const [compact, setCompact] = useState(false);
  const [palette, setPalette] = useState(false);
  const [query, setQuery] = useState("");
  const [project, setProject] = useState("");
  const [section, setSection] = useState("overview");
  const rows = sample(workspace);
  const projects = Array.from(new Set(rows.map((row) => row.project)));
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!document.querySelector('[role="dialog"]')) {
          setQuery("");
          setPalette(true);
        }
      }
    }
    function onHash() {
      setSection(location.hash.slice(1) || "overview");
    }
    onHash();
    window.addEventListener("keydown", onKey);
    window.addEventListener("hashchange", onHash);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("hashchange", onHash);
    };
  }, []);
  function showPalette() {
    setQuery("");
    setPalette(true);
  }
  const commands = [
    ...sections.map(([name, id]) => ({ name, href: "#" + id, filter: "" })),
    ...projects.map((name) => ({ name, href: "#deployments", filter: name })),
    { name: "Account", href: "/account", filter: "" },
    { name: "Manage workspaces", href: "/workspaces", filter: "" },
    { name: "Documentation", href: "/docs", filter: "" },
  ].filter((c) => c.name.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div id="overview" className={"dashboard " + (compact ? "compact" : "")}>
      <aside className="sidebar">
        <Brand compact={compact} />
        <nav aria-label="Dashboard" className="space-y-1">
          {sections.map(([label, id, Icon]) => (
            <a
              key={id}
              title={label}
              aria-label={label}
              aria-current={section === id ? "location" : undefined}
              href={"#" + id}
            >
              <Icon size={18} />
              {!compact && label}
            </a>
          ))}
        </nav>
        <Link
          className="mt-auto text-sm text-muted-foreground"
          href="/docs"
          aria-label="Documentation"
        >
          <BookOpen size={17} />
          {!compact && "Documentation"}
        </Link>
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-17 items-center gap-2 border-b bg-card px-3 sm:gap-4 sm:px-7">
          <Button
            aria-label="Toggle sidebar"
            aria-expanded={!compact}
            className="max-[900px]:hidden"
            variant="ghost"
            size="icon"
            onClick={() => setCompact(!compact)}
          >
            <PanelLeft />
          </Button>
          <Button
            size="icon"
            aria-label="Navigation"
            variant="ghost"
            className="min-[901px]:hidden"
            onClick={showPalette}
          >
            <Menu />
          </Button>
          <select
            aria-label="Sample workspace"
            className="field min-w-0 font-medium"
            value={workspace}
            onChange={(e) => {
              const i = Number(e.target.value);
              setWorkspace(i);
              setProject("");
              toast("Switched to " + workspaces[i]);
            }}
          >
            {workspaces.map((w, i) => (
              <option key={w} value={i}>
                {w}
              </option>
            ))}
          </select>
          <ChevronRight
            size={14}
            className="hidden text-muted-foreground sm:block"
          />
          <span className="hidden text-sm sm:block">Overview</span>
          <Button
            className="ml-auto px-2.5 text-muted-foreground"
            aria-label="Search workspace"
            variant="outline"
            onClick={showPalette}
          >
            <Search />
            <span className="hidden sm:block">Search</span>
            <kbd className="hidden rounded border bg-muted px-1.5 text-xs sm:block">
              Ctrl K
            </kbd>
          </Button>
          <ThemeButton />
          <Button asChild variant="ghost" size="icon">
            <Link href="/account" aria-label="Account">
              <UserRound />
            </Link>
          </Button>
        </header>
        <main className="mx-auto max-w-[1320px] space-y-5 px-4 py-7 sm:px-8">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">Overview</h1>
            <span className="rounded-md border border-primary/20 bg-primary/10 px-2 py-1 text-xs font-medium text-primary">
              Demo workspace
            </span>
          </div>
          <p className="-mt-3 text-sm text-muted-foreground">
            Sample projects and deployments. Only service health uses live data.
          </p>
          <Activity workspace={workspace} projects={projects.length} />
          <section
            id="projects"
            className="flex flex-wrap items-center gap-2 pt-2"
          >
            <h2 className="section-title mr-2">Projects</h2>
            {["", ...projects].map((p) => (
              <Button
                key={p}
                className="h-8 px-3 text-xs"
                variant={project === p ? "default" : "outline"}
                aria-pressed={project === p}
                onClick={() => setProject(p)}
              >
                {p || "All projects"}
              </Button>
            ))}
          </section>
          <Releases
            key={workspace}
            rows={rows}
            project={project}
            reset={() => setProject("")}
          />
        </main>
      </div>
      {palette && (
        <Modal title="Search workspace" close={() => setPalette(false)}>
          <input
            aria-label="Search commands"
            className="field mb-3 w-full"
            placeholder="Find a project or page…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter")
                document.getElementById("first-result")?.click();
            }}
          />
          {commands.map(({ name, href, filter }, i) => (
            <a
              className="flex items-center justify-between rounded-md px-3 py-2 text-sm hover:bg-muted"
              id={i === 0 ? "first-result" : undefined}
              key={name}
              href={href}
              onClick={() => {
                setProject(filter);
                setPalette(false);
              }}
            >
              {name}
              <ChevronRight size={14} />
            </a>
          ))}
          {!commands.length && (
            <p className="p-3 text-sm">No matching projects or pages.</p>
          )}
          <Link
            className="mt-3 block border-t p-3 text-sm text-primary"
            href="/"
          >
            CloudPilot home
          </Link>
        </Modal>
      )}
    </div>
  );
}
