"use client";
import { useEffect, useRef, useState } from "react";
import { api, Policy, PolicyCount, Run, State } from "./api";
import { ErrorLine, Icon, Loading, Pills, useAction } from "./ui";

const COUNTRIES = "Australia,Bahrain,Bangladesh,Bhutan,Brazil,Canada,Egypt,France,Germany,Ghana,Hong Kong,India,Indonesia,Ireland,Italy,Japan,Kenya,Kuwait,Malaysia,Mauritius,Mexico,Nepal,Netherlands,New Zealand,Nigeria,Oman,Pakistan,Philippines,Qatar,Rwanda,Saudi Arabia,Singapore,South Africa,South Korea,Spain,Sri Lanka,Sweden,Switzerland,Tanzania,Thailand,Turkey,Uganda,United Arab Emirates,United Kingdom,United States,Vietnam".split(",");
const SAID: Record<Policy["mention"], [string, string]> = { missing: ["Not in the spec", "waiting"], covered: ["Subject covered", "running"], named: ["Named in the spec", "done"] };
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** The laws behind one integration, and whether its spec mentions them. */
export function Policies({ run, state, reload }: { run: Run; state: State; reload: () => Promise<void> }) {
  const p = run.policies;
  const [picked, setPicked] = useState<string>();
  const [show, setShow] = useState<"all" | Policy["mention"]>("all");
  const { busy, error, run: act } = useAction();
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (new URLSearchParams(location.search).get("tab") !== "policies") return;
    const t = setTimeout(() => top.current?.scrollIntoView({ block: "start", behavior: "instant" }), 60);
    return () => clearTimeout(t);
  }, []); // opened from the Policies page
  if (!p) return <p className="empty">Policies appear once the agent has read the spec.</p>;
  const country = picked ?? p.country;
  const ai = state.engine !== "offline";
  const searching = p.status === "searching";
  const count = (m: Policy["mention"]) => p.items.filter((i) => i.mention === m).length;
  const find = () => act("find", async () => { await api(`/api/runs/${run.id}/policies`, "POST", { country }); setPicked(undefined); await reload(); });
  const shown = p.items.filter((i) => show === "all" || i.mention === show);
  return (
    <div className="stack" ref={top}>
      <section className="card policy-top">
        <div><h3>{p.items.length ? `${p.items.length} policies${p.country ? ` in ${p.country}` : ""}` : p.country ? `No policies found for ${p.country} yet` : "Which country is this for?"}</h3>
          <p className="muted">{p.items.length ? `${count("missing")} of them are not mentioned in the spec, but can still apply. Each one says who it is for.` : p.country ? ai ? "Search to find them." : "The built-in list covers India. Connect an AI provider to search other countries." : "The spec does not say. Choose a country to see its policies."}{p.kinds.length > 0 && ` Found in this spec: ${p.kinds.join(", ")}.`}</p></div>
        <div className="inline">
          <select value={country} onChange={(e) => setPicked(e.target.value)} aria-label="Country" disabled={searching}>
            <option value="" disabled>Choose a country</option>
            {[...new Set([...(country ? [country] : []), ...COUNTRIES])].sort().map((c) => <option key={c}>{c}</option>)}
          </select>
          {(ai || country !== p.country) && <button className="btn white" disabled={!country || !!busy || searching} onClick={find}>{searching ? "Searching" : ai ? p.searched ? "Search again" : "Search for more" : "Show policies"}</button>}
        </div>
        {searching && <p className="inline" role="status"><span className="spin" /> {state.engine === "claude" ? "The agent is searching the web and checking the spec. You can carry on meanwhile." : "The agent is checking the spec. You can carry on meanwhile."}</p>}
        {!ai && p.country === "India" && <p className="hint">This is the built-in list. <a href="/app/connections">Connect an AI provider</a> to look for more and check each one against the spec.</p>}
        <ErrorLine>{error || p.error}</ErrorLine>
      </section>
      {p.items.length > 0 && <Pills label="Show" value={show} onChange={setShow} options={[["all", "All"], ...(["missing", "covered", "named"] as const).filter(count).map((m) => [m, `${SAID[m][0]} ${count(m)}`] as [Policy["mention"], string])]} />}
      {shown.map((i) => <Card key={i.id} run={run} p={i} checked={p.checked} />)}
      {p.items.length > 0 && <p className="hint">This is a starting list for your compliance team, not legal advice. Rules change, so open the source before you rely on one.</p>}
    </div>
  );
}

function Card({ run, p, checked }: { run: Run; p: Policy; checked: string }) {
  const source = { rulebook: p.note || `Read on ${day(checked)}.`, web: "Found by web search.", memory: "From the AI's memory. Nobody has checked it." }[p.source];
  return (
    <article className="card policy">
      <div className="row"><h3>{p.title}</h3><span className={`tag ${SAID[p.mention][1]}`}>{SAID[p.mention][0]}</span></div>
      <p className="muted small">{[p.authority, p.reference, p.status].filter(Boolean).join(" · ")}</p>
      <ul>{p.points.map((x) => <li key={x}>{x}</li>)}</ul>
      <p className="small"><b>Applies to:</b> {p.who}</p>
      {(p.why || p.pages.length > 0) && <p className="small"><b>In the spec:</b> {p.why || (p.mention === "named" ? "The rule is named on" : "The subject comes up on")} <span className="pages">{p.pages.map((n) => <a key={n} href={`/api/runs/${run.id}/file?path=spec.pdf#page=${n}`} target="_blank" rel="noreferrer">p. {n}</a>)}</span></p>}
      <p className="muted small policy-source"><a href={p.url} target="_blank" rel="noreferrer">{p.source === "memory" ? "Look it up" : new URL(p.url).hostname.replace(/^www\./, "")} <Icon name="arrow" size={11} /></a>{source}</p>
    </article>
  );
}

/** Every integration with how many policies apply to it. */
export function AllPolicies() {
  const [list, setList] = useState<PolicyCount[]>();
  const [error, setError] = useState("");
  useEffect(() => { api<PolicyCount[]>("/api/policies").then(setList, (e) => setError(e.message)); }, []);
  return (
    <>
      <header className="top"><h1>Policies</h1></header>
      <p className="muted">The laws and regulator&apos;s rules behind each integration, whether or not the provider&apos;s spec mentions them.</p>
      <ErrorLine>{error}</ErrorLine>
      {!list ? !error && <Loading /> : list.length ? <div className="stack">{list.map((r) => {
        const all = r.missing + r.covered + r.named;
        return (
          <a key={r.id} className="card policy-row" href={`/app/integrations/${r.id}?tab=policies`}>
            <span className="round lav"><Icon name="shield" /></span>
            <span><b>{r.name}</b><span className="muted small">{[r.country || "Country not chosen", ...r.kinds].join(" · ")}</span></span>
            <span className="muted small">{r.status === "searching" ? "Searching" : all ? `${all} policies, ${r.missing} not in the spec` : "None found yet"}</span>
          </a>
        );
      })}</div> : <p className="empty">Policies appear here once the agent has read a spec. <a href="/app">Start an integration</a></p>}
    </>
  );
}
