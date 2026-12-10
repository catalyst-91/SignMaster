// Pages for the 1.2.1 additions. Each appears only while its feature is on (Settings > Advanced).
import { useEffect, useMemo, useState } from "react";
import { ago, get, post, put, useApi, useEvents } from "../api";
import { useAuth } from "../auth";
import { DaysPicker, Field, PageHead, Tabs, useAction } from "../ui";
import { THEME_DEFAULT, THEME_NAMES, loadTheme } from "../theme";

type Named = { id: any; name: string };
type ContentRef = { type: "playlist" | "layout" | "media"; id: number };

function useContentOptions() {
  const { data: pls } = useApi<Named[]>("/playlists");
  const { data: lays } = useApi<Named[]>("/layouts");
  const { data: media } = useApi<Named[]>("/media");
  return useMemo(() => [
    ...(pls || []).map((p) => ({ key: `playlist:${p.id}`, label: `Playlist: ${p.name}` })),
    ...(lays || []).filter((l: any) => !l.is_template).map((l) => ({ key: `layout:${l.id}`, label: `Layout: ${l.name}` })),
    ...(media || []).map((m) => ({ key: `media:${m.id}`, label: `Media: ${m.name}` })),
  ], [pls, lays, media]);
}

function ContentPicker({ value, onChange }: { value: ContentRef | null | undefined; onChange: (v: ContentRef | null) => void }) {
  const opts = useContentOptions();
  const key = value ? `${value.type}:${value.id}` : "";
  return <select className="input" value={key} onChange={(e) => {
    const [t, id] = e.target.value.split(":");
    onChange(e.target.value ? { type: t as ContentRef["type"], id: Number(id) } : null);
  }}><option value="">Choose…</option>{opts.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</select>;
}

const Hours = ({ value, onChange, disabled }: { value: [string, string] | null | undefined; onChange: (v: [string, string] | null) => void; disabled?: boolean }) =>
  <span className="row" style={{ gap: 6 }}>
    <label className="check"><input type="checkbox" checked={!!value} disabled={disabled} onChange={(e) => onChange(e.target.checked ? ["22:00", "06:00"] : null)} />Only between</label>
    {value && <><input className="input" type="time" value={value[0]} disabled={disabled} onChange={(e) => onChange([e.target.value, value[1]])} />and
      <input className="input" type="time" value={value[1]} disabled={disabled} onChange={(e) => onChange([value[0], e.target.value])} /></>}
  </span>;

// ISO days ("1" = Monday .. "7" = Sunday) <-> the dashboard's DaysPicker ("0" = Monday .. "6" = Sunday)
const toPicker = (iso?: string | null) => (iso ? iso.split("").map((d) => String(Number(d) - 1)).join("") : "0123456");
const fromPicker = (p: string) => (p.length === 7 ? "" : p.split("").map((d) => String(Number(d) + 1)).join(""));

// ====================================================================== queues and call staff

export function Queues() {
  const run = useAction();
  const { can } = useAuth();
  const { data: queues, reload } = useApi<any[]>("/queues");
  const { data: calls, reload: reloadCalls } = useApi<any[]>("/staff-calls");
  const { data: sites } = useApi<Named[]>("/sites");
  const [d, setD] = useState({ name: "", prefix: "", site_id: "" as number | "" });
  useEvents((m) => {
    if (m.type !== "event") return;
    if (m.event === "queue.changed") reload();
    if (m.event === "staff.called" || m.event === "staff.call_done") reloadCalls();
  }, [reload, reloadCalls]);
  const create = () => run(() => post("/queues", { ...d, site_id: d.site_id || null }), "Queue made").then((r) => r && (setD({ name: "", prefix: "", site_id: "" }), reload()));
  const origin = location.origin;
  return <>
    <PageHead title="Queues and staff calls" sub="People take a number on their phone from a QR code and watch their place. Staff call the next number here, and every screen showing the queue updates. People at a touch screen can also ask for staff." />
    <div className="grid2">
      <section className="panel" aria-labelledby="calls-h">
        <div className="panel-head"><h2 id="calls-h">Waiting for staff</h2></div>
        {calls && !calls.length && <p className="muted">Nobody is waiting. Calls from screens appear here straight away, and go to any alert channel that has "Call staff" turned on.</p>}
        {calls?.map((c) => <div key={c.id} className="list-row">
          <div><b>{c.player || "A screen"}</b> <span className="badge warn">{c.source === "voice" ? "asked by voice" : c.source === "phone" ? "from a phone" : "pressed on screen"}</span>
            {c.note && <div className="small">{c.note}</div>}<div className="muted small">{ago(c.created_at)}</div></div>
          {can("display.control") && <button className="btn small primary" onClick={() => run(() => post(`/staff-calls/${c.id}/done`), "Marked as helped").then(reloadCalls)}>Helped</button>}
        </div>)}
      </section>
      <section className="panel">
        <div className="panel-head"><h2>New queue</h2></div>
        <Field label="Name" hint="Shown on phones and available to layouts as a data source."><input className="input" value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} placeholder="Pharmacy" /></Field>
        <div className="row">
          <Field label="Number prefix" hint="Up to 4 letters, like P for P12."><input className="input" maxLength={4} value={d.prefix} onChange={(e) => setD({ ...d, prefix: e.target.value })} /></Field>
          <Field label="Site"><select className="input" value={d.site_id} onChange={(e) => setD({ ...d, site_id: Number(e.target.value) || "" })}><option value="">Any</option>{sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        </div>
        <button className="btn primary" disabled={!d.name.trim() || !can("content.write")} onClick={create}>Make queue</button>
      </section>
    </div>
    {queues?.map((q) => <section key={q.id} className="panel">
      <div className="panel-head"><h2>{q.name}</h2>{!q.open && <span className="badge">closed</span>}</div>
      <div className="row" style={{ alignItems: "center", gap: 24 }}>
        <div><div className="muted small">Now serving</div><div style={{ fontSize: 40, fontWeight: 700 }}>{q.serving || "–"}</div></div>
        <div><div className="muted small">Waiting</div><div style={{ fontSize: 40, fontWeight: 700 }}>{q.waiting}</div></div>
        <div><div className="muted small">Next</div><div style={{ fontSize: 28 }}>{q.next || "–"}</div></div>
        {can("display.control") && <button className="btn primary" style={{ fontSize: 18, padding: "12px 22px" }} disabled={!q.waiting}
          onClick={() => run(() => post<any>(`/queues/${q.id}/next`), "Called").then(reload)}>Call next</button>}
      </div>
      <p className="small">Phone link for a QR code: <span className="mono">{origin}{q.link}</span></p>
      <p className="muted small">On screens: add a data widget using the data source "Queue: {q.name}" (fields serving, next, waiting, recent).</p>
      {can("content.write") && <div className="row">
        <button className="btn small" onClick={() => run(() => put(`/queues/${q.id}`, { name: q.name, prefix: q.prefix, site_id: q.site_id, open: !q.open }), q.open ? "Queue closed" : "Queue opened").then(reload)}>{q.open ? "Close queue" : "Open queue"}</button>
        <button className="btn small ghost" onClick={() => run(() => post(`/queues/${q.id}/reset`), "Started again from 1").then(reload)}>Start again from 1</button>
      </div>}
    </section>)}
  </>;
}

// ====================================================================== phone handoff

export function Handoff() {
  const run = useAction();
  const { can } = useAuth();
  const { data: players } = useApi<Named[]>("/players");
  const [pid, setPid] = useState("");
  const { data: info, reload } = useApi<any>(pid ? `/handoff/players/${pid}` : null, [pid]);
  const [fb, setFb] = useState({ title: "", text: "", url: "" });
  useEffect(() => { if (info) setFb({ title: info.fallback.title || "", text: info.fallback.text || "", url: info.fallback.url || "" }); }, [info]);
  const opts = useContentOptions().filter((o) => !o.key.startsWith("playlist:"));
  const [ck, setCk] = useState("");
  const { data: ch, reload: reloadCh } = useApi<any>(ck ? `/handoff/content/${ck}` : null, [ck]);
  const [c, setC] = useState({ title: "", text: "", url: "" });
  useEffect(() => { setC({ title: ch?.title || "", text: ch?.text || "", url: ch?.url || "" }); }, [ch]);
  return <>
    <PageHead title="Phone handoff" sub="Put a QR code element on a layout and set its data to {handoff}. Scanning it opens, on the phone, what that screen is showing at that moment: the details you give each layout or media file below, or the screen's own text." />
    <div className="grid2">
      <section className="panel">
        <div className="panel-head"><h2>Details for content</h2></div>
        <Field label="Layout or media file"><select className="input" value={ck} onChange={(e) => setCk(e.target.value)}><option value="">Choose…</option>{opts.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</select></Field>
        {ck && <>
          <Field label="Title"><input className="input" value={c.title} onChange={(e) => setC({ ...c, title: e.target.value })} placeholder="Two burgers for $20" /></Field>
          <Field label="Text"><textarea className="input" rows={3} value={c.text} onChange={(e) => setC({ ...c, text: e.target.value })} /></Field>
          <Field label="Link (optional)" hint="Starts with https://"><input className="input" value={c.url} onChange={(e) => setC({ ...c, url: e.target.value })} /></Field>
          {can("content.write") && <button className="btn primary" onClick={() => run(() => put(`/handoff/content/${ck}`, c), "Saved").then(reloadCh)}>Save</button>}
        </>}
      </section>
      <section className="panel">
        <div className="panel-head"><h2>Each screen</h2></div>
        <Field label="Screen"><select className="input" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Choose…</option>{players?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
        {info && <>
          {!info.has_public_address && <p className="badge warn">Set the server's public address in Settings so phones can reach it.</p>}
          <p className="small">Link: <span className="mono">{info.link}</span></p>
          <p className="small">On screen now: {info.now?.now || "unknown"}. Scans: {info.scans_total} in the last 90 days (counts only; nobody is identified).</p>
          <h3>When the content has no details</h3>
          <Field label="Title"><input className="input" value={fb.title} onChange={(e) => setFb({ ...fb, title: e.target.value })} /></Field>
          <Field label="Text"><textarea className="input" rows={2} value={fb.text} onChange={(e) => setFb({ ...fb, text: e.target.value })} /></Field>
          <Field label="Link (optional)"><input className="input" value={fb.url} onChange={(e) => setFb({ ...fb, url: e.target.value })} /></Field>
          {can("players.manage") && <div className="row">
            <button className="btn primary" onClick={() => run(() => put(`/handoff/players/${pid}`, fb), "Saved").then(reload)}>Save</button>
            <button className="btn ghost" onClick={() => run(() => post(`/handoff/players/${pid}/new-link`), "New link made; old codes stop working").then(reload)}>Make a new link</button>
          </div>}
        </>}
      </section>
    </div>
  </>;
}

// ====================================================================== digital twin

export function Twin() {
  const run = useAction();
  const { can } = useAuth();
  const { data: sites } = useApi<Named[]>("/sites");
  const [sid, setSid] = useState<number | "">("");
  useEffect(() => { if (sites?.length && sid === "") setSid(sites[0].id); }, [sites]);
  const { data: t, reload } = useApi<any>(sid ? `/twin/sites/${sid}` : null, [sid]);
  const { data: media } = useApi<any[]>("/media");
  const [placing, setPlacing] = useState<string | null>(null);
  const [sel, setSel] = useState<any>(null);
  useEvents((m) => { if (m.type === "player_status") reload(); }, [reload]);
  useEffect(() => { const i = setInterval(reload, 30000); return () => clearInterval(i); }, [reload]);
  if (!sites) return null;
  if (!sites.length) return <><PageHead title="Floor plan" /><p className="muted">Add a site first (Sites and groups).</p></>;
  const plan = t?.plan || { width_m: 50, height_m: 30, media_id: null };
  const W = plan.width_m, H = plan.height_m;
  const click = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!placing) return;
    const svg = e.currentTarget, pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    const scr = t.screens.find((s: any) => s.id === placing);
    // x metres east, y metres north: the plan's top edge is north
    run(() => put(`/twin/players/${placing}`, { x: Math.round(p.x * 10) / 10, y: Math.round((H - p.y) * 10) / 10, facing_deg: scr?.facing_deg || 0, floor: scr?.floor || "" }), "Screen placed")
      .then(() => { setPlacing(null); reload(); });
  };
  const savePlan = (patch: any) => run(() => put(`/twin/sites/${sid}/plan`, { ...plan, ...patch }), "Plan saved").then(reload);
  const unplaced = (t?.screens || []).filter((s: any) => !s.placed);
  return <>
    <PageHead title="Floor plan" sub="Every screen at a site on its floor plan, with what it's showing and whether it's online. Positions here are the same ones wayfinding arrows use." />
    <div className="row" style={{ marginBottom: 12 }}>
      <Field label="Site"><select className="input" value={sid} onChange={(e) => setSid(Number(e.target.value))}>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
      {can("players.manage") && <>
        <Field label="Plan image"><select className="input" value={plan.media_id || ""} onChange={(e) => savePlan({ media_id: Number(e.target.value) || null })}>
          <option value="">None (grid)</option>{media?.filter((m) => m.kind === "image").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <Field label="Width (m)"><input className="input" type="number" min={1} defaultValue={W} key={`w${sid}${W}`} onBlur={(e) => Number(e.target.value) !== W && savePlan({ width_m: Number(e.target.value) })} /></Field>
        <Field label="Depth (m)"><input className="input" type="number" min={1} defaultValue={H} key={`h${sid}${H}`} onBlur={(e) => Number(e.target.value) !== H && savePlan({ height_m: Number(e.target.value) })} /></Field>
      </>}
    </div>
    <div className="grid2" style={{ gridTemplateColumns: "3fr 1fr" }}>
      <section className="panel">
        {placing && <p className="badge warn">Click the plan where {t.screens.find((s: any) => s.id === placing)?.name} is.</p>}
        <svg className="twin-plan" viewBox={`0 0 ${W} ${H}`} onClick={click} role="img" aria-label={`Floor plan of ${t?.site.name || "the site"}`}>
          {plan.media_id ? <image href={`/api/v1/media/${plan.media_id}/file`} x={0} y={0} width={W} height={H} preserveAspectRatio="none" opacity={0.85} />
            : Array.from({ length: Math.floor(W / 5) + 1 }, (_, i) => <line key={`v${i}`} x1={i * 5} y1={0} x2={i * 5} y2={H} stroke="#d5dae6" strokeWidth={0.1} />)
              .concat(Array.from({ length: Math.floor(H / 5) + 1 }, (_, i) => <line key={`h${i}`} x1={0} y1={i * 5} x2={W} y2={i * 5} stroke="#d5dae6" strokeWidth={0.1} />))}
          {t?.screens.filter((s: any) => s.placed).map((s: any) => {
            const cx = s.x, cy = H - s.y, colour = s.online ? (s.takeover ? "#b26b00" : "#17803d") : "#b3261e";
            return <g key={s.id} className="scr" onClick={(e) => { e.stopPropagation(); setSel(s); }}>
              <g transform={`translate(${cx} ${cy}) rotate(${s.facing_deg})`}><rect x={-1.6} y={-0.5} width={3.2} height={1} rx={0.2} fill={colour} /><path d="M0 -0.5 L0.8 -2 L-0.8 -2 Z" fill={colour} opacity={0.6} /></g>
              <text x={cx} y={cy + 2.4} textAnchor="middle" fill="#1c2333">{s.name}</text>
              <title>{`${s.name}: ${s.online ? "online" : "offline"}${s.showing ? `, showing ${s.showing}` : ""}`}</title>
            </g>;
          })}
        </svg>
        <p className="muted small">Green: online. Amber: showing something chosen with "Show this now". Red: offline. The point of each marker is the way the screen faces.</p>
      </section>
      <section className="panel">
        {sel ? <>
          <div className="panel-head"><h3>{sel.name}</h3></div>
          <p className="small">{sel.online ? "Online" : `Offline${sel.last_seen_at ? `, last seen ${ago(sel.last_seen_at)}` : ""}`}</p>
          <p className="small">Showing: {sel.takeover ? `${sel.takeover} (show this now)` : sel.showing || "unknown"}</p>
          <p className="small">Display: {sel.display}. Orientation: {sel.orientation}.</p>
          <img src={sel.screenshot} alt={`Last screenshot from ${sel.name}`} style={{ maxWidth: "100%" }} onError={(e) => ((e.target as HTMLImageElement).style.display = "none")} />
          {can("players.manage") && <div className="row">
            <button className="btn small" onClick={() => setPlacing(sel.id)}>Move</button>
            <button className="btn small ghost" onClick={() => run(() => put(`/twin/players/${sel.id}`, { x: sel.x, y: sel.y, facing_deg: (sel.facing_deg + 90) % 360, floor: sel.floor }), "Turned").then(() => { setSel({ ...sel, facing_deg: (sel.facing_deg + 90) % 360 }); reload(); })}>Turn 90°</button>
          </div>}
        </> : <p className="muted small">Choose a screen on the plan to see it.</p>}
        {unplaced.length > 0 && <><h3>Not on the plan yet</h3>{unplaced.map((s: any) => <div key={s.id} className="list-row"><span>{s.name}</span>
          {can("players.manage") && <button className="btn small" onClick={() => setPlacing(s.id)}>Place</button>}</div>)}</>}
      </section>
    </div>
  </>;
}

// ====================================================================== alert routing

const EVENT_LABEL: Record<string, string> = { player_offline: "Screen offline", health: "Health problems", emergency: "Emergency messages", deployment_failed: "Content failed to apply", call_staff: "Call staff" };

export function AlertRoutes() {
  const run = useAction();
  const { data, reload } = useApi<any>("/alert-routes");
  const { data: channels } = useApi<Named[]>("/notifications/channels");
  const { data: sites } = useApi<Named[]>("/sites");
  const [rows, setRows] = useState<any[]>([]);
  const [test, setTest] = useState({ event: "player_offline", site_id: "" as number | "" });
  const [answer, setAnswer] = useState<any>(null);
  useEffect(() => { if (data) setRows(data.routes); }, [data]);
  const upd = (i: number, patch: any) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const toggle = (list: any[], v: any) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return <>
    <PageHead title="Alert routing" sub="Decide who hears about what. When a rule matches an alert, only the rule's channels get it; when no rule matches, each channel's own choices apply. Rules use each site's local time." />
    {rows.map((r, i) => <section key={i} className="panel">
      <div className="row"><Field label="Rule name"><input className="input" value={r.name || ""} onChange={(e) => upd(i, { name: e.target.value })} placeholder="After hours: store managers" /></Field>
        <button className="btn small ghost" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>Remove</button></div>
      <div className="grid2">
        <div><h3>When</h3>
          <div className="check-list">{data?.events.map((ev: string) => <label key={ev} className="check"><input type="checkbox" checked={r.events.includes(ev)} onChange={() => upd(i, { events: toggle(r.events, ev) })} />{EVENT_LABEL[ev] || ev}</label>)}</div>
          <Field label="At sites" hint="None ticked: any site.">
            <div className="check-list">{sites?.map((s) => <label key={s.id} className="check"><input type="checkbox" checked={r.site_ids.includes(s.id)} onChange={() => upd(i, { site_ids: toggle(r.site_ids, s.id) })} />{s.name}</label>)}</div></Field>
          <Hours value={r.hours} onChange={(h) => upd(i, { hours: h })} />
          <Field label="Days"><DaysPicker value={toPicker(r.days)} onChange={(v) => upd(i, { days: fromPicker(v) || null })} /></Field>
        </div>
        <div><h3>Send to</h3>
          <div className="check-list">{channels?.map((c) => <label key={c.id} className="check"><input type="checkbox" checked={r.channel_ids.includes(c.id)} onChange={() => upd(i, { channel_ids: toggle(r.channel_ids, c.id) })} />{c.name}</label>)}</div>
          {channels && !channels.length && <p className="muted small">Add alert channels under Notifications first.</p>}
        </div>
      </div>
    </section>)}
    <div className="row">
      <button className="btn" onClick={() => setRows((x) => [...x, { name: "", events: ["player_offline"], site_ids: [], severity: [], hours: null, days: null, channel_ids: [] }])}>Add a rule</button>
      <button className="btn primary" onClick={() => run(() => put("/alert-routes", { routes: rows }), "Routing saved").then(reload)}>Save</button>
    </div>
    <section className="panel">
      <div className="panel-head"><h2>Try it</h2></div>
      <div className="row">
        <Field label="Alert"><select className="input" value={test.event} onChange={(e) => setTest({ ...test, event: e.target.value })}>{data?.events.map((ev: string) => <option key={ev} value={ev}>{EVENT_LABEL[ev] || ev}</option>)}</select></Field>
        <Field label="Site"><select className="input" value={test.site_id} onChange={(e) => setTest({ ...test, site_id: Number(e.target.value) || "" })}><option value="">None</option>{sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
        <button className="btn" onClick={() => run(() => post<any>("/alert-routes/test", { event: test.event, site_id: test.site_id || null })).then(setAnswer)}>Who would hear now?</button>
      </div>
      {answer && <p>{answer.explain}{answer.routed && `: ${answer.channels.map((c: any) => c.name).join(", ")}`}. Nothing was sent.</p>}
    </section>
  </>;
}

// ====================================================================== configuration history

const TYPE_LABEL: Record<string, string> = { playlist: "Playlist", layout: "Layout", schedule: "Schedule", player: "Screen settings", settings: "Server settings" };
const show = (v: any) => (v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v));

export function History() {
  const run = useAction();
  const { data: recent, reload: reloadRecent } = useApi<any[]>("/history");
  const [item, setItem] = useState<{ type: string; id: string; name: string } | null>(null);
  const { data: versions, reload } = useApi<any[]>(item ? `/history/${item.type}/${item.id}` : null, [item?.type, item?.id]);
  const [diff, setDiff] = useState<any>(null);
  const compare = (a: number, b?: number) => get<any>(`/history/diff?a=${a}${b ? `&b=${b}` : ""}`).then(setDiff);
  const restore = (v: any) => run(() => post(`/history/versions/${v.id}/restore`), `Version ${v.version} restored`).then(() => { reload(); reloadRecent(); setDiff(null); });
  const seen = new Set<string>();
  const items = (recent || []).filter((v) => { const k = `${v.entity_type}:${v.entity_id}`; if (seen.has(k)) return false; seen.add(k); return true; });
  return <>
    <PageHead title="Change history" sub="Every saved version of playlists, layouts, schedules, screen settings and server settings, kept from when this feature was turned on. Compare any two versions, or put an old one back: restoring saves it again, so it's a new version you can undo too." />
    <div className="grid2" style={{ gridTemplateColumns: "1fr 2fr" }}>
      <section className="panel">
        <div className="panel-head"><h2>Recently changed</h2></div>
        {recent && !recent.length && <p className="muted">Nothing yet. Versions appear here from the next save.</p>}
        {items.map((v) => <button key={`${v.entity_type}:${v.entity_id}`} className={`list-row btn-reset${item?.type === v.entity_type && item?.id === v.entity_id ? " active" : ""}`} style={{ width: "100%", textAlign: "left" }}
          onClick={() => { setItem({ type: v.entity_type, id: v.entity_id, name: v.name }); setDiff(null); }}>
          <span><b>{v.name}</b><div className="muted small">{TYPE_LABEL[v.entity_type]} · {v.actor}, {ago(v.created_at)}</div></span></button>)}
      </section>
      <section className="panel">
        {!item ? <p className="muted">Choose something on the left.</p> : <>
          <div className="panel-head"><h2>{item.name}</h2><span className="badge">{TYPE_LABEL[item.type]}</span></div>
          <table className="table"><thead><tr><th>Version</th><th>Saved</th><th>By</th><th /></tr></thead><tbody>
            {versions?.map((v, i) => <tr key={v.id}><td>{v.version}{i === 0 && " (latest)"}</td><td>{ago(v.created_at)}</td><td>{v.actor}</td>
              <td className="row" style={{ gap: 6 }}>
                <button className="btn small" onClick={() => compare(v.id)}>Compare with now</button>
                {versions[i + 1] && <button className="btn small ghost" onClick={() => compare(versions[i + 1].id, v.id)}>What changed</button>}
                {i > 0 && <button className="btn small ghost" onClick={() => restore(v)}>Restore</button>}
              </td></tr>)}
          </tbody></table>
          {diff && <div style={{ marginTop: 12 }}>
            <h3>From {diff.from} to {diff.to}</h3>
            {!diff.changes.length ? <p className="muted">No differences.</p> : <>
              <div className="diff-row muted"><b>Field</b><b>Before</b><b>After</b></div>
              {diff.changes.map((c: any) => <div key={c.path} className="diff-row"><span className="mono">{c.path}</span><span className="before">{show(c.before)}</span><span className="after">{show(c.after)}</span></div>)}
            </>}
          </div>}
        </>}
      </section>
    </div>
  </>;
}

// ====================================================================== theme and ambient

export function ThemeAmbient() {
  const run = useAction();
  const { can } = useAuth();
  const { data: sites } = useApi<Named[]>("/sites");
  const [siteId, setSiteId] = useState<number | "">("");
  const { data: th, reload } = useApi<any>(`/theme${siteId ? `?site_id=${siteId}` : ""}`, [siteId]);
  const [cols, setCols] = useState<Record<string, string>>({});
  useEffect(() => { if (th) setCols(siteId ? th.site || {} : th.server || {}); }, [th, siteId]);
  const { data: amb, reload: reloadAmb } = useApi<any>("/ambient");
  const { data: conds } = useApi<Named[]>("/conditions");
  const [a, setA] = useState<any>(null);
  useEffect(() => { if (amb) setA(amb); }, [amb]);
  const edit = can("system.manage");
  const saveTheme = () => run(() => put(siteId ? `/theme/sites/${siteId}` : "/theme", { colours: cols }), "Theme saved").then(() => { reload(); loadTheme(true); });
  return <>
    <PageHead title="Theme and ambient mode" sub="Brand colours that layouts can follow: pick a theme swatch for a colour in the Studio, and changing it here changes every layout using it. Ambient mode shows calm, dimmed content at quiet times." />
    <div className="grid2">
      <section className="panel">
        <div className="panel-head"><h2>Theme colours</h2></div>
        <Field label="For"><select className="input" value={siteId} onChange={(e) => setSiteId(Number(e.target.value) || "")}><option value="">Every site</option>{sites?.map((s) => <option key={s.id} value={s.id}>{s.name} only</option>)}</select></Field>
        {THEME_NAMES.map((n) => {
          const v = cols[n] || (siteId ? th?.theme?.[n] : THEME_DEFAULT[n]) || THEME_DEFAULT[n];
          return <label key={n} className="insp-row color" style={{ display: "flex", gap: 8, alignItems: "center", margin: "6px 0" }}>
            <input type="color" value={v} disabled={!edit} onChange={(e) => setCols({ ...cols, [n]: e.target.value })} aria-label={n} />
            <span style={{ textTransform: "capitalize", minWidth: 90 }}>{n}</span><span className="mono small">{v}</span>
            {cols[n] && <button className="btn small ghost" disabled={!edit} onClick={() => { const c = { ...cols }; delete c[n]; setCols(c); }}>{siteId ? "Use the main theme" : "Default"}</button>}
          </label>;
        })}
        {edit && <button className="btn primary" onClick={saveTheme}>Save theme</button>}
      </section>
      {a && <section className="panel">
        <div className="panel-head"><h2>Ambient mode</h2></div>
        <label className="check"><input type="checkbox" checked={a.enabled} disabled={!edit} onChange={(e) => setA({ ...a, enabled: e.target.checked })} />Show ambient content at quiet times</label>
        <Field label="Content"><ContentPicker value={a.content} onChange={(c) => setA({ ...a, content: c })} /></Field>
        <Hours value={a.hours} disabled={!edit} onChange={(h) => setA({ ...a, hours: h })} />
        <Field label="Days"><DaysPicker value={toPicker(a.days)} onChange={(v) => setA({ ...a, days: fromPicker(v) || null })} /></Field>
        <Field label="Only while this condition is on (optional)" hint="For example a sensor condition for 'nobody nearby'.">
          <select className="input" value={a.condition_id || ""} disabled={!edit} onChange={(e) => setA({ ...a, condition_id: Number(e.target.value) || null })}><option value="">No condition</option>{conds?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <Field label={`Brightness: ${Math.round((a.dim ?? 0.6) * 100)}%`}><input type="range" min={10} max={100} value={Math.round((a.dim ?? 0.6) * 100)} disabled={!edit} onChange={(e) => setA({ ...a, dim: Number(e.target.value) / 100 })} /></Field>
        <p className="muted small">Screens check the hours on their own clock, so this works offline. Emergency messages, "Show this now", display off and someone using a touch screen always come first.</p>
        {edit && <button className="btn primary" disabled={a.enabled && !a.content} onClick={() => run(() => put("/ambient", a), "Ambient mode saved").then(reloadAmb)}>Save</button>}
      </section>}
    </div>
  </>;
}

// ====================================================================== beacons

export function Beacons() {
  const run = useAction();
  const { can } = useAuth();
  const { data, reload } = useApi<any>("/beacons/rules");
  const { data: players } = useApi<Named[]>("/players");
  const [rows, setRows] = useState<any[]>([]);
  const [sim, setSim] = useState({ player_id: "", id: "", rssi: -55 });
  const [simOut, setSimOut] = useState<any>(null);
  useEffect(() => { if (data) setRows(data.rules); }, [data]);
  const upd = (i: number, patch: any) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const edit = can("display.control");
  return <>
    <PageHead title="Beacon-triggered content" sub="When a Bluetooth beacon comes near a screen (a staff badge, a VIP card, a tagged trolley), show chosen content for a few minutes. It never replaces content a person chose with Show this now, and each rule waits before it can fire again." />
    {rows.map((r, i) => <section key={i} className="panel">
      <div className="row">
        <Field label="Name"><input className="input" value={r.name || ""} onChange={(e) => upd(i, { name: e.target.value })} /></Field>
        <Field label="Beacon ID" hint="As your scanner reports it (UUID, MAC address or name)."><input className="input mono" value={r.beacon_id} onChange={(e) => upd(i, { beacon_id: e.target.value })} /></Field>
        <Field label="Closer than (signal dBm)" hint="-50 is very close, -90 is far."><input className="input" type="number" min={-120} max={0} value={r.min_rssi} onChange={(e) => upd(i, { min_rssi: Number(e.target.value) })} /></Field>
      </div>
      <div className="row">
        <Field label="Show"><ContentPicker value={r.content} onChange={(c) => upd(i, { content: c })} /></Field>
        <Field label="For (minutes)"><input className="input" type="number" min={1} max={60} value={r.minutes} onChange={(e) => upd(i, { minutes: Number(e.target.value) })} /></Field>
        <Field label="Then wait (minutes)"><input className="input" type="number" min={0} max={1440} value={r.cooldown_min} onChange={(e) => upd(i, { cooldown_min: Number(e.target.value) })} /></Field>
      </div>
      <Field label="On screens" hint="None ticked: any screen that sees it.">
        <div className="check-list" style={{ maxHeight: 140, overflow: "auto" }}>{players?.map((p) => <label key={p.id} className="check"><input type="checkbox" checked={r.player_ids.includes(p.id)}
          onChange={() => upd(i, { player_ids: r.player_ids.includes(p.id) ? r.player_ids.filter((x: string) => x !== p.id) : [...r.player_ids, p.id] })} />{p.name}</label>)}</div></Field>
      {edit && <button className="btn small ghost" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>Remove</button>}
    </section>)}
    {edit && <div className="row">
      <button className="btn" onClick={() => setRows((x) => [...x, { name: "", beacon_id: "", min_rssi: -75, content: null, minutes: 2, cooldown_min: 10, player_ids: [] }])}>Add a rule</button>
      <button className="btn primary" onClick={() => run(() => put("/beacons/rules", { rules: rows }), "Beacon rules saved").then(reload)}>Save</button>
    </div>}
    <section className="panel">
      <div className="panel-head"><h2>Try it without hardware</h2><span className="badge warn">simulated</span></div>
      <p className="muted small">Pretend a beacon was seen, to check your rules. Real sightings come from a screen's own scanner, or from a separate scanner using an API key (POST /api/v1/beacons/sighting).</p>
      <div className="row">
        <Field label="Screen"><select className="input" value={sim.player_id} onChange={(e) => setSim({ ...sim, player_id: e.target.value })}><option value="">Choose…</option>{players?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
        <Field label="Beacon ID"><input className="input mono" value={sim.id} onChange={(e) => setSim({ ...sim, id: e.target.value })} /></Field>
        <Field label="Signal (dBm)"><input className="input" type="number" value={sim.rssi} onChange={(e) => setSim({ ...sim, rssi: Number(e.target.value) })} /></Field>
        <button className="btn" disabled={!sim.player_id || !sim.id || !edit} onClick={() => run(() => post<any>("/beacons/simulate", { player_id: sim.player_id, beacons: [{ id: sim.id, rssi: sim.rssi }] })).then(setSimOut)}>Simulate</button>
      </div>
      {simOut && <p>{simOut.shown.length ? `Showing ${simOut.shown[0].content} until ${new Date(simOut.shown[0].until).toLocaleTimeString()}.` : "No rule fired (too far, cooling down, another screen, or a person's choice is showing)."}</p>}
    </section>
  </>;
}
