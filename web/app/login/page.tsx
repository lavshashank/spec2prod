import type { Metadata } from "next";
import Login from "@/components/Login";

export const metadata: Metadata = { title: "Log in to Spec2Prod", robots: { index: false, follow: false } };

export default function Page() {
  return <Login />;
}
