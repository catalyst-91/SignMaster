import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ago, del, post, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Empty, Field, Modal, PageHead, Tabs, useAction } from "../ui";
import { LayoutThumb } from "../studio/LayoutThumb";

export const PRESETS: [string, number, number][] = [["Full HD landscape", 1920, 1080], ["Full HD portrait", 1080, 1920], ["4K landscape", 3840, 2160], ["4K portrait", 2160, 3840], ["HD 720p", 1280, 720], ["Ultra-wide 32:9", 3840, 1080], ["Square", 1080, 1080], ["Video wall 2×2", 3840, 2160]];

export default function StudioList() {
  const { can } = useAuth();
  const nav = useNavigate();
  const run = useAction();
  const [tab, setTab] = useState<"layouts" | "templates">("layouts");
  const { data: layouts, reload } = useApi<any[]>("/layouts");
  const { data: templates } = useApi<any[]>("/templates");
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
            <div className="muted meta">{l.width}×{l.height}, edited {ago(l.updated_at)}{l.approval_status === "pending" && <span className="badge tally">needs approval</span>}</div>
            {write && <div className="row" style={{ gap: 4, marginTop: 6 }}><button className="btn small" onClick={() => nav(`/studio/${l.id}`)}>Edit</button>
              <button className="btn small ghost" onClick={() => run(() => post(`/layouts/${l.id}/duplicate`), "Duplicated").then(reload)}>Duplicate</button>
              <button className="btn small ghost" onClick={() => setDelq(l)}>Delete</button></div>}
          </div>))}</div>)}
      {tab === "templates" && <div className="media-grid large">{templates?.map((t) => (
        <button key={t.key} className="media-card" onClick={() => write && setCreate({ template: t })}>
          <div className="thumb" style={{ aspectRatio: `${t.width}/${t.height}` }}>{t.thumbnail ? <img src={t.thumbnail} alt="" /> : <LayoutThumb layout={t} />}</div>
          <div className="name">{t.name}</div><div className="muted meta">{t.category}, {t.width}×{t.height}</div>
        </button>))}</div>}
      {create && <CreateModal template={create.template} onClose={() => setCreate(null)} onCreated={(id) => nav(`/studio/${id}`)} />}
      {delq && <Confirm text={`Delete ${delq.name}? Playlists and schedules that use it stop showing it.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/layouts/${delq.id}`), "Layout deleted").then(reload)} />}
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
