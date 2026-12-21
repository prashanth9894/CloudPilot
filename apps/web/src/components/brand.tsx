import Link from "next/link";
import { ArrowUpRight, UserRound } from "lucide-react";
import { Button } from "./ui/button";
import { ThemeButton } from "./providers";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      aria-label="CloudPilot home"
      className="inline-flex items-center gap-2 text-[19px] min-[360px]:text-[22px] font-semibold tracking-[-.055em]"
      href="/"
    >
      <svg aria-hidden width="33" height="33" viewBox="0 0 40 40" fill="none">
        <rect width="40" height="40" rx="12" fill="#315cf5" />
        <path d="M6 25 20 7l14 18-14-7zM10 31l10-10 10 10-10-4z" fill="white" />
      </svg>
      {!compact && "CloudPilot"}
    </Link>
  );
}
export function Header() {
  return (
    <header className="border-b">
      <div className="wrap flex h-18 items-center justify-between gap-2">
        <Brand />
        <nav className="hidden items-center gap-7 text-sm font-medium text-muted-foreground md:flex">
          <Link href="/#features">Features</Link>
          <Link href="/projects">Projects</Link>
          <Link href="/operations">Operations</Link>
          <Link href="/analyze">Analyze</Link>
          <Link href="/docs">Docs</Link>
        </nav>
        <div className="flex items-center gap-0 sm:gap-3">
          <ThemeButton />
          <Button asChild variant="ghost" className="px-2 sm:px-3">
            <Link aria-label="Account" href="/account">
              <UserRound />
              <span className="hidden lg:inline">Account</span>
            </Link>
          </Button>
          <Button
            asChild
            className="bg-foreground px-2 text-background hover:bg-foreground/85 sm:px-4"
          >
            <Link href="/dashboard">
              Dashboard <ArrowUpRight className="max-[410px]:hidden" />
            </Link>
          </Button>
        </div>
      </div>
    </header>
  );
}
