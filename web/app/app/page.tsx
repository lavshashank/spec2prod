import type { Metadata } from "next";
import Dashboard from "@/components/Dashboard";

export const metadata: Metadata = { title: "Spec2Prod", robots: { index: false, follow: false } };

export default function Page() {
  return <Dashboard />;
}
