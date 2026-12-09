import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ago, del, get, post, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Empty, Field, Modal, PageHead, Tabs, useAction } from "../ui";
import { LayoutThumb } from "../studio/LayoutThumb";

import { ExpiryBadge } from "./Media";
export const PRESETS: [string, number, number][] = [["Full HD landscape", 1920, 1080], ["Full HD portrait", 1080, 1920], ["4K landscape", 3840, 2160], ["4K portrait", 2160, 3840], ["HD 720p", 1280, 720], ["Ultra-wide 32:9", 3840, 1080], ["Square", 1080, 1080], ["Video wall 2×2", 3840, 2160]];

export default function StudioList() {
  const { can } = useAuth();
  const nav = useNavigate();
  const run = useAction();
  const [tab, setTab] = useState<"layouts" | "templates">("layouts");
  const { data: layouts, reload } = useApi<any[]>("/layouts");
  const [create, setCreate] = useState<null | { template?: any }>(null);
  const [delq, setDelq] = useState<any>(null);
  const write = can("content.write");
  const own = (layouts || []).filter((l) => !l.is_template);
  return (
    <>
      <PageHead title="Studio" sub="Design layouts with text, media, widgets and live data. Layouts can be played on their own, added to playlists or scheduled directly."
        actions={write && <button className="btn primary" onClick={() => setCreate({})}>New layout</button>} />
      <Tabs value={tab} onChange={setTab} tabs={[["layouts", `Your layouts (${own.length})`], ["templates", "Templates"]]} />
      {tab === "layouts" && (own.length === 0 && layouts ? <Empty title="No layouts yet" action={write ? <button className="btn primary" onClick={() => setTab("templates")}>Browse templates</button> : undefined}>Start from a template, or create a blank layout at any resolution.</Empty> :
        <div className="media-grid large">{own.map((l) => (
          <div key={l.id} className="media-card">
            <button className="thumb" onClick={() => nav(`/studio/${l.id}`)} aria-label={`Open ${l.name}`} style={{ aspectRatio: `${l.width}/${l.height}` }}>{l.thumbnail ? <img src={l.thumbnail} alt="" /> : <span className="muted">{l.width}×{l.height}</span>}</button>
            <div className="name">{l.name}</div>
            <div className="muted meta">{l.width}×{l.height}, edited {ago(l.updated_at)}{l.approval_status === "pending" && <span className="badge tally">needs approval</span>}{l.expires_at && <ExpiryBadge at={l.expires_at} />}</div>
            {write && <div className="row" style={{ gap: 4, marginTop: 6 }}><button className="btn small" onClick={() => nav(`/studio/${l.id}`)}>Edit</button>
              <button className="btn small ghost" onClick={() => run(() => post(`/layouts/${l.id}/duplicate`), "Duplicated").then(reload)}>Duplicate</button>
              <button className="btn small ghost" onClick={() => setDelq(l)}>Delete</button></div>}
          </div>))}</div>)}
      {tab === "templates" && <TemplateBrowser onPick={(t) => write && setCreate({ template: t })} />}
      {create && <CreateModal template={create.template} onClose={() => setCreate(null)} onCreated={(id) => nav(`/studio/${id}`)} />}
      {delq && <Confirm text={`Delete ${delq.name}? Playlists and schedules that use it stop showing it. You can restore it from Recently deleted for 30 days.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/layouts/${delq.id}`), "Layout deleted").then(reload)} />}
    </>
  );
}

function CreateModal({ template, onClose, onCreated }: { template?: any; onClose: () => void; onCreated: (id: number) => void }) {
  const run = useAction();
  const [name, setName] = useState(template ? template.name : "Untitled layout");
  const [preset, setPreset] = useState(0);
  const [w, setW] = useState(1920);
  const [h, setH] = useState(1080);
  const go = async () => {
    const r: any = await run(() => template ? post("/templates/instantiate", { key: template.key, name })
      : post("/layouts", { name, width: w, height: h, document: { version: 1, background: { color: "#101820" }, elements: [] } }));
    if (r) onCreated(r.id);
  };
  return (
    <Modal title={template ? `Use ${template.name}` : "New layout"} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!name} onClick={go}>Create and open</button></>}>
      <Field label="Name"><input className="input" autoFocus value={name} onChange={(e) => setName(e.target.value)} /></Field>
      {!template && <>
        <Field label="Size"><select className="input" value={preset} onChange={(e) => { const i = Number(e.target.value); setPreset(i); if (i >= 0) { setW(PRESETS[i][1]); setH(PRESETS[i][2]); } }}>
          {PRESETS.map(([n, pw, ph], i) => <option key={n} value={i}>{n} ({pw}×{ph})</option>)}<option value={-1}>Custom</option></select></Field>
        <div className="row"><Field label="Width"><input className="input" type="number" min={64} max={16384} value={w} onChange={(e) => { setW(Number(e.target.value)); setPreset(-1); }} /></Field>
          <Field label="Height"><input className="input" type="number" min={64} max={16384} value={h} onChange={(e) => { setH(Number(e.target.value)); setPreset(-1); }} /></Field></div>
      </>}
    </Modal>
  );
}

const docCache = new Map<string, Promise<any>>();
function loadDoc(key: string) {
  if (!docCache.has(key)) docCache.set(key, get(`/templates/doc/${encodeURIComponent(key)}`).catch((e) => { docCache.delete(key); throw e; }));
  return docCache.get(key)!;
}

/** Renders a template thumbnail only once the card scrolls into view. */
function LazyTemplateThumb({ t }: { t: any }) {
  const ref = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState<any>(null);
  useEffect(() => {
    if (t.thumbnail || !ref.current) return;
    const io = new IntersectionObserver((ents) => {
      if (ents.some((e) => e.isIntersecting)) { io.disconnect(); loadDoc(t.key).then(setFull).catch(() => {}); }
    }, { rootMargin: "300px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [t.key, t.thumbnail]);
  return <div ref={ref} className="thumb" style={{ aspectRatio: `${t.width}/${t.height}` }}>
    {t.thumbnail ? <img src={t.thumbnail} alt="" /> : full ? <LayoutThumb layout={full} /> : <span className="muted">{t.width}×{t.height}</span>}</div>;
}

const MOODS: [string, string][] = [["", "Any look"], ["calm", "Calm"], ["bold", "Bold"], ["fresh", "Fresh"], ["warm", "Warm"], ["premium", "Premium"], ["playful", "Playful"], ["alert", "High visibility"]];

function TemplateCard({ t, onPick, reasons }: { t: any; onPick: (t: any) => void; reasons?: string[] }) {
  return (
    <button className="media-card tpl-card" onClick={() => onPick(t)} title={t.description}>
      <LazyTemplateThumb t={t} />
      <div className="name">{t.name}</div>
      <div className="muted meta">{t.orientation === "portrait" ? "Portrait" : "Landscape"}{t.category ? `, ${t.category}` : ""}</div>
      {reasons && reasons.length > 0 && <ul className="tpl-reasons">{reasons.slice(0, 3).map((r) => <li key={r}>{r}</li>)}</ul>}
    </button>
  );
}

function TemplateBrowser({ onPick }: { onPick: (t: any) => void }) {
  const { data: templates } = useApi<any[]>("/templates");
  const { data: purposes } = useApi<any[]>("/templates/purposes");
  const [purpose, setPurpose] = useState("");
  const [orientation, setOrientation] = useState("");
  const [mood, setMood] = useState("");
  const [distance, setDistance] = useState(3);
  const [screen, setScreen] = useState(55);
  const [q, setQ] = useState("");
  const [rec, setRec] = useState<any>(null);
  useEffect(() => {
    if (!purpose) { setRec(null); return; }
    const params = new URLSearchParams({ purpose, distance_m: String(distance || 3), screen_in: String(screen || 55), limit: "8" });
    if (orientation) params.set("orientation", orientation);
    if (mood) params.set("mood", mood);
    const h = setTimeout(() => get(`/templates/recommend?${params}`).then(setRec).catch(() => setRec(null)), 200);
    return () => clearTimeout(h);
  }, [purpose, orientation, mood, distance, screen]);
  const byKey = useMemo(() => new Map((templates || []).map((t) => [t.key, t])), [templates]);
  const list = (templates || []).filter((t) => (!purpose || t.purpose === purpose) && (!orientation || t.orientation === orientation)
    && (!mood || t.mood === mood || !t.mood) && (!q || `${t.name} ${t.description} ${(t.tags || []).join(" ")}`.toLowerCase().includes(q.toLowerCase())));
  const adv = rec?.advice;
  return (
    <div className="tpl-browser">
      <section className="panel tpl-chooser" aria-label="Help me choose">
        <div className="tpl-chooser-head">
          <div><h3>What is the screen for?</h3><p className="muted">Pick a purpose and we'll suggest designs and the text sizes that will read well where the screen is.</p></div>
        </div>
        <div className="chips" role="group" aria-label="Purpose">
          <button className={`chip ${purpose === "" ? "on" : ""}`} onClick={() => setPurpose("")}>Everything</button>
          {(purposes || []).filter((p) => p.count > 0).map((p) => <button key={p.key} className={`chip ${purpose === p.key ? "on" : ""}`} title={p.hint} onClick={() => setPurpose(p.key)}>{p.label}</button>)}
        </div>
        <div className="row tpl-filters">
          <div className="seg-ctl" role="group" aria-label="Orientation">
            {[["", "Any"], ["landscape", "Landscape"], ["portrait", "Portrait"]].map(([v, l]) => <button key={v} className={orientation === v ? "on" : ""} onClick={() => setOrientation(v)}>{l}</button>)}
          </div>
          <select className="input" style={{ width: 170 }} aria-label="Look" value={mood} onChange={(e) => setMood(e.target.value)}>{MOODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <label className="mini">Viewed from <input className="input" style={{ width: 70 }} type="number" min={0.5} max={100} step={0.5} value={distance} onChange={(e) => setDistance(Number(e.target.value))} /> m</label>
          <label className="mini">on a <input className="input" style={{ width: 70 }} type="number" min={10} max={300} value={screen} onChange={(e) => setScreen(Number(e.target.value))} /> inch screen</label>
          <input className="input" style={{ width: 220, marginLeft: "auto" }} placeholder="Search templates" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search templates" />
        </div>
        {adv && <div className="tpl-advice">
          <div className="tpl-sizes">
            <div><b>{adv.headline_px}px</b><span>headlines</span></div>
            <div><b>{adv.body_text_px}px</b><span>body text</span></div>
            <div><b>{adv.min_text_px}px</b><span>smallest text</span></div>
            <div><b>{adv.max_words}</b><span>words per screen, at most</span></div>
          </div>
          <ul className="tpl-tips">{adv.tips.map((t: string) => <li key={t}>{t}</li>)}</ul>
        </div>}
      </section>
      {rec?.results?.length > 0 && <>
        <h3 className="tpl-section">Recommended for you</h3>
        <div className="media-grid large">{rec.results.map((r: any) => <TemplateCard key={r.key} t={{ ...(byKey.get(r.key) || r) }} reasons={r.reasons} onPick={onPick} />)}</div>
      </>}
      <h3 className="tpl-section">{purpose ? "All matching templates" : "All templates"} <span className="muted">({list.length})</span></h3>
      {templates && list.length === 0 ? <Empty title="No templates match">Try another purpose or orientation, or clear the search.</Empty> :
        <div className="media-grid large">{list.map((t) => <TemplateCard key={t.key} t={t} onPick={onPick} />)}</div>}
    </div>
  );
}
