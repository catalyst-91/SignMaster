// Site-level wayfinding: destinations on a north-up site plan (metres). Each screen then only needs
// its position and the direction it faces; arrows are worked out by the server per screen.
import { useState } from "react";
import { put, useApi } from "../api";
import { Field, Modal, useAction } from "../ui";
import { ContentPicker } from "./PlayerOptions";

type Dest = { name: string; category?: string; icon?: string; x?: number | null; y?: number | null; floor?: string | null; bearing_deg?: number | null; note?: string };

export function SiteOptionsModal({ site, onClose, onSaved }: { site: any; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const { data: players } = useApi<any[]>("/players");
  const [opts, setOpts] = useState<any>(site.options || {});
  const wf = opts.wayfinding || {};
  const [dests, setDests] = useState<Dest[]>(wf.destinations || []);
  const setD = (i: number, k: keyof Dest, v: any) => setDests((d) => d.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const num = (v: string) => (v === "" ? null : Number(v));
  const save = () => run(() => put(`/sites/${site.id}`, { name: site.name, timezone: site.timezone, address: site.address, notes: site.notes,
    options: { ...opts, wayfinding: { ...wf, destinations: dests.filter((d) => d.name.trim()) } } }), "Site saved").then((r) => { if (r) { onSaved(); onClose(); } });
  const here = (players || []).filter((p) => p.site_id === site.id && p.options?.wayfinding?.enabled);
  return (
    <Modal title={`${site.name}: fallback and directions`} wide onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Save site</button></>}>
      <Field label="Fallback content for every player at this site" hint="Used when a player has no fallback of its own and nothing is scheduled.">
        <ContentPicker value={opts.fallback || null} onChange={(v) => setOpts((o: any) => ({ ...o, fallback: v }))} allowNone="None" />
      </Field>
      <h3 style={{ margin: "18px 0 4px" }}>Destinations</h3>
      <p className="muted small" style={{ marginTop: 0 }}>Measure positions in metres from any fixed point (for example the main entrance), with north up. If you don't have a plan, enter a compass bearing instead. Each screen's arrows are calculated from these and the screen's position and facing.</p>
      <div className="wf-layout">
        <div className="table-wrap"><table className="table dest-table">
          <thead><tr><th>Name</th><th>Category</th><th>East (m)</th><th>North (m)</th><th>Level</th><th>or bearing °</th><th>Note</th><th /></tr></thead>
          <tbody>{dests.map((d, i) => <tr key={i}>
            <td><input className="input" value={d.name} onChange={(e) => setD(i, "name", e.target.value)} placeholder="Reception" /></td>
            <td><input className="input" value={d.category || ""} onChange={(e) => setD(i, "category", e.target.value)} placeholder="Amenities" /></td>
            <td><input className="input" type="number" value={d.x ?? ""} onChange={(e) => setD(i, "x", num(e.target.value))} /></td>
            <td><input className="input" type="number" value={d.y ?? ""} onChange={(e) => setD(i, "y", num(e.target.value))} /></td>
            <td><input className="input" value={d.floor ?? ""} onChange={(e) => setD(i, "floor", e.target.value || null)} /></td>
            <td><input className="input" type="number" min={0} max={359} value={d.bearing_deg ?? ""} onChange={(e) => setD(i, "bearing_deg", num(e.target.value))} /></td>
            <td><input className="input" value={d.note || ""} onChange={(e) => setD(i, "note", e.target.value)} placeholder="Through the glass doors" /></td>
            <td><button className="btn ghost small" aria-label={`Remove ${d.name}`} onClick={() => setDests((x) => x.filter((_, j) => j !== i))}>Remove</button></td></tr>)}</tbody>
        </table>
          <div className="row" style={{ marginTop: 10 }}><button className="btn small" onClick={() => setDests((d) => [...d, { name: "", x: null, y: null }])}>Add destination</button>
            <label className="mini">Order<select className="input" style={{ width: 160 }} value={wf.sort || "distance"} onChange={(e) => setOpts((o: any) => ({ ...o, wayfinding: { ...wf, sort: e.target.value } }))}><option value="distance">Nearest first</option><option value="name">A to Z</option><option value="manual">As listed</option></select></label></div>
        </div>
        <SitePlan dests={dests} screens={here} />
      </div>
    </Modal>
  );
}

function SitePlan({ dests, screens }: { dests: Dest[]; screens: any[] }) {
  const pts = [...dests.filter((d) => d.x != null && d.y != null).map((d) => ({ x: d.x!, y: d.y! })),
    ...screens.filter((s) => s.options.wayfinding.x != null).map((s) => ({ x: s.options.wayfinding.x, y: s.options.wayfinding.y }))];
  if (!pts.length) return <div className="plan empty-plan muted small">Enter positions to see the plan.</div>;
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const minX = Math.min(...xs) - 5, maxX = Math.max(...xs) + 5, minY = Math.min(...ys) - 5, maxY = Math.max(...ys) + 5;
  const span = Math.max(maxX - minX, maxY - minY, 10);
  const ox = (span - (maxX - minX)) / 2, oy = (span - (maxY - minY)) / 2;
  const sx = (x: number) => ((x - minX + ox) / span) * 250 + 25, sy = (y: number) => 275 - ((y - minY + oy) / span) * 250;
  return (
    <svg className="plan" viewBox="0 0 300 300" role="img" aria-label="Site plan preview">
      <text x="286" y="18" textAnchor="middle" className="plan-n">N</text><path d="M286 22 l-4 10 h8 z" className="plan-n" />
      {dests.filter((d) => d.x != null && d.y != null).map((d, i) => <g key={i}><circle cx={sx(d.x!)} cy={sy(d.y!)} r="4" className="plan-dest" /><text x={sx(d.x!) + (sx(d.x!) > 170 ? -7 : 7)} y={sy(d.y!) + 4} textAnchor={sx(d.x!) > 170 ? "end" : "start"} className="plan-label">{d.name}</text></g>)}
      {screens.filter((s) => s.options.wayfinding.x != null).map((s) => { const w = s.options.wayfinding; const x = sx(w.x), y = sy(w.y); const a = ((w.facing_deg ?? 180) - 90) * Math.PI / 180;
        return <g key={s.id}><rect x={x - 5} y={y - 5} width="10" height="10" className="plan-screen" /><line x1={x} y1={y} x2={x + Math.cos(a) * 16} y2={y + Math.sin(a) * 16} className="plan-face" /><text x={x > 170 ? x - 8 : x + 8} y={y - 8} textAnchor={x > 170 ? "end" : "start"} className="plan-label">{s.name}</text></g>; })}
    </svg>
  );
}
