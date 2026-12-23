import type { MetadataRoute } from "next";
import { ABOUT } from "./site";

export const dynamic = "force-static";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Spec2Prod", short_name: "Spec2Prod", description: ABOUT, start_url: "/app/", display: "standalone", background_color: "#0b0b0c", theme_color: "#0b0b0c",
    icons: [{ src: "/icon-192.png", sizes: "192x192", type: "image/png" }, { src: "/icon-512.png", sizes: "512x512", type: "image/png" }],
  };
}
