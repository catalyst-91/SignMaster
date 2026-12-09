import { createContext, useContext, useEffect, useState } from "react";
import { get, post } from "../api";
import type { Doc, El } from "./catalog";

/** The layout being edited, so suggestions can match the rest of the sign. */
export const WriteHelpCtx = createContext<{ doc: Doc | null; layoutName: string }>({ doc: null, layoutName: "" });

let statusPromise: Promise<boolean> | null = null;
function aiEnabled(): Promise<boolean> {
  if (!statusPromise) statusPromise = get<{ enabled: boolean }>("/ai/status").then((r) => !!r.enabled).catch(() => false);
  return statusPromise;
}
/** Settings calls this after an admin changes writing help. */
export function resetWriteHelpStatus() { statusPromise = null; }

const MODES: [string, string][] = [["write", "Write new"], ["shorter", "Shorter"], ["friendlier", "Friendlier"], ["bolder", "Bolder"], ["fix", "Fix spelling"], ["translate", "Translate"]];

export function WriteHelp({ el, text, kind, onUse }: { el: El; text: string; kind: "text" | "ticker"; onUse: (t: string) => void }) {
  const { doc, layoutName } = useContext(WriteHelpCtx);
  const [on, setOn] = useState(false);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState(text.trim() ? "shorter" : "write");
  const [brief, setBrief] = useState("");
  const [language, setLanguage] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [options, setOptions] = useState<string[]>([]);
  useEffect(() => { let live = true; aiEnabled().then((v) => live && setOn(v)); return () => { live = false; }; }, []);
  useEffect(() => { setOptions([]); setErr(""); }, [el.id]);
  if (!on) return null;

  const needsText = mode !== "write";
  const ready = needsText ? !!text.trim() && (mode !== "translate" || !!language.trim()) : !!brief.trim();
  const ask = async () => {
    setBusy(true); setErr(""); setOptions([]);
    const other = (doc?.elements || []).filter((x) => x.id !== el.id && (x.type === "text" || x.type === "ticker")).map((x) => String(x.props?.text || "")).filter(Boolean);
    try {
      const r = await post<{ options: string[] }>("/ai/write", {
        mode, text, brief, language, kind, layout_name: layoutName, other_text: other.slice(0, 12),
        box: kind === "text" ? { w: el.w, h: el.h, font_size: el.style?.fontSize || 40 } : undefined,
      });
      setOptions(r.options);
    } catch (e: any) { setErr(e.message || String(e)); }
    finally { setBusy(false); }
  };

  if (!open) return <button type="button" className="btn small ghost write-help-open" onClick={() => setOpen(true)}>Help me write</button>;
  return (
    <div className="write-help" role="group" aria-label="Writing help">
      <div className="write-help-head"><b>Writing help</b><button type="button" className="btn small ghost" onClick={() => setOpen(false)} aria-label="Close writing help">Close</button></div>
      <div className="write-help-modes">{MODES.map(([k, l]) => <button type="button" key={k} className={mode === k ? "on" : ""} aria-pressed={mode === k} onClick={() => setMode(k)}>{l}</button>)}</div>
      {mode === "write" && <textarea className="input" rows={2} value={brief} maxLength={600} onChange={(e) => setBrief(e.target.value)} aria-label="What is this sign for?" placeholder="What's it for? For example: lunch special, soup and a roll, $9.50" />}
      {mode === "translate" && <input className="input" value={language} maxLength={40} onChange={(e) => setLanguage(e.target.value)} aria-label="Language" placeholder="Language, for example Spanish" list="write-help-langs" />}
      <datalist id="write-help-langs">{["Spanish", "French", "German", "Italian", "Chinese (Simplified)", "Japanese", "Korean", "Vietnamese", "Arabic", "Hindi", "Māori"].map((l) => <option key={l} value={l} />)}</datalist>
      {needsText && !text.trim() && <p className="muted small">Type some text first, or use Write new.</p>}
      <button type="button" className="btn small primary" disabled={!ready || busy} onClick={ask}>{busy ? "Thinking…" : options.length ? "Try again" : "Get ideas"}</button>
      {err && <p className="write-help-err" role="alert">{err}</p>}
      {options.length > 0 && <ul className="write-help-options" aria-live="polite">
        {options.map((o, i) => <li key={i}><span>{o}</span><button type="button" className="btn small" onClick={() => onUse(o)}>Use this</button></li>)}
      </ul>}
      <p className="muted small write-help-note">Suggestions come from Claude. Check prices, dates and names before publishing.</p>
    </div>
  );
}
