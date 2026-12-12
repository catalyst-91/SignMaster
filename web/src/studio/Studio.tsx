import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, api, get, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Modal, useAction, useToast } from "../ui";
import { buildElement, renderLayout, type Widget } from "../../../player/src/renderer";
import { themed } from "../theme";
import "../../../player/src/renderer.css";
import { CATALOG, compatibility, type Doc, type El, type WallGuides, uid } from "./catalog";
import { Inspector } from "./Inspector";
import ShareLinks from "./ShareLinks";
import { drawThumbnail, makeContext, type StudioData } from "./runtime";
import { PRESETS } from "../pages/StudioList";

type Handle = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
interface Drag { kind: "move" | "resize" | "rotate" | "marquee"; start: { x: number; y: number }; orig: El[]; handle?: Handle; base: Doc; additive?: boolean }
interface Guide { axis: "x" | "y"; at: number }
const SNAP = 8;

export default function Studio() {
  const { id } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const run = useAction();
  const { can } = useAuth();
  const write = can("content.write");

  // ------------------------------------------------------------------ data
  const [meta, setMeta] = useState<any>(null);
  const [doc, setDocState] = useState<Doc | null>(null);
  const past = useRef<Doc[]>([]);
  const future = useRef<Doc[]>([]);
  const [, force] = useState(0);
  const { data: media, reload: reloadMedia } = useApi<any[]>("/media");
  const { data: playlists } = useApi<any[]>("/playlists");
  const { data: dsList } = useApi<any[]>("/datasources");
  const { data: settings } = useApi<any>("/settings");
  const [dsData, setDsData] = useState<Record<number, any>>({});
  const dataRef = useRef<StudioData>({ media: [], playlists: [], datasources: {}, timezone: "Australia/Brisbane" });
  dataRef.current = { media: media || [], playlists: playlists || [], datasources: dsData, timezone: settings?.default_timezone || "Australia/Brisbane" };
  const ctx = useMemo(() => makeContext(() => dataRef.current), []);

  useEffect(() => {
    get<any>(`/layouts/${id}`).then((l) => {
      setMeta({ name: l.name, width: l.width, height: l.height, duration_ms: l.duration_ms, version: l.version, is_template: l.is_template, template_category: l.template_category, approval_status: l.approval_status, expires_at: l.expires_at || null });
      const d = l.document || {};
      const loaded: Doc = { version: 1, background: d.background || { color: "#101820" }, elements: d.elements || [], ...(d.wall_guides ? { wall_guides: d.wall_guides } : {}) };
      setDocState(loaded);
      savedJson.current = JSON.stringify({ d: loaded, m: [l.name, l.width, l.height, l.duration_ms, l.is_template, l.template_category, l.expires_at || null] });
    }).catch((e) => toast(e.message, "error"));
  }, [id]);
  useEffect(() => {
    dsList?.forEach((d) => { if (!(d.id in dsData)) get<any>(`/datasources/${d.id}`).then((x) => setDsData((o) => ({ ...o, [d.id]: x.data }))).catch(() => undefined); });
  }, [dsList]);

  // ------------------------------------------------------------------ history
  const setDoc = useCallback((next: Doc, record: Doc | null = null) => {
    setDocState((cur) => {
      if (record || (cur && record === null)) { past.current.push(record || cur!); if (past.current.length > 200) past.current.shift(); future.current = []; }
      return next;
    });
  }, []);
  const live = (next: Doc) => setDocState(next); // no history (during drags)
  const undo = () => { if (!past.current.length || !doc) return; future.current.push(doc); setDocState(past.current.pop()!); force((n) => n + 1); };
  const redo = () => { if (!future.current.length || !doc) return; past.current.push(doc); setDocState(future.current.pop()!); force((n) => n + 1); };
  const update = (fn: (d: Doc) => void) => { if (!doc) return; const n = structuredClone(doc); fn(n); setDoc(n); };

  // ------------------------------------------------------------------ selection
  const [sel, setSel] = useState<string[]>([]);
  const selected = doc?.elements.filter((e) => sel.includes(e.id)) || [];
  const expandGroups = (ids: string[]) => {
    if (!doc) return ids;
    const groups = new Set(doc.elements.filter((e) => ids.includes(e.id) && e.group).map((e) => e.group));
    return doc.elements.filter((e) => ids.includes(e.id) || (e.group && groups.has(e.group))).map((e) => e.id);
  };

  // ------------------------------------------------------------------ autosave
  const savedJson = useRef("");
  const [saveState, setSaveState] = useState<"saved" | "pending" | "saving" | "error" | "conflict">("saved");
  const curJson = doc && meta ? JSON.stringify({ d: doc, m: [meta.name, meta.width, meta.height, meta.duration_ms, meta.is_template, meta.template_category, meta.expires_at || null] }) : "";
  const save = useCallback(async (overwrite = false) => {
    if (!doc || !meta || !write) return;
    setSaveState("saving");
    const json = curJson;
    const thumbnail = await drawThumbnail(doc, meta.width, meta.height, dataRef.current.media);
    try {
      const r: any = await put(`/layouts/${id}`, { name: meta.name, width: meta.width, height: meta.height, duration_ms: meta.duration_ms, document: doc, is_template: !!meta.is_template, template_category: meta.template_category || null, expires_at: meta.expires_at || null, thumbnail },
        overwrite ? undefined : { "If-Match": String(meta.version) });
      savedJson.current = json;
      setMeta((m: any) => ({ ...m, version: r.version, approval_status: r.approval_status }));
      setSaveState("saved");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setSaveState("conflict");
      else { setSaveState("error"); toast((e as Error).message, "error"); }
    }
  }, [doc, meta, curJson, write]);
  useEffect(() => {
    if (!doc || !meta || curJson === savedJson.current || saveState === "conflict" || !write) return;
    setSaveState("pending");
    const t = setTimeout(() => save(), 1500);
    return () => clearTimeout(t);
  }, [curJson]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (curJson !== savedJson.current && write) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [curJson]);

  // ------------------------------------------------------------------ viewport
  const wrapRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const [fitScale, setFitScale] = useState(0.4);
  useLayoutEffect(() => {
    if (!wrapRef.current || !meta) return;
    const calc = () => { const r = wrapRef.current!.getBoundingClientRect(); setFitScale(Math.max(0.05, Math.min((r.width - 80) / meta.width, (r.height - 80) / meta.height))); };
    calc();
    const ro = new ResizeObserver(calc); ro.observe(wrapRef.current);
    return () => ro.disconnect();
  }, [meta?.width, meta?.height]);
  const scale = zoom === "fit" ? fitScale : zoom;
  const toLayout = (cx: number, cy: number) => { const r = stageRef.current!.getBoundingClientRect(); return { x: (cx - r.left) / scale, y: (cy - r.top) / scale }; };

  // ------------------------------------------------------------------ add / edit
  const add = (make: () => Omit<El, "id" | "x" | "y">, at?: { x: number; y: number }, patch?: Partial<El>) => {
    if (!doc || !meta) return;
    const b = { ...make(), ...patch } as El;
    b.w = Math.min(b.w, meta.width); b.h = Math.min(b.h, meta.height);
    const e: El = { ...b, id: uid(), x: Math.round(at ? at.x - b.w / 2 : (meta.width - b.w) / 2), y: Math.round(at ? at.y - b.h / 2 : (meta.height - b.h) / 2) };
    update((d) => { d.elements.push(e); });
    setSel([e.id]);
  };
  const addMedia = (m: any, at?: { x: number; y: number }) => {
    if (!meta) return;
    const kind = m.kind === "video" ? "video" : "image";
    const item = CATALOG.flatMap((g) => g.items).find((i) => i.key === kind)!;
    const ar = m.width && m.height ? m.width / m.height : 16 / 9;
    let w = Math.min(meta.width * 0.6, m.width || 960); let h = w / ar;
    if (h > meta.height * 0.8) { h = meta.height * 0.8; w = h * ar; }
    add(item.make, at, { name: m.name, w: Math.round(w), h: Math.round(h), props: { media_id: m.id, fit: "cover", ...(kind === "video" ? { muted: true, loop: true } : {}) } });
  };
  const patchEls = (ids: string[], fn: (e: El) => void) => update((d) => { d.elements.forEach((e) => { if (ids.includes(e.id)) fn(e); }); });
  const remove = () => { if (!sel.length) return; update((d) => { d.elements = d.elements.filter((e) => !sel.includes(e.id) || e.locked); }); setSel([]); };
  const clipboard = useRef<El[]>([]);
  const duplicate = (src: El[], offset = 30) => {
    const gmap: Record<string, string> = {};
    const copies = src.map((e) => ({ ...structuredClone(e), id: uid(), x: e.x + offset, y: e.y + offset, locked: false, group: e.group ? (gmap[e.group] ||= uid()) : null }));
    update((d) => { d.elements.push(...copies); });
    setSel(copies.map((c) => c.id));
  };
  const reorder = (dir: "up" | "down" | "top" | "bottom") => update((d) => {
    const ids = new Set(sel);
    const picked = d.elements.filter((e) => ids.has(e.id)); const rest = d.elements.filter((e) => !ids.has(e.id));
    if (dir === "top") d.elements = [...rest, ...picked];
    else if (dir === "bottom") d.elements = [...picked, ...rest];
    else {
      const arr = d.elements;
      const order = dir === "up" ? [...arr.keys()].reverse() : [...arr.keys()];
      for (const i of order) { const j = dir === "up" ? i + 1 : i - 1; if (ids.has(arr[i].id) && j >= 0 && j < arr.length && !ids.has(arr[j].id)) [arr[i], arr[j]] = [arr[j], arr[i]]; }
    }
  });
  const group = () => { if (sel.length < 2) return; const g = uid(); patchEls(sel, (e) => { e.group = g; }); };
  const ungroup = () => patchEls(sel, (e) => { e.group = null; });
  const align = (how: string) => {
    if (!selected.length || !meta) return;
    const box = selected.length > 1 ? bbox(selected) : { x: 0, y: 0, w: meta.width, h: meta.height };
    patchEls(sel, (e) => {
      if (e.locked) return;
      if (how === "left") e.x = box.x; if (how === "right") e.x = box.x + box.w - e.w; if (how === "hcenter") e.x = Math.round(box.x + (box.w - e.w) / 2);
      if (how === "top") e.y = box.y; if (how === "bottom") e.y = box.y + box.h - e.h; if (how === "vcenter") e.y = Math.round(box.y + (box.h - e.h) / 2);
    });
  };

  // ------------------------------------------------------------------ pointer interaction
  const drag = useRef<Drag | null>(null);
  const [guides, setGuides] = useState<Guide[]>([]);
  const [marquee, setMarquee] = useState<{ x: number; y: number; w: number; h: number } | null>(null);

  const snapLines = (exclude: Set<string>) => {
    const xs = [0, meta.width / 2, meta.width]; const ys = [0, meta.height / 2, meta.height];
    doc!.elements.forEach((e) => { if (exclude.has(e.id) || e.hidden) return; xs.push(e.x, e.x + e.w / 2, e.x + e.w); ys.push(e.y, e.y + e.h / 2, e.y + e.h); });
    return { xs, ys };
  };
  const snap1 = (vals: number[], lines: number[]) => {
    let best: { d: number; delta: number; at: number } | null = null;
    for (const v of vals) for (const l of lines) { const d = Math.abs(v - l); if (d <= SNAP / scale && (!best || d < best.d)) best = { d, delta: l - v, at: l }; }
    return best;
  };

  const onPointerDown = (e: React.PointerEvent, el?: El, handle?: Handle | "rotate") => {
    if (!doc || e.button !== 0) return;
    e.stopPropagation();
    const p = toLayout(e.clientX, e.clientY);
    let ids = sel;
    if (el && !handle) {
      ids = e.shiftKey ? (sel.includes(el.id) ? sel.filter((x) => x !== el.id) : [...sel, el.id]) : sel.includes(el.id) ? sel : [el.id];
      ids = expandGroups(ids);
      setSel(ids);
    }
    if (!el && !handle) {
      if (!e.shiftKey) setSel([]);
      drag.current = { kind: "marquee", start: p, orig: [], base: doc, additive: e.shiftKey };
    } else {
      const orig = doc.elements.filter((x) => ids.includes(x.id) && !x.locked).map((x) => structuredClone(x));
      if (!orig.length) return;
      drag.current = { kind: handle === "rotate" ? "rotate" : handle ? "resize" : "move", handle: handle && handle !== "rotate" ? handle : undefined, start: p, orig, base: doc };
    }
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current; if (!d || !doc || !meta) return;
    const p = toLayout(e.clientX, e.clientY);
    let dx = p.x - d.start.x, dy = p.y - d.start.y;
    const ids = new Set(d.orig.map((o) => o.id));
    const n = structuredClone(d.base);
    const gs: Guide[] = [];
    if (d.kind === "marquee") {
      const r = { x: Math.min(p.x, d.start.x), y: Math.min(p.y, d.start.y), w: Math.abs(dx), h: Math.abs(dy) };
      setMarquee(r);
      const hit = doc.elements.filter((x) => !x.hidden && x.x < r.x + r.w && x.x + x.w > r.x && x.y < r.y + r.h && x.y + x.h > r.y).map((x) => x.id);
      setSel(expandGroups(d.additive ? [...new Set([...sel, ...hit])] : hit));
      return;
    }
    if (d.kind === "move") {
      if (!e.altKey) {
        const b = bbox(d.orig); const { xs, ys } = snapLines(ids);
        const sx = snap1([b.x + dx, b.x + dx + b.w / 2, b.x + dx + b.w], xs); if (sx) { dx += sx.delta; gs.push({ axis: "x", at: sx.at }); }
        const sy = snap1([b.y + dy, b.y + dy + b.h / 2, b.y + dy + b.h], ys); if (sy) { dy += sy.delta; gs.push({ axis: "y", at: sy.at }); }
      }
      n.elements.forEach((x) => { const o = d.orig.find((q) => q.id === x.id); if (o) { x.x = Math.round(o.x + dx); x.y = Math.round(o.y + dy); } });
    } else if (d.kind === "resize" && d.orig.length) {
      const o = d.orig[0]; const h = d.handle!;
      let { x, y, w, h: hh } = o;
      const ar = o.w / o.h;
      if (h.includes("e")) w = o.w + dx; if (h.includes("s")) hh = o.h + dy;
      if (h.includes("w")) { w = o.w - dx; x = o.x + dx; } if (h.includes("n")) { hh = o.h - dy; y = o.y + dy; }
      if (!e.altKey && !o.rotation) {
        const { xs, ys } = snapLines(ids);
        if (h.includes("e")) { const s = snap1([x + w], xs); if (s) { w += s.delta; gs.push({ axis: "x", at: s.at }); } }
        if (h.includes("w")) { const s = snap1([x], xs); if (s) { x += s.delta; w -= s.delta; gs.push({ axis: "x", at: s.at }); } }
        if (h.includes("s")) { const s = snap1([y + hh], ys); if (s) { hh += s.delta; gs.push({ axis: "y", at: s.at }); } }
        if (h.includes("n")) { const s = snap1([y], ys); if (s) { y += s.delta; hh -= s.delta; gs.push({ axis: "y", at: s.at }); } }
      }
      const keepAr = e.shiftKey || ["image", "video", "qr"].includes(o.type) && h.length === 2;
      if (keepAr && h.length === 2) { if (Math.abs(w / ar) > Math.abs(hh)) hh = w / ar; else w = hh * ar; if (h.includes("w")) x = o.x + o.w - w; if (h.includes("n")) y = o.y + o.h - hh; }
      w = Math.max(8, w); hh = Math.max(4, hh);
      const t = n.elements.find((q) => q.id === o.id)!; Object.assign(t, { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(hh) });
    } else if (d.kind === "rotate" && d.orig.length) {
      const o = d.orig[0]; const cx = o.x + o.w / 2, cy = o.y + o.h / 2;
      let deg = (Math.atan2(p.y - cy, p.x - cx) * 180) / Math.PI + 90;
      deg = e.shiftKey ? Math.round(deg / 15) * 15 : Math.round(deg);
      if (Math.abs(deg % 90) < 3 || Math.abs(deg % 90) > 87) deg = Math.round(deg / 90) * 90;
      n.elements.find((q) => q.id === o.id)!.rotation = ((deg % 360) + 360) % 360;
    }
    setGuides(gs);
    live(n);
  };
  const onPointerUp = () => {
    const d = drag.current; drag.current = null; setGuides([]); setMarquee(null);
    if (d && d.kind !== "marquee" && doc && JSON.stringify(doc.elements) !== JSON.stringify(d.base.elements)) setDoc(doc, d.base);
  };

  // ------------------------------------------------------------------ keyboard
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      else if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
      else if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
      else if (!write) return;
      else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(); }
      else if (mod && e.key.toLowerCase() === "c") clipboard.current = structuredClone(selected);
      else if (mod && e.key.toLowerCase() === "v") { if (clipboard.current.length) duplicate(clipboard.current, 40); }
      else if (mod && e.key.toLowerCase() === "d") { e.preventDefault(); duplicate(selected); }
      else if (mod && e.key.toLowerCase() === "g") { e.preventDefault(); e.shiftKey ? ungroup() : group(); }
      else if (mod && e.key.toLowerCase() === "a") { e.preventDefault(); setSel(doc?.elements.filter((x) => !x.hidden).map((x) => x.id) || []); }
      else if (e.key === "Escape") setSel([]);
      else if (e.key === "]") reorder(mod ? "top" : "up");
      else if (e.key === "[") reorder(mod ? "bottom" : "down");
      else if (e.key.startsWith("Arrow") && sel.length) {
        e.preventDefault();
        const s = e.shiftKey ? 10 : 1;
        const [dx, dy] = { ArrowLeft: [-s, 0], ArrowRight: [s, 0], ArrowUp: [0, -s], ArrowDown: [0, s] }[e.key as "ArrowLeft"]!;
        patchEls(sel, (x) => { if (!x.locked) { x.x += dx; x.y += dy; } });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // ------------------------------------------------------------------ UI state
  const [left, setLeft] = useState<"add" | "media" | "layers">("add");
  const [preview, setPreview] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [compat, setCompat] = useState(false);
  const [check, setCheck] = useState(false);
  const [importing, setImporting] = useState(false);
  const [mq, setMq] = useState("");

  if (!doc || !meta) return <div className="studio-loading">Loading layout…</div>;
  const single = selected.length === 1 ? selected[0] : null;
  const compatRows = compatibility(doc, meta.width, meta.height, media || []);
  const worst = compatRows.some((r) => r.level === "bad") ? "bad" : compatRows.some((r) => r.level === "warn") ? "warn" : "ok";

  return (
    <div className="studio" onPointerMove={onPointerMove} onPointerUp={onPointerUp}>
      <header className="studio-top">
        <button className="btn ghost" onClick={() => nav("/studio")}>‹ Layouts</button>
        <input className="input title-input" value={meta.name} disabled={!write} onChange={(e) => setMeta({ ...meta, name: e.target.value })} aria-label="Layout name" />
        <span className="muted">{meta.width}×{meta.height}</span>
        <div className="row" style={{ gap: 4 }}>
          <button className="btn small ghost" onClick={undo} disabled={!past.current.length} title="Undo (Ctrl+Z)">Undo</button>
          <button className="btn small ghost" onClick={redo} disabled={!future.current.length} title="Redo (Ctrl+Shift+Z)">Redo</button>
        </div>
        <div className="seg-ctl" role="group" aria-label="Zoom">
          <button className={zoom === "fit" ? "on" : ""} onClick={() => setZoom("fit")}>Fit</button>
          {[0.25, 0.5, 1].map((z) => <button key={z} className={zoom === z ? "on" : ""} onClick={() => setZoom(z)}>{z * 100}%</button>)}
        </div>
        <span className={`save-state ${saveState}`} role="status">{!write ? "Read only" : { saved: "All changes saved", pending: "Unsaved changes", saving: "Saving…", error: "Save failed", conflict: "Edited elsewhere" }[saveState]}</span>
        <div className="row" style={{ marginLeft: "auto", gap: 6 }}>
          <button className="btn small" onClick={() => setCheck(true)}>Design check</button>
          <button className={`btn small compat-${worst}`} onClick={() => setCompat(true)}>Compatibility</button>
          {write && <button className="btn small" onClick={() => setImporting(true)}>Import design</button>}
          {meta.approval_status === "pending" && can("content.approve") && <button className="btn small" onClick={() => run(() => post(`/layouts/${id}/approve`), "Approved").then(() => setMeta({ ...meta, approval_status: "approved" }))}>Approve</button>}
          <button className="btn small" onClick={() => setSharing(true)}>Share preview</button>
          <button className="btn primary small" onClick={() => setPreview(true)}>Preview</button>
        </div>
      </header>
      {saveState === "conflict" && <div className="banner fault studio-banner">Someone else saved this layout while you were editing. <button className="btn small" onClick={() => location.reload()}>Load their version</button> <button className="btn small danger" onClick={() => save(true)}>Keep mine and overwrite</button></div>}

      <aside className="studio-left">
        <div className="seg-ctl full" role="tablist">{(["add", "media", "layers"] as const).map((t) => <button key={t} role="tab" aria-selected={left === t} className={left === t ? "on" : ""} onClick={() => setLeft(t)}>{{ add: "Elements", media: "Media", layers: "Layers" }[t]}</button>)}</div>
        {left === "add" && <div className="studio-scroll">{CATALOG.map((g) => <div key={g.group}><h4>{g.group}</h4><div className="add-grid">
          {g.items.map((it) => <button key={it.key} className="add-item" disabled={!write} onClick={() => add(it.make)} draggable={write} onDragStart={(e) => e.dataTransfer.setData("sm/add", it.key)}><ElementIcon k={it.key} /><span>{it.label}</span></button>)}
        </div></div>)}</div>}
        {left === "media" && <div className="studio-scroll">
          <input className="input" placeholder="Search media" value={mq} onChange={(e) => setMq(e.target.value)} style={{ marginBottom: 8 }} />
          <label className="btn small" style={{ width: "100%", marginBottom: 8 }}>Upload<input type="file" hidden multiple accept="image/*,.webp,video/*" onChange={async (e) => {
            const fd = new FormData(); Array.from(e.target.files || []).forEach((f) => fd.append("files", f));
            await run(() => api("/media", { method: "POST", form: fd }), "Uploaded"); reloadMedia();
          }} /></label>
          <div className="media-grid tiny">{media?.filter((m) => ["image", "video"].includes(m.kind) && (!mq || m.name.toLowerCase().includes(mq.toLowerCase()))).map((m) => (
            <button key={m.id} className="media-card" title={m.name} onClick={() => write && (single && (single.type === "image" || single.type === "video") ? patchEls([single.id], (x) => { x.props = { ...x.props, media_id: m.id }; x.type = m.kind === "video" ? "video" : "image"; }) : addMedia(m))}
              draggable={write} onDragStart={(e) => e.dataTransfer.setData("sm/media", String(m.id))}>
              <div className="thumb">{m.thumbnail_url ? <img src={m.thumbnail_url} alt="" /> : <span className="muted">{m.kind}</span>}</div></button>))}</div>
          <p className="muted" style={{ fontSize: 13 }}>Click to add, or drag onto the canvas. With an image selected, clicking replaces it.</p>
        </div>}
        {left === "layers" && <Layers doc={doc} sel={sel} onSelect={(ids, add) => setSel(expandGroups(add ? [...new Set([...sel, ...ids])] : ids))}
          onToggle={(eid, k) => patchEls([eid], (x) => { (x as any)[k] = !(x as any)[k]; })} onMove={(from, to) => update((d) => { const [x] = d.elements.splice(from, 1); d.elements.splice(to, 0, x); })} />}
      </aside>

      <main className="studio-canvas" ref={wrapRef} onPointerDown={(e) => onPointerDown(e)}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => {
          e.preventDefault(); if (!write) return;
          const at = toLayout(e.clientX, e.clientY);
          const mid = e.dataTransfer.getData("sm/media"); const key = e.dataTransfer.getData("sm/add");
          if (mid) { const m = media?.find((x) => x.id === Number(mid)); if (m) addMedia(m, at); }
          else if (key) { const it = CATALOG.flatMap((g) => g.items).find((i) => i.key === key); if (it) add(it.make, at); }
        }}>
        <div className="stage-outer" style={{ width: meta.width * scale, height: meta.height * scale }}>
          <div className="stage" ref={stageRef} style={{ width: meta.width, height: meta.height, transform: `scale(${scale})`, background: doc.background.gradient || doc.background.color || "#000" }}>
            {doc.background.media_id ? <ElementView ctx={ctx} el={{ id: "__bg", type: (media?.find((m) => m.id === doc.background.media_id)?.kind === "video" ? "video" : "image"), x: 0, y: 0, w: meta.width, h: meta.height, props: { media_id: doc.background.media_id, fit: doc.background.fit || "cover" } } as El} bg /> : null}
            {doc.elements.map((el) => el.hidden ? null : (
              <div key={el.id} className={`st-el ${sel.includes(el.id) ? "sel" : ""} ${el.locked ? "locked" : ""}`} onPointerDown={(e) => onPointerDown(e, el)} onDoubleClick={() => { if (el.type === "text") document.getElementById("insp-text")?.focus(); }}
                style={{ left: el.x, top: el.y, width: el.w, height: el.h, transform: el.rotation ? `rotate(${el.rotation}deg)` : undefined }}>
                <ElementView ctx={ctx} el={el} />
              </div>))}
            {single && !single.locked && write && (
              <div className="st-handles" style={{ left: single.x, top: single.y, width: single.w, height: single.h, transform: single.rotation ? `rotate(${single.rotation}deg)` : undefined, ["--s" as any]: 1 / scale }}>
                {(["n", "s", "e", "w", "ne", "nw", "se", "sw"] as Handle[]).map((h) => <span key={h} className={`h h-${h}`} onPointerDown={(e) => onPointerDown(e, single, h)} />)}
                <span className="h h-rot" onPointerDown={(e) => onPointerDown(e, single, "rotate")} title="Rotate (Shift snaps to 15°)" />
              </div>)}
            {selected.length > 1 && <div className="st-multi" style={{ ...boxStyle(bbox(selected)), ["--s" as any]: 1 / scale }} />}
            {doc.wall_guides && <WallGuideLines g={doc.wall_guides} w={meta.width} h={meta.height} scale={scale} />}
            {guides.map((g, i) => <div key={i} className={`guide ${g.axis}`} style={g.axis === "x" ? { left: g.at, ["--s" as any]: 1 / scale } : { top: g.at, ["--s" as any]: 1 / scale }} />)}
            {marquee && <div className="marquee" style={{ ...boxStyle(marquee), ["--s" as any]: 1 / scale }} />}
          </div>
        </div>
      </main>

      <aside className="studio-right">
        <Inspector doc={doc} meta={meta} sel={selected} write={write} media={media || []} playlists={playlists || []} datasources={dsList || []}
          onMeta={(m) => setMeta({ ...meta, ...m })} onDoc={(fn) => update(fn)} onEls={(fn) => patchEls(sel, fn)} presets={PRESETS}
          actions={{ remove, duplicate: () => duplicate(selected), group, ungroup, reorder, align }} />
      </aside>

      <Timeline doc={doc} duration={meta.duration_ms} sel={sel} onSelect={(i) => setSel(expandGroups([i]))} write={write}
        onChange={(eid, start, end) => patchEls([eid], (x) => { x.timeline = { start_ms: start, end_ms: end }; })} onDuration={(ms) => setMeta({ ...meta, duration_ms: ms })} />

      {sharing && <ShareLinks layoutId={Number(id)} canWrite={write} unsaved={saveState !== "saved"} onClose={() => setSharing(false)} />}
      {preview && <Preview ctx={ctx} layout={{ id: Number(id), name: meta.name, width: meta.width, height: meta.height, duration_ms: meta.duration_ms, document: doc }} onClose={() => setPreview(false)} />}
      {compat && <Modal title="Compatibility preview" onClose={() => setCompat(false)} footer={<button className="btn primary" onClick={() => setCompat(false)}>Close</button>}>
        <p className="muted" style={{ marginTop: 0 }}>Based on each platform's documented limits. It is guidance, not a hardware test: check important layouts on a real player.</p>
        {compatRows.map((r) => <div key={r.platform} className="compat-row"><span className={`badge ${r.level === "ok" ? "live" : r.level === "bad" ? "fault" : "tally"}`}>{r.level === "ok" ? "fine" : r.level === "bad" ? "will not play correctly" : "check"}</span><b>{r.platform}</b>
          {r.notes.length > 0 && <ul>{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>}</div>)}
      </Modal>}
      {check && <DesignCheck doc={doc} width={meta.width} height={meta.height} onClose={() => setCheck(false)} onSelect={(eid) => { setSel(expandGroups([eid])); setCheck(false); }} />}
      {importing && <ImportDesign onClose={() => setImporting(false)} onDone={(r) => { setImporting(false); reloadMedia(); if (r.layout_ids?.length) { toast(`Imported ${r.pages} page${r.pages > 1 ? "s" : ""}${r.playlist_id ? " and created a playlist" : ""}`); nav(`/studio/${r.layout_ids[0]}`); } }} />}
    </div>
  );
}

const PURPOSE_OPTS: [string, string][] = [["", "General"], ["menu", "Menu board"], ["info", "Information board"], ["window", "Window signage"], ["promo", "Promotion"], ["event", "Conference and events"], ["wayfinding", "Wayfinding"], ["room", "Meeting rooms"], ["kpi", "Data and KPIs"], ["safety", "Safety"], ["welcome", "Welcome screen"]];

/** Reviews the layout for legibility at the viewing distance, contrast, word count and unfinished widgets. */
function DesignCheck({ doc, width, height, onClose, onSelect }: { doc: Doc; width: number; height: number; onClose: () => void; onSelect: (id: string) => void }) {
  const [distance, setDistance] = useState(() => Number(localStorage.getItem("sm-dc-distance")) || 3);
  const [screen, setScreen] = useState(() => Number(localStorage.getItem("sm-dc-screen")) || 55);
  const [purpose, setPurpose] = useState(() => localStorage.getItem("sm-dc-purpose") || "");
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    localStorage.setItem("sm-dc-distance", String(distance)); localStorage.setItem("sm-dc-screen", String(screen)); localStorage.setItem("sm-dc-purpose", purpose);
    const h = setTimeout(() => post("/templates/design-check", { document: doc, width, height, distance_m: distance || 3, screen_in: screen || 55, purpose: purpose || null })
      .then((r) => { setRes(r); setErr(""); }).catch((e) => setErr(e.message)), 200);
    return () => clearTimeout(h);
  }, [doc, width, height, distance, screen, purpose]);
  const label = { error: "fix", warn: "check", tip: "tip" } as Record<string, string>;
  const badge = { error: "fault", warn: "tally", tip: "" } as Record<string, string>;
  return (
    <Modal title="Design check" onClose={onClose} footer={<button className="btn primary" onClick={onClose}>Close</button>}>
      <div className="row" style={{ gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 12 }}>
        <select className="input" style={{ width: 180 }} value={purpose} onChange={(e) => setPurpose(e.target.value)} aria-label="Screen purpose">{PURPOSE_OPTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <label className="mini">Viewed from <input className="input" style={{ width: 70 }} type="number" min={0.5} step={0.5} value={distance} onChange={(e) => setDistance(Number(e.target.value))} /> m</label>
        <label className="mini">on a <input className="input" style={{ width: 70 }} type="number" min={10} value={screen} onChange={(e) => setScreen(Number(e.target.value))} /> inch screen</label>
      </div>
      {err && <div className="banner fault">{err}</div>}
      {res && <>
        <p className="muted" style={{ marginTop: 0 }}>Text should be at least <b>{res.min_text_px}px</b> on this canvas to read from {distance} m. About {res.words} words on screen.</p>
        {res.findings.length === 0 ? <div className="banner ok">No problems found.</div> :
          <ul className="dc-list">{res.findings.map((f: any, i: number) => <li key={i}>
            <span className={`badge ${badge[f.level]}`}>{label[f.level]}</span>
            <span>{f.message}</span>
            {f.id && <button className="btn small ghost" onClick={() => onSelect(f.id)}>Select</button>}
          </li>)}</ul>}
      </>}
    </Modal>
  );
}

function bbox(els: { x: number; y: number; w: number; h: number }[]) {
  const x = Math.min(...els.map((e) => e.x)), y = Math.min(...els.map((e) => e.y));
  return { x, y, w: Math.max(...els.map((e) => e.x + e.w)) - x, h: Math.max(...els.map((e) => e.y + e.h)) - y };
}
const boxStyle = (b: { x: number; y: number; w: number; h: number }) => ({ left: b.x, top: b.y, width: b.w, height: b.h });

// Mounted widgets get a shared once-a-second tick so clocks and countdowns stay live in the editor.
const ticking = new Set<Widget>();
setInterval(() => { const n = Date.now(); ticking.forEach((w) => w.tick?.(n)); }, 1000);

/** Renders one element with the player's own renderer. Re-renders only when its content or style changes. */
function ElementView({ ctx, el, bg }: { ctx: ReturnType<typeof makeContext>; el: El; bg?: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const key = JSON.stringify({ t: el.type, s: el.style, p: el.props, w: el.w, h: el.h, o: el.opacity, m: ctx.manifest().media[String(el.props?.media_id)]?.url, d: el.props?.datasource_id ? ctx.datasource(el.props.datasource_id) : null });
  useEffect(() => {
    if (!host.current) return;
    if (el.type === "qr") {
      host.current.innerHTML = "";
      const img = document.createElement("img");
      img.src = `/api/v1/tools/qr.svg?data=${encodeURIComponent(el.props?.data || "")}`;
      img.className = "sm-fill"; img.alt = "";
      host.current.appendChild(img);
      return;
    }
    const w = buildElement(ctx, themed({ ...el, x: 0, y: 0, rotation: 0, animation: undefined }), 0);
    if (!w) { host.current.innerHTML = `<div class="st-unknown">${el.type}</div>`; return; }
    host.current.innerHTML = "";
    host.current.appendChild(w.el);
    if ((el.type === "image" || el.type === "video") && !el.props?.media_id) { w.el.classList.add("st-placeholder"); w.el.textContent = `Choose ${el.type === "video" ? "a video" : "an image"} in the inspector`; }
    if (el.type === "playlist" && !el.props?.playlist_id) { w.el.classList.add("st-placeholder"); w.el.textContent = "Choose a playlist"; }
    w.tick?.(Date.now());
    ticking.add(w);
    return () => { ticking.delete(w); w.dispose?.(); };
  }, [key]);
  return <div ref={host} className={bg ? "sm-fill st-bg" : "st-host"} />;
}

function Preview({ ctx, layout, onClose }: { ctx: ReturnType<typeof makeContext>; layout: any; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const slide = renderLayout(ctx, { ...layout, document: themed(layout.document) });
    ref.current.innerHTML = ""; ref.current.appendChild(slide.el);
    const t = setInterval(() => slide.tick?.(Date.now()), 250);
    const loop = setTimeout(() => setN((x) => x + 1), layout.duration_ms);
    return () => { clearInterval(t); clearTimeout(loop); slide.dispose(); };
  }, [n]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  return <div className="studio-preview" role="dialog" aria-label="Preview"><div ref={ref} className="preview-stage" /><div className="preview-bar"><span>Preview plays animations and timings as a player would. Live data uses the latest cached values.</span><button className="btn small" onClick={() => setN((x) => x + 1)}>Replay</button><button className="btn small primary" onClick={onClose}>Close (Esc)</button></div></div>;
}

function Layers({ doc, sel, onSelect, onToggle, onMove }: { doc: Doc; sel: string[]; onSelect: (ids: string[], add: boolean) => void; onToggle: (id: string, k: "hidden" | "locked") => void; onMove: (from: number, to: number) => void }) {
  const [dragI, setDragI] = useState<number | null>(null);
  const items = doc.elements.map((e, i) => ({ e, i })).reverse();
  return <div className="studio-scroll layers">
    {!items.length && <p className="muted">No elements yet.</p>}
    {items.map(({ e, i }) => <div key={e.id} className={`layer ${sel.includes(e.id) ? "on" : ""} ${dragI === i ? "dragging" : ""}`} draggable onDragStart={() => setDragI(i)} onDragEnd={() => setDragI(null)}
      onDragOver={(ev) => { ev.preventDefault(); if (dragI !== null && dragI !== i) { onMove(dragI, i); setDragI(i); } }} onClick={(ev) => onSelect([e.id], ev.shiftKey)}>
      <ElementIcon k={e.type === "shape" ? (e.props?.shape === "ellipse" ? "ellipse" : e.props?.shape === "line" ? "line" : "rect") : e.type} />
      <span className="layer-name">{e.name || e.type}{e.group ? <small className="muted"> grouped</small> : null}</span>
      <button className="icon-btn" aria-label={e.hidden ? "Show" : "Hide"} title={e.hidden ? "Show" : "Hide"} onClick={(ev) => { ev.stopPropagation(); onToggle(e.id, "hidden"); }}>{e.hidden ? "◌" : "●"}</button>
      <button className="icon-btn" aria-label={e.locked ? "Unlock" : "Lock"} title={e.locked ? "Unlock" : "Lock"} onClick={(ev) => { ev.stopPropagation(); onToggle(e.id, "locked"); }}>{e.locked ? "🔒" : "🔓"}</button>
    </div>)}
  </div>;
}

function Timeline({ doc, duration, sel, onSelect, onChange, onDuration, write }: { doc: Doc; duration: number; sel: string[]; onSelect: (id: string) => void; onChange: (id: string, s: number, e: number | null) => void; onDuration: (ms: number) => void; write: boolean }) {
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<{ id: string; edge: "start" | "end" | "both"; x0: number; s0: number; e0: number } | null>(null);
  const [tmp, setTmp] = useState<Record<string, [number, number]>>({});
  const pct = (ms: number) => `${(ms / duration) * 100}%`;
  const msAt = (dx: number) => (dx / (track.current?.clientWidth || 1)) * duration;
  const els = doc.elements.filter((e) => !e.hidden).slice().reverse();
  return (
    <section className="studio-timeline" onPointerMove={(ev) => {
      const d = drag.current; if (!d) return;
      const delta = Math.round(msAt(ev.clientX - d.x0) / 100) * 100;
      let s = d.s0, e = d.e0;
      if (d.edge !== "end") s = Math.max(0, Math.min(d.e0 - 500, d.s0 + delta));
      if (d.edge !== "start") e = Math.max(d.s0 + 500, Math.min(duration, d.e0 + delta));
      if (d.edge === "both") { const len = d.e0 - d.s0; s = Math.max(0, Math.min(duration - len, d.s0 + delta)); e = s + len; }
      setTmp({ [d.id]: [s, e] });
    }} onPointerUp={() => { const d = drag.current; drag.current = null; if (d && tmp[d.id]) { const [s, e] = tmp[d.id]; onChange(d.id, s, e >= duration ? null : e); } setTmp({}); }}>
      <div className="tl-head"><b>Timeline</b><label className="mini">Layout plays for<input className="input" type="number" min={1} disabled={!write} value={duration / 1000} onChange={(e) => onDuration(Math.max(1, Number(e.target.value)) * 1000)} />seconds</label>
        <span className="muted">Drag bar ends to set when each element appears and disappears.</span></div>
      <div className="tl-body">
        {els.map((e) => {
          const [s, en] = tmp[e.id] || [e.timeline?.start_ms || 0, e.timeline?.end_ms ?? duration];
          return <div key={e.id} className={`tl-row ${sel.includes(e.id) ? "on" : ""}`} onClick={() => onSelect(e.id)}>
            <span className="tl-name">{e.name || e.type}</span>
            <div className="tl-track" ref={track}>
              <div className="tl-bar" style={{ left: pct(s), width: pct(Math.min(duration, en) - s) }} onPointerDown={(ev) => { if (!write) return; ev.stopPropagation(); drag.current = { id: e.id, edge: "both", x0: ev.clientX, s0: s, e0: Math.min(duration, en) }; (ev.target as HTMLElement).setPointerCapture(ev.pointerId); }}>
                <span className="tl-grip l" onPointerDown={(ev) => { if (!write) return; ev.stopPropagation(); drag.current = { id: e.id, edge: "start", x0: ev.clientX, s0: s, e0: Math.min(duration, en) }; (ev.target as HTMLElement).setPointerCapture(ev.pointerId); }} />
                <span className="tl-label">{(s / 1000).toFixed(1)}s to {en >= duration ? "end" : `${(en / 1000).toFixed(1)}s`}</span>
                <span className="tl-grip r" onPointerDown={(ev) => { if (!write) return; ev.stopPropagation(); drag.current = { id: e.id, edge: "end", x0: ev.clientX, s0: s, e0: Math.min(duration, en) }; (ev.target as HTMLElement).setPointerCapture(ev.pointerId); }} />
              </div>
            </div>
          </div>;
        })}
      </div>
    </section>
  );
}

function ImportDesign({ onClose, onDone }: { onClose: () => void; onDone: (r: any) => void }) {
  const run = useAction();
  const [files, setFiles] = useState<File[]>([]);
  const [secs, setSecs] = useState(10);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const go = async () => {
    if (!files.length) return;
    setBusy(true);
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("page_seconds", String(secs));
    if (name.trim()) fd.append("name", name.trim());
    const r = await run(() => api("/import/design", { method: "POST", form: fd }));
    setBusy(false);
    if (r) onDone(r);
  };
  const move = (i: number, d: number) => setFiles((fs) => { const a = [...fs]; const j = i + d; if (j < 0 || j >= a.length) return fs; [a[i], a[j]] = [a[j], a[i]]; return a; });
  return <Modal title="Import designs" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!files.length || busy} onClick={go}>{busy ? "Importing…" : files.length > 1 ? `Import ${files.length} files` : "Import"}</button></>}>
    <p style={{ marginTop: 0 }}>Choose one file or several: images (WebP, PNG, JPEG, GIF, SVG), MP4 video, PDFs or PowerPoint presentations. From Canva, choose Share, Download, then any of these. Every image, page and slide becomes a layout, in the order below; when there's more than one, they also become one playlist.</p>
    <p className="muted">Imported designs are flat images or video, so their text can't be edited here. Recreate text you want to change with Studio text elements on top.</p>
    <input type="file" multiple accept=".png,.jpg,.jpeg,.gif,.svg,.webp,.mp4,.pdf,.ppt,.pptx,.pptm,.pps,.ppsx,.odp" aria-label="Files to import"
      onChange={(e) => { const picked = Array.from(e.target.files || []); setFiles((fs) => [...fs, ...picked]); e.target.value = ""; }} />
    {files.length > 0 && <ol className="import-list">{files.map((f, i) => <li key={`${f.name}-${i}`}>
      <span>{f.name}</span>
      <button className="btn small ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${f.name} up`}>Up</button>
      <button className="btn small ghost" disabled={i === files.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${f.name} down`}>Down</button>
      <button className="btn small ghost" onClick={() => setFiles((fs) => fs.filter((_, k) => k !== i))} aria-label={`Remove ${f.name}`}>Remove</button>
    </li>)}</ol>}
    <div className="row" style={{ marginTop: 12, gap: 16, flexWrap: "wrap" }}>
      <label className="mini">Name<input className="input" style={{ width: 200 }} value={name} placeholder={files[0]?.name.replace(/\.[^.]+$/, "") || ""} onChange={(e) => setName(e.target.value)} /></label>
      <label className="mini">Seconds per page<input className="input" type="number" min={1} value={secs} onChange={(e) => setSecs(Number(e.target.value))} /></label>
    </div>
  </Modal>;
}

const ICONS: Record<string, string> = {
  heading: "M4 6h16M4 12h10M4 18h12", body: "M4 7h16M4 11h16M4 15h12M4 19h8", text: "M5 6h14M12 6v13", ticker: "M3 9h18v6H3zM7 12h10",
  rect: "M4 6h16v12H4z", rounded: "M7 6h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3z", ellipse: "M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14z", line: "M4 18L20 6",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4", video: "M4 6h12v12H4zM16 10l4-2v8l-4-2", playlist: "M4 6h10M4 11h10M4 16h6M17 13l4 2.5-4 2.5z",
  clock: "M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16zM12 8v4l3 2", date: "M5 6h14v13H5zM5 10h14M9 4v4M15 4v4", countdown: "M10 3h4M12 7a7 7 0 1 0 0 14a7 7 0 1 0 0-14zM12 11v3",
  weather: "M7 17h10a4 4 0 0 0 0-8 6 6 0 0 0-11 2 3 3 0 0 0 1 6z", rss: "M5 5a14 14 0 0 1 14 14M5 11a8 8 0 0 1 8 8M6 18h.01", qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 18h2v2h-2z",
  datatable: "M4 5h16v14H4zM4 10h16M4 15h16M10 5v14", datavalue: "M5 18V9M10 18V5M15 18v-6M20 18v-9", powerbi: "M6 18V11M11 18V7M16 18V4",
  quote: "M7 7h4v4c0 3-2 5-4 6M14 7h4v4c0 3-2 5-4 6", audio: "M9 17V6l10-2v11M9 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM19 15a2 2 0 1 1-4 0 2 2 0 0 1 4 0z",
  analog: "M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16zM12 7v5l-3 2", countup: "M12 7a7 7 0 1 0 0 14a7 7 0 1 0 0-14zM12 11v3M9 3l3 2 3-2", radar: "M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l6-6",
  menu: "M5 4h14v16H5zM8 8h8M8 12h5M8 16h6M16 12h.01M16 16h.01", wayfinding: "M12 3l7 8h-4v9H9v-9H5z", arrow: "M12 3l7 8h-4v9H9v-9H5z", calendar: "M5 6h14v13H5zM5 10h14M9 4v4M15 4v4M8 14h4M8 17h7",
  room: "M6 20V5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v15M4 20h16M14 12h.01", social: "M7 10a3 3 0 1 0 0 .01M17 6a3 3 0 1 0 0 .01M17 18a3 3 0 1 0 0 .01M9.7 11l4.6-3M9.7 13l4.6 3",
  button: "M4 9h16v6H4zM9 12h6", popup: "M4 5h16v12H8l-4 3z", slides: "M4 5h16v11H4zM12 16v4M8 20h8M9 9l5 2-5 2z", office: "M5 4h10l4 4v12H5zM15 4v4h4M8 13h8M8 16h5",
  webpage: "M4 5h16v14H4zM4 9h16", youtube: "M4 7h16v10H4zM10 10l4 2-4 2z", html: "M9 8l-4 4 4 4M15 8l4 4-4 4", shape: "M4 6h16v12H4z",
};
function ElementIcon({ k }: { k: string }) {
  return <svg className="el-icon" viewBox="0 0 24 24" aria-hidden><path d={ICONS[k] || ICONS.rect} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

/** Where each screen of a screen wall starts and ends, and the strips hidden behind the frames. */
function WallGuideLines({ g, w, h, scale }: { g: WallGuides; w: number; h: number; scale: number }) {
  // Only draw when the layout is still the wall's size: after a resize the lines would mislead.
  if (w !== g.cols * g.screen_w + (g.cols - 1) * g.bezel_h_px || h !== g.rows * g.screen_h + (g.rows - 1) * g.bezel_v_px) return null;
  const cells = [];
  for (let r = 0; r < g.rows; r++) for (let c = 0; c < g.cols; c++) {
    cells.push(<div key={`${r}-${c}`} className="wall-guide" style={{ left: c * (g.screen_w + g.bezel_h_px), top: r * (g.screen_h + g.bezel_v_px), width: g.screen_w, height: g.screen_h, ["--s" as any]: 1 / scale }}>
      <span style={{ transform: `scale(${1 / scale})` }}>Screen {r * g.cols + c + 1}</span></div>);
  }
  const gaps = [];
  for (let c = 1; c < g.cols && g.bezel_h_px; c++) gaps.push(<div key={`v${c}`} className="wall-bezel" style={{ left: c * (g.screen_w + g.bezel_h_px) - g.bezel_h_px, top: 0, width: g.bezel_h_px, height: h }} />);
  for (let r = 1; r < g.rows && g.bezel_v_px; r++) gaps.push(<div key={`h${r}`} className="wall-bezel" style={{ top: r * (g.screen_h + g.bezel_v_px) - g.bezel_v_px, left: 0, height: g.bezel_v_px, width: w }} />);
  return <div className="wall-guides" aria-hidden>{gaps}{cells}</div>;
}
