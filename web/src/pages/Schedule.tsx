import { useEffect, useMemo, useState } from "react";
import { del, post, put, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { Confirm, DaysPicker, Empty, Field, Modal, PageHead, Tabs, useAction } from "../ui";

type View = "day" | "week" | "month";
const DAY = 86400000;
const CONTENT_LABEL: Record<string, string> = { playlist: "Playlist", layout: "Layout", media: "Single media", blackout: "Blackout", display_off: "Display off" };

/** Local naive ISO ("2026-12-08T09:00:00") to a UTC-based ms number, so arithmetic ignores the browser timezone. */
const naive = (s: string) => { const [d, t = "00:00:00"] = s.split("T"); const [y, m, dd] = d.split("-").map(Number); const [hh, mi, ss] = t.split(":").map(Number); return Date.UTC(y, m - 1, dd, hh, mi, ss || 0); };
const ymd = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const fmtDay = (ms: number, o: Intl.DateTimeFormatOptions) => new Date(ms).toLocaleDateString(undefined, { timeZone: "UTC", ...o });
function nowIn(tz: string) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date()).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute);
}
function rangeFor(view: View, anchor: number): [number, number] {
  if (view === "day") return [anchor, anchor];
  if (view === "week") { const dow = (new Date(anchor).getUTCDay() + 6) % 7; const s = anchor - dow * DAY; return [s, s + 6 * DAY]; }
  const d = new Date(anchor); const first = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1);
  const s = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY; return [s, s + 41 * DAY];
}

export default function Schedule() {
  const { can } = useAuth();
  const run = useAction();
  const { data: settings } = useApi<any>("/settings");
  const tz = settings?.default_timezone || "Australia/Brisbane";
  const [view, setView] = useState<View>("week");
  const [anchor, setAnchor] = useState(() => { const n = nowIn("Australia/Brisbane"); return n - (n % DAY); });
  const [filter, setFilter] = useState<string[]>([]);
  const [edit, setEdit] = useState<any>(null);
  const [emergency, setEmergency] = useState(false);
  const [rs, re] = rangeFor(view, anchor);
  const qs = `start=${ymd(rs)}&end=${ymd(re)}${filter.length ? `&player_ids=${filter.join(",")}` : ""}`;
  const { data: tl, reload } = useApi<any>(`/schedule-timeline?${qs}`, [qs]);
  const { data: conflicts, reload: reloadConflicts } = useApi<any[]>("/schedule-conflicts?days=30");
  const { data: players } = useApi<any[]>("/players");
  const { data: schedules, reload: reloadScheds } = useApi<any[]>("/schedules");
  const [openId] = useState(() => Number(new URLSearchParams(location.search).get("open")) || null);
  useEffect(() => { if (openId && schedules) { const s = schedules.find((x) => x.id === openId); if (s) setEdit(s); } }, [openId, schedules]);
  useEvents((m) => { if (m.type === "event" && String(m.event).startsWith("schedule")) { reload(); reloadScheds(); } }, [qs]);
  const refreshAll = () => { reload(); reloadConflicts(); reloadScheds(); };
  const write = can("schedules.write");
  const step = (dir: number) => {
    if (view === "month") { const d = new Date(anchor); setAnchor(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + dir, 1)); }
    else setAnchor(anchor + dir * (view === "day" ? 1 : 7) * DAY);
  };
  const title = view === "day" ? fmtDay(rs, { weekday: "long", day: "numeric", month: "long", year: "numeric" })
    : view === "week" ? `${fmtDay(rs, { day: "numeric", month: "short" })} to ${fmtDay(re, { day: "numeric", month: "short", year: "numeric" })}`
    : fmtDay(anchor + 10 * DAY, { month: "long", year: "numeric" });
  const emergencies = (schedules || []).filter((s) => s.is_emergency);
  const newAt = (pid: string | null, ms?: number) => setEdit({ player_ids: pid ? [pid] : [], start_date: ymd(ms ?? anchor), start_time: ms !== undefined && ms % DAY ? new Date(ms).toISOString().slice(11, 16) : null });

  return (
    <>
      <PageHead title="Schedule" sub={`Each row is one player and shows exactly what it will play. Times are in each player's local timezone; the default is ${tz}.`}
        actions={<>
          {can("display.control") && (emergencies.length ? <button className="btn danger" onClick={() => run(() => del("/emergency"), "Emergency cleared").then(refreshAll)}>Clear emergency ({emergencies.length})</button>
            : <button className="btn danger" onClick={() => setEmergency(true)}>Emergency override</button>)}
          {write && <button className="btn primary" onClick={() => newAt(null)}>New schedule</button>}
        </>} />
      {emergencies.length > 0 && <div className="banner fault" role="alert">Emergency override active: {emergencies.map((e) => e.name).join(", ")}. It replaces all other content on its players.</div>}
      {conflicts && conflicts.length > 0 && <details className="banner tally"><summary>{conflicts.length} schedule conflicts in the next 30 days. The most recently created schedule wins each one; raise a priority to choose.</summary>
        <ul>{conflicts.slice(0, 20).map((c, i) => <li key={i}>{c.player_name}: {schedules?.find((s) => s.id === c.a)?.name} and {schedules?.find((s) => s.id === c.b)?.name}, {c.from.replace("T", " ").slice(0, 16)}</li>)}</ul></details>}
      <div className="row toolbar">
        <Tabs value={view} onChange={setView} tabs={[["day", "Day"], ["week", "Week"], ["month", "Month"]]} />
        <button className="btn small" onClick={() => step(-1)} aria-label="Previous">‹</button>
        <button className="btn small" onClick={() => { const n = nowIn(tz); setAnchor(n - (n % DAY)); }}>Today</button>
        <button className="btn small" onClick={() => step(1)} aria-label="Next">›</button>
        <h2 style={{ margin: 0 }}>{title}</h2>
        <select className="input" style={{ maxWidth: 240, marginLeft: "auto" }} value="" onChange={(e) => e.target.value && setFilter([...filter, e.target.value])} aria-label="Show players">
          <option value="">{filter.length ? "Add player to view" : "Showing all players"}</option>{players?.filter((p) => !filter.includes(p.id) && !p.revoked).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        {filter.length > 0 && <button className="btn small ghost" onClick={() => setFilter([])}>Show all</button>}
      </div>
      {tl && !tl.lanes.length ? <Empty title="No players to schedule">Pair a player first; then its lane appears here.</Empty> :
        view === "month" ? <MonthView tl={tl} rs={rs} anchor={anchor} onPick={(s) => setEdit(schedules?.find((x) => x.id === s))} onDay={(ms) => { setView("day"); setAnchor(ms); }} />
          : <Lanes tl={tl} rs={rs} days={view === "day" ? 1 : 7} onPick={(sid) => setEdit(schedules?.find((x) => x.id === sid))} onEmpty={write ? newAt : undefined} />}
      <Legend />
      {edit && <ScheduleEditor initial={edit} onClose={() => setEdit(null)} onSaved={refreshAll} />}
      {emergency && <EmergencyModal onClose={() => setEmergency(false)} onDone={refreshAll} />}
    </>
  );
}

function segClass(s: any) { return s.state === "BLACKOUT" ? "blackout" : s.state === "DISPLAY_OFF" ? "off" : s.source === "fallback" ? "fallback" : s.source === "idle" ? "idle" : s.source === "emergency" ? "emergency" : "sched"; }

function Lanes({ tl, rs, days, onPick, onEmpty }: { tl: any; rs: number; days: number; onPick: (sid: number) => void; onEmpty?: (pid: string, ms: number) => void }) {
  const span = days * DAY;
  const pct = (ms: number) => `${Math.max(0, Math.min(100, ((ms - rs) / span) * 100))}%`;
  const wid = (a: number, b: number) => `${Math.max(0.15, ((Math.min(b, rs + span) - Math.max(a, rs)) / span) * 100)}%`;
  const ticks = days === 1 ? Array.from({ length: 24 }, (_, h) => ({ at: rs + h * 3600000, label: `${String(h).padStart(2, "0")}:00`, major: h % 6 === 0 }))
    : Array.from({ length: 7 }, (_, d) => ({ at: rs + d * DAY, label: fmtDay(rs + d * DAY, { weekday: "short", day: "numeric" }), major: true }));
  if (!tl) return <div className="panel lanes" style={{ minHeight: 200 }} />;
  return (
    <div className="panel lanes" role="table" aria-label="Schedule lanes">
      <div className="lane head" role="row"><div className="lane-label" />
        <div className="lane-track">{ticks.map((t) => <span key={t.at} className={`tick ${t.major ? "major" : ""}`} style={{ left: pct(t.at) }}>{(days === 1 ? t.major || true : true) && t.label}</span>)}</div></div>
      {tl.lanes.map((lane: any) => {
        const nowMs = nowIn(lane.timezone);
        const occ = lane.occurrences.map((o: any) => ({ ...o, a: naive(o.from), b: naive(o.to) })).filter((o: any) => o.b > rs && o.a < rs + span);
        // stack overlapping occurrences into rows
        const rows: any[][] = [];
        occ.sort((x: any, y: any) => x.a - y.a).forEach((o: any) => { const r = rows.find((row) => row[row.length - 1].b <= o.a); r ? r.push(o) : rows.push([o]); });
        return (
          <div className="lane" role="row" key={lane.player_id}>
            <div className="lane-label"><b>{lane.player_name}</b><span className="muted">{lane.timezone}</span></div>
            <div className="lane-track" onDoubleClick={(e) => {
              if (!onEmpty) return;
              const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
              const ms = rs + ((e.clientX - r.left) / r.width) * span;
              onEmpty(lane.player_id, ms - (ms % 1800000));
            }}>
              {ticks.map((t) => <span key={t.at} className={`grid-line ${t.major ? "major" : ""}`} style={{ left: pct(t.at) }} />)}
              <div className="plays" title="What this player will actually show">
                {lane.segments.map((s: any, i: number) => { const a = naive(s.from), b = naive(s.to); return (
                  <button key={i} className={`seg ${segClass(s)}`} style={{ left: pct(a), width: wid(a, b), background: segClass(s) === "sched" ? colorOf(lane, s.schedule_id) : undefined }}
                    title={`${s.from.slice(11, 16)}–${s.to.slice(11, 16)} ${s.state} via ${s.source}`} onClick={() => s.schedule_id && onPick(s.schedule_id)} tabIndex={s.schedule_id ? 0 : -1}>
                    {nameOf(lane, s)}</button>); })}
              </div>
              {rows.map((row, ri) => <div className="occ-row" key={ri}>{row.map((o: any, i: number) => (
                <button key={i} className={`occ ${o.is_emergency ? "emergency" : ""} ${o.condition_id ? "conditional" : ""}`} style={{ left: pct(o.a), width: wid(o.a, o.b), borderColor: o.color || undefined }} onClick={() => onPick(o.schedule_id)}
                  title={`${o.name}: ${o.from.slice(11, 16)}–${o.to.slice(11, 16)}, priority ${o.priority}${o.via_group ? ", via group" : ""}${o.condition_id ? ", only while its condition is true" : ""}`}>{o.name}{o.via_group ? " (group)" : ""}</button>))}</div>)}
              {nowMs >= rs && nowMs < rs + span && <span className="now-line" style={{ left: pct(nowMs) }} aria-label="Now" />}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function colorOf(lane: any, sid: number) { return lane.occurrences.find((o: any) => o.schedule_id === sid)?.color || undefined; }
function nameOf(lane: any, s: any) {
  if (s.state === "BLACKOUT") return "Blackout";
  if (s.state === "DISPLAY_OFF") return "Display off";
  if (s.source === "fallback") return "Fallback playlist";
  if (s.source === "idle") return "";
  return lane.occurrences.find((o: any) => o.schedule_id === s.schedule_id)?.name || "";
}

function MonthView({ tl, rs, anchor, onPick, onDay }: { tl: any; rs: number; anchor: number; onPick: (sid: number) => void; onDay: (ms: number) => void }) {
  const month = new Date(anchor + 10 * DAY).getUTCMonth();
  const byDay = useMemo(() => {
    const m = new Map<string, Map<number, any>>();
    tl?.lanes.forEach((lane: any) => lane.occurrences.forEach((o: any) => {
      const k = o.from.slice(0, 10);
      if (!m.has(k)) m.set(k, new Map());
      const e = m.get(k)!.get(o.schedule_id) || { ...o, players: new Set() };
      e.players.add(lane.player_name);
      m.get(k)!.set(o.schedule_id, e);
    }));
    return m;
  }, [tl]);
  return (
    <div className="month">
      {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="month-dow">{d}</div>)}
      {Array.from({ length: 42 }, (_, i) => {
        const ms = rs + i * DAY; const k = ymd(ms); const items = [...(byDay.get(k)?.values() || [])];
        return (
          <div key={k} className={`month-cell ${new Date(ms).getUTCMonth() !== month ? "other" : ""}`}>
            <button className="month-date" onClick={() => onDay(ms)}>{new Date(ms).getUTCDate()}</button>
            {items.slice(0, 4).map((o) => <button key={o.schedule_id} className={`chip ${o.is_emergency ? "emergency" : ""}`} style={{ borderLeftColor: o.color || undefined }} onClick={() => onPick(o.schedule_id)}
              title={`${o.name} on ${[...o.players].join(", ")}`}>{o.from.slice(11, 16) === "00:00" && o.to.slice(11, 16) === "00:00" ? "" : `${o.from.slice(11, 16)} `}{o.name}</button>)}
            {items.length > 4 && <button className="chip more" onClick={() => onDay(ms)}>{items.length - 4} more</button>}
          </div>
        );
      })}
    </div>
  );
}

function Legend() {
  return <div className="legend muted"><span><i className="seg-key sched" />Scheduled content</span><span><i className="seg-key fallback" />Fallback playlist</span><span><i className="seg-key blackout" />Blackout</span><span><i className="seg-key off" />Display off</span><span><i className="seg-key emergency" />Emergency</span><span>Double-click a lane to add a schedule there.</span></div>;
}

export function ScheduleEditor({ initial, onClose, onSaved }: { initial: any; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const { can } = useAuth();
  const { data: playlists } = useApi<any[]>("/playlists");
  const { data: layouts } = useApi<any[]>("/layouts");
  const { data: media } = useApi<any[]>("/media");
  const { data: players } = useApi<any[]>("/players");
  const { data: groups } = useApi<any[]>("/groups");
  const { data: campaigns } = useApi<any[]>("/campaigns");
  const { data: conds } = useApi<any[]>("/conditions");
  const [f, setF] = useState<any>(() => ({
    name: "", content_type: "playlist", playlist_id: null, layout_id: null, media_id: null, end_date: null, end_time: null, days_of_week: "0123456",
    exclude_holidays: false, holidays_only: false, priority: 10, enabled: true, campaign_id: null, color: "#4f8cff", player_ids: [], group_ids: [], ...initial,
    start_time: initial.start_time ?? null,
  }));
  const [allDay, setAllDay] = useState(!initial.start_time);
  const [conf, setConf] = useState<any[] | null>(null);
  const [delq, setDelq] = useState(false);
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const write = can("schedules.write");
  const body = () => ({
    name: f.name, content_type: f.content_type, playlist_id: f.content_type === "playlist" ? f.playlist_id : null, layout_id: f.content_type === "layout" ? f.layout_id : null,
    media_id: f.content_type === "media" ? f.media_id : null, start_date: f.start_date, end_date: f.end_date || null,
    start_time: allDay ? null : f.start_time || "00:00", end_time: allDay ? null : f.end_time || "00:00", days_of_week: f.days_of_week || "0123456",
    exclude_holidays: f.exclude_holidays, holidays_only: f.holidays_only, priority: Number(f.priority), is_emergency: !!f.is_emergency, enabled: f.enabled,
    campaign_id: f.campaign_id || null, color: f.color, player_ids: f.player_ids, group_ids: f.group_ids,
    condition_id: f.condition_id || null, condition_negate: !!f.condition_id && !!f.condition_negate,
  });
  const save = async () => {
    const r: any = await run(() => (f.id ? put(`/schedules/${f.id}`, body()) : post("/schedules", body())), f.id ? "Schedule saved" : "Schedule created");
    if (!r) return;
    onSaved();
    if (r.conflicts?.length) { setF(r); setConf(r.conflicts); } else onClose();
  };
  const overnight = !allDay && f.start_time && f.end_time && f.end_time <= f.start_time;
  const contentMissing = (f.content_type === "playlist" && !f.playlist_id) || (f.content_type === "layout" && !f.layout_id) || (f.content_type === "media" && !f.media_id);
  return (
    <Modal wide title={f.id ? `Edit ${f.name}` : "New schedule"} onClose={onClose} footer={<>
      {f.id && write && <button className="btn danger" style={{ marginRight: "auto" }} onClick={() => setDelq(true)}>Delete</button>}
      <button className="btn" onClick={onClose}>{conf ? "Done" : "Cancel"}</button>
      {write && <button className="btn primary" disabled={!f.name || !f.start_date || contentMissing || (!f.player_ids.length && !f.group_ids.length)} onClick={save}>{f.id ? "Save schedule" : "Create schedule"}</button>}</>}>
      {conf && <div className="banner tally" role="status">Saved, but it overlaps {conf.length} other schedule{conf.length > 1 ? "s" : ""} with the same priority: {conf.map((c) => `${c.other_name} on ${c.player_name}`).join("; ")}. The newest one wins. Change the priority to decide.</div>}
      <fieldset disabled={!write} className="form-grid">
        <div>
          <Field label="Name"><input className="input" value={f.name} onChange={(e) => set("name", e.target.value)} autoFocus /></Field>
          <Field label="What to show"><select className="input" value={f.content_type} onChange={(e) => set("content_type", e.target.value)}>{Object.entries(CONTENT_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          {f.content_type === "playlist" && <Field label="Playlist"><select className="input" value={f.playlist_id ?? ""} onChange={(e) => set("playlist_id", Number(e.target.value) || null)}><option value="">Choose a playlist</option>{playlists?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>}
          {f.content_type === "layout" && <Field label="Layout"><select className="input" value={f.layout_id ?? ""} onChange={(e) => set("layout_id", Number(e.target.value) || null)}><option value="">Choose a layout</option>{layouts?.filter((l) => !l.is_template).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>}
          {f.content_type === "media" && <Field label="Media"><select className="input" value={f.media_id ?? ""} onChange={(e) => set("media_id", Number(e.target.value) || null)}><option value="">Choose media</option>{media?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>}
          {(f.content_type === "blackout" || f.content_type === "display_off") && <p className="muted">{f.content_type === "blackout" ? "The screen shows black during this window." : "Players with power control switch the display off; others show black."}</p>}
          <div className="row">
            <Field label="Starts"><input className="input" type="date" value={f.start_date || ""} onChange={(e) => set("start_date", e.target.value)} /></Field>
            <Field label="Ends (optional)"><input className="input" type="date" value={f.end_date || ""} onChange={(e) => set("end_date", e.target.value || null)} /></Field>
          </div>
          <label className="check"><input type="checkbox" checked={allDay} onChange={(e) => setAllDay(e.target.checked)} />All day</label>
          {!allDay && <div className="row">
            <Field label="From"><input className="input" type="time" value={f.start_time || ""} onChange={(e) => set("start_time", e.target.value)} /></Field>
            <Field label="Until"><input className="input" type="time" value={f.end_time || ""} onChange={(e) => set("end_time", e.target.value)} /></Field>
          </div>}
          {overnight && <p className="muted">{f.start_time === f.end_time ? "Same start and end time runs for 24 hours." : `Runs overnight, from ${f.start_time} until ${f.end_time} the next morning. The selected days are the days it starts.`}</p>}
          <Field label="Days"><DaysPicker value={f.days_of_week} onChange={(v) => set("days_of_week", v)} /></Field>
          <div className="row">
            <label className="check"><input type="checkbox" checked={f.exclude_holidays} onChange={(e) => setF({ ...f, exclude_holidays: e.target.checked, holidays_only: false })} />Skip public holidays</label>
            <label className="check"><input type="checkbox" checked={f.holidays_only} onChange={(e) => setF({ ...f, holidays_only: e.target.checked, exclude_holidays: false })} />Only on public holidays</label>
          </div>
          {!f.is_emergency && <div className="cond-pick">
            <Field label="Only play when" hint={conds && !conds.length ? "Set up conditions such as the weather or a switch under Content → Conditions." : "Outside the condition, the next schedule down plays instead. Give this schedule a higher priority so it wins while the condition is true."}>
              <div className="row" style={{ gap: 6 }}>
                {!!f.condition_id && <select className="input" style={{ width: "auto" }} aria-label="Condition must be" value={f.condition_negate ? "not" : "is"} onChange={(e) => set("condition_negate", e.target.value === "not")}>
                  <option value="is">it's true that</option><option value="not">it's not true that</option></select>}
                <select className="input" value={f.condition_id ?? ""} onChange={(e) => {
                  const id = Number(e.target.value) || null;
                  setF({ ...f, condition_id: id, condition_negate: id ? f.condition_negate : false, priority: id && Number(f.priority) <= 10 && !f.id ? 20 : f.priority });
                }}>
                  <option value="">Always, no condition</option>
                  {conds?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
            </Field>
          </div>}
        </div>
        <div>
          <Field label="Players"><div className="check-list">{players?.filter((p) => !p.revoked).map((p) => <label key={p.id} className="check"><input type="checkbox" checked={f.player_ids.includes(p.id)} onChange={(e) => set("player_ids", e.target.checked ? [...f.player_ids, p.id] : f.player_ids.filter((x: string) => x !== p.id))} />{p.name}</label>)}</div></Field>
          {groups && groups.length > 0 && <Field label="Groups" hint="Schedules aimed directly at a player beat group schedules of the same priority."><div className="check-list">{groups.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={f.group_ids.includes(g.id)} onChange={(e) => set("group_ids", e.target.checked ? [...f.group_ids, g.id] : f.group_ids.filter((x: number) => x !== g.id))} />{g.name}</label>)}</div></Field>}
          <div className="row">
            <Field label="Priority" hint="Higher wins when schedules overlap."><input className="input" type="number" min={0} max={999} value={f.priority} onChange={(e) => set("priority", e.target.value)} /></Field>
            <Field label="Colour"><input className="input" type="color" value={f.color || "#4f8cff"} onChange={(e) => set("color", e.target.value)} style={{ height: 38, padding: 2 }} /></Field>
          </div>
          {campaigns && campaigns.length > 0 && <Field label="Campaign"><select className="input" value={f.campaign_id ?? ""} onChange={(e) => set("campaign_id", Number(e.target.value) || null)}><option value="">None</option>{campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>}
          <label className="check"><input type="checkbox" checked={f.enabled} onChange={(e) => set("enabled", e.target.checked)} />Enabled</label>
        </div>
      </fieldset>
      {delq && <Confirm text={`Delete ${f.name}?`} onClose={() => setDelq(false)} onYes={() => run(() => del(`/schedules/${f.id}`), "Schedule deleted").then(() => { onSaved(); onClose(); })} />}
    </Modal>
  );
}

function EmergencyModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const run = useAction();
  const { data: playlists } = useApi<any[]>("/playlists");
  const { data: layouts } = useApi<any[]>("/layouts");
  const { data: media } = useApi<any[]>("/media");
  const { data: players } = useApi<any[]>("/players");
  const { data: groups } = useApi<any[]>("/groups");
  const [f, setF] = useState<any>({ name: "Emergency announcement", content_type: "layout", all_players: true, player_ids: [], group_ids: [], duration_minutes: "" });
  const go = () => run(() => post("/emergency", { ...f, duration_minutes: f.duration_minutes ? Number(f.duration_minutes) : null }), "Emergency override is live").then((r) => { if (r) { onDone(); onClose(); } });
  return (
    <Modal title="Emergency override" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn danger" onClick={go}>Show on screens now</button></>}>
      <p style={{ marginTop: 0 }}>Replaces everything on the chosen players immediately, including blackouts, until you clear it or the duration ends. Players already connected switch within seconds.</p>
      <Field label="Name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <div className="row">
        <Field label="Show"><select className="input" value={f.content_type} onChange={(e) => setF({ ...f, content_type: e.target.value })}><option value="layout">Layout</option><option value="playlist">Playlist</option><option value="media">Media</option><option value="blackout">Blackout</option></select></Field>
        {f.content_type === "layout" && <Field label="Layout"><select className="input" onChange={(e) => setF({ ...f, layout_id: Number(e.target.value) })}><option>Choose</option>{layouts?.filter((l) => !l.is_template).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>}
        {f.content_type === "playlist" && <Field label="Playlist"><select className="input" onChange={(e) => setF({ ...f, playlist_id: Number(e.target.value) })}><option>Choose</option>{playlists?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>}
        {f.content_type === "media" && <Field label="Media"><select className="input" onChange={(e) => setF({ ...f, media_id: Number(e.target.value) })}><option>Choose</option>{media?.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>}
      </div>
      <label className="check"><input type="checkbox" checked={f.all_players} onChange={(e) => setF({ ...f, all_players: e.target.checked })} />All players</label>
      {!f.all_players && <><Field label="Players"><div className="check-list">{players?.map((p) => <label key={p.id} className="check"><input type="checkbox" checked={f.player_ids.includes(p.id)} onChange={(e) => setF({ ...f, player_ids: e.target.checked ? [...f.player_ids, p.id] : f.player_ids.filter((x: string) => x !== p.id) })} />{p.name}</label>)}</div></Field>
        {groups && groups.length > 0 && <Field label="Groups"><div className="check-list">{groups.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={f.group_ids.includes(g.id)} onChange={(e) => setF({ ...f, group_ids: e.target.checked ? [...f.group_ids, g.id] : f.group_ids.filter((x: number) => x !== g.id) })} />{g.name}</label>)}</div></Field>}</>}
      <Field label="Duration in minutes" hint="Leave empty to keep it until cleared."><input className="input" type="number" min={1} value={f.duration_minutes} onChange={(e) => setF({ ...f, duration_minutes: e.target.value })} /></Field>
    </Modal>
  );
}
