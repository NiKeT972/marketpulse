import type { Metadata, Viewport } from "next";
import { IBM_Plex_Sans, IBM_Plex_Sans_Condensed } from "next/font/google";
import "./globals.css";
import Nav from "@/components/Nav";
import { DEMO } from "@/lib/api";
import { DASHBOARD_URL, PUBLIC_URL } from "@/lib/sites";

const plex = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-plex", display: "swap" });
const plexCond = IBM_Plex_Sans_Condensed({ subsets: ["latin"], weight: ["500", "600"], variable: "--font-plex-cond", display: "swap" });

const TITLE = "MarketPulse: which NSE stocks moved more than they should, and why";
const DESCRIPTION = "Live NIFTY 50 prices against each stock's expected range, and a multi-agent AI system "
  + "that explains unusual moves from news and filings. Educational project. Not investment advice.";

// The public site may be found and previewed (search engines, LinkedIn, WhatsApp); the private
// dashboard stays out of search results.
export const metadata: Metadata = {
  metadataBase: new URL(DEMO ? PUBLIC_URL : DASHBOARD_URL),
  title: DEMO ? TITLE : "MarketPulse",
  description: DESCRIPTION,
  robots: DEMO ? { index: true, follow: true } : { index: false, follow: false },
  openGraph: { type: "website", siteName: "MarketPulse", title: TITLE, description: DESCRIPTION, url: "/", locale: "en_IN" },
  twitter: { card: "summary_large_image", title: TITLE, description: DESCRIPTION },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#f2f4f1" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" className={`${plex.variable} ${plexCond.variable}`}>
      <body className="flex min-h-screen flex-col overflow-x-clip">
        <Nav />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-16 pt-8 sm:px-6 sm:pt-12">{children}</main>
        <footer className="border-t border-rule">
          <div className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-5 text-xs text-mute sm:flex-row sm:justify-between sm:px-6">
            <p className="font-medium text-ink-2">Educational project. Not investment advice.</p>
            <p>Flags news, filings and unusual moves. Never recommends buying or selling. Times are IST.</p>
            {DEMO
              ? <a href={`${DASHBOARD_URL}/login`} className="text-mute">Owner sign-in →</a>
              : <a href={PUBLIC_URL} className="text-mute">Public site →</a>}
          </div>
        </footer>
      </body>
    </html>
  );
}
