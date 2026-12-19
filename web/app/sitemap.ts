import type { MetadataRoute } from "next";
import { DEMO } from "@/lib/api";
import { PUBLIC_URL } from "@/lib/sites";

/** The public site's pages; the private dashboard lists none. */
export default function sitemap(): MetadataRoute.Sitemap {
  if (!DEMO) return [];
  return ["", "/today", "/runs", "/stocks", "/metrics", "/pipeline"].map((p) => ({
    url: `${PUBLIC_URL}${p}`, changeFrequency: p === "" ? "daily" : "weekly", priority: p === "" ? 1 : 0.5,
  }));
}
