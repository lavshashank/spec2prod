import type { Metadata } from "next";
import Portal from "@/components/Portal";

export const metadata: Metadata = { title: "Spec2Prod admin", robots: { index: false, follow: false } };

export default function Page() {
  return <Portal />;
}
