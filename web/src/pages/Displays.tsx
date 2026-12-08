import { useState } from "react";
import { post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Field, Modal, PageHead, StatusDot, useAction } from "../ui";
import { DisplayBadge } from "./Players";

/** Display control: blackout / display off / force on, for one or many players, with optional duration. */
export default function Displays() {
  const { can } = useAuth();
  const run = useAction();
  const { data: players, reload } = useApi<any[]>("/players");
  const { data: groups } = useApi<any[]>("/groups");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [pending, setPending] = useState<string | null>(null);
  const [minutes, setMinutes] = useState("");
  useEvents((m) => { if (m.type === "player_status") reload(); }, []);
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
          <button className="btn" disabled={!sel.size} onClick={() => setPending("BLACKOUT")}>Black out</button>
          <button className="btn" disabled={!sel.size} onClick={() => setPending("DISPLAY_OFF")}>Display off</button>
          <button className="btn" disabled={!sel.size} onClick={() => setPending("ACTIVE")}>Force on</button>
          <button className="btn primary" disabled={!sel.size} onClick={() => apply("SCHEDULE")}>Follow schedule</button>
        </div>}
      </div>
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
              {p.manual_display_until && <div className="muted" style={{ fontSize: 13, textAlign: "left" }}>Until {new Date(p.manual_display_until).toLocaleString()}</div>}
            </button>
          );
        })}
      </div>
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
