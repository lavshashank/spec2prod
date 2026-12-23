"use client";
import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";

const PATHS: Record<string, string> = {
  home: "M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6",
  plug: "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
  brain: "M6 4h12v16l-6-4-6 4z",
  chart: "M5 20V11M12 20V4M19 20v-6",
  book: "M4 5h6a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h6z",
  plus: "M12 5v14M5 12h14",
  arrow: "M7 17L17 7M9 7h8v8",
  check: "M5 12.5l4.5 4.5L19 7.5",
  cross: "M6 6l12 12M18 6L6 18",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  code: "M8 8l-4 4 4 4M16 8l4 4-4 4",
  wrench: "M14.5 6.5a4 4 0 0 0-5 5L4 17l3 3 5.5-5.5a4 4 0 0 0 5-5L15 12l-3-3z",
  send: "M4 12l16-7-6 16-3-7z",
  question: "M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 17.5v.01",
  dot: "M12 12h.01",
  play: "M8 5l11 7-11 7z",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  people: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14a6.5 6.5 0 0 1 3.5 6",
  pause: "M9 6v12M15 6v12",
  logout: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
};

export function Icon({ name, size = 15 }: { name: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === "dot" ? 6 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="logo">
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden><path d="M9.5 2.5h9.7l8.3 8.3V24a5.5 5.5 0 0 1-5.5 5.5H9.5A5.5 5.5 0 0 1 4 24V8a5.5 5.5 0 0 1 5.5-5.5Z" fill="#DCCEFF"/><path d="M19.2 2.5v5.3a3 3 0 0 0 3 3h5.3Z" fill="#8F72DC"/><rect x="7" y="13.5" width="17.5" height="10.5" rx="5.25" fill="#17131F"/><rect x="10.8" y="16.2" width="2.7" height="5.1" rx="1.35" fill="#fff"/><path d="m16.6 18.9 1.7 1.8 3.1-3.7" fill="none" stroke="#fff" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round"/></svg>
      Spec2Prod
    </span>
  );
}

/** Runs an action, keeping the button disabled while it works and showing the reason if it fails. */
export function useAction() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  async function run(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    setError("");
    try {
      await fn();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy("");
    }
  }
  return { busy, error, run };
}

export function ErrorLine({ children }: { children: ReactNode }) {
  return children ? <p className="error" role="alert">{children}</p> : null;
}

export function Pills<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const names = options.map(([, t]) => t).join();
  // The white pill is one element that slides to the pressed button.
  useLayoutEffect(() => {
    const el = box.current!;
    const place = () => {
      const on = el.querySelector<HTMLElement>("[aria-pressed=true]");
      const mark = el.querySelector<HTMLElement>("i")!;
      mark.style.cssText = on ? `transform:translate(${on.offsetLeft}px,${on.offsetTop}px);width:${on.offsetWidth}px;height:${on.offsetHeight}px` : "opacity:0";
    };
    place();
    const watch = new ResizeObserver(place);
    watch.observe(el);
    return () => watch.disconnect();
  }, [value, names]);
  return (
    <div className="pills" role="group" aria-label={label} ref={box}>
      <i aria-hidden />
      {options.map(([k, text]) => <button key={k} aria-pressed={k === value} onClick={() => onChange(k)}>{text}</button>)}
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [closing, setClosing] = useState(false);
  const leave = () => { setClosing(true); setTimeout(onClose, 160); };
  useEffect(() => { if (!ref.current?.open) ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} className={closing ? "closing" : ""} onCancel={(e) => { e.preventDefault(); leave(); }} onClose={onClose} onClick={(e) => e.target === ref.current && leave()} aria-label={title}>
      <div className="modal">
        <header><h2>{title}</h2><button className="round" onClick={leave} aria-label="Close"><Icon name="cross" /></button></header>
        {children}
      </div>
    </dialog>
  );
}

export function Loading() {
  return <div className="loading" role="status" aria-label="Loading"><i /><i /><i /></div>;
}

/** A number that counts up to its value when it first appears or changes. */
export function Count({ value }: { value: number }) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    const start = performance.now(), a = from.current;
    const ms = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 600;
    let id = requestAnimationFrame(function step(t) {
      const p = ms ? Math.min(1, Math.max(0, t - start) / ms) : 1;
      from.current = Math.round(a + (value - a) * (1 - (1 - p) ** 3));
      setShown(from.current);
      if (p < 1) id = requestAnimationFrame(step);
    });
    const last = setTimeout(() => { from.current = value; setShown(value); }, ms + 100); // frames stop in a hidden tab
    return () => { cancelAnimationFrame(id); clearTimeout(last); };
  }, [value]);
  return <>{shown.toLocaleString()}</>;
}
