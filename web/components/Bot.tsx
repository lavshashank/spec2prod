"use client";
import { ReactNode, useEffect, useId, useRef, useState } from "react";

export type Mood = "idle" | "read" | "build" | "fix" | "happy" | "sleep";

const EYES: Record<Mood, ReactNode> = {
  idle: <><rect x="87" y="85" width="17" height="27" rx="8.5" /><rect x="136" y="85" width="17" height="27" rx="8.5" /></>,
  read: <g className="bot-scan"><rect x="87" y="92" width="17" height="19" rx="8.5" /><rect x="136" y="92" width="17" height="19" rx="8.5" /></g>,
  build: <><rect x="85" y="90" width="21" height="17" rx="8.5" /><rect x="134" y="90" width="21" height="17" rx="8.5" /></>,
  fix: <><rect x="85" y="96" width="21" height="8" rx="4" /><rect x="136" y="84" width="17" height="28" rx="8.5" /></>,
  happy: <path d="M84 105q11-20 22 0M134 105q11-20 22 0" fill="none" stroke="currentColor" strokeWidth="7" strokeLinecap="round" />,
  sleep: <path d="M85 100h20M135 100h20" fill="none" stroke="currentColor" strokeWidth="6" strokeLinecap="round" />,
};

/** The Spec2Prod bot. Its eyes and head follow the pointer, and its face, hands and tools follow its mood. */
export default function Bot({ mood = "idle", className = "" }: { mood?: Mood; className?: string }) {
  const svg = useRef<SVGSVGElement>(null);
  const id = useId();
  useEffect(() => {
    if (!matchMedia("(prefers-reduced-motion: no-preference) and (hover: hover)").matches) return;
    let frame = 0;
    const look = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const s = svg.current;
        if (!s) return;
        const b = s.getBoundingClientRect();
        const to = (at: number, mid: number, far: number) => Math.max(-1, Math.min(1, (at - mid) / far)).toFixed(2);
        s.style.setProperty("--x", to(e.clientX, b.left + b.width / 2, innerWidth / 2.5));
        s.style.setProperty("--y", to(e.clientY, b.top + b.height * 0.4, innerHeight / 2));
      });
    };
    addEventListener("pointermove", look, { passive: true });
    return () => { removeEventListener("pointermove", look); cancelAnimationFrame(frame); };
  }, []);
  const shell = `url(#${id}s)`;
  return (
    <svg ref={svg} viewBox="0 0 240 262" className={`bot ${className}`} data-mood={mood} aria-hidden focusable="false">
      <defs>
        <radialGradient id={`${id}s`} cx=".36" cy=".2" r=".95"><stop offset="0" stopColor="#fff" /><stop offset=".42" stopColor="#dcceff" /><stop offset="1" stopColor="#7f63c9" /></radialGradient>
        <linearGradient id={`${id}v`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#2a2438" /><stop offset="1" stopColor="#0c0a12" /></linearGradient>
        <radialGradient id={`${id}g`}><stop offset="0" stopColor="#000" stopOpacity=".6" /><stop offset="1" stopColor="#000" stopOpacity="0" /></radialGradient>
      </defs>
      <ellipse className="bot-shadow" cx="120" cy="252" rx="62" ry="8" fill={`url(#${id}g)`} />
      <g className="bot-float">
        <g className="bot-body">
          <rect x="76" y="146" width="88" height="82" rx="36" fill={shell} />
          <rect x="99" y="176" width="42" height="26" rx="13" fill="#17131f" />
          <g className="bot-light" fill="#dcceff"><circle cx="111" cy="189" r="3.4" /><circle cx="120" cy="189" r="3.4" /><circle cx="129" cy="189" r="3.4" /></g>
        </g>
        <g className="bot-head">
          <path d="M120 48V28" stroke="#a48ae0" strokeWidth="5" strokeLinecap="round" />
          <circle className="bot-tip" cx="120" cy="22" r="8" fill="#fff" />
          <rect x="31" y="80" width="20" height="38" rx="10" fill="#8d72d6" /><rect x="189" y="80" width="20" height="38" rx="10" fill="#8d72d6" />
          <rect x="42" y="44" width="156" height="110" rx="50" fill={shell} />
          <rect x="57" y="61" width="126" height="76" rx="35" fill={`url(#${id}v)`} />
          <path d="M76 74q14-7 36-7" stroke="#fff" strokeOpacity=".22" strokeWidth="5" strokeLinecap="round" fill="none" />
          <g className="bot-eyes" fill="currentColor"><g className="bot-blink">{EYES[mood]}</g></g>
        </g>
        {mood === "read" && <g className="bot-prop"><rect x="84" y="164" width="72" height="66" rx="8" fill="#f4f2f8" /><path d="M95 179h34M95 191h50M95 203h50M95 215h28" stroke="#a99fc4" strokeWidth="4" strokeLinecap="round" /></g>}
        {mood === "build" && <g className="bot-prop"><rect x="70" y="168" width="100" height="58" rx="10" fill="#17131f" stroke="#5d5277" strokeWidth="2" /><path d="M84 184h22M92 196h44M92 208h30" stroke="#dcceff" strokeWidth="4" strokeLinecap="round" /><path d="M114 184h28" stroke="#b9e4c0" strokeWidth="4" strokeLinecap="round" /></g>}
        <circle className="bot-hand left" cx="54" cy="192" r="17" fill={shell} />
        <g className="bot-hand right">
          {mood === "fix" && <path d="M186 188l20-34a15 15 0 1 1 13 7l-20 34a7.500 7.500 0 0 1-13-7zM214 126l-5 13 9 5 8-11" fill="#f6f5f8" stroke="#17131f" strokeWidth="2" strokeLinejoin="round" />}
          <circle cx="186" cy="192" r="17" fill={shell} />
        </g>
      </g>
    </svg>
  );
}

const SAYS: [Mood, string][] = [
  ["idle", "Hi. Hand me a provider's PDF."],
  ["read", "Page 4 and page 9 disagree. I'll ask you which is right."],
  ["build", "Writing the client and its 14 UAT cases."],
  ["fix", "10 cases failed. The rule is on page 8."],
  ["happy", "All 14 pass. Your pull request is ready."],
];

/** The bot at the top of the home page, telling the story of the sample run. Press it for the next line. */
export function HeroBot() {
  const [at, setAt] = useState(0);
  const [seen, setSeen] = useState(false);
  const box = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const watch = new IntersectionObserver(([e]) => setSeen(e.isIntersecting && !calm));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const next = () => setAt((a) => (a + 1) % SAYS.length);
  useEffect(() => {
    if (!seen) return;
    const t = setTimeout(next, 4200);
    return () => clearTimeout(t);
  }, [at, seen]);
  return (
    <button className="hero-bot" ref={box} onClick={next} aria-label="The Spec2Prod bot. Press for its next line.">
      <Bot mood={SAYS[at][0]} />
      <span className="say" key={at}>{SAYS[at][1]}</span>
    </button>
  );
}

const ASK: [string, Mood, string][] = [
  ["What do you need from me?", "read", "The provider's spec as a PDF, and a key from an AI provider. I ask you when the spec contradicts itself, and I wait for your approval three times along the way."],
  ["What if a test fails?", "fix", "I trace it to the page in the spec, change the code and run every case again. I keep the fix for the next integration with that provider."],
  ["Can you work in my repo?", "happy", "Yes. Connect GitHub and pick a repo. I find where the integration belongs, connect it, write tests and open a pull request. You decide when to merge."],
  ["What can't you do yet?", "sleep", "I can't reach the provider's own UAT environment, and I can't read scanned PDFs. You run my cases in their UAT, and their result has the final say."],
];

export function AskBot() {
  const [at, setAt] = useState(0);
  const [, mood, answer] = ASK[at];
  return (
    <div className="card askbot">
      <Bot mood={mood} />
      <div>
        <div className="ask-list" role="group" aria-label="Questions for the bot">{ASK.map(([q], i) => <button key={q} aria-pressed={i === at} onClick={() => setAt(i)}>{q}</button>)}</div>
        <p className="bot-says" aria-live="polite" key={at}>{answer.split(" ").map((w, i) => <span key={i} style={{ animationDelay: `${i * 28}ms` }}>{w} </span>)}</p>
        <p className="hint">We wrote these answers. In the app, the agent answers about your own spec, code and tests.</p>
      </div>
    </div>
  );
}

/** A field of dots behind the hero. It ripples slowly and makes room for the pointer. */
export function Dots() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const c = canvas.getContext("2d")!;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const GAP = 27;
    let w = 0, h = 0, frame = 0, on = false;
    const at = { x: -999, y: -999 }, to = { x: -999, y: -999 };
    const draw = (t: number) => {
      c.clearRect(0, 0, w, h);
      at.x += (to.x - at.x) * 0.09;
      at.y += (to.y - at.y) * 0.09;
      for (const strong of [false, true]) {
        c.fillStyle = strong ? "#dcceff" : "#8f82b4";
        for (let y = GAP / 2; y < h; y += GAP) for (let x = GAP / 2; x < w; x += GAP) {
          const wave = Math.sin(x * 0.009 + t * 0.0006) + Math.cos(y * 0.013 - t * 0.0005 + x * 0.004);
          if (wave > 0.9 !== strong) continue;
          const dx = x - at.x, dy = y - at.y, d = Math.hypot(dx, dy) || 1, push = Math.max(0, 1 - d / 150);
          const edge = Math.min(1, (h - y) / 220, y / 90);
          c.globalAlpha = Math.max(0, edge) * Math.min(1, 0.3 + Math.max(0, wave) * 0.26 + push * 0.5);
          const r = 0.8 + Math.max(0, wave) * 0.55 + push * 1.1;
          c.beginPath();
          c.arc(x + (dx / d) * push * 26, y + (dy / d) * push * 26, r, 0, 7);
          c.fill();
        }
      }
    };
    const loop = (t: number) => { draw(t); frame = requestAnimationFrame(loop); };
    const size = new ResizeObserver(() => {
      const scale = Math.min(2, devicePixelRatio);
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = w * scale; canvas.height = h * scale;
      c.scale(scale, scale);
      draw(performance.now());
    });
    size.observe(canvas);
    const watch = new IntersectionObserver(([e]) => {
      if (calm || e.isIntersecting === on) return;
      on = e.isIntersecting;
      if (on) frame = requestAnimationFrame(loop); else cancelAnimationFrame(frame);
    });
    watch.observe(canvas);
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      const b = canvas.getBoundingClientRect();
      to.x = e.clientX - b.left; to.y = e.clientY - b.top;
      if (at.x < -900) Object.assign(at, to);
    };
    if (!calm) addEventListener("pointermove", move, { passive: true });
    return () => { cancelAnimationFrame(frame); size.disconnect(); watch.disconnect(); removeEventListener("pointermove", move); };
  }, []);
  return <canvas ref={ref} className="dot-field" aria-hidden />;
}
