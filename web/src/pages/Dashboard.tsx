import { Link } from "react-router-dom";
import { ago, fmtBytes, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Empty, PageHead, StatusDot } from "../ui";

function greeting(name: string) {
  const h = new Date().getHours();
  const part = h < 5 ? "Hello" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return `${part}, ${name}`;
}

function summary(ov: any) {
  if (!ov.players_total) return "Let's get your first screen connected.";
  if (!ov.players_offline) return ov.players_total === 1 ? "Your screen is online." : `All ${ov.players_total} screens are online.`;
  return ov.players_offline === 1 ? "One screen is offline and could use a look." : `${ov.players_offline} screens are offline and could use a look.`;
}

const DISPLAY_LABEL: Record<string, string> = { ACTIVE: "Playing", BLACKOUT: "Blacked out", DISPLAY_OFF: "Display off", IDLE: "Nothing scheduled" };

export default function Dashboard() {
  const { me } = useAuth();
  const { data: ov, reload } = useApi<any>("/monitoring/overview");
  const { data: players, reload: rp } = useApi<any[]>("/players");
  const { data: alerts, reload: ra } = useApi<any[]>("/alerts");
  const { data: deps } = useApi<any[]>("/deployments?limit=8");
  const { can } = useAuth();
  const { data: ending } = useApi<any>(can("content.read") ? "/content/expiring?days=14" : null);
  useEvents((m) => { if (m.type === "player_status" || m.type === "event") { reload(); rp(); ra(); } }, []);
  if (!ov) return null;
  return (
    <>
      <PageHead title={greeting(me?.user.display_name || me?.user.username || "there")} sub={summary(ov)} actions={<Link className="btn primary" to="/players">Pair a player</Link>} />
      <div className="stats">
        <div className={`stat ${ov.players_offline ? "bad" : "good"}`}><b>{ov.players_online}/{ov.players_total}</b><span>Players online</span></div>
        <div className="stat"><b>{ov.display_states.BLACKOUT + ov.display_states.DISPLAY_OFF}</b><span>Screens blacked out or off</span></div>
        <div className={`stat ${ov.out_of_date ? "warn" : ""}`}><b>{ov.out_of_date}</b><span>Waiting for new content</span></div>
        <div className="stat"><b>{ov.plays_24h}</b><span>Confirmed plays in 24&nbsp;h</span></div>
        <div className="stat"><b>{fmtBytes(ov.media_bytes)}</b><span>{ov.media_count} media files</span></div>
        <div className={`stat ${ov.disk_free < 5e9 ? "warn" : ""}`}><b>{fmtBytes(ov.disk_free)}</b><span>Free server disk</span></div>
      </div>
      <div className="grid2">
        <section className="panel">
          <div className="panel-head"><h3>Players</h3><div className="actions"><Link to="/monitoring" className="btn small">Open wall</Link></div></div>
          {players && players.length ? (
            <table className="table"><tbody>
              {players.slice(0, 10).map((p) => (
                <tr key={p.id}><td><StatusDot online={p.online} /></td><td><b>{p.name}</b><div className="muted" style={{ fontSize: 13 }}>{p.status?.current?.name || DISPLAY_LABEL[p.display.commanded] || p.display.commanded || "Not reporting"}</div></td>
                  <td className="muted">{p.platform}</td><td className="muted" style={{ textAlign: "right" }}>{ago(p.last_heartbeat_at)}</td></tr>
              ))}
            </tbody></table>
          ) : <Empty title="No players yet">Open <span className="mono">/player</span> on a screen, or install a player app, then pair it with the code it shows.</Empty>}
        </section>
        <section className="panel">
          <div className="panel-head"><h3>Open alerts</h3></div>
          {alerts && alerts.length ? alerts.slice(0, 8).map((a) => (
            <div key={a.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--rule)" }}>
              <span className={`badge ${a.severity === "error" ? "fault" : "tally"}`}>{a.kind.replace(/_/g, " ")}</span> <span className="muted">{ago(a.created_at)}</span>
              <div>{a.message}</div>
            </div>
          )) : <p className="muted">Nothing needs attention.</p>}
          <div className="panel-head" style={{ marginTop: 18 }}><h3>Recent deployments</h3></div>
          {deps?.map((d) => <div key={d.id} className="row" style={{ padding: "4px 0" }}><span className={`badge ${d.status === "active" ? "live" : d.status === "failed" ? "fault" : ""}`}>{d.status}</span><b>{d.player_name}</b><span className="muted">{d.note}</span><span className="muted" style={{ marginLeft: "auto" }}>{ago(d.created_at)}</span></div>)}
        </section>
      </div>
      {ending && (ending.upcoming.length > 0 || ending.expired.some((x: any) => x.used_in.length) || ending.pending.length > 0) && <ComingDown r={ending} />}
    </>
  );
}

const KIND_PATH: Record<string, (id: number) => string> = { media: () => "/media", layout: (id) => `/studio/${id}`, schedule: () => "/schedule", playlist: () => "/playlists" };
const KIND_WORD: Record<string, string> = { media: "Media", layout: "Layout", schedule: "Schedule", playlist: "Playlist" };

function when(at: string) {
  const d = new Date(at.length === 10 ? at + "T23:59:59" : at);
  const days = Math.round((d.getTime() - Date.now()) / 86400000);
  if (days <= 0) return "today";
  if (days === 1) return "tomorrow";
  return `in ${days} days, ${d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}`;
}

function ComingDown({ r }: { r: any }) {
  const stale = r.expired.filter((x: any) => x.used_in.length);
  return (
    <section className="panel" style={{ marginTop: 18 }}>
      <div className="panel-head"><h3>Coming down soon</h3></div>
      <div className="ending-cols">
        {r.upcoming.length > 0 && <div>
          <h4>Ending in the next two weeks</h4>
          {r.upcoming.slice(0, 8).map((x: any) => <Link key={`${x.kind}${x.id}`} className="ending-row" to={KIND_PATH[x.kind](x.id)}>
            <span className="badge">{KIND_WORD[x.kind]}</span><b>{x.name}</b><span className="muted">{when(x.at)}</span></Link>)}
        </div>}
        {stale.length > 0 && <div>
          <h4>Expired but still in use</h4>
          {stale.slice(0, 6).map((x: any) => <Link key={`${x.kind}${x.id}`} className="ending-row" to={KIND_PATH[x.kind](x.id)}>
            <span className="badge fault">{KIND_WORD[x.kind]}</span><b>{x.name}</b><span className="muted">in {x.used_in.slice(0, 2).join(", ")}</span></Link>)}
          <p className="muted small">Screens skip these. Remove them, or set a new date.</p>
        </div>}
        {r.pending.length > 0 && <div>
          <h4>Waiting for approval</h4>
          {r.pending.slice(0, 6).map((x: any) => <Link key={`${x.kind}${x.id}`} className="ending-row" to={KIND_PATH[x.kind](x.id)}>
            <span className="badge tally">{KIND_WORD[x.kind]}</span><b>{x.name}</b></Link>)}
        </div>}
      </div>
    </section>
  );
}
