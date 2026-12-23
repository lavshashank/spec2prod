"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, Change, Pull, Question, Run, stageNo, stagesOf, State, statusText, Summary, when } from "./api";
import { RepoSelect } from "./Home";
import { MessageCard } from "./Pages";
import { Policies } from "./Policies";
import { ErrorLine, Icon, Loading, Modal, Pills, useAction } from "./ui";
import { go } from "./router";

type Tab = "product" | "changes" | "activity" | "model" | "uat" | "policies" | "signoff" | "golive" | "messages";
const EVENT_ICON: Record<string, string> = { ok: "check", fail: "cross", fix: "wrench", step: "dot", gate: "pause", question: "question", memory: "brain", message: "mail", you: "check", info: "dot" };

export default function Workspace({ id, state, onChange }: { id: string; state: State; onChange: () => void }) {
  const [run, setRun] = useState<Run>();
  const [error, setError] = useState("");
  const [view, setView] = useState<"agent" | "code">("agent");
  const [picked, setTab] = useState<Tab | undefined>(() => new URLSearchParams(location.search).get("tab") === "policies" ? "policies" : undefined);
  const [updating, setUpdating] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [file, setFile] = useState("");

  const load = useCallback(() => api<Run>(`/api/runs/${id}`).then((r) => { setRun(r); setError(""); }, (e) => setError(e.message)), [id]);
  const working = run?.status === "running";
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(() => document.hidden || load(), working ? 800 : 4000);
    return () => clearInterval(t);
  }, [load, working]);

  if (!run) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const stages = stagesOf(run);
  const tab: Tab = picked ?? (run.product?.summary ? "product" : run.previous_name ? "changes" : "activity");
  const files = new Set(run.product?.changes.map((c) => c.file)).size;
  const reload = async () => { await load(); onChange(); };
  const openFile = (path: string) => { setFile(path); setView("code"); };
  const done = run.status === "done" ? (run.pr_url ? stages.length : stages.length - 1) : stageNo(run);
  return (
    <>
      <header className="top">
        <div><a href="/app" className="back">Integrations</a><h1>{run.name}</h1></div>
        <div className="inline">
          {run.attempts.length > 0 && !working && <button className="btn outline" onClick={() => setUpdating(true)}>Upload new version</button>}
          {!working && <button className="btn outline" onClick={() => setDeleting(true)}>Delete</button>}
          <Pills label="View" value={view} onChange={setView} options={[["agent", "Agent"], ["code", "Code"]]} />
        </div>
      </header>
      <ol className="stages">
        {stages.map(([k, name], i) => <li key={k} className={i < done ? "done" : i === done && run.status !== "done" ? run.status : ""} aria-current={i === done ? "step" : undefined}><span>{i < done ? <Icon name="check" size={12} /> : i + 1}</span>{name}</li>)}
      </ol>
      <ErrorLine>{error}</ErrorLine>
      {deleting && <Delete run={run} onChange={onChange} onClose={() => setDeleting(false)} />}
      <div className="work">
        <div className="pane">
          <div className="swap" key={`${run.status}${run.gate}`}><Gate run={run} state={state} reload={reload} show={(t) => { setView("agent"); setTab(t); }} openFile={openFile} /></div>
          {view === "code" ? <div className="swap" key="code"><Code run={run} file={file} setFile={setFile} /></div> : (
            <div className="swap pane" key="agent">
              <Pills label="Section" value={tab} onChange={setTab} options={[...(run.product ? [["product", `Your product${files ? ` ${files}` : ""}`] as [Tab, string]] : []), ...(run.previous_name ? [["changes", `Changes${run.changes.length ? ` ${run.changes.length}` : ""}`] as [Tab, string]] : []), ["activity", "Activity"], ["model", "API model"], ["uat", "UAT"], ["policies", `Policies${run.policies?.items.length ? ` ${run.policies.items.length}` : ""}`], ["signoff", "Sign-off"], ["golive", "Go-live"], ["messages", `Messages${run.messages.length ? ` ${run.messages.length}` : ""}`]]} />
              <div className="swap" key={tab}>
              {tab === "product" && <Product run={run} reload={reload} />}
              {tab === "changes" && <Changes run={run} openFile={openFile} />}
              {tab === "activity" && <Activity run={run} openFile={openFile} openProduct={() => setTab("product")} />}
              {tab === "model" && <ApiModel run={run} />}
              {tab === "uat" && <Uat run={run} />}
              {tab === "policies" && <Policies run={run} state={state} reload={reload} />}
              {tab === "signoff" && <SignOff run={run} />}
              {tab === "golive" && (run.checklist.length ? <FileText run={run} path="signoff/runbook.md" /> : <p className="empty">The go-live runbook is written after the UAT cases pass.</p>)}
              {tab === "messages" && (run.messages.length ? <div className="stack">{[...run.messages].reverse().map((m) => <MessageCard key={m.id} m={m} state={state} reload={reload} />)}</div> : <p className="empty">No messages for this integration yet.</p>)}
              </div>
            </div>
          )}
        </div>
        <Chat run={run} state={state} reload={reload} />
      </div>
      {updating && <NewVersion run={run} state={state} onClose={() => setUpdating(false)} refresh={onChange} />}
    </>
  );
}

/** Starts again from a later version of the same spec, keeping what still applies. */
function NewVersion({ run, state, onClose, refresh }: { run: Run; state: State; onClose: () => void; refresh: () => void }) {
  const [file, setFile] = useState<File>();
  const input = useRef<HTMLInputElement>(null);
  const { busy, error, run: act } = useAction();
  const start = () => act("start", async () => {
    const form = new FormData();
    if (file) form.append("file", file);
    const r = await api<Summary>(`/api/runs/${run.id}/versions`, "POST", form);
    refresh();
    onClose();
    go(`/app/integrations/${r.id}`);
  });
  return (
    <Modal title="Upload new version" onClose={onClose}>
      <p className="muted">The agent lists what changed since {run.name}, keeps the answers and fixes that still apply, and tests again. {run.name} stays as it is.</p>
      <button type="button" className={`drop ${file ? "on" : ""}`} onClick={() => input.current?.click()} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); setFile(e.dataTransfer.files[0]); }}>
        <span className="round lav"><Icon name="file" /></span><b>{file ? file.name : "Choose or drop the new spec PDF"}</b><span className="muted small">Up to 20 MB</span>
      </button>
      <input ref={input} type="file" accept="application/pdf" hidden onChange={(e) => setFile(e.target.files?.[0])} />
      {file && state.engine === "offline" && <p className="hint">The offline engine only reads specs laid out like the samples. <a href="/app/connections" onClick={onClose}>Connect an AI provider</a> for other specs.</p>}
      {file && state.engine !== "offline" && <p className="hint">{state.engine === "claude" ? "The PDF is" : "The text of the PDF is"} sent to {state.engine_name} to be read.</p>}
      <ErrorLine>{error}</ErrorLine>
      <button className="btn white wide" disabled={(!file && !run.has_next_sample) || !!busy} onClick={start}>{busy ? "Starting" : file || !run.has_next_sample ? "Compare and update" : "Use the sample\u2019s next version"}</button>
    </Modal>
  );
}

function Delete({ run, onChange, onClose }: { run: Run; onChange: () => void; onClose: () => void }) {
  const { busy, error, run: act } = useAction();
  const remove = async () => {
    if (await act("delete", () => api(`/api/runs/${run.id}`, "DELETE"))) { onChange(); go("/app"); }
  };
  return (
    <Modal title={`Delete ${run.name}`} onClose={onClose}>
      <p>This deletes its spec, code, reports, chat and messages from Spec2Prod. It cannot be undone.{run.pr_url && " The pull request stays on GitHub."} Fixes the agent learned stay in Memory until you remove them there.</p>
      <ErrorLine>{error}</ErrorLine>
      <button className="btn white wide" disabled={!!busy} onClick={remove}>{busy ? "Deleting" : "Delete this integration"}</button>
    </Modal>
  );
}

const lines = (diff: string) => diff.split("\n").map((l, j) => <span key={j} className={/^(---|\+\+\+)/.test(l) ? "muted" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : ""}>{l}{"\n"}</span>);

/** What the agent changed in the imported repo, and a way to ask for more. */
function Product({ run, reload }: { run: Run; reload: () => Promise<void> }) {
  const [note, setNote] = useState("");
  const { busy, error, run: act } = useAction();
  const p = run.product!;
  const ready = run.status === "done" || (run.status === "waiting" && run.gate === "ship");
  const send = (e: React.FormEvent) => { e.preventDefault(); act("revise", async () => { await api(`/api/runs/${run.id}/revise`, "POST", { note }); setNote(""); await reload(); }); };
  return (
    <div className="stack">
      <section className="card"><h3>{p.repo}</h3>{run.request && <p className="muted">You asked: {run.request}</p>}
        <p className="prose">{p.summary || "The agent is still working on this."}</p>
        <p className="hint">Your product&apos;s own tests have not been run here. Let your checks run on the pull request before you merge.</p></section>
      {ready && <form className="card" onSubmit={send}><label>Ask for a change<textarea rows={2} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Move the check to the review step and add a test" /></label><ErrorLine>{error}</ErrorLine><button className="btn white" disabled={!note.trim() || !!busy}>{busy ? "Starting" : run.pr_url ? "Change the pull request" : "Change it"}</button></form>}
      {[...p.changes].sort((a, b) => b.round - a.round || Number(a.new) - Number(b.new)).map((c) => (
        <details className="card diff" key={c.file + c.round}><summary><span className="round"><Icon name={c.new ? "plus" : "wrench"} size={13} /></span><span><code>{c.file}</code><span className="muted small">{c.why.join(" ")}</span></span><span className="muted small">+{c.added} −{c.removed}</span></summary>
          <div className="src"><pre>{lines(c.diff)}</pre></div></details>
      ))}
    </div>
  );
}

const CHANGE_ICON = { added: "plus", changed: "wrench", removed: "cross" };

function Changes({ run, openFile }: { run: Run; openFile: (p: string) => void }) {
  if (!run.model) return <p className="empty">The changes appear once the agent has read the new spec.</p>;
  const group = (title: string, items: Change[]) => items.length > 0 && (
    <section className="card"><h3>{title}</h3>
      <ul className="feed changes">{items.map((c) => (
        <li key={c.area + c.name + c.where + c.kind}><span className={`round ${c.breaking ? "hot" : ""}`}><Icon name={CHANGE_ICON[c.kind]} size={13} /></span>
          <div><b>{c.area} <code>{c.name}</code> {c.kind}</b><p>{c.where && `${c.where}. `}{c.detail}</p></div>{c.page > 0 && <Pages run={run} pages={[c.page]} />}</li>
      ))}</ul>
    </section>
  );
  return (
    <div className="stack">
      {!run.changes.length && <p className="empty">The new spec matches {run.previous_name} in everything the agent compares.</p>}
      {group("Can break the current client", run.changes.filter((c) => c.breaking))}
      {group("Good to know", run.changes.filter((c) => !c.breaking))}
      {run.code_changes.length > 0 && <section className="card"><h3>Code changed since {run.previous_name}</h3>
        <ul className="feed changes">{run.code_changes.map((c) => <li key={c.file}><span className="round"><Icon name="code" size={13} /></span><div><button className="link" onClick={() => openFile(c.file)}>{c.file}</button></div><span className="muted small">+{c.added} −{c.removed}</span></li>)}</ul></section>}
    </div>
  );
}

/** The one thing the user should do next. */
function Gate({ run, state, reload, show, openFile }: { run: Run; state: State; reload: () => Promise<void>; show: (t: Tab) => void; openFile: (p: string) => void }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [repo, setRepo] = useState("");
  const { busy, error, run: act } = useAction();
  const post = (name: string, path: string, body: unknown) => act(name, async () => { await api(`/api/runs/${run.id}/${path}`, "POST", body); await reload(); });
  const approve = (label: string) => <button className="btn black" disabled={!!busy} onClick={() => post("approve", "approve", { gate: run.gate, answers })}>{busy === "approve" ? "Approving" : label}</button>;

  if (run.status === "running") return <section className="card now live"><span className="spin" /><div><h2>{statusText(run)}</h2><p className="muted">{run.events.at(-1)?.title}</p></div></section>;
  if (run.status === "failed") return (
    <section className="card now bad"><div><h2>{statusText(run)}</h2><p>{run.error}</p><ErrorLine>{error}</ErrorLine></div><button className="btn white" disabled={!!busy} onClick={() => post("retry", "retry", {})}>{busy ? "Retrying" : "Retry this step"}</button></section>
  );
  if (run.status === "done") return (
    <section className="card lavcard">
      <h2>{run.pr_url ? "Your pull request" : "Integration finished"}</h2>
      <p>Next, run the same cases in the provider&apos;s own UAT environment. The results so far come from a mock.</p>
      {run.pr_url && <PullStatus run={run} state={state} reload={reload} />}
      {run.pr_url ? <a className="btn black" href={run.pr_url} target="_blank" rel="noreferrer">Review on GitHub</a>
        : <div className="inline"><RepoSelect value={repo} onChange={setRepo} state={state} />{repo && <button className="btn black" disabled={!!busy} onClick={() => post("pr", "retry", { repo })}>{busy ? "Opening" : "Open pull request"}</button>}<button className="btn ghost" onClick={() => openFile("client/api.py")}>See the code</button></div>}
      <ErrorLine>{error}</ErrorLine>
    </section>
  );
  const auto = state.settings?.provider_email === "auto" && !!run.contact_email && !!state.connections?.email;
  const mail = auto ? `Approving also emails ${run.contact_email}.` : "Approving also drafts an email to the provider. You send it yourself.";
  if (run.gate === "read") return (
    <section className="card lavcard">
      <h2>{run.model!.questions.length ? "The spec is unclear on these points" : "Check the API model"}</h2>
      {run.previous_name && <p>{run.changes.length ? `${run.changes.length} changes since ${run.previous_name}, and ${run.changes.filter((c) => c.breaking).length} can break the current client.` : `Nothing changed since ${run.previous_name}.`}</p>}
      {run.model!.questions.map((q) => <Ask key={q.id} q={q} earlier={run.carried[q.id]} value={answers[q.id] ?? run.carried[q.id] ?? q.suggested} onChange={(v) => setAnswers({ ...answers, [q.id]: v })} />)}
      <div className="inline">{approve("Approve and build")}<button className="btn ghost" onClick={() => show("model")}>See the API model</button>
        {run.model!.questions.length > 0 && <button className="btn ghost" disabled={!!busy} onClick={async () => { if (await post("ask", "ask-provider", {})) show("messages"); }}>Ask the provider</button>}</div>
      <ErrorLine>{error}</ErrorLine>
    </section>
  );
  if (run.gate === "prove") return (
    <section className="card lavcard"><h2>Check the sign-off pack</h2><p>{run.events.at(-1)?.detail} {mail}</p><div className="inline">{approve("Approve the pack")}<button className="btn ghost" onClick={() => show("signoff")}>See the checklist</button></div><ErrorLine>{error}</ErrorLine></section>
  );
  if (run.product) return (
    <section className="card lavcard"><h2>Check the changes to your product</h2><p>{run.events.at(-1)?.detail} {mail}</p><div className="inline">{approve(run.pr_url ? "Approve and update pull request" : "Approve and open pull request")}<button className="btn ghost" onClick={() => show("product")}>See the changes</button><button className="btn ghost" onClick={() => show("golive")}>See the runbook</button></div><ErrorLine>{error}</ErrorLine></section>
  );
  return (
    <section className="card lavcard"><h2>Check the go-live runbook</h2><p>{run.events.at(-1)?.detail} {mail}</p><div className="inline">{approve(run.repo ? "Approve and open pull request" : "Approve and finish")}<button className="btn ghost" onClick={() => show("golive")}>See the runbook</button></div><ErrorLine>{error}</ErrorLine></section>
  );
}

/** How the pull request is doing on GitHub, including the product's own checks. */
function PullStatus({ run, state, reload }: { run: Run; state: State; reload: () => Promise<void> }) {
  const [pull, setPull] = useState<Pull>();
  const [problem, setProblem] = useState("");
  const { busy, error, run: act } = useAction();
  useEffect(() => {
    const load = () => document.hidden || api<Pull>(`/api/runs/${run.id}/pull`).then((p) => { setPull(p); setProblem(""); }, (e) => setProblem(e.message));
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [run.id, run.updated]);
  if (!pull) return <p className="muted small">{problem || "Checking GitHub"}</p>;
  const count = (r: string) => pull.checks?.filter((c) => c.result === r).length ?? 0;
  const failed = pull.checks?.filter((c) => c.result === "failed") ?? [];
  const checks = pull.checks === null ? (state.admin ? "To see your checks here, give the GitHub App read access to Checks and Actions." : "") : !pull.checks.length ? "This repo has no checks on the pull request."
    : [`${count("passed")} of ${pull.checks.length} checks passed`, count("running") && `${count("running")} still running`, failed.length && `${failed.length} failed`].filter(Boolean).join(", ") + ".";
  return (
    <div className="stack" role="status">
      <p><b>{{ open: "Open on GitHub.", merged: "Merged.", closed: "Closed without merging." }[pull.state]}</b> {checks}{pull.conflict && pull.state === "open" && " It conflicts with newer changes in your repo."}</p>
      {failed.length > 0 && <ul>{failed.map((c) => <li key={c.name}>{c.url ? <a href={c.url} target="_blank" rel="noreferrer">{c.name}</a> : c.name}</li>)}</ul>}
      {failed.length > 0 && pull.state === "open" && run.product && <button className="btn black" disabled={!!busy} onClick={() => act("fix", async () => { await api(`/api/runs/${run.id}/fix-checks`, "POST"); await reload(); })}>{busy ? "Starting" : "Let the agent fix them"}</button>}
      <ErrorLine>{error}</ErrorLine>
    </div>
  );
}

function Ask({ q, earlier, value, onChange }: { q: Question; earlier?: string; value: string; onChange: (v: string) => void }) {
  return (
    <fieldset className="ask"><legend>{q.text}</legend><p>{q.why}</p>
      <div className="opts">{q.options.map((o) => <label key={o.value}><input type="radio" name={q.id} checked={value === o.value} onChange={() => onChange(o.value)} /><span>{o.label}{o.value === earlier ? <em>Your earlier answer</em> : o.value === q.suggested && <em>Suggested</em>}</span></label>)}</div>
      {q.kind === "note" && <input value={value} onChange={(e) => onChange(e.target.value)} aria-label="Your answer" maxLength={200} />}
    </fieldset>
  );
}

function Activity({ run, openFile, openProduct }: { run: Run; openFile: (p: string) => void; openProduct: () => void }) {
  return (
    <ol className="feed" aria-live="polite">
      {[...run.events].reverse().map((e) => (
        <li key={e.id} className={e.kind}><span className="round"><Icon name={EVENT_ICON[e.kind] ?? "dot"} size={13} /></span>
          <div><b>{e.title}</b>{e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.url}</a> : e.detail && <p>{e.detail}</p>}{e.file && <button className="link" onClick={() => openFile(e.file!)}>See the change</button>}{e.product && <button className="link" onClick={openProduct}>See the change</button>}{e.pages && <Pages run={run} pages={e.pages} />}</div>
          <time>{when(e.at)}</time></li>
      ))}
    </ol>
  );
}

function Pages({ run, pages }: { run: Run; pages: number[] }) {
  return <span className="pages">{[...new Set(pages)].map((p) => <a key={p} href={`/api/runs/${run.id}/file?path=spec.pdf#page=${p}`} target="_blank" rel="noreferrer">p. {p}</a>)}</span>;
}

function ApiModel({ run }: { run: Run }) {
  const m = run.model;
  if (!m) return <p className="empty">The agent is still reading the spec.</p>;
  return (
    <div className="stack">
      <section className="card"><h3>{m.title}</h3><p>{m.summary}</p>
        <table><tbody>
          {m.environments.map((e) => <tr key={e.name}><th>{e.name}</th><td><code>{e.base_url}</code></td><td><Pages run={run} pages={[e.page]} /></td></tr>)}
          <tr><th>Sign-in</th><td>{m.auth.kind === "access_code" ? <>Access code from <code>{m.auth.code_path}</code>, sent in <code>{m.auth.code_header}</code>{m.auth.ttl_minutes && `, lasts ${m.auth.ttl_minutes} minutes`}</> : <>Fixed credentials in {m.auth.credential_headers.map((h) => <code key={h}>{h} </code>)}</>}</td><td><Pages run={run} pages={[m.auth.page]} /></td></tr>
        </tbody></table>
      </section>
      {m.endpoints.map((e) => (
        <section className="card" key={e.id}><div className="row"><h3>{e.name}</h3><Pages run={run} pages={[e.page]} /></div><p><code>{e.method} {e.path}</code></p>
          <div className="scroll"><table><thead><tr><th>Field</th><th>Type</th><th>Needed</th><th>Description</th><th>Sent as</th></tr></thead>
            <tbody>{e.fields.map((f) => { const r = (run as unknown as { rules: { field: string; rule: string; arg: string }[] }).rules.find((x) => x.field === f.name); return <tr key={f.name}><td><code>{f.name}</code></td><td>{f.kind}{f.max_length && ` ${f.max_length}`}</td><td>{f.required ? "Yes" : "No"}</td><td>{f.description}</td><td>{r ? `${r.rule.replaceAll("_", " ")} ${r.arg}` : "As given"}</td></tr>; })}</tbody></table></div>
        </section>
      ))}
      <section className="card"><h3>Error codes</h3><div className="scroll"><table><thead><tr><th>Code</th><th>HTTP</th><th>Message</th><th>Meaning</th><th>Page</th></tr></thead><tbody>{m.errors.map((e) => <tr key={e.code}><td><code>{e.code}</code></td><td>{e.http_status}</td><td>{e.message}</td><td>{e.meaning}</td><td><Pages run={run} pages={[e.page]} /></td></tr>)}</tbody></table></div></section>
    </div>
  );
}

function Uat({ run }: { run: Run }) {
  const [pick, setPick] = useState<number>();
  if (!run.attempts.length) return <p className="empty">UAT cases run after you approve the API model.</p>;
  const n = pick ?? run.attempts.length - 1;
  const got = new Map(run.attempts[n].results.map((r) => [r.id, r]));
  return (
    <div className="stack">
      <p className="hint">{run.independent_mock ? "These ran against a mock provider with its own hidden rules, not the real provider." : "The mock for this spec is built from our own reading, so passing shows the client matches that reading. Only the provider's UAT can confirm it."}</p>
      {run.attempts.length > 1 && <Pills label="Run" value={String(n)} onChange={(v) => setPick(Number(v))} options={run.attempts.map((a, i) => [String(i), `Run ${i + 1}: ${a.passed}/${a.passed + a.failed}`])} />}
      <section className="card scroll"><table><thead><tr><th>Case</th><th>What it checks</th><th>Expected</th><th>Got</th><th>Result</th></tr></thead>
        <tbody>{run.cases.map((c) => { const g = got.get(c.id); return <tr key={c.id}><td><code>{c.id}</code></td><td>{c.title}</td><td>{c.expect.code ?? "Success"}</td><td>{g ? (g.got.ok ? "Success" : g.got.code ?? "Error") : ""}</td><td>{g && <span className={`tag ${g.passed ? "done" : "failed"}`}>{g.passed ? "Pass" : "Fail"}</span>}</td></tr>; })}</tbody></table></section>
    </div>
  );
}

const STATUS: Record<string, [string, string]> = { pass: ["Pass", "done"], fail: ["Fail", "failed"], drafted: ["Drafted", "running"], needs_you: ["Needs you", "waiting"] };

function SignOff({ run }: { run: Run }) {
  if (!run.checklist.length) return <p className="empty">The sign-off checklist is filled in after the UAT cases pass.</p>;
  const get = (p: string) => `/api/runs/${run.id}/file?download=true&path=${encodeURIComponent(p)}`;
  return (
    <div className="stack">
      <div className="inline"><a className="btn outline" href={get("signoff/checklist.xlsx")}>Download checklist</a><a className="btn outline" href={get("signoff/evidence.csv")}>Download evidence</a></div>
      <section className="card scroll"><table><thead><tr><th>Item</th><th>Requirement</th><th>Evidence</th><th>Status</th></tr></thead>
        <tbody>{run.checklist.map((c) => <tr key={c.id}><td>{c.id}</td><td>{c.requirement} <Pages run={run} pages={[c.page]} /></td><td>{c.note}</td><td><span className={`tag ${STATUS[c.status][1]}`}>{STATUS[c.status][0]}</span></td></tr>)}</tbody></table></section>
    </div>
  );
}

function useFile(run: Run, path: string) {
  const [text, setText] = useState("");
  const version = run.updated;
  useEffect(() => {
    let live = true;
    if (path) fetch(`/api/runs/${run.id}/file?path=${encodeURIComponent(path)}`).then((r) => (r.ok ? r.text() : "This file could not be opened.")).then((t) => live && setText(t), () => live && setText("This file could not be opened."));
    return () => { live = false; };
  }, [run.id, path, version]);
  return text;
}

function FileText({ run, path }: { run: Run; path: string }) {
  return <pre className="card doc">{useFile(run, path)}</pre>;
}

function Code({ run, file, setFile }: { run: Run; file: string; setFile: (f: string) => void }) {
  const [files, setFiles] = useState<string[]>([]);
  const [mode, setMode] = useState<"change" | "version" | "file">("change");
  useEffect(() => { api<string[]>(`/api/runs/${run.id}/files`).then((f) => setFiles(f.filter((x) => !/\.(pdf|xlsx)$/.test(x))), () => {}); }, [run.id, run.updated]);
  const path = file || files.find((f) => f === "client/api.py") || files[0] || "";
  const text = useFile(run, path);
  const patches = run.patches.filter((p) => p.file === path);
  const since = run.code_changes.find((c) => c.file === path);
  const modes: ["change" | "version" | "file", string][] = [...(since ? [["version", `Since ${run.previous_name}`] as ["version", string]] : []), ...(patches.length ? [["change", "Agent's change"] as ["change", string]] : []), ["file", "Whole file"]];
  const shown = modes.some(([m]) => m === mode) ? mode : modes[0][0];
  const diffs = shown === "version" ? [{ why: "", diff: since!.diff }] : shown === "change" ? patches : [];
  if (!files.length) return <p className="empty">The agent has not written any code yet. It starts after you approve the API model.</p>;
  return (
    <div className="code card">
      <nav aria-label="Files">{files.map((f, i) => {
        const [dir, name] = [f.split("/").slice(0, -1).join("/"), f.split("/").at(-1)];
        return <span key={f}>{(i === 0 || !files[i - 1].startsWith(`${dir}/`)) && dir && <small>{dir}</small>}<button aria-current={f === path || undefined} onClick={() => setFile(f)}>{name}{run.patches.some((p) => p.file === f) && <i title="Changed by the agent" />}</button></span>;
      })}</nav>
      <div className="src">
        <div className="row"><code>{path}</code>{modes.length > 1 && <Pills label="Show" value={shown} onChange={setMode} options={modes} />}</div>
        {diffs.length ? diffs.map((p, i) => <div key={i}>{p.why && <p className="hint">{p.why}</p>}<pre>{lines(p.diff)}</pre></div>)
          : <pre>{text.split("\n").map((l, i) => <span key={i} className="ln">{l}{"\n"}</span>)}</pre>}
      </div>
    </div>
  );
}

function Chat({ run, state, reload }: { run: Run; state: State; reload: () => Promise<void> }) {
  const [text, setText] = useState("");
  const [pending, setPending] = useState("");
  const { busy, error, run: act } = useAction();
  const end = useRef<HTMLDivElement>(null);
  const count = run.chat.length;
  useEffect(() => { end.current?.parentElement?.scrollTo({ top: 1e6 }); }, [count, pending]);
  async function send(t: string) {
    if (!t.trim() || busy) return;
    setText("");
    setPending(t);
    if (!(await act("chat", async () => { await api(`/api/runs/${run.id}/chat`, "POST", { text: t }); await reload(); }))) setText(t);
    setPending("");
  }
  const ideas = run.patches.length ? ["What did you fix?", "Draft an email to the provider", "Post an update to the team"] : ["What is the status?", "Draft an email to the provider", "Post an update to the team"];
  return (
    <aside className="card chat" aria-label="Chat with the agent">
      <h2>Talk to the agent</h2>
      <div className="log" aria-live="polite">
        {!count && !pending && <p className="muted small">Ask about the spec, the code or a failed test. {state.engine !== "offline" ? "" : "The offline engine answers simple questions only."}</p>}
        {run.chat.map((c, i) => (pending && i === count - 1 && c.from === "you" ? null : <p key={c.id} className={c.from}>{c.text}</p>))}
        {pending && <><p className="you new">{pending}</p><p className="agent dots" role="status" aria-label="Thinking"><i /><i /><i /></p></>}
        <div ref={end} />
      </div>
      {!busy && <div className="ideas">{ideas.map((t) => <button key={t} onClick={() => send(t)}>{t}</button>)}</div>}
      <ErrorLine>{error}</ErrorLine>
      <form onSubmit={(e) => { e.preventDefault(); send(text); }}><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about E117" aria-label="Message to the agent" maxLength={4000} /><button className="round white" disabled={!!busy || !text.trim()} aria-label="Send"><Icon name="send" /></button></form>
    </aside>
  );
}
