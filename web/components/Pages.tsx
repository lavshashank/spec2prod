"use client";
import { ReactNode, useCallback, useEffect, useState } from "react";
import { AI, api, Memory, Message, Settings, State, when } from "./api";
import { ErrorLine, Icon, Pills, useAction } from "./ui";

const MSG: Record<string, [string, string]> = { draft: ["Draft", "waiting"], sending: ["Sending", "running"], sent: ["Sent", "done"], failed: ["Not sent", "failed"] };

export function Messages({ state }: { state: State }) {
  const [list, setList] = useState<Message[]>();
  const [error, setError] = useState("");
  const [who, setWho] = useState<"provider" | "team">("provider");
  const load = useCallback(() => api<Message[]>("/api/messages").then(setList, (e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const shown = list?.filter((m) => m.audience === who);
  return (
    <>
      <header className="top"><h1>Messages</h1><Pills label="Audience" value={who} onChange={setWho} options={[["provider", "To providers"], ["team", "To your team"]]} /></header>
      <ErrorLine>{error}</ErrorLine>
      {shown?.length ? <div className="stack">{shown.map((m) => <MessageCard key={m.id} m={m} state={state} reload={async () => { await load(); }} showRun />)}</div>
        : shown && <p className="empty">{who === "provider" ? "Emails to API providers appear here, starting with questions about the spec." : "Slack and email updates to your team appear here once you connect one."}</p>}
    </>
  );
}

export function MessageCard({ m, state, reload, showRun }: { m: Message; state: State; reload: () => Promise<void>; showRun?: boolean }) {
  const [edit, setEdit] = useState<{ to: string; subject: string; body: string }>();
  const { busy, error, run } = useAction();
  const open = m.status === "draft" || m.status === "failed";
  const v = edit ?? m;
  const save = () => api(`/api/messages/${m.id}`, "PUT", { to: v.to, subject: v.subject, body: v.body });
  const canSend = m.channel === "slack" ? !!state.connections?.slack : !!state.connections?.email;
  const set = (k: "to" | "subject" | "body", x: string) => setEdit({ to: v.to, subject: v.subject, body: v.body, [k]: x });
  return (
    <article className="card msg">
      <div className="row"><span className="muted small">{m.channel === "slack" ? "Slack" : "Email"}{showRun && <>, <a href={`/app/integrations/${m.run}`}>{m.run_name}</a></>}, {when(m.sent ?? m.created)}</span><span className={`tag ${MSG[m.status][1]}`}>{MSG[m.status][0]}</span></div>
      {open && m.channel === "email" ? (
        <>
          <label>To<input type="email" value={v.to} onChange={(e) => set("to", e.target.value)} placeholder="Provider's address" /></label>
          <label>Subject<input value={v.subject} onChange={(e) => set("subject", e.target.value)} /></label>
          <label>Message<textarea rows={9} value={v.body} onChange={(e) => set("body", e.target.value)} /></label>
        </>
      ) : <><h3>{m.subject}</h3>{m.channel === "email" && <p className="muted small">To {m.to}</p>}<p className="body">{m.body}</p></>}
      {m.attachments.length > 0 && <p className="muted small">Attached: {m.attachments.map((a) => a.split("/").at(-1)).join(", ")}</p>}
      <ErrorLine>{error || m.error}</ErrorLine>
      {open && <div className="inline">
        <button className="btn white" disabled={!!busy || !canSend || !v.to} onClick={() => run("send", async () => { if (edit) await save(); await api(`/api/messages/${m.id}/send`, "POST"); setEdit(undefined); await reload(); })}>{busy === "send" ? "Sending" : m.status === "failed" ? "Send again" : "Send"}</button>
        {edit && <button className="btn outline" disabled={!!busy} onClick={() => run("save", async () => { await save(); setEdit(undefined); await reload(); })}>Save draft</button>}
        {!canSend && <span className="hint"><a href="/app/connections">Connect {m.channel === "slack" ? "Slack" : "email"}</a> to send.</span>}
      </div>}
    </article>
  );
}

export function Connections({ state, refresh }: { state: State; refresh: () => Promise<void> }) {
  const c = state.connections ?? {};
  const cloud = state.mode === "cloud";
  return (
    <>
      <header className="top"><h1>Connections</h1></header>
      <ErrorLine>{new URLSearchParams(location.search).has("error") && "That connection did not finish. Try again."}</ErrorLine>
      <AIModel state={state} refresh={refresh} />
      <div className="grid wide">
        <Card kind="email" title="Email" text="Sends to API providers and your team from your own address." state={state} refresh={refresh}><EmailForm state={state} refresh={refresh} /></Card>
        <Card kind="slack" title="Slack" text="Posts approvals, test results and finished runs to one channel." state={state} refresh={refresh}>
          {state.sign_in_with.slack && <a className="btn white" href="/auth/slack/start">Add to Slack</a>}
          <SecretForm kind="slack" label="Incoming webhook link" placeholder="https://hooks.slack.com/services/..." help={<>Create one at <a href="https://api.slack.com/apps" target="_blank" rel="noreferrer">api.slack.com/apps</a>, under Incoming Webhooks.</>} refresh={refresh} />
        </Card>
        <Card kind="github" title="GitHub" text="Imports a repo you choose, pushes a branch and opens a pull request. Never merges." state={state} refresh={refresh}>
          {state.sign_in_with.github && <a className="btn white" href="/auth/github/start?next=/app/connections">Sign in with GitHub</a>}
          {state.github_app && <a className="btn outline" href="/auth/github/install" target="_blank" rel="noreferrer">Choose repos</a>}
          {!cloud && <SecretForm kind="github" label="Access token" placeholder="github_pat_..." help={<>Create a <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">fine-grained token</a> for one repo, with Contents and Pull requests set to read and write.</>} refresh={refresh} />}
        </Card>
      </div>
      <p className="hint">Keys and passwords are stored encrypted {cloud ? "on this server" : "on this computer"}. The dashboard never shows them again.</p>
      <h2>Updates</h2>
      <SettingsForm key={JSON.stringify(state.settings)} s={state.settings!} hasEmail={!!c.email} refresh={refresh} />
    </>
  );
}

/** Choose which AI runs the agent. Several can stay connected; one is in use. */
function AIModel({ state, refresh }: { state: State; refresh: () => Promise<void> }) {
  const list = state.ai ?? [];
  const [id, setId] = useState(state.engine === "offline" ? "claude" : state.engine!);
  const p = list.find((x) => x.id === id) ?? list[0];
  const { busy, error, run } = useAction();
  const using = state.engine === p.id;
  return (
    <section className="card conn ai">
      <div className="row"><h2>AI model</h2><span className={`tag ${state.engine === "offline" ? "waiting" : "done"}`}>{state.engine === "offline" ? "Offline engine in use" : `${state.engine_name} in use`}</span></div>
      <p className="muted">Reads any provider spec, fixes failed tests and answers questions. Choose the AI you already have a key for.</p>
      <Pills label="AI provider" value={p.id} onChange={setId} options={list.map((x) => [x.id, x.name])} />
      <div className="swap" key={p.id + p.connected}>
        {p.connected ? (
          <div className="stack">
            <div className="row"><b>{state.connections?.[p.id]?.label}</b><button className="btn outline" disabled={!!busy} onClick={() => run("off", async () => { await api(`/api/connections/${p.id}`, "DELETE"); await refresh(); })}>Disconnect</button></div>
            {p.id === "claude" ? <div className="inline"><span className="muted">{p.model}</span>{using ? <span className="tag done">In use</span> : <button className="btn white" disabled={!!busy} onClick={() => run("use", async () => { await api("/api/ai", "PUT", { provider: "claude" }); await refresh(); })}>Use Claude</button>}</div>
              : <ModelPick key={p.model} p={p} using={using} refresh={refresh} />}
          </div>
        ) : <KeyForm p={p} refresh={refresh} />}
      </div>
      <ErrorLine>{error}</ErrorLine>
    </section>
  );
}

function ModelPick({ p, using, refresh }: { p: AI; using: boolean; refresh: () => Promise<void> }) {
  const [models, setModels] = useState<string[]>();
  const [model, setModel] = useState(p.model);
  const [failed, setFailed] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => { api<string[]>(`/api/ai/${p.id}/models`).then(setModels, (e) => setFailed(e.message)); }, [p.id]);
  const current = using && model === p.model;
  return (
    <form onSubmit={(e) => { e.preventDefault(); run("use", async () => { await api("/api/ai", "PUT", { provider: p.id, model }); await refresh(); }); }}>
      <label>Model<input list={`models-${p.id}`} value={model} onChange={(e) => setModel(e.target.value.trim())} placeholder={models || failed ? "Type or choose a model" : "Loading models"} autoComplete="off" spellCheck={false} /></label>
      <datalist id={`models-${p.id}`}>{models?.map((m) => <option key={m} value={m} />)}</datalist>
      <p className="hint">{models ? `${models.length} models available. ` : ""}Stronger models read long specs better. We send one short test message before switching.</p>
      <ErrorLine>{error || failed}</ErrorLine>
      {current ? <span className="tag done">In use</span> : <button className="btn white" disabled={!!busy || !model}>{busy ? "Testing the model" : "Use this model"}</button>}
    </form>
  );
}

function KeyForm({ p, refresh }: { p: AI; refresh: () => Promise<void> }) {
  const [f, setF] = useState({ secret: "", host: "" });
  const { busy, error, run } = useAction();
  const own = p.id === "custom";
  return (
    <form onSubmit={(e) => { e.preventDefault(); run("go", async () => { await api(`/api/connections/${p.id}`, "POST", f); await refresh(); }); }}>
      {own && <label>Link<input value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} placeholder="http://localhost:11434/v1" autoComplete="off" /></label>}
      <label>API key<input type="password" autoComplete="off" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} placeholder={own ? "Optional" : `Your ${p.name} key`} /></label>
      <p className="hint">{own ? "Any service that follows the OpenAI format works, including models running on this computer with Ollama or LM Studio." : <>Create one at <a href={p.keys} target="_blank" rel="noreferrer">{new URL(p.keys).host}</a>. {p.name} bills you directly.</>}</p>
      <ErrorLine>{error}</ErrorLine><button className="btn white" disabled={!!busy || !(own ? f.host : f.secret)}>{busy ? "Connecting" : "Connect"}</button>
    </form>
  );
}

function Card({ kind, title, text, state, refresh, children }: { kind: string; title: string; text: string; state: State; refresh: () => Promise<void>; children: ReactNode }) {
  const c = state.connections?.[kind];
  const { busy, error, run } = useAction();
  return (
    <section className="card conn"><div className="row"><h3>{title}</h3>{c && <span className="tag done">Connected</span>}</div><p className="muted">{text}</p>
      {c ? <div className="row"><b>{c.label}</b><button className="btn outline" disabled={!!busy} onClick={() => run("off", async () => { await api(`/api/connections/${kind}`, "DELETE"); await refresh(); })}>Disconnect</button></div> : children}
      <ErrorLine>{error}</ErrorLine></section>
  );
}

function SecretForm({ kind, label, placeholder, help, refresh }: { kind: string; label: string; placeholder: string; help: ReactNode; refresh: () => Promise<void> }) {
  const [secret, setSecret] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form onSubmit={(e) => { e.preventDefault(); run("go", async () => { await api(`/api/connections/${kind}`, "POST", { secret }); await refresh(); }); }}>
      <label>{label}<input type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={placeholder} /></label>
      <p className="hint">{help}</p><ErrorLine>{error}</ErrorLine><button className="btn outline" disabled={!!busy || !secret}>{busy ? "Connecting" : "Connect"}</button>
    </form>
  );
}

function EmailForm({ state, refresh }: { state: State; refresh: () => Promise<void> }) {
  const [preset, setPreset] = useState<"gmail" | "zoho" | "outlook" | "other">("gmail");
  const [f, setF] = useState({ user: "", secret: "", host: "", port: "465" });
  const { busy, error, run } = useAction();
  const options: [typeof preset, string][] = [["gmail", "Gmail"], ["zoho", "Zoho"], ["outlook", "Outlook"]];
  if (state.mode === "local") options.push(["other", "Other"]);
  return (
    <>
      {state.sign_in_with.google && <a className="btn white" href="/auth/google/start">Sign in with Google</a>}
      <form onSubmit={(e) => { e.preventDefault(); run("go", async () => { await api("/api/connections/email", "POST", { ...f, preset, port: Number(f.port) || 0 }); await refresh(); }); }}>
        <Pills label="Mail service" value={preset} onChange={setPreset} options={options} />
        <label>Email address<input type="email" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} autoComplete="off" /></label>
        <label>App password<input type="password" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} autoComplete="new-password" /></label>
        {preset === "other" && <div className="two"><label>Mail server<input value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} placeholder="smtp.example.com" /></label><label>Port<input value={f.port} onChange={(e) => setF({ ...f, port: e.target.value })} /></label></div>}
        <p className="hint">{preset === "gmail" ? <>Create an app password at <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a>. It needs 2-Step Verification.</> : preset === "outlook" ? "Many Outlook accounts block app passwords. If this fails, use another service." : "Use an app password, not your normal one."}</p>
        <ErrorLine>{error}</ErrorLine><button className="btn outline" disabled={!!busy || !f.user || !f.secret}>{busy ? "Signing in" : "Connect"}</button>
      </form>
    </>
  );
}

function SettingsForm({ s, hasEmail, refresh }: { s: Settings; hasEmail: boolean; refresh: () => Promise<void> }) {
  const [v, setV] = useState(s);
  const { busy, error, run } = useAction();
  const dirty = v.provider_email !== s.provider_email || v.team_updates !== s.team_updates || v.team_email !== s.team_email;
  return (
    <form className="card settings" onSubmit={(e) => { e.preventDefault(); run("save", async () => { await api("/api/settings", "PUT", { provider_email: v.provider_email, team_updates: v.team_updates, team_email: v.team_email }); await refresh(); }); }}>
      <label className="switch"><input type="checkbox" checked={v.provider_email === "auto"} onChange={(e) => setV({ ...v, provider_email: e.target.checked ? "auto" : "ask" })} /><span><b>Email the provider automatically</b>Sends the sign-off pack and go-live request as soon as you approve that stage. When off, they wait as drafts.</span></label>
      <label className="switch"><input type="checkbox" checked={v.team_updates} onChange={(e) => setV({ ...v, team_updates: e.target.checked })} /><span><b>Update the team automatically</b>Posts when a run needs approval, stops or finishes.</span></label>
      <label>Team email address<input type="email" value={v.team_email} onChange={(e) => setV({ ...v, team_email: e.target.value })} placeholder={hasEmail ? "Optional" : "Connect email first"} disabled={!hasEmail && !v.team_email} /></label>
      <ErrorLine>{error}</ErrorLine><button className="btn white" disabled={!dirty || !!busy}>{busy ? "Saving" : "Save"}</button>
    </form>
  );
}

export function Memories() {
  const [list, setList] = useState<Memory[]>();
  const { error, run } = useAction();
  const load = useCallback(() => api<Memory[]>("/api/memory").then(setList), []);
  useEffect(() => { run("load", load); }, [load]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <header className="top"><h1>Memory</h1></header>
      <p className="muted">What the agent learned from failed tests. It applies these the next time you integrate the same provider.</p>
      <ErrorLine>{error}</ErrorLine>
      {list?.length ? <div className="grid">{list.map((m) => <section className="card" key={m.id}><div className="row"><h3>{m.provider}</h3><button className="round" aria-label={`Forget ${m.rule.field}`} title="Forget" onClick={() => run("del", async () => { await api(`/api/memory/${encodeURIComponent(m.id)}`, "DELETE"); await load(); })}><Icon name="cross" /></button></div><p><code>{m.rule.field}</code> {m.rule.rule.replaceAll("_", " ")} {m.rule.arg}</p><p className="muted small">{m.rule.source}</p></section>)}</div>
        : list && <p className="empty">Nothing learned yet. Rules appear here after the agent fixes a failed test.</p>}
    </>
  );
}
