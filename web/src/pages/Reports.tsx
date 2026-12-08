import { useState } from "react";
import { fmtDur, useApi } from "../api";
import { PageHead } from "../ui";

const isoDay = (d: Date) => d.toISOString().slice(0, 10);

export default function Reports() {
  const [start, setStart] = useState(isoDay(new Date(Date.now() - 7 * 86400000)));
  const [end, setEnd] = useState(isoDay(new Date(Date.now() + 86400000)));
  const [player, setPlayer] = useState("");
  const { data: players } = useApi<any[]>("/players");
  const qs = `start=${start}T00:00:00&end=${end}T00:00:00${player ? `&player_id=${player}` : ""}`;
  const { data: r } = useApi<any>(`/reports/playback?${qs}`, [qs]);
  const max = Math.max(1, ...(r?.by_content || []).map((c: any) => c.plays));
  return (
    <>
      <PageHead title="Proof of play" sub="Only playback that players confirmed is counted. Scheduled content a player did not report playing never appears here."
        actions={<a className="btn" href={`/api/v1/reports/playback.csv?${qs}`} download>Export CSV</a>} />
      <div className="row toolbar">
        <Field2 label="From"><input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field2>
        <Field2 label="Until"><input className="input" type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field2>
        <Field2 label="Player"><select className="input" value={player} onChange={(e) => setPlayer(e.target.value)}><option value="">All players</option>{players?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field2>
      </div>
      <div className="stats">
        <div className="stat"><b>{r?.total_plays ?? "–"}</b><span>Confirmed plays</span></div>
        <div className="stat"><b>{r?.by_content.length ?? "–"}</b><span>Different items</span></div>
        <div className="stat"><b>{r?.by_player.length ?? "–"}</b><span>Reporting players</span></div>
        <div className="stat"><b>{r ? fmtDur(r.by_player.reduce((s: number, p: any) => s + p.total_ms, 0)) : "–"}</b><span>Screen time</span></div>
      </div>
      <div className="grid-2">
        <section className="panel"><div className="panel-head"><h2>By content</h2></div>
          {r?.by_content.length ? <table className="table"><thead><tr><th>Item</th><th style={{ width: "40%" }}>Plays</th><th>Completed</th><th>Time</th><th>Players</th></tr></thead><tbody>
            {r.by_content.map((c: any, i: number) => <tr key={i}><td>{c.name || `${c.content_type} ${c.media_id ?? c.layout_id}`}</td>
              <td><div className="bar"><span style={{ width: `${(c.plays / max) * 100}%` }} /><b>{c.plays}</b></div></td>
              <td>{Math.round((c.completed / c.plays) * 100)}%</td><td>{fmtDur(c.total_ms)}</td><td>{c.players}</td></tr>)}
          </tbody></table> : <p className="muted">No confirmed playback in this period.</p>}
        </section>
        <section className="panel"><div className="panel-head"><h2>By player</h2></div>
          {r?.by_player.length ? <table className="table"><thead><tr><th>Player</th><th>Plays</th><th>Time</th></tr></thead><tbody>
            {r.by_player.map((p: any) => <tr key={p.player_id}><td>{p.name}</td><td>{p.plays}</td><td>{fmtDur(p.total_ms)}</td></tr>)}
          </tbody></table> : <p className="muted">No players reported playback.</p>}
        </section>
      </div>
    </>
  );
}

function Field2({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="field inline"><span>{label}</span>{children}</label>;
}
