import { useEffect, useState } from "react";
import { ago, del, get, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

const KINDS: [string, string, string][] = [
  ["weather", "Weather", "Rain, snow, sunshine, heat or cold, from a weather data source."],
  ["data", "A value in your data", "A number or word in a data source, such as stock left or a sold-out flag."],
  ["switch", "A switch", "Turned on and off here, by a button or by another system such as a till or booking app."],
  ["sensor", "A sensor reading", "A temperature, people count or other reading sent by a device."],
];
const KIND_LABEL = Object.fromEntries(KINDS.map(([k, l]) => [k, l]));

type Meta = { weather_tests: Record<string, string>; ops: Record<string, string>; needs_number: string[] };

function stateText(c: any) {
  if (c.state === null) return ["unknown", "Not known yet"];
  if (c.kind === "switch") return c.state ? ["on", "On"] : ["off", "Off"];
  return c.state ? ["on", "True right now"] : ["off", "Not right now"];
}

function rule(c: any, meta: Meta | null | undefined, sources: any[] | null | undefined) {
  const cfg = c.config || {};
  const src = sources?.find((d) => d.id === cfg.datasource_id)?.name;
  if (c.kind === "weather") {
    const t = meta?.weather_tests[cfg.test] || cfg.test;
    return `${t}${meta?.needs_number.includes(cfg.test) ? ` ${cfg.value}` : ""}${src ? `, from ${src}` : ""}`;
  }
  if (c.kind === "data" || c.kind === "sensor") {
    const what = c.kind === "data" ? `${cfg.path}${src ? ` in ${src}` : ""}` : "The reading";
    return `${what} ${meta?.ops[cfg.op] || cfg.op}${["empty", "not_empty"].includes(cfg.op) ? "" : ` ${cfg.value}`}`;
  }
  return cfg.auto_off_minutes ? `Turns itself off after ${cfg.auto_off_minutes} minutes` : "Stays on until turned off";
}

export default function Conditions() {
  const run = useAction();
  const { can } = useAuth();
  const write = can("schedules.write");
  const { data: list, reload } = useApi<any[]>("/conditions");
  const { data: meta } = useApi<Meta>("/conditions/meta");
  const { data: sources } = useApi<any[]>("/datasources");
  const [edit, setEdit] = useState<any>(null);
  const [delq, setDelq] = useState<any>(null);
  const [link, setLink] = useState<{ c: any; token: string } | null>(null);
  // Switches and sensors change from outside, so keep the page current.
  useEffect(() => { const t = setInterval(reload, 10000); return () => clearInterval(t); }, [reload]);
  const add = write && <button className="btn primary" onClick={() => setEdit({ kind: "", name: "", config: {} })}>Add a condition</button>;
  return (
    <>
      <PageHead title="Conditions" sub="Play content only when something is true: it's raining, stock is running low, someone pressed a button, or a sensor reads above a level. Choose a condition in any schedule under Only play when." actions={add} />
      {list && !list.length && <Empty title="No conditions yet" action={add}>For example, show hot drinks when it's below 15°C, or a happy-hour menu while a switch is on.</Empty>}
      <div className="cond-list">
        {list?.map((c) => {
          const [cls, txt] = stateText(c);
          return <section key={c.id} className="panel cond-card">
            <div className={`cond-state s-${cls}`}><span className="cond-dot" aria-hidden />{txt}</div>
            <div className="cond-main">
              <b>{c.name}</b>
              <div className="muted small">{KIND_LABEL[c.kind]}: {rule(c, meta, sources)}</div>
              {c.kind === "switch" && c.state && c.on_until && <div className="small">Turns off at {new Date(c.on_until).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</div>}
              {c.value && c.kind !== "switch" && <div className="small">Last seen: {c.value}{c.reading_at ? `, ${ago(c.reading_at)}` : ""}</div>}
              {c.error && <div className="err small">{c.error}</div>}
              <div className="small muted">{c.schedules.length ? <>Used by {c.schedules.map((s: any) => s.negate ? `${s.name} (when not true)` : s.name).join(", ")}</> : "Not used by any schedule yet"}
                {c.changed_at ? `. Changed ${ago(c.changed_at)}.` : ""}</div>
            </div>
            {write && <div className="cond-actions">
              {c.kind === "switch" && (c.state
                ? <button className="btn small" onClick={() => run(() => post(`/conditions/${c.id}/set`, { state: false }), `${c.name} is off`).then(reload)}>Turn off</button>
                : <button className="btn small primary" onClick={() => run(() => post(`/conditions/${c.id}/set`, { state: true }), `${c.name} is on`).then(reload)}>Turn on</button>)}
              {(c.kind === "switch" || c.kind === "sensor") && <button className="btn small ghost" onClick={() => run(() => post<any>(`/conditions/${c.id}/link`)).then((r) => r && setLink({ c, token: r.token }))}>New private link</button>}
              <button className="btn small ghost" onClick={() => setEdit(c)}>Edit</button>
              <button className="btn small ghost" onClick={() => setDelq(c)}>Delete</button>
            </div>}
          </section>;
        })}
      </div>
      {edit && meta && <Editor c={edit} meta={meta} sources={sources || []} onClose={() => setEdit(null)}
        onSaved={(r) => { setEdit(null); reload(); if (r?.token) setLink({ c: r, token: r.token }); }} />}
      {link && <LinkModal c={link.c} token={link.token} onClose={() => setLink(null)} />}
      {delq && <Confirm text={<>Delete <b>{delq.name}</b>?</>} onClose={() => setDelq(null)} onYes={() => run(() => del(`/conditions/${delq.id}`), "Condition deleted").then(reload)} />}
    </>
  );
}

function LinkModal({ c, token, onClose }: { c: any; token: string; onClose: () => void }) {
  const url = `${location.origin}/api/v1/condition-hooks/${token}`;
  const example = c.kind === "switch" ? `curl -X POST "${url}?state=on&minutes=30"` : `curl -X POST "${url}" -H "Content-Type: application/json" -d '{"value": 4.5}'`;
  return (
    <Modal title={`Private link for ${c.name}`} onClose={onClose} footer={<button className="btn primary" onClick={onClose}>Done</button>}>
      <p>Anyone with this link can {c.kind === "switch" ? "turn the switch on and off" : "send readings"}, so keep it private. It's shown only now. If it's lost, make a new one.</p>
      <div className="code-box mono small" style={{ wordBreak: "break-all" }}>{url}</div>
      <div className="row" style={{ marginTop: 8 }}><button className="btn small" onClick={() => navigator.clipboard?.writeText(url)}>Copy link</button></div>
      <p className="muted small" style={{ marginTop: 14 }}>{c.kind === "switch"
        ? <>Send a POST request with <code>state</code> set to <code>on</code>, <code>off</code> or <code>toggle</code>, and optionally <code>minutes</code> to turn it off again later. For example:</>
        : <>Send a POST request with the reading as <code>value</code>, in JSON or as <code>?value=4.5</code>. For example:</>}</p>
      <div className="code-box mono small" style={{ wordBreak: "break-all" }}>{example}</div>
    </Modal>
  );
}

function Editor({ c, meta, sources, onClose, onSaved }: { c: any; meta: Meta; sources: any[]; onClose: () => void; onSaved: (r: any) => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ ...c, config: { ...(c.config || {}) } });
  const [fields, setFields] = useState<{ path: string; sample: string }[]>([]);
  const cfg = f.config;
  const setC = (k: string, v: any) => setF({ ...f, config: { ...cfg, [k]: v } });
  useEffect(() => {
    if (f.kind === "data" && cfg.datasource_id) get<any[]>(`/conditions/fields/${cfg.datasource_id}`).then(setFields).catch(() => setFields([]));
  }, [f.kind, cfg.datasource_id]);
  const save = () => run(() => f.id ? put(`/conditions/${f.id}`, { name: f.name, kind: f.kind, config: cfg }) : post("/conditions", { name: f.name, kind: f.kind, config: cfg }), "Condition saved").then((r) => r && onSaved(r));
  const weatherSources = sources.filter((s) => s.kind === "weather");
  const opSelect = <Field label="Compare"><select className="input" value={cfg.op || (f.kind === "sensor" ? "gt" : "eq")} onChange={(e) => setC("op", e.target.value)}>
    {Object.entries(meta.ops).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>;
  const valueBox = !["empty", "not_empty"].includes(cfg.op) && <Field label="Value"><input className="input" value={cfg.value ?? ""} onChange={(e) => setC("value", e.target.value)} placeholder={f.kind === "sensor" ? "5" : "Sold out"} /></Field>;
  if (!f.kind) {
    return <Modal title="Add a condition" onClose={onClose}>
      <p className="muted" style={{ marginTop: 0 }}>What should decide when content plays?</p>
      <div className="kind-pick">{KINDS.map(([k, l, d]) => <button key={k} onClick={() => setF({ ...f, kind: k, config: k === "sensor" ? { op: "gt" } : k === "data" ? { op: "eq" } : k === "weather" ? { test: "rain" } : {} })}><b>{l}</b><span className="muted small">{d}</span></button>)}</div>
    </Modal>;
  }
  return (
    <Modal title={f.id ? `Edit ${c.name}` : `New condition: ${KIND_LABEL[f.kind].toLowerCase()}`} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!f.name.trim()} onClick={save}>Save condition</button></>}>
      <div className="stack-gap">
        <Field label="Name" hint="Shown in schedules, so say what it means: Raining, Pies running low, Happy hour."><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus /></Field>
        {f.kind === "weather" && <>
          <Field label="Weather source" hint={weatherSources.length ? undefined : "Add a weather data source under Integrations first."}>
            <select className="input" value={cfg.datasource_id ?? ""} onChange={(e) => setC("datasource_id", Number(e.target.value) || null)}>
              <option value="">Choose a weather source</option>{weatherSources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <div className="grid2">
            <Field label="True when"><select className="input" value={cfg.test || "rain"} onChange={(e) => setC("test", e.target.value)}>
              {Object.entries(meta.weather_tests).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
            {meta.needs_number.includes(cfg.test) && <Field label={cfg.test?.startsWith("rain_chance") || cfg.test === "humidity_above" ? "Percent" : cfg.test === "wind_above" ? "Speed" : "Degrees"}>
              <input className="input" type="number" value={cfg.value ?? ""} onChange={(e) => setC("value", e.target.value)} /></Field>}
          </div>
        </>}
        {f.kind === "data" && <>
          <Field label="Data source"><select className="input" value={cfg.datasource_id ?? ""} onChange={(e) => setF({ ...f, config: { ...cfg, datasource_id: Number(e.target.value) || null, path: "" } })}>
            <option value="">Choose a data source</option>{sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          {!!cfg.datasource_id && <Field label="Value to check" hint={fields.length ? "Pick one, or type a path such as rows.0.stock." : "The data source hasn't loaded any data yet. Type a path such as rows.0.stock."}>
            <select className="input" value={fields.some((x) => x.path === cfg.path) ? cfg.path : ""} onChange={(e) => setC("path", e.target.value)} aria-label="Pick a value">
              <option value="">{fields.length ? "Choose a value" : "No values found yet"}</option>
              {fields.map((x) => <option key={x.path} value={x.path}>{x.path}: {x.sample}</option>)}
            </select>
            <input className="input mono" style={{ marginTop: 6 }} value={cfg.path || ""} onChange={(e) => setC("path", e.target.value)} placeholder="rows.0.stock" aria-label="Path to the value" />
          </Field>}
          <div className="grid2">{opSelect}{valueBox}</div>
        </>}
        {f.kind === "switch" && <Field label="Turn off by itself after" hint="Minutes. Leave empty to stay on until it's turned off.">
          <input className="input" type="number" min={1} value={cfg.auto_off_minutes ?? ""} onChange={(e) => setC("auto_off_minutes", e.target.value ? Number(e.target.value) : null)} /></Field>}
        {f.kind === "sensor" && <>
          <div className="grid2">{opSelect}{valueBox}</div>
          <Field label="Count as not true when no reading for" hint="Minutes. Useful if a sensor goes quiet. Leave empty to keep the last reading.">
            <input className="input" type="number" min={1} value={cfg.stale_minutes ?? ""} onChange={(e) => setC("stale_minutes", e.target.value ? Number(e.target.value) : null)} /></Field>
        </>}
        {!f.id && (f.kind === "switch" || f.kind === "sensor") && <p className="muted small" style={{ margin: 0 }}>After saving you'll get a private link that {f.kind === "switch" ? "turns the switch on and off" : "devices send readings to"}.</p>}
      </div>
    </Modal>
  );
}
