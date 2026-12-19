import { ImageResponse } from "next/og";

// The link-preview card (LinkedIn, WhatsApp, X): name, one line, and the range gauge motif.
export const alt = "MarketPulse: which NSE stocks moved more than they should, and why";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OgImage() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between",
        padding: "72px 80px", background: "linear-gradient(135deg, #1f5e55 0%, #153f39 100%)", color: "white", fontFamily: "sans-serif" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 34, fontWeight: 600 }}>
          <div style={{ width: 22, height: 22, borderRadius: 11, background: "#e0564b" }} />
          MarketPulse
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
          <div style={{ fontSize: 64, fontWeight: 700, lineHeight: 1.1, maxWidth: 980 }}>
            Which NSE stocks moved more than they should, and why.
          </div>
          <div style={{ fontSize: 28, color: "rgba(255,255,255,0.8)" }}>
            Live NIFTY 50 ranges · multi-agent AI on news and filings · a person approves every high alert
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 24 }}>
          <div style={{ display: "flex", position: "relative", width: 560, height: 18, borderRadius: 9, background: "rgba(255,255,255,0.18)" }}>
            <div style={{ position: "absolute", left: 180, width: 200, height: 18, borderRadius: 9, background: "rgba(207,222,216,0.75)" }} />
            <div style={{ position: "absolute", left: 470, top: -9, width: 36, height: 36, borderRadius: 18, background: "#e0564b" }} />
          </div>
          <div style={{ fontSize: 24, color: "rgba(255,255,255,0.75)" }}>Educational project. Not investment advice.</div>
        </div>
      </div>
    ),
    size,
  );
}
