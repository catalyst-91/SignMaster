import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ago, get, post, useEvents } from "../api";
import { useAuth } from "../auth";
import CastPanel, { type CastStatus, spaced } from "../CastPanel";

/** Phone app: the urgent things only. Every button calls the same API as the full dashboard. */

type Summary = {
  can: { broadcast: boolean; commands: boolean; reboot: boolean; switches: boolean; approve: boolean; upload: boolean; schedule: boolean };
  players: { total: number; online: number; attention: { id: string; name: string; site: string | null; online: boolean; last_seen: string | null; problems: string[]; has_screenshot: boolean; screenshot_at: string | null }[] };
  broadcasts: { id: number; title: string; message: string; level: string; created_at: string }[];
  presets: { key: string; title: string; level: string; message: string; style: any }[];
  sites: { id: number; name: string }[];
  switches: { id: number; name: string; state: boolean | null; on_until: string | null }[];
  pending: { kind: string; id: number; name: string; thumbnail: string | null; since: string | null }[];
  showing: { type: string; id: number; name: string; until: string; players: { id: string; name: string }[] }[];
  screens: { id: string; name: string; site_id: number | null }[];
};

function usePhoneHead() {
  useEffect(() => {
    const add = (tag: string, attrs: Record<string, string>) => {
      const el = document.createElement(tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      el.dataset.phone = "1";
      document.head.appendChild(el);
    };
    add("link", { rel: "manifest", href: "/phone.webmanifest" });
    add("link", { rel: "apple-touch-icon", href: "/apple-touch-icon.png" });
    add("meta", { name: "apple-mobile-web-app-capable", content: "yes" });
    add("meta", { name: "mobile-web-app-capable", content: "yes" });
    add("meta", { name: "apple-mobile-web-app-title", content: "Signmaster" });
    add("meta", { name: "theme-color", content: "#2b2a6b" });
    const title = document.title;
    document.title = "Signmaster";
    document.body.classList.add("phone-body");
    return () => { document.querySelectorAll("[data-phone]").forEach((n) => n.remove()); document.title = title; document.body.classList.remove("phone-body"); };
  }, []);
}

export default function Phone() {
  usePhoneHead();
  const { me, logout } = useAuth();
  const [s, setS] = useState<Summary | null>(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [sheet, setSheet] = useState<null | { preset?: Summary["presets"][number] }>(null);
  const [showSheet, setShowSheet] = useState(false);
  const [castSheet, setCastSheet] = useState<string | null>(null);
  const [uploadSheet, setUploadSheet] = useState(false);
  const [casts, setCasts] = useState<CastStatus[]>([]);
  const loadCasts = useCallback(() => get<CastStatus[]>("/cast/screens").then(setCasts).catch(() => undefined), []);
  useEffect(() => { loadCasts(); }, [loadCasts]);
  const timer = useRef<number>();
  const load = useCallback(() => get<Summary>("/phone/summary").then((d) => { setS(d); setErr(""); }).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); const t = window.setInterval(load, 20000); const v = () => document.visibilityState === "visible" && load(); document.addEventListener("visibilitychange", v); return () => { clearInterval(t); document.removeEventListener("visibilitychange", v); }; }, [load]);
  useEvents(() => { clearTimeout(timer.current); timer.current = window.setTimeout(() => { load(); loadCasts(); }, 600); }, [load, loadCasts]);
  const say = (t: string) => { setNote(t); window.setTimeout(() => setNote((n) => (n === t ? "" : n)), 4000); };
  const act = async (fn: () => Promise<any>, ok: string) => { try { await fn(); say(ok); load(); return true; } catch (e: any) { say(e.message || String(e)); return false; } };

  if (!s) return <div className="phone"><PhoneTop name={me?.user.display_name || me?.user.username} onLogout={logout} />{err ? <p className="ph-err" role="alert">{err}</p> : <p className="ph-muted">Loading…</p>}</div>;
  const down = s.players.attention.filter((p) => !p.online).length;
  const sick = s.players.attention.length - down;

  return (
    <div className="phone">
      <PhoneTop name={me?.user.display_name || me?.user.username} onLogout={logout} />

      <section className={`ph-status ${s.players.attention.length ? "warn" : "ok"}`} aria-live="polite">
        <strong>{s.players.total === 0 ? "No screens yet" : s.players.attention.length ? `${s.players.attention.length} of ${s.players.total} screens need a look` : `All ${s.players.total} screens are playing`}</strong>
        <span>{[down && `${down} offline`, sick && `${sick} with a problem`].filter(Boolean).join(", ") || `${s.players.online} online`}</span>
      </section>

      {s.broadcasts.map((b) => <Live key={b.id} b={b} canClear={s.can.broadcast} onClear={() => act(() => post(`/broadcasts/${b.id}/clear`), "Emergency message cleared")} />)}

      {s.can.broadcast && <button className="ph-emergency" onClick={() => setSheet({})}>Send an emergency message</button>}

      {s.showing.map((g) => <section key={`${g.type}${g.id}${g.until}`} className="ph-card ph-showing">
        <span className="ph-muted">Showing now until {new Date(g.until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span>
        <b>{g.name}</b><span className="ph-muted">on {g.players.map((p) => p.name).join(", ")}</span>
        {s.can.commands && <button className="ph-btn" onClick={() => act(() => post("/players/show-now/stop", { player_ids: g.players.map((p) => p.id) }), "Back on schedule")}>Stop and go back to the schedule</button>}
      </section>)}

      {s.can.commands && s.screens.length > 0 && <button className="ph-btn wide ph-show" onClick={() => setShowSheet(true)}>Show something now</button>}

      {s.can.upload && (s.can.commands || s.can.schedule) && s.screens.length > 0 && <button className="ph-btn wide ph-show" onClick={() => setUploadSheet(true)}>Put photos or files on screens</button>}

      {s.can.commands && s.screens.length > 0 && <section className="ph-card">
        <h2>Guest screen sharing</h2>
        {casts.length === 0 ? <p className="ph-muted">Off on every screen.</p> :
          <ul className="ph-list">{casts.map((c) => <li key={c.player_id}><button className="ph-row ph-row-btn" onClick={() => setCastSheet(c.player_id)}>
            <span className={`ph-dot ${c.guest ? "live" : "on"}`} aria-hidden />
            <div><b>{c.name}</b><span className="ph-muted">{c.guest ? `${c.guest.name} is sharing` : `Code ${c.code ? spaced(c.code) : ""}`}{c.until ? `, until ${new Date(c.until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : ""}</span></div>
            <span className="ph-chev" aria-hidden>›</span></button></li>)}</ul>}
        <button className="ph-btn wide" onClick={() => setCastSheet("")}>Let a guest share to a screen</button>
      </section>}

      {s.players.attention.length > 0 && <section className="ph-card">
        <h2>Screens needing a look</h2>
        <ul className="ph-list">{s.players.attention.map((p) => <ScreenRow key={p.id} p={p} can={s.can} act={act} />)}</ul>
      </section>}

      {s.switches.length > 0 && <section className="ph-card">
        <h2>Switches</h2>
        <ul className="ph-list">{s.switches.map((c) => <li key={c.id} className="ph-row">
          <div><b>{c.name}</b><span className="ph-muted">{c.state ? (c.on_until ? `On until ${new Date(c.on_until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : "On") : "Off"}</span></div>
          <label className="ph-switch"><input type="checkbox" role="switch" checked={!!c.state} disabled={!s.can.switches} aria-label={c.name} onChange={(e) => act(() => post(`/conditions/${c.id}/set`, { state: e.target.checked }), `${c.name} turned ${e.target.checked ? "on" : "off"}`)} /><span /></label>
        </li>)}</ul>
      </section>}

      {s.can.approve && <section className="ph-card">
        <h2>Waiting for approval</h2>
        {s.pending.length === 0 ? <p className="ph-muted">Nothing is waiting.</p> :
          <ul className="ph-list">{s.pending.map((x) => <li key={`${x.kind}${x.id}`} className="ph-row ph-approve">
            {x.thumbnail ? <img src={x.thumbnail} alt="" /> : <span className="ph-thumb" aria-hidden />}
            <div><b>{x.name}</b><span className="ph-muted">{{ media: "Media", layout: "Layout", playlist: "Playlist" }[x.kind]}{x.since ? `, ${ago(x.since)}` : ""}</span></div>
            <div className="ph-btns">
              <button className="ph-btn" onClick={() => act(() => post(`/${x.kind === "media" ? "media" : x.kind + "s"}/${x.id}/approve?approved=false`), `${x.name} rejected`)}>Reject</button>
              <button className="ph-btn primary" onClick={() => act(() => post(`/${x.kind === "media" ? "media" : x.kind + "s"}/${x.id}/approve`), `${x.name} approved`)}>Approve</button>
            </div>
          </li>)}</ul>}
      </section>}

      <p className="ph-foot"><Link to="/">Open the full dashboard</Link></p>
      {note && <div className="ph-toast" role="status">{note}</div>}
      {castSheet !== null && <CastSheet s={s} start={castSheet} onClose={() => { setCastSheet(null); loadCasts(); }} onChange={loadCasts} />}
      {uploadSheet && <UploadSheet s={s} onClose={() => setUploadSheet(false)} onDone={(msg) => { setUploadSheet(false); say(msg); load(); }} />}
      {showSheet && <ShowSheet s={s} onClose={() => setShowSheet(false)} onSend={async (body) => { if (await act(() => post("/players/show-now", body), `Showing ${body.name}`)) setShowSheet(false); }} />}
      {sheet && <BroadcastSheet s={s} start={sheet.preset} onClose={() => setSheet(null)} onSent={async (body) => { if (await act(() => post("/broadcasts", body), "Emergency message sent")) setSheet(null); }} />}
    </div>
  );
}

function PhoneTop({ name, onLogout }: { name?: string; onLogout: () => void }) {
  return <header className="ph-top"><span className="ph-mark" aria-hidden /><b>Signmaster</b><span className="ph-who">{name}</span><button className="ph-link" onClick={onLogout}>Sign out</button></header>;
}

function Live({ b, canClear, onClear }: { b: Summary["broadcasts"][number]; canClear: boolean; onClear: () => void }) {
  const [sure, setSure] = useState(false);
  return <section className={`ph-live lvl-${b.level}`} role="alert">
    <span className="ph-live-tag">Showing now, {ago(b.created_at)}</span>
    <b>{b.title}</b>{b.message && <p>{b.message}</p>}
    {canClear && (sure ? <div className="ph-btns"><button className="ph-btn" onClick={() => setSure(false)}>Keep showing</button><button className="ph-btn light" onClick={onClear}>Yes, clear it</button></div>
      : <button className="ph-btn light" onClick={() => setSure(true)}>Clear from screens</button>)}
  </section>;
}

function ScreenRow({ p, can, act }: { p: Summary["players"]["attention"][number]; can: Summary["can"]; act: (fn: () => Promise<any>, ok: string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [shot, setShot] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false);
  const cmd = (command: string, ok: string) => act(() => post(`/players/${p.id}/commands`, { command }), ok);
  const screenshot = async () => {
    const before = p.screenshot_at;
    if (!(await cmd("screenshot", "Asked the screen for a screenshot"))) return;
    setWaiting(true);
    for (let i = 0; i < 12; i++) {
      await new Promise((r) => setTimeout(r, 2500));
      const cur = await get<any>(`/players/${p.id}`).catch(() => null);
      if (cur?.screenshot_at && cur.screenshot_at !== before) { setShot(`/api/v1/players/${p.id}/screenshot?t=${Date.now()}`); break; }
    }
    setWaiting(false);
  };
  return <li className="ph-screen">
    <button className="ph-row ph-row-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
      <span className={`ph-dot ${p.online ? "warn" : "off"}`} aria-hidden />
      <div><b>{p.name}</b><span className="ph-muted">{p.online ? p.problems.join("; ") : (p.last_seen ? `Offline, last seen ${ago(p.last_seen)}` : "Hasn't connected yet")}{p.site ? ` · ${p.site}` : ""}</span></div>
      <span className="ph-chev" aria-hidden>{open ? "−" : "+"}</span>
    </button>
    {open && <div className="ph-screen-actions">
      {!p.online && <p className="ph-muted">Commands wait until the screen is back online. Check its power and network.</p>}
      {can.commands && <div className="ph-btns wrap">
        <button className="ph-btn" onClick={() => cmd("reload", "Reload sent")}>Reload content</button>
        <button className="ph-btn" onClick={() => cmd("identify", "Showing the screen's name on it")}>Show name on screen</button>
        {p.online && <button className="ph-btn" disabled={waiting} onClick={screenshot}>{waiting ? "Waiting for screenshot…" : "See the screen"}</button>}
        {can.reboot && <button className="ph-btn" onClick={() => cmd("reboot", "Restart sent")}>Restart device</button>}
      </div>}
      {(shot || (p.has_screenshot && !waiting)) && <img className="ph-shot" src={shot || `/api/v1/players/${p.id}/screenshot`} alt={`Screenshot of ${p.name}`} />}
      {!shot && p.has_screenshot && <span className="ph-muted">Screenshot from {ago(p.screenshot_at)}</span>}
    </div>}
  </li>;
}

function BroadcastSheet({ s, start, onClose, onSent }: { s: Summary; start?: Summary["presets"][number]; onClose: () => void; onSent: (body: any) => void }) {
  const [preset, setPreset] = useState(start || null);
  const [title, setTitle] = useState(start?.title || "");
  const [message, setMessage] = useState(start?.message || "");
  const [level, setLevel] = useState(start?.level || "warning");
  const [where, setWhere] = useState<string>("all");
  const [sure, setSure] = useState(false);
  const pick = (p: Summary["presets"][number] | null) => { setPreset(p); setTitle(p?.title || ""); setMessage(p?.message || ""); setLevel(p?.level || "warning"); setSure(false); };
  const chosen = preset !== null;
  const whereLabel = where === "all" ? "every screen" : `screens at ${s.sites.find((x) => String(x.id) === where)?.name}`;
  return <div className="ph-sheet-bg" onClick={onClose}>
    <div className="ph-sheet" role="dialog" aria-modal="true" aria-label="Send an emergency message" onClick={(e) => e.stopPropagation()}>
      <div className="ph-sheet-head"><b>Emergency message</b><button className="ph-link" onClick={onClose}>Cancel</button></div>
      {!chosen ? <>
        <div className="ph-presets">{s.presets.map((p) => <button key={p.key} className={`ph-preset lvl-${p.level}`} onClick={() => pick(p)}><b>{p.title}</b><span>{p.message}</span></button>)}</div>
        <button className="ph-btn wide" onClick={() => pick({ key: "custom", title: "", level: "warning", message: "", style: { layout: "banner" } })}>Write my own</button>
      </> : <>
        <label className="ph-field">Heading<input value={title} onChange={(e) => { setTitle(e.target.value); setSure(false); }} maxLength={200} /></label>
        <label className="ph-field">Message<textarea rows={3} value={message} onChange={(e) => { setMessage(e.target.value); setSure(false); }} maxLength={2000} /></label>
        <label className="ph-field">Show on<select value={where} onChange={(e) => { setWhere(e.target.value); setSure(false); }}>
          <option value="all">Every screen</option>{s.sites.map((x) => <option key={x.id} value={x.id}>Screens at {x.name}</option>)}</select></label>
        {!sure ? <button className="ph-emergency" disabled={!title.trim()} onClick={() => setSure(true)}>Send to {whereLabel}</button>
          : <div className="ph-confirm"><p>This covers {whereLabel} straight away, until you clear it.</p>
            <button className="ph-emergency" onClick={() => onSent({ title: title.trim(), message, level, style: preset?.style || { layout: "banner" }, scope: where === "all" ? "all" : "sites", target_ids: where === "all" ? [] : [Number(where)] })}>Yes, send it now</button></div>}
        <button className="ph-link back" onClick={() => pick(null)}>Choose a different message</button>
      </>}
    </div>
  </div>;
}

function ShowSheet({ s, onClose, onSend }: { s: Summary; onClose: () => void; onSend: (body: any) => void }) {
  const [items, setItems] = useState<{ type: string; id: number; name: string }[] | null>(null);
  const [q, setQ] = useState("");
  const [pick, setPick] = useState<{ type: string; id: number; name: string } | null>(null);
  const [where, setWhere] = useState("all");
  const [mins, setMins] = useState(30);
  useEffect(() => {
    Promise.all([get<any[]>("/layouts"), get<any[]>("/playlists"), get<any[]>("/media")]).then(([l, p, m]) => setItems([
      ...l.map((x) => ({ type: "layout", id: x.id, name: x.name, ok: x.approval_status !== "pending" })),
      ...p.map((x) => ({ type: "playlist", id: x.id, name: x.name, ok: x.approval_status !== "pending" })),
      ...m.filter((x) => x.status === "ready").map((x) => ({ type: "media", id: x.id, name: x.name, ok: x.approval_status !== "pending" })),
    ].filter((x) => x.ok))).catch(() => setItems([]));
  }, []);
  const ids = where === "all" ? s.screens.map((x) => x.id) : where.startsWith("site:") ? s.screens.filter((x) => String(x.site_id) === where.slice(5)).map((x) => x.id) : [where];
  const shown = (items || []).filter((x) => x.name.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 40);
  const kind = (t: string) => ({ layout: "Design", playlist: "Playlist", media: "File" } as any)[t];
  return <div className="ph-sheet-bg" onClick={onClose}>
    <div className="ph-sheet" role="dialog" aria-modal="true" aria-label="Show something now" onClick={(e) => e.stopPropagation()}>
      <div className="ph-sheet-head"><b>Show something now</b><button className="ph-link" onClick={onClose}>Cancel</button></div>
      {!pick ? <>
        <label className="ph-field">Find it<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name of a design, playlist or file" /></label>
        {items === null ? <p className="ph-muted">Loading…</p> : shown.length === 0 ? <p className="ph-muted">Nothing matches.</p> :
          <ul className="ph-list">{shown.map((x) => <li key={x.type + x.id}><button className="ph-row ph-row-btn" onClick={() => setPick(x)}><div><b>{x.name}</b><span className="ph-muted">{kind(x.type)}</span></div><span className="ph-chev" aria-hidden>›</span></button></li>)}</ul>}
      </> : <>
        <div className="ph-picked"><span className="ph-muted">{kind(pick.type)}</span><b>{pick.name}</b></div>
        <label className="ph-field">Show on<select value={where} onChange={(e) => setWhere(e.target.value)}>
          <option value="all">Every screen</option>
          {s.sites.map((x) => <option key={x.id} value={`site:${x.id}`}>Screens at {x.name}</option>)}
          {s.screens.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select></label>
        <div className="ph-field">For how long<div className="ph-chips" role="group" aria-label="For how long">{[[15, "15 min"], [30, "30 min"], [60, "1 hour"], [120, "2 hours"]].map(([m, l]) => <button key={m} className={mins === m ? "on" : ""} aria-pressed={mins === m} onClick={() => setMins(m as number)}>{l}</button>)}</div></div>
        <p className="ph-muted">Then the screens go back to their schedule by themselves.</p>
        <button className="ph-btn primary wide" disabled={!ids.length} onClick={() => onSend({ player_ids: ids, content_type: pick.type, content_id: pick.id, minutes: mins, name: pick.name })}>Show it on {ids.length} {ids.length === 1 ? "screen" : "screens"}</button>
        <button className="ph-link back" onClick={() => setPick(null)}>Choose something else</button>
      </>}
    </div>
  </div>;
}

function CastSheet({ s, start, onClose, onChange }: { s: Summary; start: string; onClose: () => void; onChange: () => void }) {
  const [id, setId] = useState(start);
  const name = s.screens.find((x) => x.id === id)?.name;
  return <div className="ph-sheet-bg" onClick={onClose}>
    <div className="ph-sheet" role="dialog" aria-modal="true" aria-label="Guest screen sharing" onClick={(e) => e.stopPropagation()}>
      <div className="ph-sheet-head"><b>{name ? `Sharing to ${name}` : "Guest screen sharing"}</b><button className="ph-link" onClick={onClose}>Done</button></div>
      {!id ? <>
        <p className="ph-muted">Which screen should guests share to?</p>
        <ul className="ph-list">{s.screens.map((x) => <li key={x.id}><button className="ph-row ph-row-btn" onClick={() => setId(x.id)}><div><b>{x.name}</b></div><span className="ph-chev" aria-hidden>›</span></button></li>)}</ul>
      </> : <>
        <CastPanel playerId={id} canControl={s.can.commands} onChange={onChange} compact />
        {!start && <button className="ph-link back" onClick={() => setId("")}>Choose a different screen</button>}
      </>}
    </div>
  </div>;
}

const PHONE_ACCEPT = "image/*,video/*,.webp,.pdf,.ppt,.pptx,.pps,.ppsx,.odp";
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
type Pick = { key: number; file: File; preview: string | null; pct: number; id?: number; ready?: boolean; error?: string };

/** Upload from the phone, then show it now or schedule it, on whichever screens are chosen. */
function UploadSheet({ s, onClose, onDone }: { s: Summary; onClose: () => void; onDone: (msg: string) => void }) {
  const [picks, setPicks] = useState<Pick[]>([]);
  const [action, setAction] = useState<"show_now" | "schedule">(s.can.commands ? "show_now" : "schedule");
  const [screens, setScreens] = useState<string[]>([]);
  const [everyScreen, setEveryScreen] = useState(false);
  const [mins, setMins] = useState(30);
  const [secs, setSecs] = useState(10);
  const [name, setName] = useState("");
  const today = new Date().toLocaleDateString("en-CA");
  const [start, setStart] = useState(today);
  const [end, setEnd] = useState("");
  const [allDay, setAllDay] = useState(true);
  const [from, setFrom] = useState("09:00");
  const [to, setTo] = useState("17:00");
  const [days, setDays] = useState("0123456");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const keyRef = useRef(0);
  const live = useRef(true);
  const previews = useRef<string[]>([]);
  useEffect(() => () => { live.current = false; previews.current.forEach((u) => URL.revokeObjectURL(u)); }, []);

  const patchPick = (key: number, x: Partial<Pick>) => setPicks((ps) => ps.map((p) => (p.key === key ? { ...p, ...x } : p)));
  const send = (p: Pick) => new Promise<void>((resolve) => {
    const fd = new FormData();
    fd.append("files", p.file);
    fd.append("page_seconds", String(secs));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/media");
    xhr.upload.onprogress = (e) => patchPick(p.key, { pct: e.loaded / e.total });
    xhr.onload = async () => {
      let body: any = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* shown below */ }
      if (xhr.status >= 300 || !body?.[0]?.id) {
        patchPick(p.key, { error: body?.[0]?.error || (typeof body?.detail === "string" ? body.detail : `Upload failed (${xhr.status})`) });
        return resolve();
      }
      const id = body[0].id;
      patchPick(p.key, { id, pct: 1 });
      // Videos are converted and PDFs or slides turned into pictures, so wait until the file is ready.
      for (let i = 0; i < 600 && live.current; i++) {
        const m = await get<any>(`/media/${id}`).catch(() => null);
        if (m?.status === "ready") { patchPick(p.key, { ready: true }); break; }
        if (m?.status === "error") { patchPick(p.key, { error: m.error || "Couldn't be processed" }); break; }
        await new Promise((r) => setTimeout(r, 2000));
      }
      resolve();
    };
    xhr.onerror = () => { patchPick(p.key, { error: "No connection to the server" }); resolve(); };
    xhr.send(fd);
  });
  const add = (files: FileList | null) => {
    const list = Array.from(files || []).map((file) => ({ key: keyRef.current++, file, pct: 0, preview: file.type.startsWith("image/") ? URL.createObjectURL(file) : null }));
    list.forEach((p) => p.preview && previews.current.push(p.preview));
    setPicks((ps) => [...ps, ...list]);
    (async () => { for (const p of list) await send(p); })();
  };

  const kept = picks.filter((p) => !p.error);
  const waiting = kept.some((p) => !p.ready);
  const several = kept.length > 1 || kept.some((p) => /\.(pdf|pptx?|ppsx?|pptm|odp)$/i.test(p.file.name));
  const toggleScreen = (id: string) => setScreens((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));
  const target = everyScreen ? s.screens.length : screens.length;
  const go = async () => {
    setBusy(true); setErr("");
    try {
      const body: any = { media_ids: kept.map((p) => p.id), name: name.trim(), seconds: secs, action, player_ids: everyScreen ? [] : screens, all_players: everyScreen };
      if (action === "show_now") body.minutes = mins;
      else Object.assign(body, { start_date: start || today, end_date: end || null, days_of_week: days, ...(allDay ? {} : { start_time: from, end_time: to }) });
      const r = await post<any>("/phone/publish", body);
      const where = `${target} ${target === 1 ? "screen" : "screens"}`;
      onDone(action === "show_now" ? `Showing ${r.name} on ${where} for ${mins >= 60 ? `${mins / 60} hour${mins > 60 ? "s" : ""}` : `${mins} minutes`}` : `${r.name} is on the schedule for ${where}`);
    } catch (e: any) { setErr(e.message || String(e)); }
    setBusy(false);
  };

  return <div className="ph-sheet-bg" onClick={onClose}>
    <div className="ph-sheet" role="dialog" aria-modal="true" aria-label="Put photos or files on screens" onClick={(e) => e.stopPropagation()}>
      <div className="ph-sheet-head"><b>Put photos or files on screens</b><button className="ph-link" onClick={onClose}>Cancel</button></div>
      <div className="ph-btns">
        <label className="ph-btn ph-pick">Take a photo or video<input type="file" accept="image/*,video/*" capture="environment" hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>
        <label className="ph-btn ph-pick">Choose files<input type="file" multiple accept={PHONE_ACCEPT} hidden onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>
      </div>
      {picks.length === 0 && <p className="ph-muted">Photos, videos, PDFs and PowerPoint files. Choose as many as you like; they upload while you pick the screens.</p>}
      {picks.length > 0 && <ul className="ph-uploads">{picks.map((p) => <li key={p.key}>
        {p.preview ? <img src={p.preview} alt="" /> : <span className="ph-thumb" aria-hidden />}
        <div><b>{p.file.name}</b><span className={p.error ? "ph-err" : "ph-muted"}>{p.error || (p.ready ? "Ready" : p.id ? "Getting it ready…" : `Uploading ${Math.round(p.pct * 100)}%`)}</span>
          {!p.ready && !p.error && <span className="ph-bar"><span style={{ width: `${Math.round((p.id ? 1 : p.pct) * 100)}%` }} /></span>}</div>
        <button className="ph-link" aria-label={`Remove ${p.file.name}`} onClick={() => setPicks((ps) => ps.filter((x) => x.key !== p.key))}>Remove</button>
      </li>)}</ul>}

      {kept.length > 0 && <>
        {s.can.commands && s.can.schedule && <div className="ph-chips" role="group" aria-label="When">
          <button className={action === "show_now" ? "on" : ""} aria-pressed={action === "show_now"} onClick={() => setAction("show_now")}>Show now</button>
          <button className={action === "schedule" ? "on" : ""} aria-pressed={action === "schedule"} onClick={() => setAction("schedule")}>Add to the schedule</button>
        </div>}

        <fieldset className="ph-field ph-screens"><legend>Which screens</legend>
          <label className="ph-check"><input type="checkbox" checked={everyScreen} onChange={(e) => setEveryScreen(e.target.checked)} /> Every screen</label>
          {!everyScreen && <>
            {s.sites.length > 1 && <div className="ph-chips">{s.sites.map((x) => { const ids = s.screens.filter((y) => y.site_id === x.id).map((y) => y.id); return ids.length ? <button key={x.id} onClick={() => setScreens((xs) => [...new Set([...xs, ...ids])])}>All at {x.name}</button> : null; })}</div>}
            {s.screens.map((x) => <label key={x.id} className="ph-check"><input type="checkbox" checked={screens.includes(x.id)} onChange={() => toggleScreen(x.id)} /> {x.name}</label>)}
          </>}
        </fieldset>

        {several && <>
          <label className="ph-field">Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Shown in the dashboard" /></label>
          <label className="ph-field">Seconds for each picture, page or slide<input type="number" inputMode="numeric" min={1} max={3600} value={secs} onChange={(e) => setSecs(Math.max(1, Number(e.target.value) || 1))} /></label>
        </>}

        {action === "show_now" ? <>
          <div className="ph-field">For how long<div className="ph-chips" role="group" aria-label="For how long">{[[15, "15 min"], [30, "30 min"], [60, "1 hour"], [120, "2 hours"], [480, "All day"]].map(([m, l]) => <button key={m} className={mins === m ? "on" : ""} aria-pressed={mins === m} onClick={() => setMins(m as number)}>{l}</button>)}</div></div>
          <p className="ph-muted">Then the screens go back to their schedule by themselves.</p>
        </> : <>
          <div className="ph-two">
            <label className="ph-field">From<input type="date" value={start} min={today} onChange={(e) => setStart(e.target.value)} /></label>
            <label className="ph-field">Until (optional)<input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} /></label>
          </div>
          <div className="ph-field">Days<div className="ph-chips" role="group" aria-label="Days">{DAYS.map((d, i) => { const on = days.includes(String(i)); return <button key={d} className={on ? "on" : ""} aria-pressed={on} onClick={() => { const n = on ? days.replace(String(i), "") : [...days, String(i)].sort().join(""); if (n) setDays(n); }}>{d}</button>; })}</div></div>
          <label className="ph-check"><input type="checkbox" checked={allDay} onChange={(e) => setAllDay(e.target.checked)} /> All day</label>
          {!allDay && <div className="ph-two">
            <label className="ph-field">Start<input type="time" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
            <label className="ph-field">End<input type="time" value={to} onChange={(e) => setTo(e.target.value)} /></label>
          </div>}
        </>}

        {err && <p className="ph-err" role="alert">{err}</p>}
        <button className="ph-btn primary wide" disabled={busy || waiting || !target} onClick={go}>
          {waiting ? "Waiting for the upload…" : !target ? "Choose at least one screen" : busy ? "Sending…" : action === "show_now" ? `Show it on ${target} ${target === 1 ? "screen" : "screens"}` : `Schedule it on ${target} ${target === 1 ? "screen" : "screens"}`}
        </button>
      </>}
    </div>
  </div>;
}
