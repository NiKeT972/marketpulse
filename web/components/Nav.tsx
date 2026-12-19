"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { DEMO } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { supabase } from "@/lib/supabase";

const LINKS = [
  ["/", "Today"], ["/runs", "Runs"], ["/stocks", "Stocks"], ["/ask", "Ask"],
  ["/metrics", "Metrics"], ["/pipeline", "Pipeline"], ["/label", "Label"], ["/settings", "Settings"],
] as const;

/** The mark: an expected-range band with one move landing outside it. */
export function Mark({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 16" aria-hidden="true" className={className}>
      <rect x="1" y="7" width="26" height="2" rx="1" fill="currentColor" opacity="0.25" />
      <rect x="9" y="5" width="10" height="6" rx="1.5" fill="currentColor" opacity="0.35" />
      <circle cx="23.5" cy="8" r="3" fill="var(--color-sev-high)" />
    </svg>
  );
}

export default function Nav() {
  const path = usePathname();
  const { me, signedIn } = useMe();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  const current = LINKS.find(([h]) => active(h))?.[1];

  const account = !DEMO && (signedIn ? (
    <div className="flex items-center gap-3 text-sm">
      {me && <span className="text-mute">{me.role === "owner" ? "Owner" : "Reader"}</span>}
      <button className="btn-ghost min-h-9 py-1.5"
        onClick={async () => { await supabase()?.auth.signOut(); location.href = "/login"; }}>Sign out</button>
    </div>
  ) : (
    <Link href="/login" className="btn-primary min-h-9 py-1.5">Sign in</Link>
  ));

  return (
    <header className="sticky top-0 z-30 border-b border-rule bg-ground/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2 text-ink no-underline hover:no-underline">
          <Mark className="h-4 w-7 text-ink" />
          <span className="ticker text-lg">MarketPulse</span>
          {DEMO && <span className="rounded-full bg-pine-wash px-2 py-0.5 text-xs font-medium text-pine">Demo</span>}
        </Link>

        <nav aria-label="Main" className="hidden flex-1 items-center gap-1 lg:flex">
          {LINKS.map(([href, label]) => (
            <Link key={href} href={href} aria-current={active(href) ? "page" : undefined}
              className={`rounded-lg px-2.5 py-1.5 text-sm no-underline hover:bg-sunk hover:no-underline ${
                active(href) ? "bg-surface font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-rule)]" : "text-ink-2"}`}>
              {label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto hidden lg:block">{account}</div>

        <button className="ml-auto flex min-h-10 items-center gap-2 rounded-lg px-2 text-sm font-medium text-ink lg:hidden"
          aria-expanded={open} aria-controls="mobile-nav" onClick={() => setOpen((o) => !o)}>
          {current && <span className="text-mute">{current}</span>}
          <svg viewBox="0 0 20 20" className="h-5 w-5" aria-hidden="true">
            {open
              ? <path d="M5 5l10 10M15 5L5 15" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              : <path d="M3 6h14M3 10h14M3 14h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />}
          </svg>
          <span className="sr-only">{open ? "Close menu" : "Open menu"}</span>
        </button>
      </div>

      {open && (
        <div id="mobile-nav" className="border-t border-rule bg-surface lg:hidden">
          <nav aria-label="Main" className="mx-auto grid max-w-6xl grid-cols-2 gap-1 p-3 sm:grid-cols-4">
            {LINKS.map(([href, label]) => (
              <Link key={href} href={href} aria-current={active(href) ? "page" : undefined}
                className={`rounded-lg px-3 py-3 text-base no-underline hover:no-underline ${
                  active(href) ? "bg-ink text-white" : "text-ink hover:bg-ground"}`}>
                {label}
              </Link>
            ))}
          </nav>
          {account && <div className="border-t border-rule px-4 py-3">{account}</div>}
        </div>
      )}

      {DEMO && (
        <p className="border-t border-rule bg-pine-wash px-4 py-1.5 text-center text-xs text-pine">
          Demo: four fictional companies and made-up news. Nothing here is a real stock.
        </p>
      )}
    </header>
  );
}
