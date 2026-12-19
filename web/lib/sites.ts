// The two sites and the public API, each overridable by environment variable.
// The public site (NEXT_PUBLIC_DEMO=1) never reads real alerts; it links to the private dashboard.

const trim = (u: string) => u.replace(/\/+$/, "");

/** The private dashboard (sign-in, real alerts). */
export const DASHBOARD_URL = trim(process.env.NEXT_PUBLIC_DASHBOARD_URL ?? "https://marketpulse-psi-pearl.vercel.app");

/** The public site (live NIFTY 50 board and the fictional walkthrough). */
export const PUBLIC_URL = trim(process.env.NEXT_PUBLIC_PUBLIC_URL ?? "https://marketpulse-demo.vercel.app");

/** The API's public endpoints (/metrics, /monitored); server-side use only. */
export const PUBLIC_API = trim(process.env.MARKETPULSE_API_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL
  ?? "https://marketpulse-api-liie.onrender.com");
