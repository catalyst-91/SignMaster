import { useRef, useState } from "react";
import { ago, api, del, fmtBytes, post, put, useApi } from "../api";
import { Confirm, Field, Modal, PageHead, Tabs, useAction } from "../ui";

export default function System() {
  const [tab, setTab] = useState<"status" | "updates" | "backups" | "audit">("status");
  return (
    <>
      <PageHead title="System" sub="Server health, updates, backups and the audit log." />
      <Tabs value={tab} onChange={setTab} tabs={[["status", "Status"], ["updates", "Updates"], ["backups", "Backup and restore"], ["audit", "Audit log"]]} />
      {tab === "status" && <Status />}
      {tab === "updates" && <Updates />}
      {tab === "backups" && <Backups />}
      {tab === "audit" && <Audit />}
    </>
  );
}

function Status() {
  const { data: s } = useApi<any>("/system/status");
  if (!s) return null;
  const used = 1 - s.disk_free / s.disk_total;
  const kv = (k: string, v: any) => <tr><td className="muted" style={{ width: 240 }}>{k}</td><td>{v}</td></tr>;
  return (
    <div className="grid-2">
      <section className="panel"><div className="panel-head"><h2>Server</h2></div><table className="table"><tbody>
        {kv("Version", `${s.version} (player protocol ${s.protocol})`)}
        {kv("Running for", `${Math.floor(s.uptime_s / 3600)} h ${Math.floor((s.uptime_s % 3600) / 60)} min`)}
        {kv("Host", `${s.hostname}, ${s.os}`)}
        {s.public_url && kv("Public address", <span className="mono">{s.public_url}</span>)}
        {kv(s.public_url ? "Local network address" : "Player address", s.addresses.map((a: string) => `${s.tls ? "https" : "http"}://${a}:${s.port}`).join("  "))}
        {kv("Hosting", s.cloud_mode ? "Cloud / offsite: screens anywhere connect to the public address" : "Local network")}
        {kv("Database", `${s.database}, schema ${s.schema_revision || "unknown"}`)}
        {kv("Connected players", s.connected_players)}
        {kv("Default timezone", s.timezone_default)}
        {kv("Video processing", s.ffmpeg && s.ffprobe ? "FFmpeg available" : <span className="err">FFmpeg not found: videos are stored as uploaded and not converted</span>)}
        {kv("HTTPS", s.tls ? "Enabled" : s.public_url?.startsWith("https://") ? "Handled by the tunnel or reverse proxy in front" : "Off. Fine on a private network; enable it if players connect over the internet.")}
      </tbody></table></section>
      <section className="panel"><div className="panel-head"><h2>Storage</h2></div>
        <div className="progress big"><span style={{ width: `${used * 100}%`, background: used > 0.9 ? "var(--fault)" : undefined }} /></div>
        <p>{fmtBytes(s.disk_free)} free of {fmtBytes(s.disk_total)}</p>
        <table className="table"><tbody>{kv("Data folder", <span className="mono">{s.data_dir}</span>)}{kv("Media", <span className="mono">{s.media_dir}</span>)}{kv("Backups", <span className="mono">{s.backup_dir}</span>)}</tbody></table>
        <a className="btn" href="/api/v1/export/config" download>Export configuration (JSON)</a>
      </section>
    </div>
  );
}

const INSTALL_KIND: Record<string, string> = {
  windows: "Windows installer", "linux-service": "Ubuntu service", docker: "Docker container", source: "Source checkout",
};

function Updates() {
  const run = useAction();
  const { data: u, reload, setData } = useApi<any>("/system/updates");
  const [confirm, setConfirm] = useState(false);
  if (!u) return null;
  const prefs = u.prefs || {};
  const save = (change: any) => run(() => put("/settings", { values: { updates: { ...prefs, ...change } } }), "Update settings saved").then(reload);
  const hours = Array.from({ length: 24 }, (_, h) => h);
  const inst = u.install;
  return (
    <div className="grid-2">
      <section className="panel"><div className="panel-head"><h2>This server</h2>
        <button className="btn small" onClick={() => run(() => post("/system/updates/check")).then((r) => r && setData(r))}>Check now</button></div>
        {u.available
          ? <div className="banner tally" role="status"><b>Version {u.latest} is available.</b> You are running {u.current}.
              {u.html_url && <> <a href={u.html_url} target="_blank" rel="noreferrer">What changed</a></>}</div>
          : <p>Running <b>{u.current}</b>{u.latest ? ", the latest version." : "."}</p>}
        {u.note && <p className="muted">{u.note}</p>}
        {u.error && <p className="err">{u.error}</p>}
        {inst && <p className={inst.status === "failed" ? "err" : "muted"}>
          {inst.status === "started" && `Installing ${inst.version} (started ${ago(inst.started_at)}). The server restarts when it is done.`}
          {inst.status === "installed" && `Updated to ${inst.version} ${ago(inst.finished_at)}.`}
          {inst.status === "failed" && `Updating to ${inst.version} failed${inst.error ? `: ${inst.error}` : ""}. The server kept running the previous version.`}
        </p>}
        <p className="muted">Installed as: {INSTALL_KIND[u.install_kind] || u.install_kind}. Last checked {u.checked_at ? ago(u.checked_at) : "never"}.</p>
        {u.available && (u.can_self_install
          ? <button className="btn primary" onClick={() => setConfirm(true)}>Install {u.latest} now</button>
          : <p>Update this server with: <span className="mono">{u.manual_command}</span></p>)}
        {confirm && <Confirm text={`Install ${u.latest} now? A backup is taken first. The dashboard and players pause for a minute or two while the server restarts; screens keep showing their cached content.`}
          onClose={() => setConfirm(false)} onYes={() => run(() => post("/system/updates/install")).then((r: any) => { if (r) setData(r.status); })} />}
      </section>
      <section className="panel"><div className="panel-head"><h2>Automatic updates</h2></div>
        <label className="check"><input type="checkbox" checked={prefs.check !== false} onChange={(e) => save({ check: e.target.checked })} />Check for new versions twice a day</label>
        <Field label="Server updates"><select className="input" value={prefs.server} onChange={(e) => save({ server: e.target.value })}>
          <option value="auto">Install automatically in the update window</option><option value="notify">Only tell me</option></select></Field>
        <Field label="Player updates" hint="Windows and Linux (AppImage) players and the Android APK update themselves. Browser players reload after a server update. Samsung, LG and BrightSign players are updated by reinstalling the package.">
          <select className="input" value={prefs.players} onChange={(e) => save({ players: e.target.value })}>
          <option value="auto">Update automatically in the update window</option><option value="off">Don't update players</option></select></Field>
        <div className="row">
          <Field label="Update window from"><select className="input" value={prefs.window_start} onChange={(e) => save({ window_start: Number(e.target.value) })}>{hours.map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}</select></Field>
          <Field label="to"><select className="input" value={prefs.window_end} onChange={(e) => save({ window_end: Number(e.target.value) })}>{hours.map((h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}</select></Field>
        </div>
        <p className="muted">Times are in the server's default time zone. Every download is checked against the release's published SHA-256 checksums before it is installed.</p>
        <h3>Players</h3>
        <p>{u.players.self_updating} self-updating, {u.players.behind} behind{u.players.manual ? `, ${u.players.manual} to update by hand` : ""}.</p>
        {u.players.behind > 0 && <button className="btn" onClick={() => run(() => post("/system/updates/players"), "Update sent to players").then((r: any) => r && setData(r.status))}>Update players now</button>}
      </section>
    </div>
  );
}

function Backups() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/backups");
  const [make, setMake] = useState<any>(null);
  const [restore, setRestore] = useState<any>(null);
  const [verify, setVerify] = useState<any>(null);
  const [delq, setDelq] = useState<any>(null);
  const [staged, setStaged] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const doRestore = async () => {
    const fd = new FormData();
    if (restore.file) fd.append("file", restore.file); else fd.append("backup_id", String(restore.id));
    if (restore.password) fd.append("password", restore.password);
    const r: any = await run(() => api("/backups/restore", { method: "POST", form: fd }));
    if (r) { setRestore(null); setStaged(r.next_step); reload(); }
  };
  return (
    <>
      {staged && <div className="banner tally" role="status">Restore verified and staged. A safety backup of the current data was taken. {staged}</div>}
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10 }}>
        <button className="btn" onClick={() => file.current?.click()}>Restore from file</button>
        <button className="btn primary" onClick={() => setMake({ include_media: false, password: "", note: "" })}>Back up now</button>
        <input ref={file} type="file" hidden accept=".smbak" onChange={(e) => e.target.files?.[0] && setRestore({ file: e.target.files[0], name: e.target.files[0].name, password: "" })} />
      </div>
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Backup</th><th>Size</th><th>Contents</th><th>Checked</th><th>Created</th><th /></tr></thead><tbody>
        {data?.map((b) => <tr key={b.id}><td><b className="mono">{b.filename}</b><div className="muted">{b.kind}{b.note ? `: ${b.note}` : ""}</div></td><td>{fmtBytes(b.size)}</td>
          <td className="muted">{b.includes_media ? "Database and media" : "Database and settings"}{b.encrypted ? ", encrypted" : ""}</td>
          <td>{b.verified ? <span className="badge live">verified {ago(b.verified_at)}</span> : <span className="badge">not checked</span>}</td><td className="muted">{ago(b.created_at)}</td>
          <td className="row" style={{ gap: 4 }}><button className="btn small ghost" onClick={() => b.encrypted ? setVerify({ ...b, password: "" }) : run(() => post(`/backups/${b.id}/verify`, {}), "Backup verified: all checksums match").then(reload)}>Verify</button>
            <a className="btn small ghost" href={`/api/v1/backups/${b.id}/download`}>Download</a>
            <button className="btn small ghost" onClick={() => setRestore({ id: b.id, name: b.filename, encrypted: b.encrypted, password: "" })}>Restore</button>
            <button className="btn small ghost" onClick={() => setDelq(b)}>Delete</button></td></tr>)}
        {data && !data.length && <tr><td colSpan={6} className="muted">No backups yet. Automatic backups run every day and keep the last 14.</td></tr>}
      </tbody></table></div>
      <p className="muted">Keep copies off this server: download backups or point the backup folder at a network share. Media is large; include it at least once, then back up the database daily.</p>
      {make && <Modal title="Back up now" onClose={() => setMake(null)} footer={<><button className="btn" onClick={() => setMake(null)}>Cancel</button><button className="btn primary" onClick={() => run(() => post("/backups", { include_media: make.include_media, password: make.password || null, note: make.note || null }), "Backup created").then((r) => { if (r) { setMake(null); reload(); } })}>Create backup</button></>}>
        <label className="check"><input type="checkbox" checked={make.include_media} onChange={(e) => setMake({ ...make, include_media: e.target.checked })} />Include media files</label>
        <Field label="Encryption password (optional)" hint="AES-256. Without the password the backup cannot be restored, so store it safely."><input className="input" type="password" autoComplete="new-password" value={make.password} onChange={(e) => setMake({ ...make, password: e.target.value })} /></Field>
        <Field label="Note"><input className="input" value={make.note} onChange={(e) => setMake({ ...make, note: e.target.value })} placeholder="Before upgrade" /></Field>
      </Modal>}
      {verify && <Modal title="Verify encrypted backup" onClose={() => setVerify(null)} footer={<><button className="btn" onClick={() => setVerify(null)}>Cancel</button><button className="btn primary" onClick={() => run(() => post(`/backups/${verify.id}/verify`, { password: verify.password }), "Backup verified").then(() => { setVerify(null); reload(); })}>Verify</button></>}>
        <Field label="Password"><input className="input" type="password" autoFocus value={verify.password} onChange={(e) => setVerify({ ...verify, password: e.target.value })} /></Field></Modal>}
      {restore && <Modal title={`Restore ${restore.name}`} onClose={() => setRestore(null)} footer={<><button className="btn" onClick={() => setRestore(null)}>Cancel</button><button className="btn danger" onClick={doRestore}>Verify and stage restore</button></>}>
        <p style={{ marginTop: 0 }}>The backup is checked first. If it is valid, SIGNMASTER takes a safety backup of the current data and replaces it the next time the service restarts. Players keep playing their cached content meanwhile.</p>
        <Field label="Password (if encrypted)"><input className="input" type="password" value={restore.password} onChange={(e) => setRestore({ ...restore, password: e.target.value })} /></Field>
      </Modal>}
      {delq && <Confirm text={`Delete ${delq.filename}?`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/backups/${delq.id}`), "Backup deleted").then(reload)} />}
    </>
  );
}

function Audit() {
  const [q, setQ] = useState("");
  const { data } = useApi<any[]>(`/audit?limit=500${q ? `&action=${encodeURIComponent(q)}` : ""}`, [q]);
  return (
    <>
      <input className="input" style={{ maxWidth: 300, marginBottom: 10 }} placeholder="Filter by action, for example schedule" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>Details</th><th>From</th></tr></thead><tbody>
        {data?.map((a) => <tr key={a.id}><td className="muted" title={a.at}>{new Date(a.at).toLocaleString()}</td><td>{a.actor_name || a.actor_type}</td><td className="mono">{a.action}</td><td className="muted">{a.target_type}{a.target_id ? ` ${a.target_id}` : ""}</td>
          <td className="muted mono" style={{ maxWidth: 360, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={JSON.stringify(a.detail)}>{a.detail && Object.keys(a.detail).length ? JSON.stringify(a.detail) : ""}</td><td className="muted">{a.ip}</td></tr>)}
      </tbody></table></div>
    </>
  );
}
