import { ORIENTATION_LABELS, ScreenSetupTab } from "./Fleet";
import { HealthBadge, HealthIssues, PlaybackTab, WallTab, WayfindingTab } from "./PlayerOptions";
import { useEffect, useState } from "react";
import { ago, del, fmtBytes, get, patch, post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import CastPanel from "../CastPanel";
import { Confirm, Drawer, Empty, Field, Modal, PageHead, StatusDot, Tabs, useAction } from "../ui";

export const ORIENTATIONS = ORIENTATION_LABELS;

export default function Players() {
  const { can } = useAuth();
  const { data: players, reload } = useApi<any[]>("/players");
  const { data: groups } = useApi<any[]>("/groups");
  const { data: sites } = useApi<any[]>("/sites");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<string | null>(() => new URLSearchParams(location.search).get("open"));
  const [pairing, setPairing] = useState(false);
  const [bulk, setBulk] = useState(false);
  useEvents((m) => { if (m.type === "player_status" || m.type === "event") reload(); }, []);

  const list = (players || []).filter((p) => !q || `${p.name} ${p.platform} ${p.model || ""} ${(p.tags || []).join(" ")}`.toLowerCase().includes(q.toLowerCase()));
  const toggle = (id: string) => { const s = new Set(sel); s.has(id) ? s.delete(id) : s.add(id); setSel(s); };
  const gname = (ids: number[]) => ids.map((i) => groups?.find((g) => g.id === i)?.name).filter(Boolean).join(", ");

  return (
    <>
      <PageHead title="Players" sub="Each player has its own content, schedule, orientation and display settings. Changes to one player never affect another unless you select several."
        actions={<>
          {sel.size > 0 && <button className="btn" onClick={() => setBulk(true)}>Edit {sel.size} selected</button>}
          {can("players.pair") && <button className="btn primary" onClick={() => setPairing(true)}>Pair a player</button>}
        </>} />
      <div className="row" style={{ marginBottom: 12 }}>
        <input className="input" style={{ maxWidth: 320 }} placeholder="Search players" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search players" />
        <span className="muted">{list.length} players</span>
      </div>
      {players && !players.length ? (
        <Empty title="No players paired yet" action={can("players.pair") ? <button className="btn primary" onClick={() => setPairing(true)}>Pair a player</button> : undefined}>
          On the screen, open <span className="mono">{location.origin}/player</span> or start a SIGNMASTER player app. It will show an eight-character code.
        </Empty>
      ) : (
        <div className="panel table-wrap" style={{ padding: 0 }}>
          <table className="table">
            <thead><tr>
              <th style={{ width: 32 }}><input type="checkbox" aria-label="Select all" checked={sel.size > 0 && sel.size === list.length} onChange={(e) => setSel(e.target.checked ? new Set(list.map((p) => p.id)) : new Set())} /></th>
              <th>Name</th><th>Now showing</th><th>Display</th><th>Health</th><th>Platform</th><th>Resolution</th><th>Groups</th><th>Last seen</th>
            </tr></thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id} className={`clickable ${sel.has(p.id) ? "selected" : ""}`} onClick={() => setOpen(p.id)}>
                  <td onClick={(e) => e.stopPropagation()}><input type="checkbox" aria-label={`Select ${p.name}`} checked={sel.has(p.id)} onChange={() => toggle(p.id)} /></td>
                  <td><div className="row" style={{ gap: 8 }}><StatusDot online={p.online} /><b>{p.name}</b>{p.revoked && <span className="badge fault">revoked</span>}{p.is_test_player && <span className="badge info">test</span>}</div>
                    <div className="muted" style={{ fontSize: 13 }}>{sites?.find((s) => s.id === p.site_id)?.name}</div></td>
                  <td>{p.status?.current?.name || <span className="muted">{p.status?.current?.source || "–"}</span>}</td>
                  <td><DisplayBadge p={p} /></td>
                  <td><HealthBadge p={p} /></td>
                  <td>{p.platform}<div className="muted" style={{ fontSize: 13 }}>{p.model}</div></td>
                  <td>{p.status?.resolution || "–"}<div className="muted" style={{ fontSize: 13 }}>{p.orientation}{p.resolution_override ? `, forced ${p.resolution_override}` : ""}</div></td>
                  <td className="muted">{gname(p.group_ids)}</td>
                  <td className="muted">{ago(p.last_heartbeat_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pairing && <PairModal onClose={() => { setPairing(false); reload(); }} sites={sites || []} groups={groups || []} players={players || []} />}
      {bulk && <BulkModal ids={[...sel]} groups={groups || []} onClose={() => { setBulk(false); reload(); }} />}
      {open && <PlayerDrawer id={open} onClose={() => { setOpen(null); reload(); }} groups={groups || []} sites={sites || []} players={players || []} />}
    </>
  );
}

export function DisplayBadge({ p }: { p: any }) {
  const st = p.display?.commanded;
  if (!p.online) return <span className="badge fault">offline</span>;
  if (st === "BLACKOUT") return <span className="badge tally">blackout</span>;
  if (st === "DISPLAY_OFF") return <span className="badge tally" title={p.display.power_confirmable ? "Power state reported by hardware" : "Requested; this player cannot confirm power state"}>off{p.display.power_confirmable ? "" : " (requested)"}</span>;
  return <span className="badge live">active</span>;
}

function PairModal({ onClose, sites, groups, players }: { onClose: () => void; sites: any[]; groups: any[]; players: any[] }) {
  const run = useAction();
  const { data: pending, reload } = useApi<any[]>("/pairing");
  useEvents((m) => { if (m.type === "pairing_pending") reload(); }, []);
  const [f, setF] = useState({ code: "", name: "", site_id: sites[0]?.id ?? null, group_ids: [] as number[], orientation: "landscape", replace: "" });
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    setErr(null);
    try {
      await post("/pairing/claim", { code: f.code, name: f.name, site_id: f.site_id, group_ids: f.group_ids, config: { orientation: f.orientation }, replace_player_id: f.replace || null });
      onClose();
    } catch (e: any) { setErr(e.message); }
  };
  return (
    <Modal title="Pair a player" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={f.code.replace(/\W/g, "").length !== 8 || !f.name} onClick={submit}>Pair player</button></>}>
      <p className="muted" style={{ marginTop: 0 }}>Read the eight-character code from the screen. Codes are never shown here, so only someone who can see the display can pair it.</p>
      <Field label="Pairing code"><input className="input mono" style={{ fontSize: 22, letterSpacing: ".15em", textTransform: "uppercase" }} maxLength={9} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} autoFocus placeholder="XXXX XXXX" /></Field>
      <Field label="Player name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Reception left" /></Field>
      <div className="row">
        <Field label="Site"><select className="input" value={f.site_id ?? ""} onChange={(e) => setF({ ...f, site_id: e.target.value ? Number(e.target.value) : null })}><option value="">None</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Orientation"><select className="input" value={f.orientation} onChange={(e) => setF({ ...f, orientation: e.target.value })}>{ORIENTATIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      </div>
      {groups.length > 0 && <Field label="Groups"><div className="row">{groups.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={f.group_ids.includes(g.id)} onChange={(e) => setF({ ...f, group_ids: e.target.checked ? [...f.group_ids, g.id] : f.group_ids.filter((x) => x !== g.id) })} />{g.name}</label>)}</div></Field>}
      {players.some((p) => p.revoked) && <Field label="Replace a revoked player (keeps its settings and schedules)"><select className="input" value={f.replace} onChange={(e) => setF({ ...f, replace: e.target.value })}><option value="">No, this is a new player</option>{players.filter((p) => p.revoked).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>}
      {err && <div className="err" role="alert">{err}</div>}
      <h3 style={{ marginTop: 16 }}>Waiting to be paired</h3>
      {pending?.length ? pending.map((r) => <div key={r.id} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--rule)" }}><b>{r.platform}</b><span className="muted">{r.info?.model || ""} {r.info?.resolution || ""}</span><span className="muted">{r.ip}</span><span className="muted" style={{ marginLeft: "auto" }}>{ago(r.created_at)}</span>
        <button className="btn small ghost" onClick={() => run(() => post(`/pairing/${r.id}/reject`)).then(reload)}>Reject</button></div>)
        : <p className="muted">No screens are showing a code right now.</p>}
    </Modal>
  );
}

function BulkModal({ ids, groups, onClose }: { ids: string[]; groups: any[]; onClose: () => void }) {
  const run = useAction();
  const [ch, setCh] = useState<any>({});
  const [add, setAdd] = useState<number[]>([]);
  const [rem, setRem] = useState<number[]>([]);
  const save = () => run(() => post("/players/bulk", { player_ids: ids, changes: ch, add_group_ids: add, remove_group_ids: rem }), `Updated ${ids.length} players`).then(onClose);
  return (
    <Modal title={`Edit ${ids.length} players`} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Apply to {ids.length} players</button></>}>
      <p className="muted" style={{ marginTop: 0 }}>Only the fields you change are applied. Everything else stays as it is on each player.</p>
      <div className="row">
        <Field label="Orientation"><select className="input" value={ch.orientation || ""} onChange={(e) => setCh({ ...ch, orientation: e.target.value || undefined })}><option value="">Keep current</option>{ORIENTATIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Volume"><input className="input" type="number" min={0} max={100} placeholder="Keep current" onChange={(e) => setCh({ ...ch, volume: e.target.value === "" ? undefined : Number(e.target.value) })} /></Field>
      </div>
      <Field label="Timezone"><input className="input" placeholder="Keep current" onChange={(e) => setCh({ ...ch, timezone: e.target.value || undefined })} /></Field>
      <div className="row">
        <Field label="Add to groups"><select multiple className="input" onChange={(e) => setAdd([...e.target.selectedOptions].map((o) => Number(o.value)))}>{groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}</select></Field>
        <Field label="Remove from groups"><select multiple className="input" onChange={(e) => setRem([...e.target.selectedOptions].map((o) => Number(o.value)))}>{groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}</select></Field>
      </div>
    </Modal>
  );
}

function PlayerDrawer({ id, onClose, groups, sites, players }: { id: string; onClose: () => void; groups: any[]; sites: any[]; players: any[] }) {
  const { can } = useAuth();
  const run = useAction();
  const { data: p, reload } = useApi<any>(`/players/${id}`);
  const [tab, setTab] = useState<"overview" | "settings" | "playback" | "wall" | "wayfinding" | "screen" | "schedules" | "deployments" | "logs" | "commands">("overview");
  useEvents((m) => { if ((m.type === "player_status" || m.type === "screenshot") && m.id === id) reload(); }, [id]);
  if (!p) return null;
  return (
    <Drawer title={<span className="row" style={{ gap: 10 }}><StatusDot online={p.online} />{p.name}</span>} onClose={onClose}>
      <Tabs value={tab} onChange={setTab} tabs={[["overview", "Overview"], ["settings", "Settings"], ["playback", "Playback"], ["wall", "Video wall"], ["wayfinding", "Directions"], ["screen", "Screen setup"], ["schedules", "Schedules"], ["deployments", "Deployments"], ["logs", "Logs"], ["commands", "Remote control"]]} />
      {tab === "overview" && <Overview p={p} />}
      {tab === "settings" && <PlayerSettings p={p} groups={groups} sites={sites} onSaved={reload} />}
      {tab === "playback" && <PlaybackTab p={p} onSaved={reload} />}
      {tab === "wall" && <WallTab p={p} onSaved={reload} />}
      {tab === "wayfinding" && <WayfindingTab p={p} onSaved={reload} />}
      {tab === "screen" && <ScreenSetupTab p={p} onSaved={reload} />}
      {tab === "schedules" && <PlayerSchedules p={p} players={players} />}
      {tab === "deployments" && <PlayerDeployments id={id} />}
      {tab === "logs" && <PlayerLogs id={id} />}
      {tab === "commands" && <Commands p={p} onChanged={reload} />}
      {can("players.pair") && tab === "settings" && <DangerZone p={p} players={players} onDone={onClose} />}
    </Drawer>
  );
}

function Overview({ p }: { p: any }) {
  const { data: now } = useApi<any>(`/players/${p.id}/now`);
  const st = p.status || {};
  const kv = (k: string, v: any) => <tr><td className="muted" style={{ width: 220 }}>{k}</td><td>{v ?? "–"}</td></tr>;
  return (
    <>
      <HealthIssues p={p} />
      {p.has_screenshot && <img src={`/api/v1/players/${p.id}/screenshot?t=${p.screenshot_at}`} alt={`Screenshot of ${p.name}`} style={{ width: "100%", borderRadius: 6, border: "1px solid var(--rule)", marginBottom: 12 }} />}
      <table className="table"><tbody>
        {kv("Reported now playing (confirmed)", st.current?.name || st.current?.source)}
        {kv("Scheduled now (expected)", now ? `${now.state} via ${now.source}${now.schedule_name ? `: ${now.schedule_name}` : ""}` : null)}
        {kv("Display state commanded", st.display_state)}
        {kv("Display power", p.display.power_confirmable ? st.display_power : "Not confirmable on this hardware")}
        {kv("Content version", p.active_manifest_version ? <span className="mono">{p.active_manifest_version.slice(0, 12)}</span> : null)}
        {kv("Deployment", st.deployment_status === "downloading" && st.download ? `Downloading ${fmtBytes(st.download.done)} of ${fmtBytes(st.download.total)}` : st.deployment_status)}
        {kv("Detected resolution", st.resolution)}
        {kv("Storage free", fmtBytes(st.storage_free))}
        {kv("Local cache", fmtBytes(st.cache_bytes))}
        {kv("Clock offset", st.clock_offset_ms !== undefined ? `${st.clock_offset_ms} ms` : null)}
        {kv("Platform", `${p.platform} ${p.app_version || ""}`)}
        {kv("Model / serial", [p.model, p.serial].filter(Boolean).join(" / "))}
        {kv("IP address", p.last_ip)}
        {kv("Last heartbeat", ago(p.last_heartbeat_at))}
        {kv("Uptime", st.uptime_s ? `${Math.round(st.uptime_s / 3600)} h` : null)}
        {kv("Video codecs", (p.capabilities?.video_codecs || []).join(", "))}
        {kv("Recent errors", (st.errors || []).join("; ") || "None")}
      </tbody></table>
    </>
  );
}

function PlayerSettings({ p, groups, sites, onSaved }: { p: any; groups: any[]; sites: any[]; onSaved: () => void }) {
  const run = useAction();
  const { can } = useAuth();
  const { data: playlists } = useApi<any[]>("/playlists");
  const { data: syncs } = useApi<any[]>("/sync-groups");
  const [f, setF] = useState<any>({});
  useEffect(() => setF({
    name: p.name, site_id: p.site_id, orientation: p.orientation, resolution_override: p.resolution_override || "", timezone: p.timezone || "",
    default_playlist_id: p.default_playlist_id, sync_group_id: p.sync_group_id, volume: p.volume, is_test_player: p.is_test_player,
    notes: p.notes || "", tags: (p.tags || []).join(", "), group_ids: p.group_ids, maintenance: p.maintenance || {},
  }), [p]);
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const save = () => run(() => patch(`/players/${p.id}`, { ...f, timezone: f.timezone || null, tags: f.tags.split(",").map((t: string) => t.trim()).filter(Boolean) }), "Player saved").then(onSaved);
  const ro = !can("players.manage");
  return (
    <fieldset disabled={ro} style={{ border: 0, padding: 0, margin: 0 }}>
      <Field label="Name"><input className="input" value={f.name || ""} onChange={(e) => set("name", e.target.value)} /></Field>
      <div className="row">
        <Field label="Site"><select className="input" value={f.site_id ?? ""} onChange={(e) => set("site_id", e.target.value ? Number(e.target.value) : null)}><option value="">None</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <Field label="Orientation"><select className="input" value={f.orientation} onChange={(e) => set("orientation", e.target.value)}>{ORIENTATIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      </div>
      <div className="row">
        <Field label="Resolution override" hint={`Leave empty to use the detected resolution (${p.status?.resolution || "unknown"}).`}><input className="input" placeholder="1920x1080" value={f.resolution_override} onChange={(e) => set("resolution_override", e.target.value)} /></Field>
        <Field label="Timezone" hint="Empty uses the site timezone."><input className="input" placeholder="Australia/Brisbane" value={f.timezone} onChange={(e) => set("timezone", e.target.value)} /></Field>
      </div>
      <div className="row">
        <Field label="Sync group" hint="Players in the same group switch items at the same moment."><select className="input" value={f.sync_group_id ?? ""} onChange={(e) => set("sync_group_id", e.target.value ? Number(e.target.value) : null)}><option value="">Not synchronised</option>{syncs?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
      </div>
      <div className="row">
        <Field label={`Volume (${f.volume})`}><input type="range" min={0} max={100} value={f.volume ?? 100} onChange={(e) => set("volume", Number(e.target.value))} /></Field>
        <Field label="Tags"><input className="input" value={f.tags || ""} onChange={(e) => set("tags", e.target.value)} placeholder="foyer, 4k" /></Field>
      </div>
      <Field label="Groups"><div className="row">{groups.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={(f.group_ids || []).includes(g.id)} onChange={(e) => set("group_ids", e.target.checked ? [...f.group_ids, g.id] : f.group_ids.filter((x: number) => x !== g.id))} />{g.name}</label>)}{!groups.length && <span className="muted">No groups yet.</span>}</div></Field>
      <div className="row">
        <Field label="Maintenance window start"><input className="input" type="time" value={f.maintenance?.start || ""} onChange={(e) => set("maintenance", { ...f.maintenance, start: e.target.value })} /></Field>
        <Field label="Maintenance window end"><input className="input" type="time" value={f.maintenance?.end || ""} onChange={(e) => set("maintenance", { ...f.maintenance, end: e.target.value })} /></Field>
        <label className="check"><input type="checkbox" checked={!!f.maintenance?.allow_reboot} onChange={(e) => set("maintenance", { ...f.maintenance, allow_reboot: e.target.checked })} />Allow reboots</label>
      </div>
      <label className="check" style={{ marginBottom: 12 }}><input type="checkbox" checked={!!f.is_test_player} onChange={(e) => set("is_test_player", e.target.checked)} />Use as a test player for staged deployments</label>
      <Field label="Notes"><textarea className="input" value={f.notes} onChange={(e) => set("notes", e.target.value)} /></Field>
      {!ro && <button className="btn primary" onClick={save}>Save player</button>}
    </fieldset>
  );
}

function PlayerSchedules({ p, players }: { p: any; players: any[] }) {
  const run = useAction();
  const { data } = useApi<any[]>(`/schedules?player_id=${p.id}`);
  const [targets, setTargets] = useState<string[]>([]);
  return (
    <>
      {data?.length ? <table className="table"><thead><tr><th>Schedule</th><th>Content</th><th>When</th><th>Priority</th><th>Via</th></tr></thead><tbody>
        {data.map((s) => <tr key={s.id}><td><b>{s.name}</b>{s.is_emergency && <span className="badge fault">emergency</span>}</td><td>{s.content_type}</td>
          <td className="muted">{s.start_date}{s.end_date ? ` to ${s.end_date}` : ""} {s.start_time ? `${s.start_time}–${s.end_time}` : "all day"}</td><td>{s.priority}</td>
          <td className="muted">{s.player_ids.includes(p.id) ? "Direct" : "Group"}</td></tr>)}
      </tbody></table> : <p className="muted">No schedules reach this player. It plays its fallback playlist or the idle screen.</p>}
      <h3 style={{ marginTop: 18 }}>Copy this player's schedules</h3>
      <p className="muted">Creates independent copies on the chosen players, so later edits don't affect this one.</p>
      <select multiple className="input" style={{ minHeight: 100 }} onChange={(e) => setTargets([...e.target.selectedOptions].map((o) => o.value))}>
        {players.filter((x) => x.id !== p.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
      </select>
      <button className="btn" style={{ marginTop: 8 }} disabled={!targets.length} onClick={() => run(() => post("/schedules/copy", { from_player_id: p.id, to_player_ids: targets, mode: "clone" }), "Schedules copied")}>Copy to {targets.length} players</button>
    </>
  );
}

function PlayerDeployments({ id }: { id: string }) {
  const run = useAction();
  const { data, reload } = useApi<any[]>(`/players/${id}/deployments`);
  return data?.length ? <table className="table"><thead><tr><th>Version</th><th>Status</th><th>Note</th><th>Size</th><th>Created</th><th /></tr></thead><tbody>
    {data.map((d) => <tr key={d.id}><td className="mono">{d.version.slice(0, 10)}</td><td><span className={`badge ${d.status === "active" ? "live" : d.status === "failed" ? "fault" : ""}`}>{d.status}</span></td>
      <td className="muted">{d.note}{d.warnings.length ? ` (${d.warnings.length} warnings)` : ""}</td><td>{fmtBytes(d.total_bytes)}</td><td className="muted">{ago(d.created_at)}</td>
      <td>{d.status !== "active" && d.status !== "published" && <button className="btn small" onClick={() => run(() => post("/deployments/rollback", { player_id: id, deployment_id: d.id }), "Rolled back").then(reload)}>Roll back to this</button>}</td></tr>)}
  </tbody></table> : <p className="muted">No deployments yet.</p>;
}

function PlayerLogs({ id }: { id: string }) {
  const { data, reload } = useApi<any[]>(`/players/${id}/logs`);
  return <><button className="btn small" onClick={reload} style={{ marginBottom: 8 }}>Refresh</button>
    {data?.length ? <div className="mono" style={{ maxHeight: 500, overflow: "auto" }}>{data.map((l) => <div key={l.id} style={{ color: l.level === "error" ? "#ff9a9d" : l.level === "warn" ? "var(--tally)" : undefined }}>{l.at.slice(0, 19).replace("T", " ")} [{l.level}] {l.message}</div>)}</div> : <p className="muted">No logs received.</p>}</>;
}

function Commands({ p, onChanged }: { p: any; onChanged: () => void }) {
  const run = useAction();
  const { can } = useAuth();
  const { data, reload } = useApi<any[]>(`/players/${p.id}/commands`);
  const send = (command: string, payload: any = {}) => run(() => post(`/players/${p.id}/commands`, { command, payload }), `Sent ${command.replace("_", " ")}`).then(() => { reload(); setTimeout(reload, 3000); setTimeout(onChanged, 4000); });
  const display = (state: string) => run(() => post("/players/display", { player_ids: [p.id], state }), state === "SCHEDULE" ? "Back on schedule" : `Display set to ${state.toLowerCase()}`).then(onChanged);
  return (
    <>
      <h3>Display</h3>
      <div className="row" style={{ margin: "8px 0 18px" }}>
        <button className="btn" onClick={() => display("BLACKOUT")}>Black out</button>
        <button className="btn" onClick={() => display("DISPLAY_OFF")}>Turn display off</button>
        <button className="btn" onClick={() => display("ACTIVE")}>Force on</button>
        <button className="btn primary" onClick={() => display("SCHEDULE")}>Follow schedule</button>
      </div>
      {!p.capabilities?.display_power_control && <p className="muted">This player can't control display power, so "Turn display off" shows a black screen and the server records it as requested, not confirmed.</p>}
      <h3>Player</h3>
      <div className="row" style={{ margin: "8px 0 18px" }}>
        <button className="btn" onClick={() => send("identify")}>Identify on screen</button>
        <button className="btn" onClick={() => send("sync_now")}>Check for content</button>
        <button className="btn" onClick={() => send("screenshot")} disabled={!p.capabilities?.screenshot} title={p.capabilities?.screenshot ? "" : "Not supported by this player"}>Take screenshot</button>
        <button className="btn" onClick={() => send("collect_diagnostics")}>Collect diagnostics</button>
        <button className="btn" onClick={() => send("reload")}>Reload player</button>
        {can("players.manage") && <><button className="btn" onClick={() => send("reboot")}>Reboot</button><button className="btn danger" onClick={() => send("clear_cache")}>Clear local cache</button></>}
      </div>
      <h3>Guest screen sharing</h3>
      <CastPanel playerId={p.id} canControl={can("display.control")} />
      <h3 style={{ marginTop: 18 }}>History</h3>
      {data?.map((c) => <div key={c.id} className="row" style={{ padding: "5px 0", borderBottom: "1px solid var(--rule)" }}><b>{c.command}</b><span className={`badge ${c.status === "acked" ? "live" : c.status === "failed" ? "fault" : ""}`}>{c.status}</span><span className="muted">{ago(c.created_at)}</span>
        {c.result && Object.keys(c.result).length > 0 && <details style={{ width: "100%" }}><summary className="muted">Result</summary><pre className="mono" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(c.result, null, 2)}</pre></details>}</div>)}
    </>
  );
}

function DangerZone({ p, players, onDone }: { p: any; players: any[]; onDone: () => void }) {
  const run = useAction();
  const [confirm, setConfirm] = useState<null | "revoke" | "delete">(null);
  const [dup, setDup] = useState<string[]>([]);
  return (
    <div className="panel" style={{ marginTop: 24, borderColor: "rgba(255,90,95,.35)" }}>
      <h3>Copy configuration</h3>
      <p className="muted">Copies orientation, resolution, timezone, fallback playlist, volume, maintenance window, site, groups and direct schedules.</p>
      <select multiple className="input" onChange={(e) => setDup([...e.target.selectedOptions].map((o) => o.value))}>{players.filter((x) => x.id !== p.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
      <button className="btn" style={{ marginTop: 8 }} disabled={!dup.length} onClick={() => run(() => post(`/players/${p.id}/duplicate-config`, { target_ids: dup }), "Configuration copied")}>Copy to {dup.length} players</button>
      <h3 style={{ marginTop: 18 }}>Credentials</h3>
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn danger" onClick={() => setConfirm("revoke")} disabled={p.revoked}>Revoke credential</button>
        <button className="btn danger" onClick={() => setConfirm("delete")}>Delete player</button>
      </div>
      {confirm === "revoke" && <Confirm yes="Revoke" text={`${p.name} will stop receiving content and return to its pairing screen. Its settings and schedules are kept so you can re-pair it.`} onClose={() => setConfirm(null)} onYes={() => run(() => post(`/players/${p.id}/revoke`), "Credential revoked").then(onDone)} />}
      {confirm === "delete" && <Confirm text={`Delete ${p.name} with its history? This can't be undone.`} onClose={() => setConfirm(null)} onYes={() => run(() => del(`/players/${p.id}`), "Player deleted").then(onDone)} />}
    </div>
  );
}

export async function loadPlayers() { return get<any[]>("/players"); }
