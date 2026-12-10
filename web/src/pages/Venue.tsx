// Venue Event Mode: bookings, rooms and levels, wayfinding routes, backgrounds, screens, preview and settings.
// Shown only when an admin has turned the mode on under Settings > Advanced.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, del, get, post, put, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Confirm, Field, Modal, PageHead, Tabs, useAction, useToast } from "../ui";
import { VENUE_CSS, VenueView } from "../../../player/src/venue";

type Site = { id: number; name: string; timezone: string };
type Level = { id: number; site_id: number; label: string; order: number };
type Room = { id: number; site_id: number; name: string; level_id: number | null; capacity: number | null; x: number | null; y: number | null; background_id: number | null; closed: boolean };
type Loc = { id: number; site_id: number; name: string; level_id: number | null; x: number | null; y: number | null; facing_deg: number | null; lift_arrow: string | null; stairs_arrow: string | null; accessible_only: boolean };
type Bg = { id: number; name: string; kind: "media" | "color" | "gradient"; media_id: number | null; value: string | null };
type Booking = { id: number; site_id: number; client_name: string; title: string | null; logo_media_id: number | null; background_id: number | null; date: string; start: string; end: string;
  show_before_min: number | null; hide_after_min: number | null; status: string; state: string; room_ids: number[]; conflicts?: any[] };
type Warning = { kind: string; message: string; booking_ids?: number[]; player_id?: string; location_id?: number };

const ARROWS: [string, string][] = [["up_left", "↖"], ["up", "↑"], ["up_right", "↗"], ["left", "←"], ["", "·"], ["right", "→"], ["down_left", "↙"], ["down", "↓"], ["down_right", "↘"]];
const ARROW_CHAR: Record<string, string> = Object.fromEntries(ARROWS.filter(([k]) => k));
const STATE_LABEL: Record<string, string> = { draft: "Draft", scheduled: "Scheduled", active: "On now", ended: "Ended", cancelled: "Cancelled" };
type Tab = "bookings" | "rooms" | "routes" | "backgrounds" | "screens" | "preview" | "settings";

export default function Venue() {
  const { can } = useAuth();
  const { data: sites } = useApi<Site[]>("/sites");
  const [siteId, setSiteId] = useState<number | null>(null);
  const [tab, setTab] = useState<Tab>("bookings");
  useEffect(() => { if (sites?.length && siteId === null) setSiteId(sites[0].id); }, [sites, siteId]);
  const site = sites?.find((s) => s.id === siteId) || null;
  const q = siteId ? `?site_id=${siteId}` : "";
  const levels = useApi<Level[]>(siteId ? `/venue/levels${q}` : null);
  const rooms = useApi<Room[]>(siteId ? `/venue/rooms${q}` : null);
  const locs = useApi<Loc[]>(siteId ? `/venue/locations${q}` : null);
  const bgs = useApi<Bg[]>("/venue/backgrounds");
  const warns = useApi<Warning[]>(siteId ? `/venue/warnings${q}` : null);
  useEvents((m) => { if (m.type === "event" && String(m.event).startsWith("venue")) warns.reload(); }, [siteId]);
  const ctx = { site, levels: levels.data || [], rooms: rooms.data || [], locs: locs.data || [], bgs: bgs.data || [],
    reload: () => { levels.reload(); rooms.reload(); locs.reload(); bgs.reload(); warns.reload(); }, canWrite: can("content.write"), admin: can("system.manage") };
  return (
    <>
      <PageHead title="Venue Event Mode" sub="Room door screens and wayfinding screens, filled from your room bookings."
        actions={sites && sites.length > 1 ? <select className="input" aria-label="Venue" value={siteId ?? ""} onChange={(e) => setSiteId(Number(e.target.value))}>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select> : null} />
      {!!warns.data?.length && <section className="panel vn-warn" aria-label="Things to check">
        <b>Things to check</b>
        <ul>{warns.data.slice(0, 8).map((w, i) => <li key={i}>{w.message}</li>)}</ul>
        {warns.data.length > 8 && <span className="muted small">and {warns.data.length - 8} more</span>}
      </section>}
      <Tabs<Tab> value={tab} onChange={setTab} tabs={[["bookings", "Bookings"], ["rooms", "Rooms and levels"], ["routes", "Wayfinding routes"], ["backgrounds", "Backgrounds"], ["screens", "Screens"], ["preview", "Preview"], ["settings", "Settings"]]} />
      {site && tab === "bookings" && <Bookings {...ctx} />}
      {site && tab === "rooms" && <RoomsLevels {...ctx} />}
      {site && tab === "routes" && <Routes {...ctx} />}
      {tab === "backgrounds" && <Backgrounds {...ctx} />}
      {site && tab === "screens" && <Screens {...ctx} />}
      {site && tab === "preview" && <Preview {...ctx} />}
      {tab === "settings" && <VenueSettings {...ctx} />}
      {!sites?.length && <p className="muted">Add a site first under Sites and groups. Rooms and bookings belong to a site.</p>}
    </>
  );
}
/** Like Field, but for groups of buttons: a <label> around buttons would press the first one when clicked. */
function Group({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return <div className="field" role="group" aria-label={label}><span>{label}</span>{children}{hint && <small className="hint">{hint}</small>}</div>;
}
type Ctx = { site: Site | null; levels: Level[]; rooms: Room[]; locs: Loc[]; bgs: Bg[]; reload: () => void; canWrite: boolean; admin: boolean };

// ------------------------------------------------------------------ bookings
function useImages() {
  const { data, reload } = useApi<any[]>("/media?kind=image");
  return { images: data || [], reload };
}

function LogoPicker({ value, onChange }: { value: number | null; onChange: (v: number | null) => void }) {
  const { images, reload } = useImages();
  const run = useAction();
  const file = useRef<HTMLInputElement>(null);
  const upload = async (f: File) => {
    const fd = new FormData();
    fd.append("files", f);
    const r = await run(() => api<any[]>("/media", { method: "POST", form: fd }));
    if (r && r[0]) { await reload(); onChange(r[0].id); }
  };
  return (
    <div className="row" style={{ gap: 8 }}>
      {value ? <img className="vn-logo-thumb" src={`/api/v1/media/${value}/thumbnail`} alt="" /> : null}
      <select className="input" aria-label="Logo image" style={{ flex: 1 }} value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
        <option value="">No logo (initials are shown)</option>
        {images.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      <button type="button" className="btn small" onClick={() => file.current?.click()}>Upload</button>
      <input ref={file} type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
    </div>
  );
}

const today = () => new Date().toISOString().slice(0, 10);

function BookingForm({ initial, ctx, onClose, onSaved }: { initial: Partial<Booking>; ctx: Ctx; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState<Partial<Booking>>({ date: today(), start: "09:00", end: "17:00", status: "scheduled", room_ids: [], ...initial });
  const [conflicts, setConflicts] = useState<any[]>([]);
  const toggleRoom = (id: number) => setF((x) => ({ ...x, room_ids: x.room_ids!.includes(id) ? x.room_ids!.filter((r) => r !== id) : [...x.room_ids!, id] }));
  const save = () => run(async () => {
    const body = { site_id: ctx.site!.id, client_name: f.client_name, title: f.title || null, logo_media_id: f.logo_media_id ?? null, room_ids: f.room_ids,
      date: f.date, start: f.start, end: f.end, show_before_min: f.show_before_min === null || f.show_before_min === undefined || (f.show_before_min as any) === "" ? null : Number(f.show_before_min),
      hide_after_min: f.hide_after_min === null || f.hide_after_min === undefined || (f.hide_after_min as any) === "" ? null : Number(f.hide_after_min), background_id: f.background_id ?? null, status: f.status };
    return f.id ? put<Booking>(`/venue/bookings/${f.id}`, body) : post<Booking>("/venue/bookings", body);
  }, f.id ? "Booking saved" : "Booking added").then((r) => {
    if (!r) return;
    onSaved();
    if (r.conflicts?.length) setConflicts(r.conflicts); else onClose();
  });
  const crosses = f.start && f.end && f.end <= f.start;
  return (
    <Modal title={f.id ? "Edit booking" : "New booking"} onClose={onClose} wide footer={<><button className="btn" onClick={onClose}>{conflicts.length ? "Close" : "Cancel"}</button>
      <button className="btn primary" disabled={!f.client_name || !f.room_ids?.length || !ctx.canWrite} onClick={save}>{f.id ? "Save" : "Add booking"}</button></>}>
      {!!conflicts.length && <p className="vn-conflict" role="alert">Saved, but this overlaps another booking in the same room. Check the times or rooms.</p>}
      <div className="row">
        <Field label="Client name"><input className="input" autoFocus value={f.client_name || ""} onChange={(e) => setF({ ...f, client_name: e.target.value })} placeholder="Acme Pty Ltd" /></Field>
        <Field label="Event name (optional)"><input className="input" value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Annual strategy day" /></Field>
      </div>
      <Group label="Logo"><LogoPicker value={f.logo_media_id ?? null} onChange={(v) => setF({ ...f, logo_media_id: v })} /></Group>
      <Group label="Rooms" hint="Choose every room the booking uses.">
        <div className="vn-chips">{ctx.rooms.map((r) => <button type="button" key={r.id} className={f.room_ids!.includes(r.id) ? "on" : ""} aria-pressed={f.room_ids!.includes(r.id)} onClick={() => toggleRoom(r.id)}>{r.name}</button>)}</div>
        {!ctx.rooms.length && <p className="muted small">Add rooms under Rooms and levels first.</p>}
      </Group>
      <div className="row">
        <Field label="Date"><input className="input" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
        <Field label="Starts"><input className="input" type="time" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></Field>
        <Field label="Ends" hint={crosses ? "Ends the next day" : undefined}><input className="input" type="time" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></Field>
      </div>
      <details>
        <summary>More options</summary>
        <div className="row">
          <Field label="Show this many minutes before" hint="Empty uses the venue setting."><input className="input" type="number" min={0} value={f.show_before_min ?? ""} onChange={(e) => setF({ ...f, show_before_min: e.target.value as any })} /></Field>
          <Field label="Keep showing minutes after the end"><input className="input" type="number" min={0} value={f.hide_after_min ?? ""} onChange={(e) => setF({ ...f, hide_after_min: e.target.value as any })} /></Field>
        </div>
        <div className="row">
          <Field label="Background"><select className="input" value={f.background_id ?? ""} onChange={(e) => setF({ ...f, background_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Room or venue default</option>{ctx.bgs.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
          <Field label="Status"><select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="scheduled">Scheduled</option><option value="draft">Draft (not shown)</option><option value="cancelled">Cancelled</option></select></Field>
        </div>
      </details>
    </Modal>
  );
}

function ImportDialog({ ctx, kind, onClose, onDone }: { ctx: Ctx; kind: "bookings" | "routes"; onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const [text, setText] = useState("");
  const [fmt, setFmt] = useState<"csv" | "ics">("csv");
  const [check, setCheck] = useState<any>(null);
  const path = kind === "bookings" ? "/venue/bookings/import" : "/venue/routes/import";
  const go = (dry: boolean) => run(() => post<any>(path, { site_id: ctx.site!.id, text, format: fmt, dry_run: dry })).then((r) => {
    if (!r) return;
    if (dry) setCheck(r); else { onDone(); onClose(); }
  });
  return (
    <Modal title={kind === "bookings" ? "Import bookings" : "Import routes"} onClose={onClose} wide footer={<><button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn" disabled={!text} onClick={() => go(true)}>Check</button><button className="btn primary" disabled={!text} onClick={() => go(false)}>Import</button></>}>
      {kind === "bookings" && <div className="row"><label className="check"><input type="radio" checked={fmt === "csv"} onChange={() => setFmt("csv")} />CSV</label>
        <label className="check"><input type="radio" checked={fmt === "ics"} onChange={() => setFmt("ics")} />Calendar file (.ics)</label></div>}
      <p className="muted small">{kind === "bookings"
        ? (fmt === "csv" ? "Columns: client_name, title, rooms (separate several with ;), date (YYYY-MM-DD), start, end (HH:MM), show_before_min, hide_after_min, status." : "Event title becomes the client name and the location names the rooms. Importing the same calendar again updates its events.")
        : "Columns: location, room, arrow (up, down, left, right, up_left, up_right, down_left, down_right), via (same, lift, stairs), target_level, note."}</p>
      <input type="file" accept=".csv,.ics,text/csv,text/calendar" onChange={async (e) => { const f = e.target.files?.[0]; if (f) { setText(await f.text()); if (f.name.endsWith(".ics")) setFmt("ics"); } }} />
      <textarea className="input" rows={8} style={{ marginTop: 8, fontFamily: "ui-monospace, monospace" }} value={text} onChange={(e) => setText(e.target.value)} placeholder="Or paste here" />
      {check && <p>{kind === "bookings" ? `${check.created} ready to import.` : `${check.imported} routes ready.`} {check.errors?.length ? `${check.errors.length} problems:` : "No problems found."}</p>}
      {check?.errors?.length ? <ul className="small">{check.errors.slice(0, 10).map((e: string, i: number) => <li key={i}>{e}</li>)}</ul> : null}
    </Modal>
  );
}

function Bookings(ctx: Ctx) {
  const run = useAction();
  const [from, setFrom] = useState(today());
  const { data, reload } = useApi<Booking[]>(`/venue/bookings?site_id=${ctx.site!.id}&start=${from}`);
  const [edit, setEdit] = useState<Partial<Booking> | null>(null);
  const [imp, setImp] = useState(false);
  const [delq, setDelq] = useState<Booking | null>(null);
  useEvents((m) => { if (m.type === "event" && String(m.event).startsWith("venue.booking")) reload(); }, [from]);
  const roomName = (id: number) => ctx.rooms.find((r) => r.id === id)?.name || "?";
  const days = useMemo(() => {
    const out: Record<string, Booking[]> = {};
    for (const b of data || []) (out[b.date] ||= []).push(b);
    return Object.entries(out);
  }, [data]);
  const done = () => { reload(); ctx.reload(); };
  return (
    <section className="panel">
      <div className="panel-head">
        <label className="row" style={{ gap: 6 }}>From <input className="input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <div className="actions">
          <a className="btn" href={`/api/v1/venue/bookings.csv?site_id=${ctx.site!.id}`}>Export CSV</a>
          {ctx.canWrite && <button className="btn" onClick={() => setImp(true)}>Import</button>}
          {ctx.canWrite && <button className="btn primary" onClick={() => setEdit({})}>New booking</button>}
        </div>
      </div>
      {data && !data.length && <p className="muted">No bookings from this date. Add one, or import a CSV or calendar file.</p>}
      {days.map(([day, list]) => (
        <div key={day} className="vn-day">
          <h3>{new Date(day + "T00:00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</h3>
          <table className="table">
            <thead><tr><th>Time</th><th>Client</th><th>Rooms</th><th>Status</th><th /></tr></thead>
            <tbody>{list.map((b) => (
              <tr key={b.id} className="clickable" onClick={() => setEdit(b)}>
                <td className="nowrap">{b.start}–{b.end}{b.end <= b.start ? " (+1)" : ""}</td>
                <td><div className="row" style={{ gap: 8 }}>{b.logo_media_id ? <img className="vn-logo-thumb" src={`/api/v1/media/${b.logo_media_id}/thumbnail`} alt="" /> : null}<b>{b.client_name}</b>{b.title && <span className="muted">{b.title}</span>}</div></td>
                <td>{b.room_ids.map(roomName).join(", ")}</td>
                <td><span className={`badge ${b.state === "active" ? "ok" : ""}`}>{STATE_LABEL[b.state] || b.state}</span></td>
                <td className="nowrap" onClick={(e) => e.stopPropagation()}>{ctx.canWrite && <button className="btn small ghost" onClick={() => setDelq(b)}>Delete</button>}</td>
              </tr>))}</tbody>
          </table>
        </div>
      ))}
      {edit && <BookingForm initial={edit} ctx={ctx} onClose={() => setEdit(null)} onSaved={done} />}
      {imp && <ImportDialog ctx={ctx} kind="bookings" onClose={() => setImp(false)} onDone={done} />}
      {delq && <Confirm text={`Delete the booking for ${delq.client_name}?`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/venue/bookings/${delq.id}`), "Booking deleted").then(done)} />}
    </section>
  );
}

// --------------------------------------------------------------- rooms/levels
function RoomsLevels(ctx: Ctx) {
  const run = useAction();
  const [lv, setLv] = useState<Partial<Level> | null>(null);
  const [room, setRoom] = useState<Partial<Room> | null>(null);
  const [loc, setLoc] = useState<Partial<Loc> | null>(null);
  const sid = ctx.site!.id;
  const levelName = (id: number | null) => ctx.levels.find((l) => l.id === id)?.label || "–";
  const num = (v: any) => (v === "" || v === null || v === undefined ? null : Number(v));
  return (
    <div className="grid-2">
      <section className="panel">
        <div className="panel-head"><h2>Levels</h2><div className="actions">{ctx.canWrite && <button className="btn" onClick={() => setLv({ label: "", order: ctx.levels.length })}>Add level</button>}</div></div>
        {!ctx.levels.length && <p className="muted">For example Ground, Level 1, Level 2. The order number sorts them (0 is ground, negative is below ground).</p>}
        <table className="table"><tbody>{ctx.levels.map((l) => <tr key={l.id} className="clickable" onClick={() => setLv(l)}><td>{l.label}</td><td className="muted">order {l.order}</td></tr>)}</tbody></table>
        <div className="panel-head" style={{ marginTop: 18 }}><h2>Wayfinding locations</h2><div className="actions">{ctx.canWrite && <button className="btn" onClick={() => setLoc({ name: "", accessible_only: false })}>Add location</button>}</div></div>
        <p className="muted small" style={{ marginTop: 0 }}>Where a wayfinding screen stands. Its level and its route table come from here.</p>
        <table className="table"><tbody>{ctx.locs.map((l) => <tr key={l.id} className="clickable" onClick={() => setLoc(l)}><td>{l.name}</td><td className="muted">{levelName(l.level_id)}</td><td>{l.accessible_only ? <span className="badge">Lifts only</span> : null}</td></tr>)}</tbody></table>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Rooms</h2><div className="actions">{ctx.canWrite && <button className="btn primary" onClick={() => setRoom({ name: "", level_id: ctx.levels[0]?.id ?? null, closed: false })}>Add room</button>}</div></div>
        {!ctx.rooms.length && <p className="muted">Add each bookable room. Coordinates (in metres on a north-up plan) are optional; with them, routes on the same level are suggested for you.</p>}
        <table className="table"><thead><tr><th>Room</th><th>Level</th><th>Capacity</th><th /></tr></thead>
          <tbody>{ctx.rooms.map((r) => <tr key={r.id} className="clickable" onClick={() => setRoom(r)}><td>{r.name}</td><td>{levelName(r.level_id)}</td><td>{r.capacity ?? "–"}</td><td>{r.closed ? <span className="badge fault">Closed</span> : null}</td></tr>)}</tbody></table>
      </section>
      {lv && <Modal title={lv.id ? "Level" : "Add level"} onClose={() => setLv(null)} footer={<>
        {lv.id && ctx.canWrite && <button className="btn danger" onClick={() => run(() => del(`/venue/levels/${lv.id}`), "Level deleted").then(() => { setLv(null); ctx.reload(); })}>Delete</button>}
        <button className="btn" onClick={() => setLv(null)}>Cancel</button>
        <button className="btn primary" disabled={!lv.label} onClick={() => run(() => lv.id ? put(`/venue/levels/${lv.id}`, { site_id: sid, label: lv.label, order: Number(lv.order) || 0 }) : post("/venue/levels", { site_id: sid, label: lv.label, order: Number(lv.order) || 0 }), "Saved").then((r) => { if (r) { setLv(null); ctx.reload(); } })}>Save</button></>}>
        <Field label="Name"><input className="input" autoFocus value={lv.label || ""} onChange={(e) => setLv({ ...lv, label: e.target.value })} placeholder="Level 2" /></Field>
        <Field label="Order"><input className="input" type="number" value={lv.order ?? 0} onChange={(e) => setLv({ ...lv, order: Number(e.target.value) })} /></Field>
      </Modal>}
      {room && <Modal title={room.id ? "Room" : "Add room"} onClose={() => setRoom(null)} footer={<>
        {room.id && ctx.canWrite && <button className="btn danger" onClick={() => run(() => del(`/venue/rooms/${room.id}`), "Room deleted").then(() => { setRoom(null); ctx.reload(); })}>Delete</button>}
        <button className="btn" onClick={() => setRoom(null)}>Cancel</button>
        <button className="btn primary" disabled={!room.name} onClick={() => {
          const body = { site_id: sid, name: room.name, level_id: room.level_id ?? null, capacity: num(room.capacity), x: num(room.x), y: num(room.y), background_id: room.background_id ?? null, closed: !!room.closed };
          run(() => room.id ? put(`/venue/rooms/${room.id}`, body) : post("/venue/rooms", body), "Saved").then((r) => { if (r) { setRoom(null); ctx.reload(); } });
        }}>Save</button></>}>
        <Field label="Name"><input className="input" autoFocus value={room.name || ""} onChange={(e) => setRoom({ ...room, name: e.target.value })} placeholder="Banksia Room" /></Field>
        <div className="row">
          <Field label="Level"><select className="input" value={room.level_id ?? ""} onChange={(e) => setRoom({ ...room, level_id: e.target.value ? Number(e.target.value) : null })}><option value="">None</option>{ctx.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select></Field>
          <Field label="Capacity"><input className="input" type="number" min={0} value={room.capacity ?? ""} onChange={(e) => setRoom({ ...room, capacity: e.target.value as any })} /></Field>
        </div>
        <div className="row">
          <Field label="East (x, metres)"><input className="input" type="number" value={room.x ?? ""} onChange={(e) => setRoom({ ...room, x: e.target.value as any })} /></Field>
          <Field label="North (y, metres)"><input className="input" type="number" value={room.y ?? ""} onChange={(e) => setRoom({ ...room, y: e.target.value as any })} /></Field>
        </div>
        <Field label="Background for this room"><select className="input" value={room.background_id ?? ""} onChange={(e) => setRoom({ ...room, background_id: e.target.value ? Number(e.target.value) : null })}><option value="">Venue default</option>{ctx.bgs.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
        <label className="check"><input type="checkbox" checked={!!room.closed} onChange={(e) => setRoom({ ...room, closed: e.target.checked })} />Closed right now (wayfinding screens show it as closed)</label>
      </Modal>}
      {loc && <Modal title={loc.id ? "Wayfinding location" : "Add location"} onClose={() => setLoc(null)} footer={<>
        {loc.id && ctx.canWrite && <button className="btn danger" onClick={() => run(() => del(`/venue/locations/${loc.id}`), "Location deleted").then(() => { setLoc(null); ctx.reload(); })}>Delete</button>}
        <button className="btn" onClick={() => setLoc(null)}>Cancel</button>
        <button className="btn primary" disabled={!loc.name} onClick={() => {
          const body = { site_id: sid, name: loc.name, level_id: loc.level_id ?? null, x: num(loc.x), y: num(loc.y), facing_deg: num(loc.facing_deg), lift_arrow: loc.lift_arrow || null, stairs_arrow: loc.stairs_arrow || null, accessible_only: !!loc.accessible_only };
          run(() => loc.id ? put(`/venue/locations/${loc.id}`, body) : post("/venue/locations", body), "Saved").then((r) => { if (r) { setLoc(null); ctx.reload(); } });
        }}>Save</button></>}>
        <Field label="Name"><input className="input" autoFocus value={loc.name || ""} onChange={(e) => setLoc({ ...loc, name: e.target.value })} placeholder="Main foyer" /></Field>
        <Field label="Level"><select className="input" value={loc.level_id ?? ""} onChange={(e) => setLoc({ ...loc, level_id: e.target.value ? Number(e.target.value) : null })}><option value="">None</option>{ctx.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select></Field>
        <div className="row">
          <Group label="Way to the nearest lift"><ArrowPick value={loc.lift_arrow || ""} onChange={(v) => setLoc({ ...loc, lift_arrow: v || null })} /></Group>
          <Group label="Way to the nearest stairs"><ArrowPick value={loc.stairs_arrow || ""} onChange={(v) => setLoc({ ...loc, stairs_arrow: v || null })} /></Group>
        </div>
        <p className="muted small">Arrows are as a person standing in front of the screen sees them: up means straight ahead.</p>
        <div className="row">
          <Field label="East (x)"><input className="input" type="number" value={loc.x ?? ""} onChange={(e) => setLoc({ ...loc, x: e.target.value as any })} /></Field>
          <Field label="North (y)"><input className="input" type="number" value={loc.y ?? ""} onChange={(e) => setLoc({ ...loc, y: e.target.value as any })} /></Field>
          <Field label="Screen faces (compass °)" hint="0 north, 90 east"><input className="input" type="number" min={0} max={359} value={loc.facing_deg ?? ""} onChange={(e) => setLoc({ ...loc, facing_deg: e.target.value as any })} /></Field>
        </div>
        <label className="check"><input type="checkbox" checked={!!loc.accessible_only} onChange={(e) => setLoc({ ...loc, accessible_only: e.target.checked })} />Accessible routes only: always send people by lift</label>
      </Modal>}
    </div>
  );
}

function ArrowPick({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return <div className="vn-arrowpick" role="radiogroup">{ARROWS.map(([k, ch]) => <button type="button" key={k || "none"} role="radio" aria-checked={value === k}
    aria-label={k ? k.replace("_", " ") : "none"} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{ch}</button>)}</div>;
}

// -------------------------------------------------------------------- routes
function Routes(ctx: Ctx) {
  const run = useAction();
  const [locId, setLocId] = useState<number | null>(ctx.locs[0]?.id ?? null);
  const { data, reload } = useApi<any[]>(locId ? `/venue/locations/${locId}/routes` : null);
  const [rows, setRows] = useState<Record<number, any>>({});
  const [imp, setImp] = useState(false);
  useEffect(() => {
    const m: Record<number, any> = {};
    for (const r of data || []) m[r.room_id] = r.manual ? { ...r.manual } : { arrow: "", via: "same", target_level_id: null };
    setRows(m);
  }, [data]);
  if (!ctx.locs.length) return <section className="panel"><p className="muted">Add a wayfinding location under Rooms and levels first.</p></section>;
  const save = () => run(() => put(`/venue/locations/${locId}/routes`, Object.entries(rows).map(([room_id, r]) => ({ room_id: Number(room_id), arrow: r.arrow || null, via: r.via, target_level_id: r.target_level_id ?? null, note: r.note || null }))), "Routes saved").then(() => { reload(); ctx.reload(); });
  const set = (room: number, k: string, v: any) => setRows((x) => ({ ...x, [room]: { ...x[room], [k]: v } }));
  return (
    <section className="panel">
      <div className="panel-head">
        <select className="input" aria-label="Location" value={locId ?? ""} onChange={(e) => setLocId(Number(e.target.value))}>{ctx.locs.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>
        <div className="actions">
          <a className="btn" href={`/api/v1/venue/routes.csv?site_id=${ctx.site!.id}`}>Export CSV</a>
          {ctx.canWrite && <button className="btn" onClick={() => setImp(true)}>Import</button>}
          {ctx.canWrite && <button className="btn primary" onClick={save}>Save routes</button>}
        </div>
      </div>
      <p className="muted small" style={{ marginTop: 0 }}>Leave the arrow empty to use the suggestion. Suggestions come from room and screen positions on the same level, and from the lift and stairs arrows for other levels.</p>
      <table className="table vn-routes">
        <thead><tr><th>Room</th><th>Arrow</th><th>How</th><th>To level</th><th>Shown now</th></tr></thead>
        <tbody>{(data || []).map((r) => {
          const row = rows[r.room_id] || {};
          return <tr key={r.room_id}>
            <td><b>{r.room}</b><div className="muted small">{r.room_level || ""}</div></td>
            <td><ArrowPick value={row.arrow || ""} onChange={(v) => set(r.room_id, "arrow", v)} /></td>
            <td><select className="input" value={row.via || "same"} onChange={(e) => set(r.room_id, "via", e.target.value)}><option value="same">Same level</option><option value="lift">Lift</option><option value="stairs">Stairs</option></select></td>
            <td>{row.via && row.via !== "same" ? <select className="input" value={row.target_level_id ?? ""} onChange={(e) => set(r.room_id, "target_level_id", e.target.value ? Number(e.target.value) : null)}><option value="">Room's level</option>{ctx.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select> : <span className="muted">–</span>}</td>
            <td>{r.resolved ? <span className="vn-resolved"><span className="vn-big-arrow">{ARROW_CHAR[r.resolved.arrow]}</span>{r.resolved.via !== "same" ? `${r.resolved.via === "lift" ? "Lift" : "Stairs"} to ${r.resolved.target_level || "?"}` : "Same level"}<span className="muted small"> ({r.resolved.source})</span></span> : <span className="badge fault">No route</span>}</td>
          </tr>;
        })}</tbody>
      </table>
      {imp && <ImportDialog ctx={ctx} kind="routes" onClose={() => setImp(false)} onDone={() => { reload(); ctx.reload(); }} />}
    </section>
  );
}

// --------------------------------------------------------------- backgrounds
const PRESETS: [string, string, string][] = [["Midnight", "gradient", "linear-gradient(160deg, #13284a, #0a1220)"], ["Forest", "gradient", "linear-gradient(160deg, #134e3a, #0b2a20)"],
  ["Charcoal", "color", "#22252b"], ["White", "color", "#ffffff"], ["Plum", "gradient", "linear-gradient(160deg, #4a1d4f, #1e0d24)"]];

function Backgrounds(ctx: Ctx) {
  const run = useAction();
  const [edit, setEdit] = useState<Partial<Bg> | null>(null);
  const { data: media } = useApi<any[]>("/media");
  const swatch = (b: Partial<Bg>) => b.kind === "media" && b.media_id ? { backgroundImage: `url(/api/v1/media/${b.media_id}/thumbnail)`, backgroundSize: "cover" } : { background: b.value || "#333" };
  return (
    <section className="panel">
      <div className="panel-head"><h2>Backgrounds</h2><div className="actions">{ctx.canWrite && <button className="btn primary" onClick={() => setEdit({ name: "", kind: "gradient", value: PRESETS[0][2] })}>Add background</button>}</div></div>
      <p className="muted small" style={{ marginTop: 0 }}>Choose the venue default under Settings. A room or a booking can use its own.</p>
      <div className="vn-bgs">{ctx.bgs.map((b) => <button key={b.id} className="vn-bg-card" onClick={() => setEdit(b)}><span style={swatch(b)} /><b>{b.name}</b></button>)}</div>
      {edit && <Modal title={edit.id ? "Background" : "Add background"} onClose={() => setEdit(null)} footer={<>
        {edit.id && ctx.canWrite && <button className="btn danger" onClick={() => run(() => del(`/venue/backgrounds/${edit.id}`), "Deleted").then(() => { setEdit(null); ctx.reload(); })}>Delete</button>}
        <button className="btn" onClick={() => setEdit(null)}>Cancel</button>
        <button className="btn primary" disabled={!edit.name} onClick={() => run(() => edit.id ? put(`/venue/backgrounds/${edit.id}`, edit) : post("/venue/backgrounds", edit), "Saved").then((r) => { if (r) { setEdit(null); ctx.reload(); } })}>Save</button></>}>
        <Field label="Name"><input className="input" value={edit.name || ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Type"><select className="input" value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value as any })}><option value="gradient">Gradient</option><option value="color">Colour</option><option value="media">Picture or video from Media</option></select></Field>
        {edit.kind === "media" ? <Field label="Picture or video"><select className="input" value={edit.media_id ?? ""} onChange={(e) => setEdit({ ...edit, media_id: e.target.value ? Number(e.target.value) : null })}><option value="">Choose…</option>
          {(media || []).filter((m) => m.kind === "image" || m.kind === "video").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
          : <>
            <Group label={edit.kind === "color" ? "Colour" : "CSS gradient"}><div className="row" style={{ gap: 8 }}>{edit.kind === "color" && <input type="color" value={edit.value || "#000000"} onChange={(e) => setEdit({ ...edit, value: e.target.value })} />}<input className="input" aria-label="Value" style={{ flex: 1 }} value={edit.value || ""} onChange={(e) => setEdit({ ...edit, value: e.target.value })} /></div></Group>
            <div className="vn-chips">{PRESETS.filter((p) => p[1] === edit.kind).map((p) => <button type="button" key={p[0]} onClick={() => setEdit({ ...edit, value: p[2], name: edit.name || p[0] })}>{p[0]}</button>)}</div>
          </>}
        <div className="vn-bg-preview" style={swatch(edit)} />
      </Modal>}
    </section>
  );
}

// -------------------------------------------------------------------- screens
function Screens(ctx: Ctx) {
  const run = useAction();
  const toast = useToast();
  const { can } = useAuth();
  const { data, reload } = useApi<any[]>("/venue/screens");
  const { data: links, reload: reloadLinks } = useApi<any[]>("/venue/links");
  const assign = (pid: string, role: string, target: number | null, mounted: string | null) =>
    run(() => put(`/venue/screens/${pid}`, { role, room_id: role === "door" ? target : null, location_id: role === "wayfinding" ? target : null, mounted }), "Screen updated").then(() => { reload(); ctx.reload(); });
  const makeLink = async (kind: string, target: number, name: string) => {
    const r = await run(() => post<any>("/venue/links", { kind, target_id: target, name }));
    if (!r) return;
    reloadLinks();
    try { await navigator.clipboard.writeText(r.url); toast("Link copied. Keep it private: anyone with it can see this screen."); } catch { toast(r.url); }
  };
  const players = (data || []).filter((p) => p.site_id === ctx.site!.id || p.site_id === null);
  return (
    <>
      <section className="panel">
        <div className="panel-head"><h2>Screens</h2></div>
        <p className="muted small" style={{ marginTop: 0 }}>Make a player a room door screen or a wayfinding screen. "Mounted as" is how the screen hangs on the wall; arrows are turned to match if its rotation differs.</p>
        <table className="table">
          <thead><tr><th>Player</th><th>Shows</th><th>Room or location</th><th>Mounted as</th><th>Set on the screen</th></tr></thead>
          <tbody>{players.map((p) => {
            const targets = p.role === "door" ? ctx.rooms : p.role === "wayfinding" ? ctx.locs : [];
            const target = p.role === "door" ? p.room_id : p.location_id;
            return <tr key={p.player_id}>
              <td><b>{p.name}</b></td>
              <td><select className="input" disabled={!can("players.manage")} value={p.role} onChange={(e) => {
                const role = e.target.value;
                const first = role === "door" ? ctx.rooms[0]?.id : role === "wayfinding" ? ctx.locs[0]?.id : null;
                if (role !== "none" && !first) { toast(role === "door" ? "Add a room first" : "Add a wayfinding location first", "error"); return; }
                assign(p.player_id, role, first ?? null, p.mounted);
              }}><option value="none">Normal content</option><option value="door">Room door</option><option value="wayfinding">Wayfinding</option></select></td>
              <td>{p.role !== "none" && <select className="input" disabled={!can("players.manage")} value={target ?? ""} onChange={(e) => assign(p.player_id, p.role, Number(e.target.value), p.mounted)}>
                {targets.map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>}</td>
              <td>{p.role !== "none" && <select className="input" disabled={!can("players.manage")} value={p.mounted || ""} onChange={(e) => assign(p.player_id, p.role, target, e.target.value || null)}>
                <option value="">Same as its rotation</option><option value="landscape">Landscape</option><option value="portrait">Portrait</option><option value="landscape_flipped">Landscape upside down</option><option value="portrait_flipped">Portrait, turned left</option></select>}</td>
              <td className="small">{p.local ? <LocalSummary local={p.local} cloud={p.orientation} /> : <span className="muted">Not changed on the screen</span>}</td>
            </tr>;
          })}</tbody>
        </table>
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Web page links</h2></div>
        <p className="muted small" style={{ marginTop: 0 }}>A private web address that shows a room door or wayfinding screen in any browser, or as a web zone in another signage system. Add <code>?rotate=180&amp;scale=1.2&amp;safe=2,2,2,2</code> to turn it, size the text and keep away from the edges. Turn a link off at any time.</p>
        <div className="row" style={{ gap: 8, marginBottom: 10 }}>
          <select className="input" id="vn-link-target" defaultValue="">
            <option value="" disabled>Choose a room or location…</option>
            <optgroup label="Room doors">{ctx.rooms.map((r) => <option key={"d" + r.id} value={`door:${r.id}:${r.name}`}>{r.name}</option>)}</optgroup>
            <optgroup label="Wayfinding">{ctx.locs.map((l) => <option key={"w" + l.id} value={`wayfinding:${l.id}:${l.name}`}>{l.name}</option>)}</optgroup>
          </select>
          {ctx.canWrite && <button className="btn" onClick={() => {
            const v = (document.getElementById("vn-link-target") as HTMLSelectElement).value;
            if (!v) return;
            const [kind, id, ...name] = v.split(":");
            makeLink(kind, Number(id), name.join(":"));
          }}>Make a link</button>}
        </div>
        <table className="table"><tbody>{(links || []).map((l) => <tr key={l.id}><td>{l.name}</td><td className="muted">{l.kind === "door" ? "Room door" : "Wayfinding"}</td>
          <td className="muted small">{l.last_used_at ? `last opened ${new Date(l.last_used_at).toLocaleString()}` : "not opened yet"}</td>
          <td>{ctx.canWrite && <button className="btn small ghost" onClick={() => run(() => del(`/venue/links/${l.id}`), "Link turned off").then(reloadLinks)}>Turn off</button>}</td></tr>)}</tbody></table>
      </section>
    </>
  );
}

function LocalSummary({ local, cloud }: { local: any; cloud: string }) {
  const diff = local.orientation && local.orientation !== cloud;
  return <span>{local.orientation || cloud}{local.scale && local.scale !== 1 ? `, text ${Math.round(local.scale * 100)}%` : ""}{local.locked ? ", locked" : ""}
    {diff && <span className="badge warn" title="The screen's own setting differs from the one set here">differs from {cloud}</span>}</span>;
}

// -------------------------------------------------------------------- preview
const SIZES: [string, number, number][] = [["1920 × 1080 landscape", 1920, 1080], ["1080 × 1920 portrait", 1080, 1920], ["1280 × 720", 1280, 720], ["3840 × 2160 (4K)", 3840, 2160], ["800 × 1280 door tablet", 800, 1280]];

function Preview(ctx: Ctx) {
  const [kind, setKind] = useState<"door" | "wayfinding">(ctx.rooms.length ? "door" : "wayfinding");
  const [target, setTarget] = useState<number | null>(null);
  const [at, setAt] = useState(() => { const d = new Date(); d.setSeconds(0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); });
  const [size, setSize] = useState(0);
  const [orientation, setOrientation] = useState("landscape");
  const [scale, setScale] = useState(1);
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<VenueView | null>(null);
  const [W, H] = [SIZES[size][1], SIZES[size][2]];
  const list = kind === "door" ? ctx.rooms : ctx.locs;
  // pick the first room or location once the lists have loaded, and again when switching kind
  useEffect(() => { if (!list.some((t: any) => t.id === target)) setTarget(list[0]?.id ?? null); }, [kind, list]); // eslint-disable-line
  useEffect(() => {
    if (!document.getElementById("sm-venue-css")) { const s = document.createElement("style"); s.id = "sm-venue-css"; s.textContent = VENUE_CSS; document.head.appendChild(s); }
  }, []);
  useEffect(() => {
    if (!host.current || !target) return;
    host.current.innerHTML = "";
    view.current = new VenueView(host.current, (id) => ({ url: `/api/v1/media/${id}/file`, video: false }));
    const when = new Date(at);
    get<any>(`/venue/preview?kind=${kind}&target_id=${target}&at=${encodeURIComponent(when.toISOString())}`).then((d) => {
      if (!view.current) return;
      view.current.setOptions({ orientation, textScale: scale });
      view.current.set({ ...d, role: kind });
      view.current.tick(when.getTime());
    }).catch(() => undefined);
  }, [kind, target, at, size, orientation, scale]);
  const box = 640;
  const k = Math.min(box / W, (box * 0.75) / H);
  return (
    <section className="panel">
      <div className="row vn-preview-bar">
        <select className="input" value={kind} onChange={(e) => setKind(e.target.value as any)}><option value="door">Room door</option><option value="wayfinding">Wayfinding</option></select>
        <select className="input" value={target ?? ""} onChange={(e) => setTarget(Number(e.target.value))}>{list.map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
        <input className="input" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} aria-label="Date and time" />
        <select className="input" value={size} onChange={(e) => setSize(Number(e.target.value))}>{SIZES.map((s, i) => <option key={i} value={i}>{s[0]}</option>)}</select>
        <select className="input" value={orientation} onChange={(e) => setOrientation(e.target.value)} aria-label="Screen rotation"><option value="landscape">Not rotated</option><option value="portrait">Rotated 90°</option><option value="landscape_flipped">Upside down</option><option value="portrait_flipped">Rotated 270°</option></select>
        <label className="row small" style={{ gap: 6 }}>Text {Math.round(scale * 100)}%<input type="range" min={0.8} max={1.5} step={0.05} value={scale} onChange={(e) => setScale(Number(e.target.value))} /></label>
      </div>
      <p className="muted small">Shows the screen as it will look at that date and time, using your real bookings and routes. Times use the venue's time zone ({ctx.site?.timezone}).</p>
      <div className="vn-preview-frame" style={{ width: W * k, height: H * k }}>
        <div ref={host} style={{ position: "relative", width: W, height: H, transform: `scale(${k})`, transformOrigin: "0 0", overflow: "hidden" }} />
      </div>
    </section>
  );
}

// ------------------------------------------------------------------- settings
function VenueSettings(ctx: Ctx) {
  const run = useAction();
  const { data, reload } = useApi<any>("/venue/settings");
  const [f, setF] = useState<any>(null);
  useEffect(() => { if (data) setF(data); }, [data]);
  if (!f) return null;
  return (
    <section className="panel" style={{ maxWidth: 720 }}>
      <fieldset disabled={!ctx.admin} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className="row">
          <Field label="Show bookings this many minutes before they start"><input className="input" type="number" min={0} value={f.show_before_min} onChange={(e) => setF({ ...f, show_before_min: Number(e.target.value) })} /></Field>
          <Field label="Keep showing minutes after they end"><input className="input" type="number" min={0} value={f.hide_after_min} onChange={(e) => setF({ ...f, hide_after_min: Number(e.target.value) })} /></Field>
        </div>
        <Field label="Default background"><select className="input" value={f.default_background_id ?? ""} onChange={(e) => setF({ ...f, default_background_id: e.target.value ? Number(e.target.value) : null })}><option value="">Built-in dark blue</option>{ctx.bgs.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
        <Field label="When a room has no booking"><select className="input" value={f.idle} onChange={(e) => setF({ ...f, idle: e.target.value })}><option value="available">Show the room name and "{f.available_text}"</option><option value="fallback">Show the screen's usual content</option></select></Field>
        <div className="row">
          <Field label="Word for a free room"><input className="input" value={f.available_text} onChange={(e) => setF({ ...f, available_text: e.target.value })} /></Field>
          <Field label="Seconds per page on wayfinding screens"><input className="input" type="number" min={3} max={120} value={f.page_seconds} onChange={(e) => setF({ ...f, page_seconds: Number(e.target.value) })} /></Field>
          <Field label="Time format"><select className="input" value={f.time_format} onChange={(e) => setF({ ...f, time_format: e.target.value })}><option value="24h">14:30</option><option value="12h">2:30 pm</option></select></Field>
        </div>
        {ctx.admin && <button className="btn primary" onClick={() => run(() => put("/venue/settings", { show_before_min: f.show_before_min, hide_after_min: f.hide_after_min, default_background_id: f.default_background_id, idle: f.idle, available_text: f.available_text, page_seconds: f.page_seconds, time_format: f.time_format }), "Settings saved").then(reload)}>Save settings</button>}
      </fieldset>
    </section>
  );
}
