import { useRef, useState } from "react";
import { ago, api, del, fmtBytes, post, useApi } from "../api";
import { Confirm, Field, Modal, PageHead, Tabs, useAction } from "../ui";

export default function System() {
  const [tab, setTab] = useState<"status" | "backups" | "audit">("status");
  return (
    <>
      <PageHead title="System" sub="Server health, backups and the audit log." />
      <Tabs value={tab} onChange={setTab} tabs={[["status", "Status"], ["backups", "Backup and restore"], ["audit", "Audit log"]]} />
      {tab === "status" && <Status />}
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
        {kv("Player address", s.addresses.map((a: string) => `${s.tls ? "https" : "http"}://${a}:${s.port}`).join("  "))}
        {kv("Database", `${s.database}, schema ${s.schema_revision || "unknown"}`)}
        {kv("Connected players", s.connected_players)}
        {kv("Default timezone", s.timezone_default)}
        {kv("Video processing", s.ffmpeg && s.ffprobe ? "FFmpeg available" : <span className="err">FFmpeg not found: videos are stored as uploaded and not converted</span>)}
        {kv("HTTPS", s.tls ? "Enabled" : "Off. Fine on a private network; enable it if players connect over the internet.")}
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
