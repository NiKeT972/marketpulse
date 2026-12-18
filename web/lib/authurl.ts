// Where the browser sends Supabase Auth requests.
//
// Some Indian ISPs fail to resolve *.supabase.co, so the browser cannot reach Supabase at all
// (net::ERR_NAME_NOT_RESOLVED). The site therefore calls its own origin under /sb, and a Vercel
// rewrite (next.config.ts) forwards those requests to the real Supabase URL from Vercel's servers.
// Set NEXT_PUBLIC_SUPABASE_PROXY=0 to talk to Supabase directly.

export const SUPABASE_PROXY_PATH = "/sb";

/** The Supabase base URL the browser should use. */
export function authBaseUrl(origin: string | null, configured: string, proxy: string | undefined): string {
  if (proxy === "0" || !origin) return configured;
  return `${origin.replace(/\/$/, "")}${SUPABASE_PROXY_PATH}`;
}
