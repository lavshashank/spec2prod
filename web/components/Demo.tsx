"use client";
import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui";

const SCENES = [["Read", "Reads the PDF"], ["Build", "Writes the client"], ["Test", "Runs and fixes"], ["Prove", "Fills the checklist"], ["Ship", "Opens the pull request"]];
const MS = 5200;

/** The product, playing one real sample run on a loop. */
export default function Demo() {
  const [at, setAt] = useState(0);
  const [play, setPlay] = useState(true);
  const box = useRef<HTMLElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const watch = new IntersectionObserver(([e]) => setSeen(e.isIntersecting && !calm), { threshold: 0.3 });
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const going = play && seen;
  useEffect(() => {
    if (!going) return;
    const t = setTimeout(() => setAt((a) => (a + 1) % SCENES.length), MS);
    return () => clearTimeout(t);
  }, [at, going]);
  return (
    <figure className="demo" ref={box} aria-label="Spec2Prod working through a sample credit bureau spec">
      <div className="demo-bar"><i /><i /><i /><span>Sample Bureau 2.4</span><button onClick={() => setPlay(!play)} aria-label={play ? "Pause the demo" : "Play the demo"}><Icon name={play ? "pause" : "play"} size={13} /></button></div>
      <div className="demo-body">
        <ol>{SCENES.map(([name, what], i) => <li key={name}><button aria-current={i === at ? "step" : undefined} className={i < at ? "past" : ""} onClick={() => { setAt(i); setPlay(false); }}><span className="round">{i < at ? <Icon name="check" size={13} /> : i + 1}</span><span><b>{name}</b><small>{what}</small></span>{i === at && going && <em key={at} style={{ animationDuration: `${MS}ms` }} />}</button></li>)}</ol>
        <div className="scene" key={at}>{[<Read key="0" />, <Build key="1" />, <Test key="2" />, <Prove key="3" />, <Ship key="4" />][at]}</div>
      </div>
    </figure>
  );
}

const later = (ms: number) => ({ animationDelay: `${ms}ms` });

function Read() {
  return (
    <>
      <div className="sheet"><b>4. Individual report</b>{["testFlag", "operatorId", "dateOfBirth", "panNo"].map((f, i) => <p key={f} style={later(200 + i * 260)}><code>{f}</code><span>{["Y for test, N for live", "Issued by the bureau", "In the bureau format", "10 characters"][i]}</span></p>)}<i className="scan" /></div>
      <div className="lavcard bubble" style={later(1700)}><b>Which values does testFlag take?</b><p>Page 4 says Y and N. Page 9 says T and L.</p><span className="chips"><span className="on">T in UAT, L in production</span><span>Y in UAT, N in production</span></span></div>
    </>
  );
}

function Build() {
  const lines = ['ENDPOINTS = {', '  "individual_report": {  # spec page 4', '    "method": "POST",', '    "path": "/v1/reports/individual",', '    "headers": {"X-Product": "CIR-IND"},', '  },', '}'];
  return <><pre className="typing">{lines.map((l, i) => <span key={i} style={later(150 + i * 330)}>{l}</span>)}</pre><div className="chips">{["Token renewal", "Masked logs", "Separate UAT and production"].map((t, i) => <span key={t} style={later(2700 + i * 250)}>{t}</span>)}</div></>;
}

function Test() {
  return (
    <>
      <div className="cases" role="img" aria-label="10 of 14 cases fail, then all 14 pass">{Array.from({ length: 14 }, (_, i) => <i key={i} className={[3, 6, 9, 12].includes(i) ? "ok" : "heal"} style={{ animationDelay: `${i * 60}ms, ${2700 + i * 70}ms` }} />)}</div>
      <ul className="feed">
        <li className="fail" style={later(700)}><span className="round"><Icon name="cross" size={13} /></span><div><b>10 of 14 cases failed</b><p>E117 Invalid operator</p></div></li>
        <li className="fix" style={later(1600)}><span className="round"><Icon name="wrench" size={13} /></span><div><b>Page 8: operatorId takes digits only</b><p><code>+ &quot;operatorId&quot;: digits_only</code></p></div></li>
        <li className="ok" style={later(3600)}><span className="round"><Icon name="check" size={13} /></span><div><b>All 14 cases passed</b><p>Saved for the next integration</p></div></li>
      </ul>
    </>
  );
}

function Prove() {
  const rows: [string, string, string][] = [["Positive cases for each endpoint", "Pass", "done"], ["Every documented error handled", "Pass", "done"], ["Personal data masked in logs", "Pass", "done"], ["Access code renewed on expiry", "Pass", "done"], ["Production IP addresses", "Needs you", "waiting"]];
  return <><b>Sign-off checklist</b><ul className="rows">{rows.map(([t, s, c], i) => <li key={t} style={later(200 + i * 420)}><span>{t}</span><span className={`tag ${c}`} style={later(450 + i * 420)}>{s}</span></li>)}</ul><p className="muted">Anything only your team can answer is marked, never guessed.</p></>;
}

function Ship() {
  return (
    <>
      <div className="card pr" style={later(200)}><span className="round lav"><Icon name="code" size={13} /></span><div><b>Add Sample Bureau integration</b><p className="muted">spec2prod/sample-bureau into main</p></div><span className="tag done">Open</span></div>
      <ul className="feed">
        <li className="message" style={later(1100)}><span className="round"><Icon name="mail" size={13} /></span><div><b>Go-live email drafted</b><p>You send it from your own address</p></div></li>
        <li className="ok" style={later(1900)}><span className="round"><Icon name="check" size={13} /></span><div><b>Team told on Slack</b><p>Integration ready for review</p></div></li>
      </ul>
    </>
  );
}
