import type { MetadataRoute } from "next";
import { DEMO } from "@/lib/api";
import { PUBLIC_URL } from "@/lib/sites";

/** Public site: crawlable, with a sitemap. Private dashboard: nothing to crawl. */
export default function robots(): MetadataRoute.Robots {
  if (!DEMO) return { rules: { userAgent: "*", disallow: "/" } };
  return { rules: { userAgent: "*", allow: "/", disallow: "/api/" }, sitemap: `${PUBLIC_URL}/sitemap.xml` };
}
