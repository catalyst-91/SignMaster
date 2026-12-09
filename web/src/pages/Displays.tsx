import { useState } from "react";
import { post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Field, Modal, PageHead, StatusDot, useAction } from "../ui";
import { DisplayBadge } from "./Players";
import { ContentPicker } from "./PlayerOptions";

const DURATIONS: [number, string][] = [[15, "15 minutes"], [30, "30 minutes"], [60, "1 hour"], [120, "2 hours"]];

/** Display control: blackout / display off / force on, for one or many players, with optional duration. */
export default function Displays() {
  const { can } = useAuth();
  const run = useAction();
  const { data: players, reload } = useApi<any[]>("/players");
  const { data: groups } = useApi<any[]>("/groups");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [pending, setPending] = useState<string | null>(null);
  const [minutes, setMinutes] = useState("");
  const [showing, setShowing] = useState(false);
  const [what, setWhat] = useState<any>(null);
  const [showMins, setShowMins] = useState(30);
  const { data: active, reload: reloadActive } = useApi<any[]>("/players/show-now/active");
  useEvents((m) => { if (m.type === "player_status") reload(); if (m.type === "event" && m.event === "show_now") { reload(); reloadActive(); } }, []);
  const showNow = () => run(() => post("/players/show-now", { player_ids: [...sel], content_type: what.type, content_id: what.id, minutes: showMins }),
    `Showing on ${sel.size} ${sel.size === 1 ? "screen" : "screens"} for ${DURATIONS.find((d) => d[0] === showMins)?.[1] || showMins + " minutes"}`).then((r) => { if (r) { setShowing(false); reload(); reloadActive(); } });
  const stop = (ids: string[]) => run(() => post("/players/show-now/stop", { player_ids: ids }), "Back on schedule").then(() => { reload(); reloadActive(); });
  const live = (players || []).filter((p) => !p.revoked);
  const selectGroup = (gid: number) => setSel(new Set(live.filter((p) => p.group_ids.includes(gid)).map((p) => p.id)));
  const apply = (state: string) => run(() => post("/players/display", { player_ids: [...sel], state, duration_minutes: minutes ? Number(minutes) : null }),
    state === "SCHEDULE" ? `${sel.size} players back on schedule` : `${sel.size} players set to ${label(state)}`).then(() => { setPending(null); reload(); });
  const ctl = can("display.control");
  return (
    <>
      <PageHead title="Displays" sub="Black out or switch off screens without touching their schedules. Choose players, pick an action, and optionally say how long it should last." />
      <div className="row" style={{ marginBottom: 12, flexWrap: "wrap" }}>
        <button className="btn small" onClick={() => setSel(new Set(live.map((p) => p.id)))}>Select all</button>
        <button className="btn small" onClick={() => setSel(new Set())}>Clear</button>
        {groups?.map((g) => <button key={g.id} className="btn small ghost" onClick={() => selectGroup(g.id)}>{g.name}</button>)}
        {ctl && <div className="row" style={{ marginLeft: "auto" }}>
          <button className="btn" disabled={!sel.size} onClick={() => { setWhat(null); setShowing(true); }}>Show something now</button>
          <button className="btn" disabled={!sel.size} onClick={() => setPending("BLACKOUT")}>Black out</button>
          <button className="btn" disabled={!sel.size} onClick={() => setPending("DISPLAY_OFF")}>Display off</button>
          <button className="btn" disabled={!sel.size} onClick={() => setPending("ACTIVE")}>Force on</button>
          <button className="btn primary" disabled={!sel.size} onClick={() => apply("SCHEDULE")}>Follow schedule</button>
        </div>}
      </div>
      {active && active.length > 0 && <section className="panel showing-now">
        <div className="panel-head"><h2>Showing now</h2></div>
        <ul className="plain-list">{active.map((a) => <li key={`${a.type}${a.id}${a.until}`}>
          <div><b>{a.name}</b> on {a.players.map((p: any) => p.name).join(", ")}
            <span className="muted"> until {new Date(a.until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}, then back to the schedule</span></div>
          {ctl && <button className="btn small" onClick={() => stop(a.players.map((p: any) => p.id))}>Stop now</button>}
        </li>)}</ul>
      </section>}
      <div className="display-grid">
        {live.map((p) => {
          const st = p.display?.commanded || "ACTIVE";
          return (
            <button key={p.id} className={`display-card ${sel.has(p.id) ? "on" : ""}`} aria-pressed={sel.has(p.id)}
              onClick={() => { const s = new Set(sel); s.has(p.id) ? s.delete(p.id) : s.add(p.id); setSel(s); }}>
              <div className={`display-face ${st !== "ACTIVE" ? "dark" : ""} ${p.orientation?.startsWith("portrait") ? "portrait" : ""}`}>
                {p.has_screenshot && st === "ACTIVE" ? <img src={`/api/v1/players/${p.id}/screenshot?t=${p.screenshot_at}`} alt="" /> : <span>{st === "ACTIVE" ? (p.status?.current?.name || "") : label(st)}</span>}
              </div>
              <div className="row" style={{ gap: 8, marginTop: 8 }}><StatusDot online={p.online} /><b style={{ textAlign: "left" }}>{p.name}</b><span style={{ marginLeft: "auto" }}><DisplayBadge p={p} /></span></div>
              {p.takeover && <div className="muted" style={{ fontSize: 13, textAlign: "left" }}>Showing {p.takeover.name} until {new Date(p.takeover.until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</div>}
              {p.manual_display_until && <div className="muted" style={{ fontSize: 13, textAlign: "left" }}>Until {new Date(p.manual_display_until).toLocaleString()}</div>}
            </button>
          );
        })}
      </div>
      {showing && (
        <Modal title={`Show something now on ${sel.size} ${sel.size === 1 ? "screen" : "screens"}`} onClose={() => setShowing(false)}
          footer={<><button className="btn" onClick={() => setShowing(false)}>Cancel</button><button className="btn primary" disabled={!what?.id} onClick={showNow}>Show it now</button></>}>
          <Field label="What to show"><ContentPicker value={what} onChange={setWhat} allowNone="Choose…" /></Field>
          <div className="field"><span>For how long</span>
            <div className="seg-ctl full" role="group" aria-label="For how long">{DURATIONS.map(([m, l]) => <button key={m} className={showMins === m ? "on" : ""} aria-pressed={showMins === m} onClick={() => setShowMins(m)}>{l}</button>)}</div>
          </div>
          <p className="muted">After that the screens go back to their schedule by themselves, even if they lose their connection. Emergency messages still take priority.</p>
        </Modal>
      )}
      {pending && (
        <Modal title={`${label(pending)} on ${sel.size} players`} onClose={() => setPending(null)}
          footer={<><button className="btn" onClick={() => setPending(null)}>Cancel</button><button className="btn primary" onClick={() => apply(pending)}>{label(pending)}</button></>}>
          <p style={{ marginTop: 0 }}>{pending === "ACTIVE" ? "Players show their scheduled content even during a scheduled blackout or display-off window." : pending === "BLACKOUT" ? "The screen goes black but stays powered, so it comes back instantly." : "Players with display power control switch the panel off. Others show black and report the request as unconfirmed."}</p>
          <Field label="Duration in minutes" hint="Leave empty to keep it until you choose Follow schedule."><input className="input" type="number" min={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} /></Field>
          <p className="muted">Emergency overrides still take priority.</p>
        </Modal>
      )}
    </>
  );
}

function label(s: string) { return ({ BLACKOUT: "Black out", DISPLAY_OFF: "Display off", ACTIVE: "Force on", SCHEDULE: "Follow schedule" } as any)[s] || s; }
