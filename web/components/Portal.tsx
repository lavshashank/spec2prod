"use client";
import { useCallback, useEffect, useState } from "react";
import { api, statusText, Summary, when } from "./api";
import { useRoute } from "./router";
import { Count, ErrorLine, Icon, Loading, Logo, Pills, useAction } from "./ui";

type Site = { paused: boolean; signups: boolean; runs_per_day: number; notice: string };
type Person = { id: string; name: string; since: string; blocked: boolean; admin: boolean; runs: number; done: number; last: string; tokens: number; sent: number };
type Data = {
  people: Person[]; runs: (Summary & { owner: string; owner_name: string })[]; days: { day: string; finished: number; other: number }[];
  ai: { provider: string; model: string; calls: number; tokens: number }[]; sent: number; not_sent: number; site: Site; log: { id: string; who: string; action: string; at: string }[];
  system: { cloud: boolean; sandbox: string | null; python: string; up_seconds: number; data_bytes: number; free_bytes: number; sign_in: Record<string, boolean>; shared_key: boolean };
};
const n = (x: number) => x.toLocaleString();
const size = (b: number) => (b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${(b / 1e6).toFixed(1)} MB`);
const time = (s: number) => (s > 86400 ? `${Math.floor(s / 86400)} days` : s > 3600 ? `${Math.floor(s / 3600)} hours` : `${Math.max(1, Math.floor(s / 60))} min`);

type Session = { cloud: boolean; signed_in: boolean; login: string; ready: boolean };

const NAV = [["", "Overview", "chart"], ["people", "People", "people"], ["integrations", "Integrations", "home"], ["controls", "Controls", "shield"], ["system", "System", "plug"]];

/** The admin portal at /admin. It has its own login, so being logged in to the dashboard does not open it. */
export default function Portal() {
  const [session, setSession] = useState<Session>();
  const [failed, setFailed] = useState("");
  const check = useCallback(() => api<Session>("/api/admin/session").then((s) => { setSession(s); setFailed(""); }, (e) => setFailed(e.message)), []);
  useEffect(() => { check(); }, [check]);
  if (!session) return <main className="center">{failed ? <ErrorLine>{failed}</ErrorLine> : <Loading />}</main>;
  return session.signed_in ? <Signed session={session} check={check} /> : <AdminLogin session={session} check={check} />;
}

function AdminLogin({ session, check }: { session: Session; check: () => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();
  const out = new URLSearchParams(location.search).has("out");
  const enter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run("login", () => api("/auth/admin/login", "POST", { email, password }))) await check(); else setPassword("");
  };
  return (
    <main className="center"><form className="card signin" onSubmit={enter}>
      <span className="inline"><Logo /><span className="tag running">Admin</span></span>
      <h1>Admin login</h1>
      {session.ready ? <>
        <p className="muted">{out ? "You are logged out of the admin portal." : "For admins only. This login is separate from the dashboard and lasts 8 hours."}</p>
        <label>Email<input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        <ErrorLine>{error}</ErrorLine>
        <button className="btn white wide" disabled={!!busy}>{busy ? "Logging in" : "Log in"}</button>
      </> : <p className="muted">No admin password has been set on this server yet. Whoever runs the server sets it with the admin-login command.</p>}
    </form></main>
  );
}

function Signed({ session, check }: { session: Session; check: () => Promise<void> }) {
  const [d, setD] = useState<Data>();
  const [failed, setFailed] = useState("");
  const [page] = useRoute("/admin");
  const { busy, error, run } = useAction();
  const load = useCallback(() => api<Data>("/api/admin").then((x) => { setD(x); setFailed(""); }, (e) => { setFailed(e.message); check(); }), [check]);
  useEffect(() => { load(); const t = setInterval(() => document.hidden || load(), 5000); return () => clearInterval(t); }, [load]);
  const title = NAV.find(([k]) => k === page)?.[1];
  useEffect(() => { document.title = `${title ?? "Page not found"}, Spec2Prod admin`; }, [title, d]);
  const act = (name: string, path: string, method = "POST", body?: unknown) => run(name, async () => { await api(`/api/admin/${path}`, method, body); await load(); });
  const leave = async () => {
    await api("/auth/admin/logout", "POST").catch(() => {});
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    location.assign("/admin/?out=1");
  };
  return (
    <div className="shell">
      <nav className="side" aria-label="Admin">
        <a href="/admin/" className="brand"><Logo /><span className="tag running">Admin</span></a>
        {NAV.map(([k, text, icon]) => <a key={k} href={`/admin/${k}`} className="nav" aria-current={page === k ? "page" : undefined}><span className="round"><Icon name={icon} /></span><span>{text}</span></a>)}
        {session.cloud && <div className="account pinned"><span className="round lav" aria-hidden>{session.login[0]?.toUpperCase()}</span><span className="who" title={session.login}>{session.login}</span><button className="btn outline" onClick={leave}><Icon name="logout" />Log out</button></div>}
      </nav>
      <main className="main" key={page}>
        <header className="top"><h1>{title ?? "Page not found"}</h1></header>
        <ErrorLine>{error || failed}</ErrorLine>
        {!d ? !failed && <Loading />
          : page === "" ? <Overview d={d} />
          : page === "people" ? <People d={d} busy={busy} act={act} />
          : page === "integrations" ? <Runs d={d} busy={busy} act={act} />
          : page === "controls" ? <Controls key={JSON.stringify(d.site)} d={d} busy={busy} save={(s) => act("site", "site", "PUT", s)} />
          : page === "system" ? <System d={d} />
          : <p className="empty">This page does not exist. <a href="/admin/">Go to Overview</a></p>}
      </main>
    </div>
  );
}

type Act = (name: string, path: string, method?: string, body?: unknown) => Promise<boolean>;

function Overview({ d }: { d: Data }) {
  const tiles: [string, number, string][] = [["People", d.people.length, "people"], ["Integrations", d.runs.length, "home"], ["Finished", d.runs.filter((r) => r.status === "done").length, "check"], ["AI tokens", d.ai.reduce((t, a) => t + a.tokens, 0), "chart"]];
  const stopped = d.runs.filter((r) => r.status === "failed");
  const max = Math.max(1, ...d.days.map((x) => x.finished + x.other));
  return (
    <>
      <section className="tiles">{tiles.map(([t, v, i]) => <div className="card tile" key={t}><span className="round lav"><Icon name={i} /></span><div><strong><Count value={v} /></strong><span>{t}</span></div></div>)}</section>
      <div className="home">
        <section className="card"><h2>Integrations started, last 14 days</h2>
          <figure className="chart"><div className="legend"><span><i className="k-pass" />Finished</span><span><i className="k-rest" />Not finished</span></div>
            <div className="bars"><div className="axis"><span>{max}</span><span>0</span></div>{d.days.map((x, i) => <div key={x.day} className="col" style={{ animationDelay: `${i * 25}ms` }} title={`${x.day}: ${x.finished} finished, ${x.other} not finished`}>{x.other > 0 && <i className="k-rest" style={{ height: (x.other / max) * 118 }} />}{x.finished > 0 && <i className="k-pass" style={{ height: (x.finished / max) * 118 }} />}</div>)}</div>
            <figcaption>{d.days[0].day} to {d.days.at(-1)!.day}</figcaption></figure></section>
        <section className="card"><h2>Stopped</h2>
          {stopped.length ? <ul className="feed">{stopped.slice(0, 4).map((r) => <li key={r.id} className="fail"><span className="round"><Icon name="cross" size={13} /></span><div><b>{r.name}</b><p>{r.error}</p></div></li>)}</ul> : <p className="empty">Nothing has stopped.</p>}</section>
      </div>
      <section className="card"><h2>AI models</h2>{d.ai.length ? <div className="scroll"><table><thead><tr><th>Provider</th><th>Model</th><th>Requests</th><th>Tokens</th></tr></thead><tbody>{d.ai.map((a) => <tr key={a.provider + a.model}><td>{a.provider}</td><td>{a.model}</td><td>{n(a.calls)}</td><td>{n(a.tokens)}</td></tr>)}</tbody></table></div> : <p className="empty">No AI provider has been used yet.</p>}</section>
    </>
  );
}

function People({ d, busy, act }: { d: Data; busy: string; act: Act }) {
  const [q, setQ] = useState("");
  const shown = d.people.filter((p) => p.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <section className="card">
      {d.system.cloud ? <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search people" aria-label="Search people" /> : <p className="hint">On this computer there is one person. In the cloud version, everyone who signs in with GitHub is listed here.</p>}
      <div className="scroll"><table><thead><tr><th>Person</th><th>Integrations</th><th>Finished</th><th>AI tokens</th><th>Messages sent</th><th>Last active</th><th /></tr></thead>
        <tbody>{shown.map((p) => <tr key={p.id}><td>{p.name} {p.admin && <span className="tag running">Admin</span>} {p.blocked && <span className="tag failed">Blocked</span>}</td><td>{p.runs}</td><td>{p.done}</td><td>{n(p.tokens)}</td><td>{p.sent}</td><td>{p.last ? when(p.last) : "Not yet"}</td>
          <td>{!p.admin && (p.blocked ? <button className="link" disabled={!!busy} onClick={() => act(p.id, `people/${p.id}/block`, "POST", { blocked: false })}>Unblock</button> : <Sure label="Block" ask={`Block ${p.name}?`} busy={!!busy} onYes={() => act(p.id, `people/${p.id}/block`, "POST", { blocked: true })} />)}</td></tr>)}</tbody></table></div>
      {!shown.length && <p className="empty">Nobody matches that.</p>}
    </section>
  );
}

function Runs({ d, busy, act }: { d: Data; busy: string; act: Act }) {
  const [f, setF] = useState<"all" | Summary["status"]>("all");
  const shown = d.runs.filter((r) => f === "all" || r.status === f);
  return (
    <>
      <Pills label="Filter" value={f} onChange={setF} options={[["all", "All"], ["running", "Working"], ["waiting", "Waiting"], ["failed", "Stopped"], ["done", "Finished"]]} />
      <section className="card">
        {shown.length ? <div className="scroll"><table><thead><tr><th>Integration</th><th>Person</th><th>Status</th><th>Cases passing</th><th>Fixes</th><th>Updated</th><th /></tr></thead>
          <tbody>{shown.map((r) => <tr key={r.id}><td>{d.system.cloud ? r.name : <a href={`/app/integrations/${r.id}`}>{r.name}</a>}</td><td>{r.owner_name}</td><td><span className={`tag ${r.status}`}>{r.status === "waiting" ? "Waiting for approval" : statusText(r)}</span>{r.error && <p className="muted small">{r.error}</p>}</td><td>{r.total ? `${r.passed}/${r.total}` : "None yet"}</td><td>{r.fixes}</td><td>{when(r.updated)}</td>
            <td><span className="acts">{r.status === "running" && <button className="link" disabled={!!busy} onClick={() => act(r.id, `runs/${r.id}/stop`)}>Stop</button>}{r.status === "failed" && <button className="link" disabled={!!busy} onClick={() => act(r.id, `runs/${r.id}/retry`)}>Retry</button>}{r.status !== "running" && <Sure label="Delete" ask="Delete for good?" busy={!!busy} onYes={() => act(r.id, `runs/${r.id}`, "DELETE")} />}</span></td></tr>)}</tbody></table></div>
          : <p className="empty">Nothing here with this filter.</p>}
        <p className="hint">Stop takes effect at the run&apos;s next step. Delete removes its spec, code, tests and messages.{d.system.cloud && " You cannot open another person's spec or code."}</p>
      </section>
    </>
  );
}

function Sure({ label, ask, busy, onYes }: { label: string; ask: string; busy: boolean; onYes: () => void }) {
  const [open, setOpen] = useState(false);
  if (!open) return <button className="link" disabled={busy} onClick={() => setOpen(true)}>{label}</button>;
  return <span className="sure">{ask} <button className="link danger" disabled={busy} onClick={onYes}>{label}</button><button className="link" onClick={() => setOpen(false)}>Cancel</button></span>;
}

function Controls({ d, busy, save }: { d: Data; busy: string; save: (s: Site) => void }) {
  const [s, setS] = useState(d.site);
  const dirty = JSON.stringify(s) !== JSON.stringify(d.site);
  return (
    <form className="card settings" onSubmit={(e) => { e.preventDefault(); save(s); }}>
      <label className="switch"><input type="checkbox" checked={s.paused} onChange={(e) => setS({ ...s, paused: e.target.checked })} /><span><b>Pause new integrations</b>Nobody can start one. Those already started keep working.</span></label>
      {d.system.cloud && <>
        <label className="switch"><input type="checkbox" checked={s.signups} onChange={(e) => setS({ ...s, signups: e.target.checked })} /><span><b>Allow new sign-ups</b>When off, only people who have signed in before can sign in.</span></label>
        <label>Integrations per person per day<input type="number" min={1} max={1000} required value={s.runs_per_day || ""} onChange={(e) => setS({ ...s, runs_per_day: Number(e.target.value) })} /></label>
      </>}
      <label>Notice shown at the top of every dashboard page<input value={s.notice} maxLength={200} onChange={(e) => setS({ ...s, notice: e.target.value })} placeholder="Optional" /></label>
      {!d.system.cloud && <p className="hint">Sign-ups and daily limits appear here in the cloud version.</p>}
      <button className="btn white" disabled={!dirty || !!busy}>{busy === "site" ? "Saving" : "Save"}</button>
    </form>
  );
}

function System({ d }: { d: Data }) {
  const s = d.system;
  const rows: [string, string, boolean | null][] = [
    ["Test sandbox", s.sandbox === "macos" ? "Mac sandbox" : s.sandbox ? "Linux sandbox" : "Not available, so tests cannot run", !!s.sandbox],
    ["Free disk space", size(s.free_bytes), s.free_bytes > 2e9], ["Spec2Prod data", size(s.data_bytes), null], ["Running for", time(s.up_seconds), null], ["Python", s.python, null],
    ["Messages", `${n(d.sent)} sent, ${n(d.not_sent)} failed`, d.not_sent === 0],
    ...(s.cloud ? ([["GitHub sign-in", s.sign_in.github ? "Set up" : "Not set up", s.sign_in.github], ["Google sign-in", s.sign_in.google ? "Set up" : "Not set up, people use an app password", null], ["Slack sign-in", s.sign_in.slack ? "Set up" : "Not set up, people use a webhook", null], ["Shared Claude key", s.shared_key ? "In use, you pay for everyone" : "None, people bring their own", null]] as [string, string, boolean | null][]) : []),
  ];
  return (
    <div className="home">
      <section className="card"><h2>Health</h2><table><tbody>{rows.map(([k, v, ok]) => <tr key={k}><th>{k}</th><td>{v}</td><td>{ok !== null && <span className={`tag ${ok ? "done" : "failed"}`}>{ok ? "OK" : "Check"}</span>}</td></tr>)}</tbody></table></section>
      <section className="card"><h2>Admin activity</h2>{d.log.length ? <ul className="log-list">{d.log.map((l) => <li key={l.id}><span>{l.action}</span><small>{l.who}, {when(l.at)}</small></li>)}</ul> : <p className="empty">Changes made here are listed with who made them.</p>}</section>
    </div>
  );
}
