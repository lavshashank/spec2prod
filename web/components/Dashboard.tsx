"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, logOut, State, Summary } from "./api";
import Account from "./Account";
import Home from "./Home";
import Workspace from "./Workspace";
import { Connections, Memories, Messages } from "./Pages";
import { Guide, Usage } from "./Usage";
import { AllPolicies } from "./Policies";
import { PAGES, useRoute } from "./router";
import { ErrorLine, Icon, Loading, Logo } from "./ui";

const NAV = [["", "Integrations", "home"], ["policies", "Policies", "shield"], ["messages", "Messages", "mail"], ["connections", "Connections", "plug"], ["memory", "Memory", "brain"], ["usage", "Usage", "chart"], ["guide", "How to use", "book"]];

export default function Dashboard() {
  const [state, setState] = useState<State>();
  const [runs, setRuns] = useState<Summary[]>();
  const [page, id] = useRoute();
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const s = await api<State>("/api/state");
      setState(s);
      if (s.signed_in) setRuns(await api<Summary[]>("/api/runs"));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(refresh);
    const t = setInterval(() => document.hidden || refresh(), 3000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [refresh]);

  const out = state && !state.signed_in;
  useEffect(() => { if (out) location.replace(`/login/?next=${encodeURIComponent(location.pathname)}`); }, [out]);
  const name = page === "integrations" && id ? runs?.find((r) => r.id === id)?.name ?? "Integration" : PAGES[page];
  useEffect(() => { document.title = name ? `${name}, Spec2Prod` : "Spec2Prod"; }, [name, state]); // again once loaded, because the page's own title arrives late

  if (!state) return <main className="center">{error ? <ErrorLine>{error}</ErrorLine> : <Loading />}</main>;
  if (!state.signed_in) return <main className="center"><Loading /></main>;

  const waiting = runs?.filter((r) => r.status === "waiting").length ?? 0;
  return (
    <div className="shell">
      <nav className="side" aria-label="Main">
        <Link href="/" className="brand"><Logo /></Link>
        {NAV.map(([k, text, icon]) => (
          <a key={k} href={`/app/${k}`} className="nav" aria-current={page === k || (k === "" && page === "integrations") ? "page" : undefined}>
            <span className="round"><Icon name={icon} /></span><span>{text}</span>
            {k === "" && waiting > 0 && <b className="count" title={`${waiting} waiting for you`}>{waiting}</b>}
          </a>
        ))}
        <div className="engine">
          <strong>{state.engine === "offline" ? "Offline engine" : state.engine_name}</strong>
          <p>{state.engine !== "offline" ? state.engine_model && <span className="model">{state.engine_model}</span> : null}{state.engine !== "offline" ? "Reads any provider spec and answers questions." : "Fixed rules, no AI. Works with the two sample specs."}</p>
          <a href="/app/connections">{state.engine === "offline" ? "Connect an AI provider" : "Change"}</a>
        </div>
        {state.mode === "cloud" && <div className="account"><span className="round lav" aria-hidden>{(state.user?.login || "?")[0].toUpperCase()}</span><a className="who" href="/app/account" title="Your account">{state.user?.login}</a><button className="btn outline" onClick={logOut}><Icon name="logout" />Log out</button></div>}
      </nav>
      <main className="main" key={page + id}>
        {state.notice && <p className="notice" role="status">{state.notice}</p>}
        <ErrorLine>{error}</ErrorLine>
        {page === "integrations" && id ? <Workspace key={id} id={id} state={state} onChange={refresh} />
          : page === "messages" ? <Messages state={state} />
          : page === "policies" ? <AllPolicies />
          : page === "connections" ? <Connections state={state} refresh={refresh} />
          : page === "memory" ? <Memories />
          : page === "usage" ? <Usage state={state} />
          : page === "account" ? <Account state={state} />
          : page === "guide" ? <Guide state={state} hasRuns={!!runs?.length} />
          : page in PAGES || page === "integrations" ? runs ? <Home runs={runs} state={state} refresh={refresh} /> : <Loading />
          : <p className="empty">This page does not exist, or you cannot open it. <a href="/app">Go to Integrations</a></p>}
      </main>
    </div>
  );
}
