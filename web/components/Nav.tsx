"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { DEMO } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { supabase } from "@/lib/supabase";

const LINKS = [
  ["/", "Today"], ["/runs", "Runs"], ["/stocks", "Stocks"], ["/pipeline", "Pipeline"],
  ["/metrics", "Metrics"], ["/ask", "Ask"], ["/label", "Label"], ["/settings", "Settings"],
] as const;

export default function Nav() {
  const path = usePathname();
  const { me, signedIn } = useMe();
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  return (
    <header className="bg-navy-900 text-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
        <Link href="/" className="mr-2 font-semibold tracking-tight text-white no-underline">
          MarketPulse{DEMO && <span className="ml-2 rounded bg-white/15 px-1.5 py-0.5 text-xs font-medium">Demo</span>}
        </Link>
        <nav className="-mx-1 flex flex-1 gap-1 overflow-x-auto text-sm">
          {LINKS.map(([href, label]) => (
            <Link key={href} href={href}
              className={`whitespace-nowrap rounded px-2 py-1 text-white/80 no-underline hover:bg-white/10 hover:text-white ${active(href) ? "bg-white/15 text-white" : ""}`}>
              {label}
            </Link>
          ))}
        </nav>
        {!DEMO && (signedIn ? (
          <span className="flex items-center gap-2 text-xs text-white/70">
            {me && <span className="hidden sm:inline">{me.email} · {me.role}</span>}
            <button className="rounded border border-white/30 px-2 py-1 text-white hover:bg-white/10"
              onClick={async () => { await supabase()?.auth.signOut(); location.href = "/login"; }}>Sign out</button>
          </span>
        ) : (
          <Link href="/login" className="text-sm text-white">Sign in</Link>
        ))}
      </div>
      {DEMO && (
        <div className="bg-navy-800 px-4 py-1.5 text-center text-xs text-white/80">
          Demo with four fictional companies and made-up news. Read-only.
        </div>
      )}
    </header>
  );
}
