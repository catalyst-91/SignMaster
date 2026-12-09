import { useRef, useState } from "react";
import { ApiError, api, del, fmtBytes, fmtDur, patch, post, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Confirm, Drawer, Empty, Field, Modal, PageHead, useAction, useToast } from "../ui";

export default function Media() {
  const { can } = useAuth();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [folder, setFolder] = useState<number | "">("");
  const qs = new URLSearchParams({ ...(q && { q }), ...(kind && { kind }), ...(folder !== "" && { folder_id: String(folder) }) }).toString();
  const { data: media, reload } = useApi<any[]>(`/media${qs ? `?${qs}` : ""}`, [qs]);
  const folders = useApi<any[]>("/media-folders");
  const [open, setOpen] = useState<number | null>(() => { const o = new URLSearchParams(location.search).get("open"); return o ? Number(o) : null; });
  const [uploads, setUploads] = useState<{ name: string; pct: number; error?: string }[]>([]);
  const [drag, setDrag] = useState(false);
  const [newFolder, setNewFolder] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEvents((m) => { if (m.type === "media_updated") reload(); }, []);
  const write = can("media.write");

  const upload = (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      const fd = new FormData();
      fd.append("files", file);
      if (folder !== "") fd.append("folder_id", String(folder));
      const idx = uploads.length;
      setUploads((u) => [...u, { name: file.name, pct: 0 }]);
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/v1/media");
      xhr.upload.onprogress = (e) => setUploads((u) => u.map((x) => (x.name === file.name ? { ...x, pct: e.loaded / e.total } : x)));
      xhr.onload = () => {
        let err: string | undefined;
        try {
          const body = JSON.parse(xhr.responseText);
          if (xhr.status >= 300) err = typeof body.detail === "string" ? body.detail : body.detail?.message || `HTTP ${xhr.status}`;
          else if (body[0]?.error) err = body[0].error;
          else if (body[0]?.duplicate) toast(`${file.name} was already in the library, so the existing copy is reused`);
        } catch { if (xhr.status >= 300) err = `HTTP ${xhr.status}`; }
        setUploads((u) => u.map((x) => (x.name === file.name ? { ...x, pct: 1, error: err } : x)));
        if (!err) setTimeout(() => setUploads((u) => u.filter((x) => x.name !== file.name)), 1500);
        reload();
      };
      xhr.onerror = () => setUploads((u) => u.map((x) => (x.name === file.name ? { ...x, error: "Network error" } : x)));
      xhr.send(fd);
      void idx;
    }
  };

  return (
    <>
      <PageHead title="Media library" sub="One shared library for every player. Videos are checked and converted to a format your players can decode; identical files are stored once."
        actions={write && <><button className="btn" onClick={() => setNewFolder("")}>New folder</button><button className="btn primary" onClick={() => input.current?.click()}>Upload files</button></>} />
      <input ref={input} type="file" multiple hidden accept="image/*,video/*,audio/*,.pdf,.svg,.html,.zip" onChange={(e) => e.target.files && upload(e.target.files)} />
      <div className="row" style={{ marginBottom: 12, flexWrap: "wrap" }}>
        <input className="input" style={{ maxWidth: 280 }} placeholder="Search media" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search media" />
        <select className="input" style={{ maxWidth: 160 }} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type"><option value="">All types</option><option value="image">Images</option><option value="video">Videos</option><option value="audio">Audio</option><option value="pdf">PDFs</option><option value="html">HTML</option></select>
        <select className="input" style={{ maxWidth: 200 }} value={folder} onChange={(e) => setFolder(e.target.value === "" ? "" : Number(e.target.value))} aria-label="Folder"><option value="">All folders</option>{folders.data?.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>
        {folder !== "" && write && <button className="btn small ghost" onClick={() => api(`/media-folders/${folder}`, { method: "DELETE" }).then(() => { setFolder(""); folders.reload(); }).catch((e) => toast(e.message, "error"))}>Delete folder</button>}
      </div>
      {write && <div className={`dropzone ${drag ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }} onClick={() => input.current?.click()} role="button" tabIndex={0}>
        Drop images, videos, audio, PDFs or Canva exports here, or click to choose files
      </div>}
      {uploads.length > 0 && <div className="panel" style={{ marginBottom: 12 }}>{uploads.map((u) => <div key={u.name} className="row" style={{ padding: "4px 0" }}><span style={{ minWidth: 220 }}>{u.name}</span>
        {u.error ? <span className="err">{u.error}</span> : <div className="progress" style={{ flex: 1 }}><span style={{ width: `${Math.round(u.pct * 100)}%` }} /></div>}</div>)}</div>}
      {media && !media.length ? <Empty title="Nothing here yet">Upload files to use them in playlists, layouts and schedules.</Empty> : (
        <div className="media-grid">
          {media?.map((m) => (
            <button key={m.id} className="media-card" onClick={() => setOpen(m.id)}>
              <div className="thumb">{m.thumbnail_url ? <img src={m.thumbnail_url} alt="" loading="lazy" /> : <span className="muted">{m.kind}</span>}
                {m.kind === "video" && m.duration_ms ? <span className="dur">{fmtDur(m.duration_ms)}</span> : null}</div>
              <div className="name" title={m.name}>{m.name}</div>
              <div className="muted meta">{m.width ? `${m.width}×${m.height}` : m.kind} {fmtBytes(m.size)}
                {m.status !== "ready" && <span className={`badge ${m.status === "error" ? "fault" : "tally"}`}>{m.status}</span>}
                {m.approval_status === "pending" && <span className="badge tally">needs approval</span>}
                {m.expires_at && <ExpiryBadge at={m.expires_at} />}</div>
            </button>
          ))}
        </div>
      )}
      {open !== null && <MediaDrawer id={open} folders={folders.data || []} onClose={() => { setOpen(null); reload(); }} />}
      {newFolder !== null && <Modal title="New folder" onClose={() => setNewFolder(null)} footer={<><button className="btn" onClick={() => setNewFolder(null)}>Cancel</button><button className="btn primary" disabled={!newFolder} onClick={() => post("/media-folders", { name: newFolder }).then(() => { setNewFolder(null); folders.reload(); })}>Create folder</button></>}>
        <Field label="Folder name"><input className="input" autoFocus value={newFolder} onChange={(e) => setNewFolder(e.target.value)} /></Field></Modal>}
    </>
  );
}

function MediaDrawer({ id, folders, onClose }: { id: number; folders: any[]; onClose: () => void }) {
  const { can } = useAuth();
  const run = useAction();
  const { data: m, reload } = useApi<any>(`/media/${id}`);
  const [f, setF] = useState<any>(null);
  const [inUse, setInUse] = useState<any>(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const rep = useRef<HTMLInputElement>(null);
  if (!m) return null;
  const form = f || { name: m.name, folder_id: m.folder_id, tags: (m.tags || []).join(", "), expires_at: m.expires_at ? m.expires_at.slice(0, 16) : "" };
  const save = () => run(() => patch(`/media/${id}`, { name: form.name, folder_id: form.folder_id, tags: form.tags.split(",").map((t: string) => t.trim()).filter(Boolean), ...(form.expires_at ? { expires_at: new Date(form.expires_at).toISOString() } : { clear_expiry: true }) }), "Media saved").then(reload);
  const tryDelete = async (force = false) => {
    try { await del(`/media/${id}${force ? "?force=true" : ""}`); onClose(); }
    catch (e) { if (e instanceof ApiError && e.status === 409) setInUse(e.detail.usage); else run(() => Promise.reject(e)); }
  };
  const replace = (file: File) => { const fd = new FormData(); fd.append("file", file); run(() => api(`/media/${id}/replace`, { form: fd, method: "POST" }), "File replaced; players update on next publish").then(reload); };
  const usage = m.usage || {};
  return (
    <Drawer title={m.name} onClose={onClose}>
      <div className="preview-box">
        {m.kind === "image" && <img src={m.file_url} alt={m.name} />}
        {m.kind === "video" && <video src={m.file_url} controls muted />}
        {m.kind === "audio" && <audio src={m.file_url} controls />}
        {!["image", "video", "audio"].includes(m.kind) && m.thumbnail_url && <img src={m.thumbnail_url} alt="" />}
      </div>
      {m.error && <div className="err" role="alert">{m.error}</div>}
      <table className="table"><tbody>
        <tr><td className="muted">Type</td><td>{m.mime} {m.codecs?.video ? `(${m.codecs.video}${m.codecs.audio ? ` / ${m.codecs.audio}` : ""})` : ""}</td></tr>
        <tr><td className="muted">Size</td><td>{fmtBytes(m.size)} {m.width ? `${m.width}×${m.height}` : ""} {m.duration_ms ? fmtDur(m.duration_ms) : ""}</td></tr>
        <tr><td className="muted">Processing</td><td>{m.status}{m.variants?.length ? `, player copy: ${m.variants.map((v: any) => `${v.profile} ${fmtBytes(v.size)}`).join(", ")}` : ""}</td></tr>
        <tr><td className="muted">Checksum</td><td className="mono" style={{ wordBreak: "break-all" }}>{m.sha256}</td></tr>
        <tr><td className="muted">Version</td><td>{m.version}</td></tr>
        <tr><td className="muted">Used in</td><td>{usage.in_use ? [...(usage.playlists || []).map((p: any) => `Playlist: ${p.name}`), ...(usage.layouts || []).map((l: any) => `Layout: ${l.name}`), ...(usage.schedules || []).map((s: any) => `Schedule: ${s.name}`)].join("; ") : "Not used"}</td></tr>
      </tbody></table>
      {can("media.write") && <>
        <Field label="Name"><input className="input" value={form.name} onChange={(e) => setF({ ...form, name: e.target.value })} /></Field>
        <div className="row">
          <Field label="Folder"><select className="input" value={form.folder_id ?? ""} onChange={(e) => setF({ ...form, folder_id: e.target.value ? Number(e.target.value) : null })}><option value="">No folder</option>{folders.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
          <Field label="Stop showing after" hint="Expired media is skipped by players."><input className="input" type="datetime-local" value={form.expires_at} onChange={(e) => setF({ ...form, expires_at: e.target.value })} /></Field>
        </div>
        <Field label="Tags"><input className="input" value={form.tags} onChange={(e) => setF({ ...form, tags: e.target.value })} placeholder="promo, winter" /></Field>
        <div className="row">
          <button className="btn primary" onClick={save}>Save</button>
          <button className="btn" onClick={() => rep.current?.click()}>Replace file</button>
          {m.approval_status === "pending" && can("content.approve") && <button className="btn" onClick={() => run(() => post(`/media/${id}/approve`), "Approved").then(reload)}>Approve</button>}
          <a className="btn ghost" href={m.file_url} download>Download</a>
          <button className="btn danger" style={{ marginLeft: "auto" }} onClick={() => setConfirmDel(true)}>Delete</button>
        </div>
        <input ref={rep} type="file" hidden onChange={(e) => e.target.files?.[0] && replace(e.target.files[0])} />
      </>}
      {m.versions?.length > 0 && <><h3 style={{ marginTop: 18 }}>Earlier versions</h3>{m.versions.map((v: any) => <div key={v.version} className="muted">Version {v.version}: {v.original_name}, {fmtBytes(v.size)}</div>)}</>}
      {confirmDel && <Confirm text={`Delete ${m.name}? You can restore it from Recently deleted for 30 days.`} onClose={() => setConfirmDel(false)} onYes={() => tryDelete(false)} />}
      {inUse && <Modal title="This file is in use" onClose={() => setInUse(null)} footer={<><button className="btn" onClick={() => setInUse(null)}>Keep it</button><button className="btn danger" onClick={() => tryDelete(true)}>Delete anyway</button></>}>
        <p style={{ marginTop: 0 }}>Deleting it removes it from:</p>
        <ul>{[...inUse.playlists.map((p: any) => `Playlist ${p.name}`), ...inUse.layouts.map((l: any) => `Layout ${l.name}`), ...inUse.schedules.map((s: any) => `Schedule ${s.name}`)].map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="muted">Players that already downloaded it keep playing their current version until the next publish.</p>
      </Modal>}
    </Drawer>
  );
}

export function ExpiryBadge({ at }: { at: string }) {
  const ms = new Date(at).getTime() - Date.now();
  if (ms <= 0) return <span className="badge fault" title={new Date(at).toLocaleString()}>expired</span>;
  const days = Math.ceil(ms / 86400000);
  if (days > 14) return null;
  return <span className="badge tally" title={new Date(at).toLocaleString()}>{days <= 1 ? "ends today" : `ends in ${days} days`}</span>;
}
