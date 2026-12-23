"use client";
import { ReactNode, useEffect, useState } from "react";
import { api, State, statusText, Summary } from "./api";
import { Count, ErrorLine, Icon, Loading } from "./ui";

type Data = { runs: (Summary & { messages: number })[]; ai: { provider: string; model: string; task: string; calls: number; input: number; output: number }[]; messages: number; today: number; limit: number | null };
const TASK: Record<string, string> = { read: "Reading specs", fix: "Fixing failed tests", integrate: "Changing your product", chat: "Chat", check: "Checking a model" };
const n = (x: number) => x.toLocaleString();

export function Usage({ state }: { state: State }) {
  const [d, setD] = useState<Data>();
  const [error, setError] = useState("");
  useEffect(() => { api<Data>("/api/usage").then(setD, (e) => setError(e.message)); }, []);
  if (!d) return error ? <ErrorLine>{error}</ErrorLine> : <Loading />;
  const tokens = d.ai.reduce((t, c) => t + c.input + c.output, 0);
  const tiles: [number, string, string, number?][] = [
    [d.limit ? d.today : d.runs.length, d.limit ? "Integrations today" : "Integrations", "home", d.limit ?? undefined],
    [d.runs.reduce((t, r) => t + r.attempts.length, 0), "UAT runs", "check"],
    [d.messages, "Messages sent", "mail"], [tokens, "AI tokens", "chart"],
  ];
  return (
    <>
      <header className="top"><h1>Usage</h1></header>
      <section className="tiles">{tiles.map(([v, t, i, of]) => <div className="card tile" key={t}><span className="round lav"><Icon name={i} /></span><div><strong><Count value={v} />{of !== undefined && `/${of}`}</strong><span>{t}</span></div></div>)}</section>
      <section className="card"><h2>AI usage</h2>
        {d.ai.length ? <div className="scroll"><table><thead><tr><th>Provider</th><th>Model</th><th>Used for</th><th>Requests</th><th>Tokens in</th><th>Tokens out</th></tr></thead><tbody>{d.ai.map((c) => <tr key={c.provider + c.model + c.task}><td>{c.provider}</td><td>{c.model}</td><td>{TASK[c.task] ?? c.task}</td><td>{n(c.calls)}</td><td>{n(c.input)}</td><td>{n(c.output)}</td></tr>)}</tbody></table></div>
          : <p className="empty">{state.engine !== "offline" ? "Nothing used yet." : <>The offline engine uses no tokens. <a href="/app/connections">Connect an AI provider</a> to read your own specs.</>}</p>}
        <p className="hint">Each provider bills you on your own account with them.</p>
      </section>
      <section className="card"><h2>By integration</h2>
        {d.runs.length ? <div className="scroll"><table><thead><tr><th>Integration</th><th>Status</th><th>UAT runs</th><th>Cases passing</th><th>Fixes</th><th>Messages sent</th></tr></thead><tbody>{d.runs.map((r) => <tr key={r.id}><td><a href={`/app/integrations/${r.id}`}>{r.name}</a></td><td>{statusText(r)}</td><td>{r.attempts.length}</td><td>{r.passed}/{r.total}</td><td>{r.fixes}</td><td>{r.messages}</td></tr>)}</tbody></table></div> : <p className="empty">No integrations yet.</p>}
      </section>
    </>
  );
}

export function Guide({ state, hasRuns }: { state: State; hasRuns: boolean }) {
  const c = state.connections ?? {};
  const setup: [string, ReactNode, boolean][] = [
    ["Connect an AI provider", <>Claude, Gemini, OpenAI or another. Needed to read your own provider&apos;s spec. The two samples work without it. <a href="/app/connections">Open Connections</a></>, state.engine !== "offline"],
    ["Connect GitHub", <>The agent imports the repo you pick and opens a pull request in it. It never merges. <a href="/app/connections">Open Connections</a></>, !!c.github],
    ["Connect email and Slack", <>Email reaches the provider and your team. Slack keeps the team posted. <a href="/app/connections">Open Connections</a></>, !!c.email && !!c.slack],
    ["Start an integration", <>Choose Import from GitHub to work inside your product, or New integration for the client alone. <a href="/app">Open Integrations</a></>, hasRuns],
  ];
  const steps = [
    ["Read", "Answer the agent's questions, or send them to the provider. Then approve."],
    ["Build and Test", "Nothing to do. The agent writes the client, runs the cases and fixes what fails."],
    ["Integrate", "Only for an imported repo. The agent reads your code, adds the tested client, connects it to your product and writes tests in your style. Files that may hold secrets are left out."],
    ["Prove", "Check the checklist and evidence. Fill in the items marked \"Needs you\", such as IP addresses. Then approve."],
    ["Ship", "Check the go-live runbook and approve. The pull request opens if a repo is chosen."],
    ["After that", "Run the same cases in the provider's own UAT environment. Results here come from a mock."],
  ];
  return (
    <>
      <header className="top"><h1>How to use Spec2Prod</h1></header>
      <h2>Set up</h2>
      <ol className="guide">{setup.map(([t, d, ok], i) => <li className="card" key={t}><span className={`round ${ok ? "lav" : ""}`}>{ok ? <Icon name="check" /> : i + 1}</span><div><h3>{t}</h3><p>{d}</p></div>{ok && <span className="tag done">Done</span>}</li>)}</ol>
      <h2>What happens in a run</h2>
      <ol className="guide">{steps.map(([t, d]) => <li key={t}><div><h3>{t}</h3><p>{d}</p></div></li>)}</ol>
      <h2>While it works</h2>
      <ol className="guide">
        <li><div><h3>Agent and Code</h3><p>Agent shows each step and result. Code shows the files, with the agent&apos;s own changes highlighted.</p></div></li>
        <li><div><h3>Your product</h3><p>For an imported repo, this tab shows every file changed and why. Ask for another change there or in chat. After the pull request opens, new changes go to the same one.</p></div></li>
        <li><div><h3>Upload new version</h3><p>When the provider sends a new spec, open the integration and upload it. The Changes tab shows what is different and what can break. Answers and fixes that still apply are kept.</p></div></li>
        <li><div><h3>Chat</h3><p>Ask what an error code means, what was fixed, or for an email to the provider. Emails wait in Messages until you send them, unless you turn on automatic sending in Connections.</p></div></li>
      </ol>
    </>
  );
}
