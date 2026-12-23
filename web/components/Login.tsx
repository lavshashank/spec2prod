"use client";
import { useEffect, useState } from "react";
import { api, logOut, State } from "./api";
import { ErrorLine, Icon, Loading, Logo } from "./ui";

const PROBLEM: Record<string, string> = { signin: "Login did not finish. Try again.", blocked: "An admin has blocked this account.", closed: "New sign-ups are closed for now." };

export default function Login() {
  const [state, setState] = useState<State>();
  const [error, setError] = useState("");
  useEffect(() => {
    api<State>("/api/state").then((s) => {
      if (s.signed_in) location.replace(next() || "/app/"); else setState(s);
    }, (e) => setError(e.message));
  }, []);
  if (!state) return <main className="center">{error ? <ErrorLine>{error}</ErrorLine> : <Loading />}</main>;
  const q = new URLSearchParams(location.search);
  const start = `/auth/github/start?next=${encodeURIComponent(next())}`;
  return (
    <main className="center"><div className="card signin">
      {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
      <a href="/" aria-label="Spec2Prod home"><Logo /></a>
      <h1>Log in to Spec2Prod</h1>
      <p className="muted">{q.has("out") ? "You are logged out." : "Use your GitHub account. If you are new, this also creates your Spec2Prod account."}</p>
      {state.sign_in_with.github ? <><a className="btn white" href={start}>Continue with GitHub</a><a className="small" href={`${start}&switch=1`}>Use a different GitHub account</a></> : <ErrorLine>GitHub login is not set up on this server yet.</ErrorLine>}
      <ErrorLine>{PROBLEM[q.get("error") ?? ""]}</ErrorLine>
      <p className="hint">You choose which repos Spec2Prod can use. It never merges. <a href="/data/">How your data is handled</a></p>
    </div></main>
  );
}

/** The dashboard page to return to. The server checks it again. */
function next() {
  const to = new URLSearchParams(location.search).get("next") ?? "";
  return /^\/app(\/[\w-]+)*\/?$/.test(to) ? to : "";
}

/** Login and logout on the home page. On a person's own computer there are no accounts, so neither shows. */
export function HeaderButtons() {
  const [state, setState] = useState<State>();
  useEffect(() => { api<State>("/api/state").then(setState, () => {}); }, []);
  const cloud = state?.mode === "cloud";
  return (
    <>
      {cloud && state.signed_in && <button className="btn outline" onClick={logOut}><Icon name="logout" />Log out</button>}
      {cloud && !state.signed_in ? <a className="btn white" href="/login/">Log in</a> : <a className="btn white" href="/app/">{cloud ? "Dashboard" : "Open Spec2Prod"}</a>}
    </>
  );
}
