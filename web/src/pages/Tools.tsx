// Pages and panels for the optional feature groups (Settings > Advanced). Each one appears only while
// its feature is on; the kill switch is always available to people who can control displays.
import { useEffect, useState } from "react";
import { ago, get, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { useFeatures } from "../features";
import { Empty, Field, Modal, PageHead, Tabs, useAction } from "../ui";

type Named = { id: any; name: string };
const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const isoDays = (d?: string | null) => (d ? d.split("").map((x) => DAY_NAMES[Number(x) - 1]).join(", ") : "every day");
const today = () => new Date().toISOString().slice(0, 10);

// ====================================================================== kill switch

export function KillSwitch() {
  const run = useAction();
  const { data: players } = useApi<Named[]>("/players");
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<"all" | "players">("players");
  const [ids, setIds] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const go = () => run(() => post("/kill-switch", { scope, target_ids: scope === "all" ? [] : ids, reason }), "Screens blanked").then((r) => r && setOpen(false));
  return <>
    <button className="btn" onClick={() => setOpen(true)}>Blank screens</button>
    {open && <Modal title="Blank screens now" onClose={() => setOpen(false)}
      footer={<><button className="btn ghost" onClick={() => setOpen(false)}>Cancel</button>
        <button className="btn solid-danger" disabled={reason.trim().length < 3 || (scope === "players" && !ids.length)} onClick={go}>Blank screens</button></>}>
      <p className="muted" style={{ marginTop: 0 }}>For wrong content on air or a take-down request. The chosen screens go black within seconds, above every schedule. Emergency messages still show. Clear it from the list on this page.</p>
      <Field label="Which screens">
        <select className="input" value={scope} onChange={(e) => setScope(e.target.value as any)}>
          <option value="players">Chosen screens</option><option value="all">Every screen</option>
        </select>
      </Field>
      {scope === "players" && <div className="check-list" style={{ maxHeight: 200, overflow: "auto" }}>
        {players?.map((p) => <label key={p.id} className="check"><input type="checkbox" checked={ids.includes(p.id)}
          onChange={(e) => setIds((l) => (e.target.checked ? [...l, p.id] : l.filter((x) => x !== p.id)))} />{p.name}</label>)}
      </div>}
      <Field label="Reason" hint="Kept in the audit log.">
        <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Wrong price on the lunch menu" />
      </Field>
    </Modal>}
  </>;
}

// ====================================================================== advertiser rules

export function AdRules() {
  const [tab, setTab] = useState<"content" | "bookings" | "sentence" | "preview">("content");
  return <>
    <PageHead title="Advertiser rules" sub="Keep competing brands apart, give advertisers the share of airtime they paid for, and book airtime ahead. Players apply the rules to each loop, so they keep working offline." />
    <Tabs tabs={[["content", "Advertisers and categories"], ["preview", "Check a loop"], ["bookings", "Bookings"], ["sentence", "Schedule from a sentence"]]} value={tab} onChange={setTab} />
    {tab === "content" && <ContentMeta />}
    {tab === "preview" && <LoopPreview />}
    {tab === "bookings" && <Bookings />}
    {tab === "sentence" && <Sentence />}
  </>;
}

function ContentMeta() {
  const run = useAction();
  const { can } = useAuth();
  const { data: media } = useApi<Named[]>("/media");
  const { data: meta, reload } = useApi<Record<string, any>>("/rules/meta");
  const [edit, setEdit] = useState<Record<string, any>>({});
  const save = (key: string) => run(() => put(`/rules/meta/${key}`, { ...(meta?.[key] || {}), ...edit[key], share: edit[key]?.share === "" ? null : edit[key]?.share ?? meta?.[key]?.share }), "Saved").then(() => { setEdit((e) => ({ ...e, [key]: undefined })); reload(); });
  if (media && !media.length) return <Empty title="No media yet">Upload adverts to the media library, then set who they belong to here.</Empty>;
  return <section className="panel table-wrap">
    <table className="table">
      <thead><tr><th>Media</th><th>Advertiser</th><th>Category</th><th>Share of loop (%)</th><th /></tr></thead>
      <tbody>{media?.map((m) => {
        const key = `media:${m.id}`, cur = { ...(meta?.[key] || {}), ...(edit[key] || {}) };
        const set = (k: string, v: any) => setEdit((e) => ({ ...e, [key]: { ...(e[key] || {}), [k]: v } }));
        return <tr key={key}>
          <td>{m.name}</td>
          <td><input className="input" aria-label={`Advertiser for ${m.name}`} value={cur.advertiser || ""} onChange={(e) => set("advertiser", e.target.value)} /></td>
          <td><input className="input" aria-label={`Category for ${m.name}`} value={cur.category || ""} placeholder="cola, banks…" onChange={(e) => set("category", e.target.value)} /></td>
          <td><input className="input" type="number" min={0} max={100} style={{ width: 90 }} aria-label={`Share for ${m.name}`} value={cur.share ?? ""} onChange={(e) => set("share", e.target.value === "" ? "" : Number(e.target.value))} /></td>
          <td>{can("content.write") && edit[key] && <button className="btn small primary" onClick={() => save(key)}>Save</button>}</td>
        </tr>;
      })}</tbody>
    </table>
    <p className="muted small">Content in the same category never plays back to back. A share is a percentage of each loop's running time; short items are repeated to reach it.</p>
  </section>;
}

function LoopPreview() {
  const { data: playlists } = useApi<Named[]>("/playlists");
  const [pid, setPid] = useState<number | null>(null);
  const [res, setRes] = useState<any>(null);
  useEffect(() => { if (pid) get(`/rules/playlists/${pid}`).then(setRes).catch(() => setRes(null)); }, [pid]);
  return <section className="panel">
    <Field label="Playlist"><select className="input" value={pid ?? ""} onChange={(e) => setPid(Number(e.target.value) || null)}>
      <option value="">Choose a playlist</option>{playlists?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
    {res && <>
      <p>Loop length {res.loop_seconds}s.</p>
      {res.warnings?.map((w: string) => <p key={w} className="badge warn">{w}</p>)}
      <ol>{res.order.map((o: any, i: number) => <li key={i}>{o.name}{o.advertiser ? ` (${o.advertiser})` : ""} <span className="muted small">{o.seconds}s{o.category ? `, ${o.category}` : ""}</span></li>)}</ol>
      {res.achieved && Object.keys(res.achieved).length > 0 && <table className="table"><thead><tr><th>Advertiser</th><th>Promised</th><th>On air</th></tr></thead>
        <tbody>{Object.entries(res.achieved).map(([a, v]: any) => <tr key={a}><td>{a}</td><td>{v.promised ? `${v.promised}%` : "—"}</td><td>{v.share}%</td></tr>)}</tbody></table>}
    </>}
  </section>;
}

function Bookings() {
  const run = useAction();
  const { data: list, reload } = useApi<any[]>("/rules/reservations");
  const { data: players } = useApi<Named[]>("/players");
  const [d, setD] = useState({ advertiser: "", share: 20, start_date: today(), end_date: today(), player_ids: [] as string[] });
  const name = (id: string) => players?.find((p) => p.id === id)?.name || id;
  const add = () => run(() => post("/rules/reservations", d), "Booked").then((r) => r && reload());
  return <div className="grid2">
    <section className="panel">
      <div className="panel-head"><h3>Book airtime</h3></div>
      <Field label="Advertiser"><input className="input" value={d.advertiser} onChange={(e) => setD({ ...d, advertiser: e.target.value })} /></Field>
      <div className="row">
        <Field label="Share (%)"><input className="input" type="number" min={1} max={100} value={d.share} onChange={(e) => setD({ ...d, share: Number(e.target.value) })} /></Field>
        <Field label="From"><input className="input" type="date" value={d.start_date} onChange={(e) => setD({ ...d, start_date: e.target.value })} /></Field>
        <Field label="To"><input className="input" type="date" value={d.end_date} onChange={(e) => setD({ ...d, end_date: e.target.value })} /></Field>
      </div>
      <div className="check-list" style={{ maxHeight: 180, overflow: "auto" }}>{players?.map((p) => <label key={p.id} className="check">
        <input type="checkbox" checked={d.player_ids.includes(p.id)} onChange={(e) => setD({ ...d, player_ids: e.target.checked ? [...d.player_ids, p.id] : d.player_ids.filter((x) => x !== p.id) })} />{p.name}</label>)}</div>
      <button className="btn primary" disabled={!d.advertiser || !d.player_ids.length} onClick={add}>Book</button>
      <p className="muted small">A booking that would take any screen over 100% on any day is refused, with the days that clash.</p>
    </section>
    <section className="panel">
      <div className="panel-head"><h3>Booked</h3></div>
      {list && !list.length && <p className="muted">No bookings yet.</p>}
      {list?.map((r) => <div key={r.id} className="list-row"><div><b>{r.advertiser}</b> {r.share}%
        <div className="muted small">{r.start_date} to {r.end_date} on {r.player_ids.map(name).join(", ")}{r.status !== "confirmed" ? ` (${r.status})` : ""}</div></div></div>)}
    </section>
  </div>;
}

function Sentence() {
  const run = useAction();
  const [text, setText] = useState("");
  const [p, setP] = useState<any>(null);
  const [done, setDone] = useState<string | null>(null);
  return <section className="panel">
    <Field label="Describe the schedule" hint='For example: "Show Summer menu on Foyer TV weekdays 7am to 11am until 31 March". Nothing is saved until you confirm.'>
      <input className="input" value={text} onChange={(e) => { setText(e.target.value); setP(null); setDone(null); }} />
    </Field>
    <button className="btn" disabled={text.trim().length < 3} onClick={() => run(() => post("/rules/parse", { text })).then((r) => r && setP(r))}>Read it</button>
    {p && <div className="subpanel" style={{ marginTop: 12 }}>
      <p><b>{p.summary}</b></p>
      <p className="muted small">Days: {isoDays(p.days)}. {p.start_time ? `${p.start_time} to ${p.end_time}` : "All day"}. {p.start_date ? `From ${p.start_date}` : "From today"}{p.end_date ? ` until ${p.end_date}` : ""}.</p>
      {p.unclear?.length > 0 && <p className="badge warn">Not understood: {p.unclear.join("; ")}</p>}
      <button className="btn primary" disabled={!p.ok} onClick={() => run(() => post<any>("/rules/parse/confirm", { proposal: p }), "Schedule created").then((r) => r && (setDone(r.name), setP(null)))}>Create this schedule</button>
    </div>}
    {done && <p>Created “{done}”. It's on the Schedule page.</p>}
  </section>;
}

// ====================================================================== compliance

export function Compliance() {
  const [tab, setTab] = useState<"rules" | "checks" | "sources">("rules");
  return <>
    <PageHead title="Content rules and checks" sub="Keep restricted content away from places and times where it isn't allowed, check layouts for readability, and record where content came from." />
    <Tabs tabs={[["rules", "Place and time rules"], ["checks", "Layout checks"], ["sources", "Where content came from"]]} value={tab} onChange={setTab} />
    {tab === "rules" && <ComplianceRules />}
    {tab === "checks" && <LayoutChecks />}
    {tab === "sources" && <Sources />}
  </>;
}

function ComplianceRules() {
  const run = useAction();
  const { can } = useAuth();
  const { data, reload } = useApi<{ rules: any[]; flags: string[] }>("/compliance/rules");
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => { if (data) setRows(data.rules); }, [data]);
  const set = (i: number, k: string, v: any) => setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const save = () => run(() => put("/compliance/rules", rows.map((r) => ({ ...r, site_tags: typeof r.site_tags === "string" ? r.site_tags.split(",").map((s: string) => s.trim()).filter(Boolean) : r.site_tags || [], hours: r.hours?.[0] ? r.hours : null, days: r.days || null }))), "Rules saved").then(reload);
  return <section className="panel">
    <p className="muted" style={{ marginTop: 0 }}>Mark content with flags (alcohol, gambling and so on) in the media library. A rule stops flagged content playing at sites with a tag, during hours you set. Players check this against their own clock, offline too.</p>
    {rows.map((r, i) => <div key={i} className="row subpanel" style={{ marginBottom: 8 }}>
      <Field label="Content flagged"><select className="input" value={r.flags?.[0] || ""} onChange={(e) => set(i, "flags", [e.target.value])}>
        <option value="" />{data?.flags.map((f) => <option key={f}>{f}</option>)}</select></Field>
      <Field label="At sites tagged" hint="Comma separated. Empty means every site."><input className="input" value={Array.isArray(r.site_tags) ? r.site_tags.join(", ") : r.site_tags || ""} onChange={(e) => set(i, "site_tags", e.target.value)} /></Field>
      <Field label="From"><input className="input" type="time" value={r.hours?.[0] || ""} onChange={(e) => set(i, "hours", [e.target.value, r.hours?.[1] || "23:59"])} /></Field>
      <Field label="To"><input className="input" type="time" value={r.hours?.[1] || ""} onChange={(e) => set(i, "hours", [r.hours?.[0] || "00:00", e.target.value])} /></Field>
      <Field label="Days" hint="1 = Monday … 7 = Sunday"><input className="input" value={r.days || ""} placeholder="12345" onChange={(e) => set(i, "days", e.target.value.replace(/[^1-7]/g, ""))} /></Field>
      <button className="btn small ghost" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>Remove</button>
    </div>)}
    {can("system.manage") && <div className="row"><button className="btn" onClick={() => setRows((x) => [...x, { flags: [], site_tags: [], hours: null, days: "" }])}>Add a rule</button>
      <button className="btn primary" onClick={save}>Save rules</button></div>}
  </section>;
}

function LayoutChecks() {
  const { data } = useApi<any[]>("/compliance/checks");
  if (data && !data.length) return <Empty title="No layouts yet" />;
  return <section className="panel">
    {data?.map((l) => <div key={l.layout_id} className="list-row" style={{ alignItems: "flex-start" }}>
      <div><b>{l.name}</b>
        {l.findings.length ? <ul className="small">{l.findings.map((f: any, i: number) => <li key={i}><span className={`badge ${f.level === "error" ? "fault" : "warn"}`}>{f.check.replace("_", " ")}</span> {f.message}</li>)}</ul>
          : <div className="muted small">No problems found.</div>}</div>
      <span className="muted small">{l.errors} errors, {l.warnings} warnings</span>
    </div>)}
  </section>;
}

function Sources() {
  const { data } = useApi<any[]>("/compliance/provenance");
  return <section className="panel table-wrap"><table className="table">
    <thead><tr><th>Media</th><th>Source</th><th>AI generated</th><th>Uploaded</th><th>Fingerprint</th></tr></thead>
    <tbody>{data?.map((m) => <tr key={m.key}><td>{m.name}</td><td>{m.source || <span className="muted">not recorded</span>}</td>
      <td>{m.ai_generated === undefined ? "—" : m.ai_generated ? "Yes" : "No"}</td><td>{m.uploaded ? ago(m.uploaded) : "—"}</td>
      <td className="mono small" title={m.sha256}>{m.sha256?.slice(0, 12)}</td></tr>)}</tbody>
  </table></section>;
}

// ====================================================================== insights

export function Insights() {
  const { on } = useFeatures();
  const tabs: ["proof" | "trends" | "roi" | "audience" | "optimiser", string][] = [["proof", "Proof of play"], ["trends", "Unusual days"], ["roi", "Cost and return"]];
  if (on("audience")) tabs.push(["audience", "Audience"]);
  if (on("optimiser")) tabs.push(["optimiser", "Airtime suggestions"]);
  const [tab, setTab] = useState(tabs[0][0]);
  return <>
    <PageHead title="Insights" sub="Tamper-evident proof of what played, unusual changes in plays and scans, and what your screens cost and return." />
    <Tabs tabs={tabs} value={tab} onChange={setTab} />
    {tab === "proof" && <Proof />}
    {tab === "trends" && <Trends />}
    {tab === "roi" && <Roi />}
    {tab === "audience" && <Audience />}
    {tab === "optimiser" && <Optimiser />}
  </>;
}

function Proof() {
  const run = useAction();
  const { data, reload } = useApi<any>("/insights/proof/verify");
  return <section className="panel">
    <p className="muted" style={{ marginTop: 0 }}>Each day's plays are sealed into a chain of fingerprints. If a sealed play is changed or deleted later, checking the chain shows the day it happened. Days are sealed automatically every hour once they're over.</p>
    {data && (data.ok ? <p><span className="badge live">Chain intact</span> {data.days} days, {data.records} plays sealed.</p>
      : <p><span className="badge fault">Changed</span> {data.day}: {data.problem}</p>)}
    <button className="btn" onClick={() => run(() => post("/insights/proof/seal"), "Sealed up to yesterday").then(reload)}>Seal now</button>
  </section>;
}

function Trends() {
  const [metric, setMetric] = useState("plays");
  const { data } = useApi<any>(`/insights/anomalies?metric=${metric}`, [metric]);
  const max = Math.max(1, ...(data?.series || []).map((s: any) => s.value));
  const flagged = new Set((data?.anomalies || []).map((a: any) => a.date));
  return <section className="panel">
    <Field label="Measure"><select className="input" value={metric} onChange={(e) => setMetric(e.target.value)}><option value="plays">Plays</option><option value="scans">QR scans</option><option value="audience">People counted</option></select></Field>
    <svg viewBox={`0 0 ${(data?.series.length || 1) * 8} 80`} style={{ width: "100%", height: 120 }} role="img" aria-label={`Daily ${metric}`}>
      {data?.series.map((s: any, i: number) => <rect key={s.date} x={i * 8 + 1} width={6} y={80 - (s.value / max) * 76} height={(s.value / max) * 76} rx={1}
        fill={flagged.has(s.date) ? "var(--fault)" : "var(--accent)"}><title>{s.date}: {s.value}</title></rect>)}
    </svg>
    {data && (data.anomalies.length ? <ul>{data.anomalies.map((a: any) => <li key={a.date}>{a.date}: {a.value} ({a.direction === "up" ? "well above" : "well below"} the usual {a.expected})</li>)}</ul>
      : <p className="muted">Nothing unusual in the last {data.series.length} days.</p>)}
  </section>;
}

function Roi() {
  const run = useAction();
  const [d, setD] = useState({ screens: 10, hardware_cost: 1200, monthly_running: 25, months: 36, revenue_per_month: 2500, content_cost_per_month: 0 });
  const [r, setR] = useState<any>(null);
  const f = (k: keyof typeof d, label: string) => <Field label={label}><input className="input" type="number" min={0} value={d[k]} onChange={(e) => setD({ ...d, [k]: Number(e.target.value) })} /></Field>;
  return <section className="panel">
    <div className="row">{f("screens", "Screens")}{f("hardware_cost", "Hardware per screen")}{f("monthly_running", "Running cost per screen, monthly")}</div>
    <div className="row">{f("months", "Months")}{f("revenue_per_month", "Revenue or savings, monthly")}{f("content_cost_per_month", "Content cost, monthly")}</div>
    <button className="btn primary" onClick={() => run(() => post("/insights/roi", d)).then(setR)}>Work it out</button>
    {r && <p>Total cost {r.total_cost.toLocaleString()}, return {r.total_revenue.toLocaleString()}, net {r.net.toLocaleString()}. {r.payback_months !== null ? `Pays for itself in ${r.payback_months} months.` : "Doesn't pay for itself in this period."}</p>}
  </section>;
}

function Audience() {
  const run = useAction();
  const { data: players } = useApi<Named[]>("/players");
  const [pid, setPid] = useState("");
  const { data, reload } = useApi<any>(`/audience/summary${pid ? `?player_id=${pid}` : ""}`, [pid]);
  const max = Math.max(1, ...(data?.by_hour_utc || [0]));
  return <section className="panel">
    <p className="muted" style={{ marginTop: 0 }}>Counts only: sensors send how many people passed and how long they stayed. No images or identities are stored, and counts are deleted after the retention period.</p>
    <div className="row"><Field label="Screen"><select className="input" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">All screens</option>{players?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
      {pid && <button className="btn" onClick={() => run(() => post(`/audience/simulate?player_id=${pid}&hours=24`), "Added a day of simulated counts").then(reload)}>Add simulated counts</button>}</div>
    {data && <>
      {data.simulated && <p className="badge warn">These counts are simulated test data, not from a real sensor.</p>}
      <p>{data.people} people in 7 days{data.average_dwell_s !== null ? `, staying ${data.average_dwell_s}s on average` : ""}.</p>
      <svg viewBox="0 0 192 60" style={{ width: "100%", height: 90 }} role="img" aria-label="People by hour (UTC)">
        {data.by_hour_utc.map((v: number, h: number) => <rect key={h} x={h * 8 + 1} width={6} y={60 - (v / max) * 56} height={(v / max) * 56} rx={1} fill="var(--accent)"><title>{h}:00 UTC: {v}</title></rect>)}
      </svg>
    </>}
  </section>;
}

function Optimiser() {
  const { data: playlists } = useApi<Named[]>("/playlists");
  const [pid, setPid] = useState<number | null>(null);
  const [res, setRes] = useState<any>(null);
  useEffect(() => { if (pid) get(`/insights/optimiser/${pid}`).then(setRes).catch(() => setRes(null)); }, [pid]);
  return <section className="panel">
    <p className="muted" style={{ marginTop: 0 }}>Suggests airtime for each item from plays and recorded results (sales, scans, sign-ups). Items with little evidence keep a fair share. Nothing changes until you edit the playlist or the shares.</p>
    <Field label="Playlist"><select className="input" value={pid ?? ""} onChange={(e) => setPid(Number(e.target.value) || null)}>
      <option value="">Choose a playlist</option>{playlists?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
    {res && <table className="table"><thead><tr><th>Item</th><th>Plays</th><th>Results</th><th>Suggested share</th></tr></thead>
      <tbody>{Object.entries(res.weights).map(([k, w]: any) => <tr key={k}><td>{k}</td><td>{res.evidence[k].plays}</td><td>{res.evidence[k].results}</td><td>{w}%</td></tr>)}</tbody></table>}
  </section>;
}

// ====================================================================== engagement

export function Polls() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/polls");
  const [q, setQ] = useState("");
  const [opts, setOpts] = useState("Yes\nNo");
  useEffect(() => { const t = setInterval(reload, 5000); return () => clearInterval(t); }, [reload]);
  const create = () => run(() => post("/polls", { question: q, options: opts.split("\n").map((s) => s.trim()).filter(Boolean) }), "Poll started").then((r) => r && (setQ(""), reload()));
  return <>
    <PageHead title="Live polls" sub="Ask a question on screen. People vote on their phones from a QR code; one vote per phone. Put the results link in a web page or data widget to show live results." />
    <div className="grid2">
      <section className="panel">
        <div className="panel-head"><h3>New poll</h3></div>
        <Field label="Question"><input className="input" value={q} onChange={(e) => setQ(e.target.value)} /></Field>
        <Field label="Answers" hint="One per line, 2 to 8."><textarea className="input" rows={4} value={opts} onChange={(e) => setOpts(e.target.value)} /></Field>
        <button className="btn primary" disabled={q.trim().length < 3} onClick={create}>Start poll</button>
      </section>
      <section className="panel">
        <div className="panel-head"><h3>Polls</h3></div>
        {data && !data.length && <p className="muted">No polls yet.</p>}
        {data?.map((p) => <div key={p.id} className="subpanel" style={{ marginBottom: 8 }}>
          <b>{p.question}</b> {!p.open && <span className="badge">closed</span>}
          <div className="small mono">{p.url}</div>
          {p.results.map((r: any) => <div key={r.option} className="small">{r.option}: {r.votes} ({r.pct}%)</div>)}
          {p.open && <button className="btn small ghost" onClick={() => run(() => post(`/polls/${p.id}/close`), "Poll closed").then(reload)}>Close</button>}
        </div>)}
      </section>
    </div>
  </>;
}

export function Requests() {
  const run = useAction();
  const { can } = useAuth();
  const { data, reload } = useApi<any[]>("/requests");
  const { data: sites } = useApi<Named[]>("/sites");
  const [d, setD] = useState({ title: "", body: "" });
  const [link, setLink] = useState<string | null>(null);
  const approver = can("content.approve");
  const decide = (r: any, status: string) => run(() => put(`/requests/${r.id}`, { status }), status === "approved" ? "Approved" : status === "rejected" ? "Rejected" : "Marked done").then(reload);
  return <>
    <PageHead title="Requests" sub="Staff ask for content changes here. Photos sent from the public photo-wall link wait here for approval before they can play." />
    <div className="grid2">
      <section className="panel">
        <div className="panel-head"><h3>Ask for a change</h3></div>
        <Field label="What needs changing"><input className="input" value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} /></Field>
        <Field label="Details"><textarea className="input" rows={3} value={d.body} onChange={(e) => setD({ ...d, body: e.target.value })} /></Field>
        <button className="btn primary" disabled={d.title.trim().length < 3} onClick={() => run(() => post("/requests", d), "Request sent").then((r) => r && (setD({ title: "", body: "" }), reload()))}>Send request</button>
        {approver && sites && sites.length > 0 && <div style={{ marginTop: 16 }}>
          <div className="panel-head"><h3>Photo wall</h3></div>
          <p className="muted small">A link the public can use to send photos for a site's screens. Making a new link stops the old one.</p>
          {sites.map((s) => <button key={s.id} className="btn small" onClick={() => run(() => post<any>(`/sites/${s.id}/photo-wall-link`)).then((r) => r && setLink(r.url))}>New link for {s.name}</button>)}
          {link && <p className="mono small">{link}</p>}
        </div>}
      </section>
      <section className="panel">
        <div className="panel-head"><h3>{approver ? "Inbox" : "Your requests"}</h3></div>
        {data && !data.length && <p className="muted">Nothing here.</p>}
        {data?.map((r) => <div key={r.id} className="list-row" style={{ alignItems: "flex-start" }}>
          <div><b>{r.title}</b> <span className="badge">{r.kind === "submission" ? "photo" : "request"}</span> {r.status !== "open" && <span className="badge">{r.status}</span>}
            {r.body && <div className="small">{r.body}</div>}
            {r.media_id && <img src={`/api/v1/media/${r.media_id}/thumbnail`} alt="" style={{ maxWidth: 160, display: "block", marginTop: 4 }} />}
            <div className="muted small">From {r.submitted_by}{r.created_at ? `, ${ago(r.created_at)}` : ""}</div></div>
          {approver && r.status === "open" && <div className="row">
            {r.kind === "submission" ? <><button className="btn small primary" onClick={() => decide(r, "approved")}>Approve</button><button className="btn small ghost" onClick={() => decide(r, "rejected")}>Reject</button></>
              : <button className="btn small" onClick={() => decide(r, "done")}>Mark done</button>}
          </div>}
        </div>)}
      </section>
    </div>
  </>;
}

// ====================================================================== settings panels

export function ReliabilityPanel({ canEdit }: { canEdit: boolean }) {
  const run = useAction();
  const { data, reload } = useApi<any>("/reliability");
  const { data: players } = useApi<Named[]>("/players");
  const [s, setS] = useState<any>(null);
  const [hands, setHands] = useState<string | null>(null);
  useEffect(() => { if (data) setS(data.settings); }, [data]);
  if (!s) return null;
  const save = () => run(() => put("/reliability", s), "Reliability settings saved").then(reload);
  return <section className="panel">
    <div className="panel-head"><h2>Reliability</h2></div>
    <div className="row">
      <Field label="Startup spread (seconds)" hint="After a power cut, screens wait up to this long before downloading, so a whole site doesn't download at once. Cached content plays meanwhile.">
        <input className="input" type="number" min={0} max={3600} value={s.stagger_s} disabled={!canEdit} onChange={(e) => setS({ ...s, stagger_s: Number(e.target.value) })} /></Field>
      <Field label="Fallback after no contact (hours)" hint="0 = off. After this long without reaching a server, screens show their fallback content instead of the cached schedule.">
        <input className="input" type="number" min={0} max={720} value={s.deadman_hours} disabled={!canEdit} onChange={(e) => setS({ ...s, deadman_hours: Number(e.target.value) })} /></Field>
    </div>
    <label className="check"><input type="checkbox" checked={!!s.pixel_shift.enabled} disabled={!canEdit} onChange={(e) => setS({ ...s, pixel_shift: { ...s.pixel_shift, enabled: e.target.checked } })} />
      Burn-in protection: move the picture by up to {s.pixel_shift.px} pixels, one pixel every {s.pixel_shift.minutes} minutes</label>
    <label className="check"><input type="checkbox" checked={!!s.quarantine.enabled} disabled={!canEdit} onChange={(e) => setS({ ...s, quarantine: { ...s.quarantine, enabled: e.target.checked } })} />
      Roll back new content that fails {s.quarantine.errors} times within {s.quarantine.window_s} seconds</label>
    {canEdit && <button className="btn primary" onClick={save}>Save</button>}
    <h3>Spare screens</h3>
    <p className="muted small">Mark a player as a spare in its options. If a screen at the same site is offline for {s.spare_after_min} minutes, the spare shows its content until it's back.</p>
    {data.spares.length ? data.spares.map((p: any) => <div key={p.id} className="small">{p.name}{p.standing_in_for ? ` is covering for ${players?.find((x) => x.id === p.standing_in_for)?.name || p.standing_in_for}` : ", standing by"}</div>) : <p className="muted small">No spares.</p>}
    {data.quarantined.length > 0 && <><h3>Rolled back</h3>{data.quarantined.map((q: any, i: number) => <div key={i} className="small">{q.player_id}: {q.note} ({ago(q.at)})</div>)}</>}
    <h3>Remote hands</h3>
    <p className="muted small">A one-time link for someone on site (a cleaner, a store manager) to see what a screen should show and report back.</p>
    <div className="row">{players?.slice(0, 50).map((p) => <button key={p.id} className="btn small ghost" onClick={() => run(() => post<any>(`/players/${p.id}/hands-link`)).then((r) => r && setHands(`${p.name}: ${r.url}`))}>Link for {p.name}</button>)}</div>
    {hands && <p className="mono small">{hands}</p>}
  </section>;
}

export function BuildingPanel({ canEdit }: { canEdit: boolean }) {
  const run = useAction();
  const { data: conds } = useApi<Named[]>("/conditions");
  const { data: drivers } = useApi<any[]>("/drivers");
  const [map, setMap] = useState<{ event: string; condition_id: number | ""; state: boolean }[]>([{ event: "fire_alarm", condition_id: "", state: true }]);
  const save = () => run(() => put("/venue-systems/building-map", Object.fromEntries(map.filter((m) => m.event && m.condition_id).map((m) => [m.event, { condition_id: m.condition_id, state: m.state }]))), "Building events saved");
  return <section className="panel">
    <div className="panel-head"><h2>Building systems</h2></div>
    <p className="muted small" style={{ marginTop: 0 }}>Building events (a lift out of service, a fire alarm test) arrive at <span className="mono">POST /api/v1/venue-systems/building-event</span> and turn a switch condition on or off, so schedules can react.</p>
    {map.map((m, i) => <div key={i} className="row">
      <Field label="Event name"><input className="input" value={m.event} onChange={(e) => setMap((x) => x.map((y, j) => (j === i ? { ...y, event: e.target.value } : y)))} /></Field>
      <Field label="Turns condition"><select className="input" value={m.condition_id} onChange={(e) => setMap((x) => x.map((y, j) => (j === i ? { ...y, condition_id: Number(e.target.value) || "" } : y)))}>
        <option value="" />{conds?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
      <Field label="To"><select className="input" value={m.state ? "on" : "off"} onChange={(e) => setMap((x) => x.map((y, j) => (j === i ? { ...y, state: e.target.value === "on" } : y)))}><option value="on">On</option><option value="off">Off</option></select></Field>
    </div>)}
    {canEdit && <div className="row"><button className="btn" onClick={() => setMap((x) => [...x, { event: "", condition_id: "", state: true }])}>Add an event</button><button className="btn primary" onClick={save}>Save</button></div>}
    <h3>Hardware drivers</h3>
    <table className="table"><thead><tr><th>Driver</th><th>Kind</th><th>Status</th></tr></thead>
      <tbody>{drivers?.map((d) => <tr key={d.name}><td>{d.name}</td><td>{d.kind}</td><td>{d.simulated ? <span className="badge warn">simulated</span> : <span className="badge">needs hardware</span>}</td></tr>)}</tbody></table>
  </section>;
}
