import { KillSwitch } from "./Tools";
import { useState } from "react";
import { ago, post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Empty, Field, Modal, PageHead, useAction } from "../ui";

type Broadcast = { id: number; title: string; message: string; level: string; scope: string; target_ids: any[]; style: any; active: boolean; created_at: string; ends_at: string | null; cleared_at: string | null };
const LEVELS: [string, string][] = [["info", "Information"], ["warning", "Warning"], ["critical", "Critical"], ["evacuation", "Evacuation"]];

/** Emergency messages: instant full-screen or banner messages over everything on the chosen screens. */
export default function Broadcasts() {
  const { can } = useAuth();
  const { data: live, reload } = useApi<Broadcast[]>("/broadcasts");
  const { data: history, reload: rh } = useApi<Broadcast[]>("/broadcasts?include_cleared=true");
  const { data: presets } = useApi<any[]>("/broadcasts/presets");
  const [draft, setDraft] = useState<any | null>(null);
  const run = useAction();
  useEvents((m) => { if (m.type === "event" && String(m.event).startsWith("emergency.")) { reload(); rh(); } }, []);
  const clear = (b: Broadcast) => run(() => post(`/broadcasts/${b.id}/clear`), "Message cleared from screens").then(() => { reload(); rh(); });
  const allowed = can("display.control");
  return (
    <>
      <PageHead title="Emergency messages" sub="Show an urgent message over all content within seconds. It works with auto-publish off, and screens that are blacked out or off are woken up for full-screen messages."
        actions={allowed && <><KillSwitch /><button className="btn solid-danger" onClick={() => setDraft({ title: "", message: "", level: "critical", scope: "all", target_ids: [], style: { layout: "fullscreen", flash: false }, duration_minutes: "" })}>New emergency message</button></>} />
      {live && live.length > 0 && <section className="panel" style={{ marginBottom: 16, borderColor: "color-mix(in srgb, var(--fault) 45%, transparent)" }}>
        <div className="panel-head"><h3>On screens now</h3></div>
        {live.map((b) => <div key={b.id} className={`list-row em-level ${b.level}`}>
          <div><b>{b.title}</b><div className="muted">{b.message || "No message text"} · {b.scope === "all" ? "All screens" : `${b.target_ids.length} ${b.scope}`} · started {ago(b.created_at)}{b.ends_at ? ` · ends ${new Date(b.ends_at).toLocaleTimeString()}` : ""}</div></div>
          {allowed && <button className="btn" onClick={() => clear(b)}>Clear from screens</button>}
        </div>)}
      </section>}
      {allowed && <section className="panel" style={{ marginBottom: 16 }}>
        <div className="panel-head"><h3>Start from a preset</h3></div>
        <div className="preset-grid">{(presets || []).map((p) => <button key={p.key} className={`preset em-level ${p.level}`} onClick={() => setDraft({ ...p, scope: "all", target_ids: [], duration_minutes: "" })}><b>{p.title}</b><span>{p.message}</span></button>)}</div>
      </section>}
      <section className="panel">
        <div className="panel-head"><h3>History</h3></div>
        {history && history.length ? history.map((b) => <div key={b.id} className={`list-row em-level ${b.level}`}><div><b>{b.title}</b><div className="muted">{b.message}</div></div>
          <span className="muted small">{ago(b.created_at)}{b.cleared_at ? ` · cleared ${ago(b.cleared_at)}` : b.active ? " · live" : " · expired"}</span></div>)
          : <Empty title="No emergency messages yet">Messages you send appear here with when they were cleared.</Empty>}
      </section>
      {draft && <BroadcastModal draft={draft} onClose={() => setDraft(null)} onDone={() => { reload(); rh(); }} />}
    </>
  );
}

function BroadcastModal({ draft, onClose, onDone }: { draft: any; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState(draft);
  const { data: sites } = useApi<any[]>("/sites");
  const { data: groups } = useApi<any[]>("/groups");
  const { data: players } = useApi<any[]>("/players");
  const run = useAction();
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const options = f.scope === "sites" ? sites : f.scope === "groups" ? groups : f.scope === "players" ? players : [];
  const toggle = (id: any) => set("target_ids", f.target_ids.includes(id) ? f.target_ids.filter((x: any) => x !== id) : [...f.target_ids, id]);
  const send = () => run(() => post("/broadcasts", { ...f, duration_minutes: f.duration_minutes ? Number(f.duration_minutes) : null }), "Emergency message is on screens")
    .then((r) => { if (r) { onDone(); onClose(); } });
  return (
    <Modal title="Emergency message" onClose={onClose} wide footer={<><button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn solid-danger" disabled={!f.title || (f.scope !== "all" && !f.target_ids.length)} onClick={send}>Show on screens now</button></>}>
      <div className="form-grid">
        <div>
          <Field label="Headline"><input className="input" value={f.title} maxLength={200} onChange={(e) => set("title", e.target.value)} autoFocus /></Field>
          <Field label="Message"><textarea className="input" rows={4} value={f.message} onChange={(e) => set("message", e.target.value)} /></Field>
          <Field label="Severity"><div className="seg-ctl full">{LEVELS.map(([k, l]) => <button key={k} className={f.level === k ? "on" : ""} onClick={() => set("level", k)}>{l}</button>)}</div></Field>
          <Field label="How it appears"><div className="seg-ctl full">{[["fullscreen", "Full screen"], ["banner", "Banner along the bottom"]].map(([k, l]) => <button key={k} className={(f.style?.layout || "fullscreen") === k ? "on" : ""} onClick={() => set("style", { ...f.style, layout: k })}>{l}</button>)}</div></Field>
          <label className="check"><input type="checkbox" checked={!!f.style?.flash} onChange={(e) => set("style", { ...f.style, flash: e.target.checked })} />Flash the headline</label>
          <Field label="Clear automatically after (minutes)" hint="Leave empty to keep it on screen until you clear it."><input className="input" type="number" min={1} value={f.duration_minutes} onChange={(e) => set("duration_minutes", e.target.value)} /></Field>
        </div>
        <div>
          <Field label="Show on"><div className="seg-ctl full">{[["all", "All screens"], ["sites", "Sites"], ["groups", "Groups"], ["players", "Players"]].map(([k, l]) => <button key={k} className={f.scope === k ? "on" : ""} onClick={() => setF((x: any) => ({ ...x, scope: k, target_ids: [] }))}>{l}</button>)}</div></Field>
          {f.scope !== "all" && <div className="check-list" style={{ maxHeight: 180 }}>{(options || []).map((o: any) => <label key={o.id} className="check"><input type="checkbox" checked={f.target_ids.includes(o.id)} onChange={() => toggle(o.id)} />{o.name}</label>)}</div>}
          <div className="field"><span>Preview</span>
            <div className={`em-preview ${f.level} ${f.style?.layout || "fullscreen"}`}><div className="em-preview-box"><b>{f.title || "Headline"}</b>{f.message && <span>{f.message}</span>}</div></div></div>
        </div>
      </div>
    </Modal>
  );
}
