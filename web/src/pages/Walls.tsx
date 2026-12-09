import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { del, post, put, useApi } from "../api";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

type Tile = { row: number; col: number; player_id: string | null; player_name?: string | null; online?: boolean };
type Wall = { id?: number; name: string; site_id: number | null; rows: number; cols: number; orientation: string;
  screen_w: number; screen_h: number; bezel_h_px: number; bezel_v_px: number; tiles: Tile[]; canvas_w?: number; canvas_h?: number };

// Common menu-board arrangements. Sizes are each screen as it hangs on the wall.
const PRESETS: { key: string; label: string; rows: number; cols: number; orientation: string }[] = [
  { key: "3p", label: "3 portrait screens in a row", rows: 1, cols: 3, orientation: "portrait" },
  { key: "4p", label: "4 portrait screens in a row", rows: 1, cols: 4, orientation: "portrait" },
  { key: "2l", label: "2 landscape screens side by side", rows: 1, cols: 2, orientation: "landscape" },
  { key: "3l", label: "3 landscape screens in a row", rows: 1, cols: 3, orientation: "landscape" },
  { key: "2x2", label: "2 × 2 landscape grid", rows: 2, cols: 2, orientation: "landscape" },
];
const ORIENT: [string, string][] = [["portrait", "Portrait"], ["landscape", "Landscape"], ["portrait_flipped", "Portrait, mounted the other way up"], ["landscape_flipped", "Landscape, upside down"]];
const isPortrait = (o: string) => o.startsWith("portrait");
const blank = (): Wall => ({ name: "", site_id: null, rows: 1, cols: 3, orientation: "portrait", screen_w: 1080, screen_h: 1920, bezel_h_px: 0, bezel_v_px: 0, tiles: [] });
const canvas = (w: Wall) => [w.cols * w.screen_w + (w.cols - 1) * w.bezel_h_px, w.rows * w.screen_h + (w.rows - 1) * w.bezel_v_px];

function WallPicture({ w, onPick, active }: { w: Wall; onPick?: (r: number, c: number) => void; active?: string }) {
  const [cw, ch] = canvas(w);
  const tile = (r: number, c: number) => w.tiles.find((t) => t.row === r && t.col === c);
  return (
    <div className="wall-pic" style={{ aspectRatio: `${cw}/${ch}`, gridTemplateColumns: `repeat(${w.cols}, 1fr)`, gridTemplateRows: `repeat(${w.rows}, 1fr)`,
      columnGap: `${(w.bezel_h_px / cw) * 100}%`, rowGap: `${(w.bezel_v_px / ch) * 100}%` }}>
      {Array.from({ length: w.rows * w.cols }, (_, i) => {
        const r = Math.floor(i / w.cols), c = i % w.cols, t = tile(r, c);
        const label = t?.player_name || (t?.player_id ? "Assigned" : "Empty");
        const inner = <><span className="wall-num">{i + 1}</span><span className="wall-name">{label}</span>
          {t?.player_id && t.online !== undefined && <span className={`dot ${t.online ? "live" : "fault"}`} aria-label={t.online ? "Online" : "Offline"} />}</>;
        return onPick
          ? <button type="button" key={i} className={`wall-tile ${t?.player_id ? "set" : ""} ${active === `${r}:${c}` ? "active" : ""}`} onClick={() => onPick(r, c)}
              aria-label={`Screen ${i + 1}: ${label}`}>{inner}</button>
          : <div key={i} className={`wall-tile ${t?.player_id ? "set" : ""}`}>{inner}</div>;
      })}
    </div>
  );
}

export default function Walls() {
  const run = useAction();
  const nav = useNavigate();
  const { data: walls, reload } = useApi<Wall[]>("/walls");
  const [edit, setEdit] = useState<Wall | null>(null);
  const [delq, setDelq] = useState<Wall | null>(null);
  const add = <button className="btn primary" onClick={() => setEdit(blank())}>Set up a wall</button>;
  return (
    <>
      <PageHead title="Screen walls" sub="Join several screens into one big picture, like the menu boards above a fast-food counter. Every screen shows its own slice and changes at the same moment." actions={add} />
      {walls && !walls.length && <Empty title="No screen walls yet" action={add}>Pick an arrangement, say which player is in each spot, then design one layout that runs across all of them.</Empty>}
      <div className="wall-list">
        {walls?.map((w) => <section key={w.id} className="panel wall-card">
          <WallPicture w={w} />
          <div>
            <h2>{w.name}</h2>
            <p className="muted small">{w.rows > 1 ? `${w.rows} rows of ${w.cols}` : `${w.cols} screens in a row`}, {ORIENT.find(([k]) => k === w.orientation)?.[1].toLowerCase()}.
              {" "}Layouts for this wall are {w.canvas_w} × {w.canvas_h} pixels.</p>
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              <button className="btn small primary" onClick={() => run(() => post<any>(`/walls/${w.id}/layout`, {}), "Layout created").then((l) => l && nav(`/studio/${l.id}`))}>Design a layout for this wall</button>
              <button className="btn small" onClick={() => run(() => post(`/walls/${w.id}/identify`), "Each screen is showing its number")}>Show screen numbers</button>
              <button className="btn small ghost" onClick={() => setEdit(w)}>Edit</button>
              <button className="btn small ghost" onClick={() => setDelq(w)}>Delete</button>
            </div>
          </div>
        </section>)}
      </div>
      {edit && <WallEditor wall={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); }} />}
      {delq && <Confirm text={<>Delete <b>{delq.name}</b>? Its screens go back to showing content on their own.</>} onClose={() => setDelq(null)}
        onYes={() => run(() => del(`/walls/${delq.id}`), "Wall deleted").then(reload)} />}
    </>
  );
}

function WallEditor({ wall, onClose, onSaved }: { wall: Wall; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const { data: players } = useApi<any[]>("/players");
  const { data: sites } = useApi<any[]>("/sites");
  const [w, setW] = useState<Wall>({ ...wall, tiles: wall.tiles.map((t) => ({ row: t.row, col: t.col, player_id: t.player_id, player_name: t.player_name })) });
  const [pick, setPick] = useState<string>("0:0");
  const set = (p: Partial<Wall>) => setW((o) => {
    const n = { ...o, ...p };
    n.tiles = n.tiles.filter((t) => t.row < n.rows && t.col < n.cols);
    return n;
  });
  const shape = (rows: number, cols: number, orientation: string) => {
    const long = Math.max(w.screen_w, w.screen_h), short = Math.min(w.screen_w, w.screen_h);
    set({ rows, cols, orientation, screen_w: isPortrait(orientation) ? short : long, screen_h: isPortrait(orientation) ? long : short });
  };
  const preset = PRESETS.find((p) => p.rows === w.rows && p.cols === w.cols && p.orientation === w.orientation)?.key || "custom";
  const [pr, pc] = pick.split(":").map(Number);
  const current = w.tiles.find((t) => t.row === pr && t.col === pc);
  const assign = (pid: string) => {
    const p = players?.find((x) => x.id === pid);
    const tiles = w.tiles.filter((t) => !(t.row === pr && t.col === pc) && t.player_id !== pid);
    if (pid) tiles.push({ row: pr, col: pc, player_id: pid, player_name: p?.name });
    set({ tiles });
    // Move on to the next empty spot, which makes setting up a long row quick.
    for (let i = pr * w.cols + pc + 1; i < w.rows * w.cols; i++) {
      const r = Math.floor(i / w.cols), c = i % w.cols;
      if (!tiles.some((t) => t.row === r && t.col === c)) { setPick(`${r}:${c}`); break; }
    }
  };
  const save = () => run(() => {
    const body = { ...w, tiles: w.tiles.map(({ row, col, player_id }) => ({ row, col, player_id })) };
    return w.id ? put(`/walls/${w.id}`, body) : post("/walls", body);
  }, "Wall saved").then((r) => r && onSaved());
  const [cw, ch] = canvas(w);
  const num = (v: string, min: number, max: number) => Math.max(min, Math.min(max, Math.round(Number(v) || 0)));
  return (
    <Modal wide title={w.id ? `Edit ${wall.name}` : "Set up a screen wall"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!w.name.trim()} onClick={save}>Save wall</button></>}>
      <div className="wall-editor">
        <div className="stack">
          <Field label="Name"><input value={w.name} onChange={(e) => set({ name: e.target.value })} placeholder="Counter menu" autoFocus /></Field>
          <Field label="Arrangement">
            <select value={preset} onChange={(e) => { const p = PRESETS.find((x) => x.key === e.target.value); if (p) shape(p.rows, p.cols, p.orientation); }}>
              {PRESETS.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
              <option value="custom" disabled={preset !== "custom"}>Custom</option>
            </select>
          </Field>
          <div className="grid2">
            <Field label="Rows"><input type="number" min={1} max={16} value={w.rows} onChange={(e) => set({ rows: num(e.target.value, 1, 16) })} /></Field>
            <Field label="Screens per row"><input type="number" min={1} max={16} value={w.cols} onChange={(e) => set({ cols: num(e.target.value, 1, 16) })} /></Field>
          </div>
          <Field label="How the screens hang"><select value={w.orientation} onChange={(e) => shape(w.rows, w.cols, e.target.value)}>{ORIENT.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <div className="grid2">
            <Field label="Each screen's width" hint="Pixels, as mounted"><input type="number" value={w.screen_w} onChange={(e) => set({ screen_w: num(e.target.value, 320, 8192) })} /></Field>
            <Field label="Each screen's height"><input type="number" value={w.screen_h} onChange={(e) => set({ screen_h: num(e.target.value, 320, 8192) })} /></Field>
          </div>
          <div className="grid2">
            <Field label="Frame gap across" hint="Pixels hidden behind the frames between screens"><input type="number" min={0} max={500} value={w.bezel_h_px} onChange={(e) => set({ bezel_h_px: num(e.target.value, 0, 500) })} /></Field>
            {w.rows > 1 && <Field label="Frame gap down"><input type="number" min={0} max={500} value={w.bezel_v_px} onChange={(e) => set({ bezel_v_px: num(e.target.value, 0, 500) })} /></Field>}
          </div>
          {!!sites?.length && <Field label="Site"><select value={w.site_id ?? ""} onChange={(e) => set({ site_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Any site</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>}
        </div>
        <div className="stack">
          <p className="muted small" style={{ margin: 0 }}>Click a screen, then choose the player that's in that spot. Numbers run left to right{w.rows > 1 ? ", top row first" : ""}, as you face the wall.</p>
          <WallPicture w={w} onPick={(r, c) => setPick(`${r}:${c}`)} active={pick} />
          <Field label={`Player for screen ${pr * w.cols + pc + 1}`}>
            <select value={current?.player_id || ""} onChange={(e) => assign(e.target.value)} aria-label={`Player for screen ${pr * w.cols + pc + 1}`}>
              <option value="">No player yet</option>
              {players?.filter((p) => !w.site_id || p.site_id === w.site_id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <p className="muted small" style={{ margin: 0 }}>Layouts for this wall will be {cw} × {ch} pixels. Saving turns each player to {isPortrait(w.orientation) ? "portrait" : "landscape"} and keeps them changing in step.</p>
        </div>
      </div>
    </Modal>
  );
}
