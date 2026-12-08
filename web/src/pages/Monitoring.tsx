import { useEffect, useState } from "react";
import { ago, post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { PageHead, useAction } from "../ui";

/** Multiview wall: every player as a monitor tile, like a broadcast gallery. */
export default function Monitoring() {
  const run = useAction();
  const { can } = useAuth();
  const [group, setGroup] = useState<number | "">("");
  const [size, setSize] = useState<"s" | "m" | "l">("m");
  const { data: groups } = useApi<any[]>("/groups");
  const { data: wall, reload } = useApi<any[]>(`/monitoring/wall${group !== "" ? `?group_id=${group}` : ""}`, [group]);
  const { data: alerts, reload: reloadAlerts } = useApi<any[]>("/alerts");
  const [full, setFull] = useState(false);
  useEvents((m) => { if (m.type === "player_status" || m.type === "screenshot") reload(); if (m.type === "event") reloadAlerts(); }, [group]);
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [group]);
  const shootAll = () => wall && run(async () => { for (const p of wall.filter((x) => x.online && x.capabilities?.screenshot)) await post(`/players/${p.id}/commands`, { command: "screenshot" }); }, "Screenshots requested");
  const online = wall?.filter((p) => p.online).length || 0;
  return (
    <div className={full ? "mv-fullscreen" : ""}>
      {!full && <PageHead title="Monitoring wall" sub="Every player at a glance. Tiles show the last screenshot or the item the player reports it is playing." />}
      <div className="row toolbar">
        <span className="mv-count"><b>{online}</b> of {wall?.length || 0} on air</span>
        <select className="input" style={{ maxWidth: 200 }} value={group} onChange={(e) => setGroup(e.target.value === "" ? "" : Number(e.target.value))} aria-label="Group"><option value="">All players</option>{groups?.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}</select>
        <div className="seg-ctl" role="group" aria-label="Tile size">{(["s", "m", "l"] as const).map((s) => <button key={s} className={size === s ? "on" : ""} onClick={() => setSize(s)}>{{ s: "Small", m: "Medium", l: "Large" }[s]}</button>)}</div>
        {can("players.manage") && <button className="btn small" onClick={shootAll}>Refresh screenshots</button>}
        <button className="btn small" onClick={() => setFull(!full)}>{full ? "Exit full screen" : "Full screen"}</button>
      </div>
      <div className={`multiview size-${size}`}>
        {wall?.map((p) => {
          const st = p.display?.commanded || "ACTIVE";
          const cls = !p.online ? "fault" : st !== "ACTIVE" ? "dark" : "live";
          const img = p.screenshot_url || p.current_thumbnail;
          return (
            <figure key={p.id} className={`mv-tile ${cls}`}>
              <div className={`mv-screen ${p.orientation?.startsWith("portrait") ? "portrait" : ""}`}>
                {img && p.online && st === "ACTIVE" ? <img src={img} alt={`${p.name} output`} /> : null}
                {!p.online && <span className="mv-msg">No signal<small>Last seen {ago(p.last_heartbeat_at)}</small></span>}
                {p.online && st === "BLACKOUT" && <span className="mv-msg">Blackout</span>}
                {p.online && st === "DISPLAY_OFF" && <span className="mv-msg">Display off{!p.display?.power_confirmable && <small>Requested, not confirmed</small>}</span>}
                {p.online && st === "ACTIVE" && !img && <span className="mv-msg">{p.current?.name || "Idle"}</span>}
                <span className="mv-tally" aria-hidden />
              </div>
              <figcaption><b>{p.name}</b><span>{p.online ? (p.current?.name || p.current?.source || "Idle") : "Offline"}</span>
                {p.status?.deployment_status === "downloading" && <span className="badge tally">updating</span>}
                {(p.status?.errors || []).length > 0 && <span className="badge fault">{p.status.errors.length} errors</span>}</figcaption>
            </figure>
          );
        })}
      </div>
      {!full && <section className="panel" style={{ marginTop: 18 }}>
        <div className="panel-head"><h2>Open alerts</h2></div>
        {alerts?.length ? alerts.map((a) => <div key={a.id} className="list-row"><span className={`badge ${a.severity === "critical" || a.severity === "error" ? "fault" : "tally"}`}>{a.severity}</span><span style={{ flex: 1 }}>{a.message}</span><span className="muted">{ago(a.created_at)}</span>
          <button className="btn small ghost" onClick={() => run(() => post(`/alerts/${a.id}/resolve`)).then(reloadAlerts)}>Resolve</button></div>) : <p className="muted">No open alerts.</p>}
      </section>}
    </div>
  );
}
