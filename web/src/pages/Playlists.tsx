import { useEffect, useState } from "react";
import { del, fmtDur, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

const TRANSITIONS = ["fade", "cut", "slide-left", "slide-up", "zoom"];
const FITS = [["contain", "Fit inside"], ["cover", "Fill and crop"], ["stretch", "Stretch"]];

export default function Playlists() {
  const { can } = useAuth();
  const run = useAction();
  const { data: lists, reload } = useApi<any[]>("/playlists");
  const [sel, setSel] = useState<number | null>(() => { const o = new URLSearchParams(location.search).get("open"); return o ? Number(o) : null; });
  const [creating, setCreating] = useState<string | null>(null);
  useEffect(() => { if (sel === null && lists?.length) setSel(lists[0].id); }, [lists, sel]);
  const write = can("content.write");
  return (
    <>
      <PageHead title="Playlists" sub="An ordered list of media and layouts. Drag to reorder; each item plays for its own duration, and videos play to the end unless you set one."
        actions={write && <button className="btn primary" onClick={() => setCreating("")}>New playlist</button>} />
      {lists && !lists.length ? <Empty title="No playlists yet" action={write ? <button className="btn primary" onClick={() => setCreating("")}>New playlist</button> : undefined}>Add images, videos and Studio layouts to a playlist, then schedule it on players.</Empty> : (
        <div className="split">
          <nav className="panel list-nav" aria-label="Playlists">
            {lists?.map((p) => <button key={p.id} className={sel === p.id ? "on" : ""} onClick={() => setSel(p.id)}>
              <b>{p.name}</b><span className="muted">{p.items.length} items{p.approval_status === "pending" ? ", needs approval" : ""}</span></button>)}
          </nav>
          {sel !== null && <Editor key={sel} id={sel} onChanged={reload} onDeleted={() => { setSel(null); reload(); }} />}
        </div>
      )}
      {creating !== null && <Modal title="New playlist" onClose={() => setCreating(null)} footer={<><button className="btn" onClick={() => setCreating(null)}>Cancel</button>
        <button className="btn primary" disabled={!creating} onClick={() => run(() => post("/playlists", { name: creating }), "Playlist created").then((p: any) => { if (p) { setCreating(null); reload(); setSel(p.id); } })}>Create playlist</button></>}>
        <Field label="Name"><input className="input" autoFocus value={creating} onChange={(e) => setCreating(e.target.value)} /></Field></Modal>}
    </>
  );
}

function Editor({ id, onChanged, onDeleted }: { id: number; onChanged: () => void; onDeleted: () => void }) {
  const { can } = useAuth();
  const run = useAction();
  const { data: pl } = useApi<any>(`/playlists/${id}`);
  const { data: media } = useApi<any[]>("/media");
  const { data: layouts } = useApi<any[]>("/layouts");
  const [d, setD] = useState<any>(null);
  const [dirty, setDirty] = useState(false);
  const [dragI, setDragI] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { if (pl) { setD(structuredClone(pl)); setDirty(false); } }, [pl]);
  if (!d) return <div className="panel" />;
  const write = can("content.write");
  const upd = (fn: (x: any) => void) => { const n = structuredClone(d); fn(n); setD(n); setDirty(true); };
  const itemInfo = (it: any) => it.item_type === "media" ? media?.find((m) => m.id === it.media_id) : layouts?.find((l) => l.id === it.layout_id);
  const total = d.items.reduce((s: number, it: any) => s + (it.duration_ms || itemInfo(it)?.duration_ms || 10000), 0);
  const save = () => run(() => put(`/playlists/${id}`, { name: d.name, description: d.description, shuffle: d.shuffle,
    items: d.items.map((i: any) => ({ item_type: i.item_type, media_id: i.media_id, layout_id: i.layout_id, duration_ms: i.duration_ms, transition: i.transition, fit: i.fit })) }), "Playlist saved").then((r) => { if (r) { setDirty(false); onChanged(); } });
  const move = (from: number, to: number) => upd((x) => { const [it] = x.items.splice(from, 1); x.items.splice(to, 0, it); });
  return (
    <section className="panel">
      <div className="row" style={{ marginBottom: 12 }}>
        <input className="input title-input" value={d.name} disabled={!write} onChange={(e) => upd((x) => { x.name = e.target.value; })} aria-label="Playlist name" />
        <span className="muted">{d.items.length} items, about {fmtDur(total)} per loop</span>
        <label className="check"><input type="checkbox" checked={d.shuffle} disabled={!write} onChange={(e) => upd((x) => { x.shuffle = e.target.checked; })} />Shuffle</label>
      </div>
      {d.items.length === 0 && <Empty title="This playlist is empty">Add media or layouts to start.</Empty>}
      <ol className="pl-list">
        {d.items.map((it: any, i: number) => {
          const info = itemInfo(it);
          return (
            <li key={`${i}-${it.media_id}-${it.layout_id}`} className={`pl-item ${dragI === i ? "dragging" : ""}`} draggable={write}
              onDragStart={() => setDragI(i)} onDragEnd={() => setDragI(null)} onDragOver={(e) => { e.preventDefault(); if (dragI !== null && dragI !== i) { move(dragI, i); setDragI(i); } }}>
              <span className="grip" aria-hidden>⋮⋮</span>
              <div className="pl-thumb">{info?.thumbnail_url ? <img src={info.thumbnail_url} alt="" /> : info?.thumbnail ? <img src={info.thumbnail} alt="" /> : <span className="muted">{it.item_type === "layout" ? "Layout" : info?.kind}</span>}</div>
              <div style={{ flex: 1, minWidth: 0 }}><b>{info?.name || "Missing item"}</b><div className="muted">{it.item_type === "layout" ? `Layout ${info ? `${info.width}×${info.height}` : ""}` : `${info?.kind || ""} ${info?.width ? `${info.width}×${info.height}` : ""}`}</div></div>
              <label className="mini">Seconds<input className="input" type="number" min={1} disabled={!write} placeholder={info?.duration_ms ? String(Math.round(info.duration_ms / 1000)) : "10"} value={it.duration_ms ? it.duration_ms / 1000 : ""} onChange={(e) => upd((x) => { x.items[i].duration_ms = e.target.value ? Math.max(1, Number(e.target.value)) * 1000 : null; })} /></label>
              <label className="mini">Transition<select className="input" disabled={!write} value={it.transition} onChange={(e) => upd((x) => { x.items[i].transition = e.target.value; })}>{TRANSITIONS.map((t) => <option key={t}>{t}</option>)}</select></label>
              <label className="mini">Fit<select className="input" disabled={!write} value={it.fit} onChange={(e) => upd((x) => { x.items[i].fit = e.target.value; })}>{FITS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
              {write && <div className="col-btns"><button className="btn small ghost" aria-label="Move up" disabled={i === 0} onClick={() => move(i, i - 1)}>↑</button><button className="btn small ghost" aria-label="Move down" disabled={i === d.items.length - 1} onClick={() => move(i, i + 1)}>↓</button>
                <button className="btn small ghost" onClick={() => upd((x) => { x.items.splice(i, 1); })}>Remove</button></div>}
            </li>
          );
        })}
      </ol>
      {write && <div className="row" style={{ marginTop: 12 }}>
        <button className="btn" onClick={() => setAdding(true)}>Add items</button>
        <button className="btn primary" disabled={!dirty} onClick={save}>Save playlist</button>
        <button className="btn ghost" onClick={() => run(() => post(`/playlists/${id}/duplicate`), "Playlist duplicated").then(onChanged)}>Duplicate</button>
        {d.approval_status === "pending" && can("content.approve") && <button className="btn" onClick={() => run(() => post(`/playlists/${id}/approve`), "Approved").then(onChanged)}>Approve</button>}
        <button className="btn danger" style={{ marginLeft: "auto" }} onClick={() => setConfirm(true)}>Delete</button>
      </div>}
      {adding && <AddItems media={media || []} layouts={layouts || []} onClose={() => setAdding(false)} onAdd={(items) => { upd((x) => { x.items.push(...items); }); setAdding(false); }} />}
      {confirm && <Confirm text={`Delete ${d.name}? Schedules that use it stop playing it. You can restore it from Recently deleted for 30 days.`} onClose={() => setConfirm(false)} onYes={() => run(() => del(`/playlists/${id}`), "Playlist deleted").then(onDeleted)} />}
    </section>
  );
}

function AddItems({ media, layouts, onClose, onAdd }: { media: any[]; layouts: any[]; onClose: () => void; onAdd: (items: any[]) => void }) {
  const [picked, setPicked] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const has = (t: string, id: number) => picked.some((p) => p.item_type === t && (p.media_id ?? p.layout_id) === id);
  const toggle = (t: string, id: number) => setPicked(has(t, id) ? picked.filter((p) => !(p.item_type === t && (p.media_id ?? p.layout_id) === id)) : [...picked, { item_type: t, media_id: t === "media" ? id : null, layout_id: t === "layout" ? id : null, duration_ms: null, transition: "fade", fit: "contain" }]);
  const match = (n: string) => !q || n.toLowerCase().includes(q.toLowerCase());
  return (
    <Modal wide title="Add items" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!picked.length} onClick={() => onAdd(picked)}>Add {picked.length} items</button></>}>
      <input className="input" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} style={{ marginBottom: 10 }} autoFocus />
      <h3>Layouts</h3>
      <div className="media-grid small">{layouts.filter((l) => !l.is_template && match(l.name)).map((l) => <button key={`l${l.id}`} className={`media-card ${has("layout", l.id) ? "on" : ""}`} onClick={() => toggle("layout", l.id)}>
        <div className="thumb">{l.thumbnail ? <img src={l.thumbnail} alt="" /> : <span className="muted">{l.width}×{l.height}</span>}</div><div className="name">{l.name}</div></button>)}</div>
      <h3>Media</h3>
      <div className="media-grid small">{media.filter((m) => ["image", "video", "pdf", "html"].includes(m.kind) && match(m.name)).map((m) => <button key={`m${m.id}`} className={`media-card ${has("media", m.id) ? "on" : ""}`} onClick={() => toggle("media", m.id)}>
        <div className="thumb">{m.thumbnail_url ? <img src={m.thumbnail_url} alt="" /> : <span className="muted">{m.kind}</span>}</div><div className="name">{m.name}</div></button>)}</div>
    </Modal>
  );
}
