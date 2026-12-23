import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/ui";

export const metadata: Metadata = { title: "Page not found, Spec2Prod" };

export default function NotFound() {
  return (
    <main className="center"><div className="card signin">
      <Logo />
      <h1>Page not found</h1>
      <p className="muted">The link may be old or mistyped.</p>
      <div className="inline"><a className="btn white" href="/app/">Open the dashboard</a><Link className="btn outline" href="/">Home</Link></div>
    </div></main>
  );
}
