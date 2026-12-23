import type { MetadataRoute } from "next";
import { SITE } from "./site";

export const dynamic = "force-static";

// The private pages also say "noindex", which search engines can only read if they may open them.
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: ["/api/", "/auth/"] }, sitemap: `${SITE}/sitemap.xml` };
}
