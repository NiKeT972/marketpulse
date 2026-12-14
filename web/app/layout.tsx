import type { Metadata, Viewport } from "next";
import "./globals.css";
import Nav from "@/components/Nav";

export const metadata: Metadata = {
  title: "MarketPulse",
  description: "An event monitor for 15 NSE stocks. Educational project. Not investment advice.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0b1e3f" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN">
      <body className="flex min-h-screen flex-col">
        <Nav />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
        <footer className="border-t border-slate-200 bg-white">
          <div className="mx-auto max-w-6xl px-4 py-4 text-xs text-slate-500">
            <p className="font-medium text-slate-700">Educational project. Not investment advice.</p>
            <p>An event monitor: it flags news, filings and unusual moves. It never recommends buying or selling. Times are IST.</p>
          </div>
        </footer>
      </body>
    </html>
  );
}
