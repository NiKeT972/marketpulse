"use client";
import Link from "next/link";
import type { Loaded } from "@/lib/hooks";

/** Loading, cold-start and error states shared by every page. Renders children once data is in. */
export function Status<T>({ res, children }: { res: Loaded<T>; children: (data: T) => React.ReactNode }) {
  if (res.error) {
    const e = res.error;
    if (e.status === 401) return <Notice>Sign in to see this. <Link href="/login">Go to sign in</Link></Notice>;
    if (e.status === 403) return <Notice>Your account is not on the reader list. Ask the owner to add your email in Settings.</Notice>;
    if (e.status === 404) return <Notice>Nothing here. It may have been removed, or the link is wrong.</Notice>;
    return (
      <Notice tone="error">
        Could not load this ({e.message || "error"}).{" "}
        <button className="font-medium text-pine underline underline-offset-2" onClick={res.reload}>Try again</button>
      </Notice>
    );
  }
  if (res.loading || !res.data) {
    return (
      <div className="card space-y-3" aria-busy="true">
        <div className="h-3 w-1/3 animate-pulse rounded bg-sunk" />
        <div className="h-3 w-2/3 animate-pulse rounded bg-sunk" />
        <div className="h-3 w-1/2 animate-pulse rounded bg-sunk" />
        {res.slow && (
          <p className="muted">The API sleeps when idle on the free plan. Waking it can take up to a minute.</p>
        )}
      </div>
    );
  }
  return <>{children(res.data)}</>;
}

export function Notice({ children, tone }: { children: React.ReactNode; tone?: "error" }) {
  return <div className={`card text-sm ${tone === "error" ? "border-sev-high/30 text-sev-high" : "text-ink-2"}`}>{children}</div>;
}
