"use client";
import { useEffect, useRef, useState } from "react";
import { api, stageNo, stagesOf, State, statusText, Summary, when } from "./api";
import { Count, ErrorLine, Icon, Modal, Pills, useAction } from "./ui";
import { go } from "./router";

type Filter = "all" | "waiting" | "running" | "failed" | "done";
const SAMPLE: Record<string, [string, string]> = {
  "sample-bureau": ["Sample Bureau", "Credit reports, 2 endpoints, 14 error codes"],
  "sample-billpay": ["Sample BillPay", "Bill payments, 2 endpoints, 7 error codes"],
};

export default function Home({ runs, state, refresh }: { runs: Summary[]; state: State; refresh: () => void }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [open, setOpen] = useState<"" | "new" | "import">("");
  const needs = runs.filter((r) => r.status === "waiting" || r.status === "failed");
  const shown = runs.filter((r) => filter === "all" || r.status === filter);
  const sum = (f: (r: Summary) => number) => runs.reduce((n, r) => n + f(r), 0);
  const tiles: [string, number, string, number?][] = [
    ["Integrations", runs.length, "home"],
    ["Finished", runs.filter((r) => r.status === "done").length, "check"],
    ["UAT cases passing", sum((r) => r.passed), "file", sum((r) => r.total)],
    ["Fixes by the agent", sum((r) => r.fixes), "wrench"],
  ];
  return (
    <>
      <header className="top"><h1>Integrations</h1><div className="inline"><button className="btn outline" onClick={() => setOpen("new")}><Icon name="plus" />New integration</button><button className="btn white" onClick={() => setOpen("import")}><Icon name="code" />Import from GitHub</button></div></header>
      {(state.engine === "offline" || !state.connections?.github) && <p className="notice">To work in your own product, {state.engine === "offline" && <a href="/app/connections">connect an AI provider</a>}{state.engine === "offline" && !state.connections?.github && " and "}{!state.connections?.github && <a href="/app/connections">connect GitHub</a>}. The two samples work without either.</p>}
      <section className="tiles">{tiles.map(([t, v, i, of]) => <div className="card tile" key={t}><span className="round lav"><Icon name={i} /></span><div><strong><Count value={v} />{of !== undefined && <>/<Count value={of} /></>}</strong><span>{t}</span></div></div>)}</section>
      <div className="home">
        <section className="card">
          <h2>UAT results by run</h2>
          <Chart runs={runs} />
        </section>
        <section className="card lavcard">
          <h2>{needs.length ? "Needs you" : "Start with your product"}</h2>
          {needs.length ? (
            <ul className="needs">{needs.slice(0, 3).map((r) => <li key={r.id}><a href={`/app/integrations/${r.id}`}><span><b>{r.name}</b>{statusText(r)}</span><span className="round dark"><Icon name="arrow" /></span></a></li>)}</ul>
          ) : (
            <><p>Import a repo and add the provider&apos;s PDF. The agent builds and tests the integration, puts it into your code and opens a pull request.</p><button className="btn black" onClick={() => setOpen("import")}>Import from GitHub</button></>
          )}
        </section>
      </div>
      <section>
        <div className="row"><h2>All integrations</h2>
          <Pills label="Filter" value={filter} onChange={setFilter} options={[["all", "All"], ["waiting", "Needs you"], ["running", "Working"], ["failed", "Stopped"], ["done", "Finished"]]} />
        </div>
        {shown.length ? <div className="grid">{shown.map((r) => <RunCard key={r.id} r={r} />)}</div>
          : <p className="empty">{runs.length ? "Nothing here with this filter." : "No integrations yet. Try one of the samples to see the whole flow."}</p>}
      </section>
      {open && <NewRun key={open} into={open === "import"} state={state} onClose={() => setOpen("")} refresh={refresh} />}
    </>
  );
}

function RunCard({ r }: { r: Summary }) {
  const all = stagesOf(r).length;
  const done = r.status === "done" ? all : stageNo(r);
  return (
    <a className="card run" href={`/app/integrations/${r.id}`}>
      <div className="row"><h3>{r.name}</h3><span className="round"><Icon name="arrow" /></span></div>
      <span className="inline"><span className={`tag ${r.status}`}>{statusText(r)}</span>{r.previous_name && <span className="muted small">Update of {r.previous_name}</span>}{r.integrate && <span className="muted small">In {r.repo}</span>}</span>
      <div className="bar" role="img" aria-label={`${done} of ${all} stages done`}><i style={{ width: `${(done / all) * 100}%` }} /></div>
      <div className="row muted small"><span>{r.total ? `${r.passed} of ${r.total} cases pass` : "No tests yet"}</span><span>{when(r.updated)}</span></div>
    </a>
  );
}

/** Stacked bars: one per UAT run, oldest first, so a self-fix shows as failures turning into passes. */
function Chart({ runs }: { runs: Summary[] }) {
  const [tip, setTip] = useState<number | null>(null);
  const bars = [...runs].reverse().flatMap((r) => r.attempts.map((a, i) => ({ ...a, name: r.name, n: i + 1 }))).slice(-12);
  if (!bars.length) return <p className="empty">Results appear here after the first UAT run.</p>;
  const max = Math.max(...bars.map((b) => b.passed + b.failed));
  const H = 118;
  return (
    <figure className="chart">
      <div className="legend"><span><i className="k-pass" />Passed</span><span><i className="k-fail" />Failed</span></div>
      <div className="bars" onMouseLeave={() => setTip(null)}>
        <div className="axis"><span>{max}</span><span>0</span></div>
        {bars.map((b, i) => (
          <button key={b.at + i} className="col" style={{ animationDelay: `${i * 35}ms` }} onMouseEnter={() => setTip(i)} onFocus={() => setTip(i)} onBlur={() => setTip(null)} aria-label={`${b.name}, run ${b.n}: ${b.passed} passed, ${b.failed} failed`}>
            {b.failed > 0 && <i className="k-fail" style={{ height: (b.failed / max) * H }} />}
            {b.passed > 0 && <i className="k-pass" style={{ height: (b.passed / max) * H }} />}
            {tip === i && <span className="tip"><b>{b.name}</b>Run {b.n}: {b.passed} passed, {b.failed} failed</span>}
          </button>
        ))}
      </div>
      <figcaption>{tip === null ? "Each bar is one UAT run, oldest first" : `${bars[tip].name}, run ${bars[tip].n}`}</figcaption>
    </figure>
  );
}

export function RepoSelect({ value, onChange, state, none = "No pull request" }: { value: string; onChange: (v: string) => void; state: State; none?: string }) {
  const [repos, setRepos] = useState<string[]>();
  const [error, setError] = useState("");
  const on = !!state.connections?.github;
  useEffect(() => {
    if (!on) return;
    const load = () => api<string[]>("/api/github/repos").then((r) => { setRepos(r); setError(""); }, (e) => setError(e.message));
    load();
    addEventListener("focus", load); // repos may have been added on GitHub in another tab
    return () => removeEventListener("focus", load);
  }, [on]);
  if (!on) return <p className="hint"><a href="/app/connections">Connect GitHub</a> to choose a repo.</p>;
  return <><select value={value} onChange={(e) => onChange(e.target.value)} disabled={!repos} aria-label="GitHub repo"><option value="">{repos || error ? none : "Loading repos"}</option>{repos?.map((r) => <option key={r}>{r}</option>)}</select>{state.github_app && <span className="hint">{repos?.length === 0 ? "Spec2Prod cannot see any of your repos yet. " : "Repo not listed? "}<a href="/auth/github/install" target="_blank" rel="noreferrer">Choose repos on GitHub</a></span>}<ErrorLine>{error}</ErrorLine></>;
}

function NewRun({ into, state, onClose, refresh }: { into: boolean; state: State; onClose: () => void; refresh: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [sample, setSample] = useState("");
  const [email, setEmail] = useState("");
  const [repo, setRepo] = useState("");
  const [over, setOver] = useState(false);
  const [request, setRequest] = useState("");
  const [auto, setAuto] = useState(true);
  const input = useRef<HTMLInputElement>(null);
  const { busy, error, run } = useAction();
  const offline = state.engine === "offline";
  function pick(f?: File) { if (f) { setFile(f); setSample(""); } }
  async function start(e: React.FormEvent) {
    e.preventDefault();
    const form = new FormData();
    if (file) form.append("file", file); else form.append("sample", sample);
    form.append("contact_email", email);
    form.append("repo", repo);
    if (into) { form.append("integrate", "true"); form.append("auto", String(auto)); form.append("request", request); }
    await run("start", async () => {
      const r = await api<Summary>("/api/runs", "POST", form);
      refresh();
      onClose();
      go(`/app/integrations/${r.id}`);
    });
  }
  return (
    <Modal title={into ? "Import from GitHub" : "New integration"} onClose={onClose}>
      <form onSubmit={start}>
        {into && offline && <p className="notice">The agent needs an AI provider to change your code. <a href="/app/connections" onClick={onClose}>Connect one first</a></p>}
        {into && <label>Your product&apos;s repo<RepoSelect value={repo} onChange={setRepo} state={state} none="Choose a repo" /></label>}
        {into && <label>What should the agent build?<textarea rows={3} maxLength={4000} value={request} onChange={(e) => setRequest(e.target.value)} placeholder="Check the applicant&apos;s credit score before a loan is approved" /><span className="hint">Leave it empty to let the agent choose where the integration fits.</span></label>}
        <button type="button" className={`drop ${over ? "over" : ""} ${file ? "on" : ""}`} onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}>
          <span className="round lav"><Icon name="file" /></span><b>{file ? file.name : into ? "Choose or drop the provider\u2019s spec PDF" : "Choose or drop the spec PDF"}</b><span className="muted small">Up to 20 MB</span>
        </button>
        <input ref={input} type="file" accept="application/pdf" hidden onChange={(e) => pick(e.target.files?.[0])} />
        {file && offline && !into && <p className="hint">The offline engine only reads specs laid out like the samples. <a href="/app/connections" onClick={onClose}>Connect an AI provider</a> for other specs.</p>}
        {file && !offline && <p className="hint">{state.engine === "claude" ? "The PDF is" : "The text of the PDF is"} sent to {state.engine_name} to be read.</p>}
        <fieldset><legend>Or use a fictional sample</legend>
          <div className="two">{state.samples.map((s) => <button type="button" key={s} className="choice" aria-pressed={sample === s && !file} onClick={() => { setSample(s); setFile(null); }}><b>{SAMPLE[s]?.[0] ?? s}</b><span>{SAMPLE[s]?.[1]}</span></button>)}</div>
        </fieldset>
        <label>Provider&apos;s email, for questions and sign-off<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Optional" /></label>
        {into ? <>
          <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /><span><b>Do everything without asking me</b><span className="hint">The agent uses its suggested answers and opens the pull request, which lists them for you to confirm. Emails to the provider stay as drafts.</span></span></label>
          {!offline && <p className="hint">Parts of your code are sent to {state.engine_name}. Files that usually hold secrets, such as .env, are left out. Nothing is merged.</p>}
        </> : <label>GitHub repo for the pull request<RepoSelect value={repo} onChange={setRepo} state={state} /></label>}
        <ErrorLine>{error}</ErrorLine>
        <button className="btn white wide" disabled={(!file && !sample) || (into && (!repo || offline)) || !!busy}>{busy ? "Starting" : into ? "Import and start" : "Start"}</button>
      </form>
    </Modal>
  );
}
