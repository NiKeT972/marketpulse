"use client";
import Link from "next/link";
import type { Loaded } from "@/lib/hooks";

/** Loading, cold-start and error states shared by every page. Renders children once data is in. */
export function Status<T>({ res, children }: { res: Loaded<T>; children: (data: T) => React.ReactNode }) {
  if (res.error) {
    const e = res.error;
    if (e.status === 401) return <Notice>Please <Link href="/login">sign in</Link> to see this.</Notice>;
    if (e.status === 403) return <Notice>Your account is not on the reader list. Ask the owner to add you.</Notice>;
    if (e.status === 404) return <Notice>Not found.</Notice>;
    return (
      <Notice>
        Could not load this ({e.message || "error"}). <button className="underline" onClick={res.reload}>Try again</button>
      </Notice>
    );
  }
  if (res.loading || !res.data) {
    return (
      <Notice>
        Loading…{res.slow && " The API sleeps when idle on the free plan; waking it can take up to a minute."}
      </Notice>
    );
  }
  return <>{children(res.data)}</>;
}

export function Notice({ children }: { children: React.ReactNode }) {
  return <div className="card text-sm text-slate-600">{children}</div>;
}
