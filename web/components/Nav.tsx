"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { DEMO } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { supabase } from "@/lib/supabase";

const LINKS = [
  ["/today", "Today"], ["/runs", "Runs"], ["/stocks", "Stocks"], ["/ask", "Ask"],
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
  // On the private dashboard "/" is Today; on the demo it is the front page.
  const active = (href: string) => path.startsWith(href) || (href === "/today" && path === "/" && !DEMO);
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
    <header className="sticky top-0 z-30 px-3 pt-3 sm:px-6 sm:pt-4">
      <div className="mx-auto max-w-6xl rounded-2xl border border-white/70 bg-surface/85 backdrop-blur-md"
        style={{ boxShadow: "var(--shadow-2)" }}>
        <div className="flex h-14 items-center gap-6 px-4 sm:h-16 sm:px-5">
          <Link href="/" className="flex items-center gap-2.5 text-ink no-underline hover:no-underline">
            <Mark className="h-4 w-7 text-ink" />
            <span className="ticker text-lg sm:text-xl">MarketPulse</span>
            {DEMO && <span className="rounded-full bg-pine-wash px-2 py-0.5 text-xs font-medium text-pine">Walkthrough</span>}
          </Link>

          <nav aria-label="Main" className="hidden flex-1 items-center gap-0.5 lg:flex">
            {LINKS.map(([href, label]) => (
              <Link key={href} href={href} aria-current={active(href) ? "page" : undefined}
                className={`rounded-xl px-3 py-2 text-sm no-underline transition-colors hover:no-underline ${
                  active(href) ? "bg-ink font-medium text-white" : "text-ink-2 hover:bg-ground"}`}>
                {label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto hidden lg:block">{account}</div>

          <button className="ml-auto flex min-h-10 items-center gap-2 rounded-xl px-2 text-sm font-medium text-ink lg:hidden"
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
          <div id="mobile-nav" className="border-t border-rule-soft lg:hidden">
            <nav aria-label="Main" className="grid grid-cols-2 gap-1.5 p-3 sm:grid-cols-4">
              {LINKS.map(([href, label]) => (
                <Link key={href} href={href} aria-current={active(href) ? "page" : undefined}
                  className={`rounded-xl px-4 py-3 text-base no-underline hover:no-underline ${
                    active(href) ? "bg-ink text-white" : "bg-ground/70 text-ink hover:bg-ground"}`}>
                  {label}
                </Link>
              ))}
            </nav>
            {account && <div className="border-t border-rule-soft px-4 py-3">{account}</div>}
          </div>
        )}
      </div>
      {DEMO && path !== "/" && (
        <p className="mx-auto mt-2 max-w-6xl text-center text-xs text-mute">
          Walkthrough of a full run on four fictional companies with made-up news. Nothing here is a real stock or a real alert.
        </p>
      )}
    </header>
  );
}
