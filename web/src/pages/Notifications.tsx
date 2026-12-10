import { useEffect, useState } from "react";
import { ago, del, patch, post, put, useApi } from "../api";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

const KINDS: [string, string, string][] = [
  ["email", "Email", "Send to one or more addresses through your email server."],
  ["teams", "Microsoft Teams", "Post to a Teams channel using a Workflows webhook."],
  ["slack", "Slack", "Post to a Slack channel using an incoming webhook."],
  ["sms", "Text message", "Send SMS through your Twilio account."],
];
const KIND_LABEL = Object.fromEntries(KINDS.map(([k, l]) => [k, l]));
const EVENTS: [string, string][] = [
  ["player_offline", "A screen goes offline (and when it's back)"],
  ["health", "Player health alerts, such as low storage or frozen video"],
  ["emergency", "Emergency messages shown or cleared"],
  ["deployment_failed", "A screen couldn't apply new content"],
  ["call_staff", "Someone at a screen asks for staff (needs Queues and call staff)"],
  ["daily_summary", "A daily summary of every screen"],
  ["weekly_digest", "Monday: content expiring soon and waiting for approval"],
];
const EVENT_SHORT: Record<string, string> = { player_offline: "Offline", health: "Health", emergency: "Emergency", deployment_failed: "Failed updates", call_staff: "Call staff", daily_summary: "Daily summary", weekly_digest: "Weekly digest" };
const hour = (h: number) => `${((h + 11) % 12) + 1}:00 ${h < 12 ? "am" : "pm"}`;

export default function Notifications() {
  const run = useAction();
  const { data: channels, reload } = useApi<any[]>("/notifications/channels");
  const { data: log, reload: reloadLog } = useApi<any[]>("/notifications/log?limit=20");
  const { data: sites } = useApi<any[]>("/sites");
  const [edit, setEdit] = useState<any>(null);
  const [delq, setDelq] = useState<any>(null);
  const refresh = () => { reload(); reloadLog(); };
  return (
    <>
      <PageHead title="Notifications" sub="Get a message when a screen goes offline, an alert opens or an emergency message goes out, plus a daily summary if you like."
        actions={<button className="btn primary" onClick={() => setEdit({ kind: "", name: "", config: {}, events: ["player_offline", "emergency"], site_ids: [], offline_minutes: 10, daily_hour: 8, enabled: true })}>Add a channel</button>} />
      {channels && !channels.length && <Empty title="No channels yet" action={<button className="btn primary" onClick={() => setEdit({ kind: "", name: "", config: {}, events: ["player_offline", "emergency"], site_ids: [], offline_minutes: 10, daily_hour: 8, enabled: true })}>Add a channel</button>}>
        Add an email list, a Teams or Slack channel, or phone numbers for text messages.</Empty>}
      {!!channels?.length && <div className="notify-list">
        {channels.map((c) => <div key={c.id} className={`panel notify-card ${c.enabled ? "" : "off"}`}>
          <div className={`notify-kind k-${c.kind}`} aria-hidden>{KIND_LABEL[c.kind]?.slice(0, 1)}</div>
          <div className="notify-main">
            <b>{c.name}</b>
            <div className="muted small">{KIND_LABEL[c.kind]}{c.kind === "email" || c.kind === "sms" ? `, ${(c.config.to || []).join(", ")}` : ""}</div>
            <div className="notify-events">{c.events.map((e: string) => <span key={e} className="badge">{EVENT_SHORT[e] || e}{e === "player_offline" ? ` after ${c.offline_minutes} min` : e === "daily_summary" ? ` at ${hour(c.daily_hour)}` : ""}</span>)}</div>
            {c.last_status === "error" && <div className="err small">Last message failed: {c.last_error}</div>}
            {c.last_status === "ok" && c.last_sent_at && <div className="muted small">Last message sent {ago(c.last_sent_at)}</div>}
            {!c.enabled && <div className="muted small">Paused</div>}
          </div>
          <div className="notify-actions">
            <button className="btn small" onClick={() => run(() => post(`/notifications/channels/${c.id}/test`), "Test message sent").then(refresh)}>Send a test</button>
            <button className="btn small ghost" onClick={() => setEdit(c)}>Edit</button>
            <button className="btn small ghost" onClick={() => setDelq(c)}>Delete</button>
          </div>
        </div>)}
      </div>}
      <div className="grid2" style={{ marginTop: 18 }}>
        <SmtpPanel />
        <section className="panel">
          <div className="panel-head"><h2>Recent messages</h2></div>
          {log && !log.length && <p className="muted">Nothing sent yet.</p>}
          {!!log?.length && <table className="table"><tbody>{log.map((e) => <tr key={e.id}>
            <td>{e.ok ? <span className="badge live">Sent</span> : <span className="badge fault" title={e.error}>Failed</span>}</td>
            <td>{e.title}<div className="muted small">{channels?.find((c) => c.id === e.channel_id)?.name}</div></td>
            <td className="muted" style={{ whiteSpace: "nowrap" }}>{ago(e.created_at)}</td></tr>)}</tbody></table>}
        </section>
      </div>
      {edit && <ChannelModal ch={edit} sites={sites || []} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refresh(); }} />}
      {delq && <Confirm text={`Delete ${delq.name}? It stops getting messages.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/notifications/channels/${delq.id}`), "Channel deleted").then(refresh)} />}
    </>
  );
}

function ChannelModal({ ch, sites, onClose, onSaved }: { ch: any; sites: any[]; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ ...ch, config: { ...ch.config, to: Array.isArray(ch.config?.to) ? ch.config.to.join(", ") : ch.config?.to || "" } });
  const set = (k: string, v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const setC = (k: string, v: any) => setF((x: any) => ({ ...x, config: { ...x.config, [k]: v } }));
  const toggle = (list: string, v: any) => setF((x: any) => ({ ...x, [list]: x[list].includes(v) ? x[list].filter((y: any) => y !== v) : [...x[list], v] }));
  const save = () => {
    const body = { name: f.name, config: f.config, events: f.events, site_ids: f.site_ids, offline_minutes: Number(f.offline_minutes) || 10, daily_hour: Number(f.daily_hour), enabled: f.enabled };
    return run(() => ch.id ? patch(`/notifications/channels/${ch.id}`, body) : post("/notifications/channels", { ...body, kind: f.kind }), "Channel saved").then((r) => r && onSaved());
  };
  if (!f.kind) return (
    <Modal title="Add a channel" onClose={onClose}>
      <p style={{ marginTop: 0 }}>Where should messages go?</p>
      <div className="kind-pick">{KINDS.map(([k, l, d]) => <button key={k} onClick={() => setF({ ...f, kind: k, name: l })}><span className={`notify-kind k-${k}`} aria-hidden>{l.slice(0, 1)}</span><b>{l}</b><span className="muted small">{d}</span></button>)}</div>
    </Modal>
  );
  return (
    <Modal title={ch.id ? `Edit ${ch.name}` : `Add ${KIND_LABEL[f.kind]}`} onClose={onClose} wide
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save} disabled={!f.name || !f.events.length}>Save channel</button></>}>
      <div className="grid2">
        <div>
          <Field label="Name"><input className="input" value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
          {f.kind === "email" && <Field label="Email addresses" hint="Separate addresses with commas."><textarea className="input" value={f.config.to} onChange={(e) => setC("to", e.target.value)} placeholder="facilities@example.com, it@example.com" /></Field>}
          {(f.kind === "teams" || f.kind === "slack") && <Field label="Webhook address" hint={f.kind === "teams" ? "In Teams: the channel's … menu → Workflows → \"Post to a channel when a webhook request is received\". Copy the address it gives you." : "In Slack: Apps → Incoming Webhooks → Add to Slack, pick the channel and copy the webhook URL."}>
            <input className="input" type="password" autoComplete="off" value={f.config.webhook_url || ""} onChange={(e) => setC("webhook_url", e.target.value)} placeholder="https://" /></Field>}
          {f.kind === "sms" && <>
            <p className="muted small" style={{ marginTop: 0 }}>Uses your Twilio account. Find the account SID and auth token on the Twilio console home page. Twilio charges for each message.</p>
            <div className="row"><Field label="Account SID"><input className="input" value={f.config.account_sid || ""} onChange={(e) => setC("account_sid", e.target.value)} /></Field>
              <Field label="Auth token"><input className="input" type="password" autoComplete="off" value={f.config.auth_token || ""} onChange={(e) => setC("auth_token", e.target.value)} /></Field></div>
            <Field label="Send from" hint="Your Twilio phone number, for example +61400000000."><input className="input" value={f.config.from_number || ""} onChange={(e) => setC("from_number", e.target.value)} /></Field>
            <Field label="Send to" hint="Mobile numbers in international format, separated by commas."><input className="input" value={f.config.to} onChange={(e) => setC("to", e.target.value)} /></Field>
          </>}
          <label className="check"><input type="checkbox" checked={f.enabled} onChange={(e) => set("enabled", e.target.checked)} />Send messages to this channel</label>
        </div>
        <div>
          <Field label="Send a message when"><div className="check-list">{EVENTS.map(([k, l]) => <label key={k} className="check"><input type="checkbox" checked={f.events.includes(k)} onChange={() => toggle("events", k)} />{l}</label>)}</div></Field>
          {f.events.includes("player_offline") && <Field label="Offline for at least (minutes)" hint="Short network blips under this are ignored."><input className="input" type="number" min={1} max={1440} value={f.offline_minutes} onChange={(e) => set("offline_minutes", e.target.value)} /></Field>}
          {(f.events.includes("daily_summary") || f.events.includes("weekly_digest")) && <Field label="Send summaries at"><select className="input" value={f.daily_hour} onChange={(e) => set("daily_hour", Number(e.target.value))}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{hour(h)}</option>)}</select></Field>}
          {sites.length > 1 && <Field label="Screens at" hint="Leave all unticked for every site."><div className="check-list">{sites.map((s) => <label key={s.id} className="check"><input type="checkbox" checked={f.site_ids.includes(s.id)} onChange={() => toggle("site_ids", s.id)} />{s.name}</label>)}</div></Field>}
        </div>
      </div>
    </Modal>
  );
}

function SmtpPanel() {
  const run = useAction();
  const { data, reload } = useApi<any>("/notifications/smtp");
  const { data: settings, reload: rs } = useApi<any>("/settings");
  const [f, setF] = useState<any>(null);
  const [url, setUrl] = useState("");
  useEffect(() => { if (data) setF(data); }, [data]);
  useEffect(() => { if (settings) setUrl(settings.public_url || ""); }, [settings]);
  if (!f) return null;
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  return (
    <section className="panel">
      <div className="panel-head"><h2>Email server</h2></div>
      <p className="muted small" style={{ marginTop: 0 }}>Needed for email channels. Microsoft 365: smtp.office365.com, port 587. Google Workspace: smtp.gmail.com, port 587 with an app password.</p>
      <div className="row"><Field label="Server"><input className="input" value={f.host} onChange={(e) => set("host", e.target.value)} placeholder="smtp.example.com" /></Field>
        <Field label="Port"><input className="input" type="number" value={f.port} onChange={(e) => set("port", e.target.value)} style={{ maxWidth: 110 }} /></Field></div>
      <Field label="Security"><select className="input" value={f.security} onChange={(e) => set("security", e.target.value)}><option value="starttls">STARTTLS (usually port 587)</option><option value="ssl">SSL/TLS (usually port 465)</option><option value="none">None (local relay only)</option></select></Field>
      <div className="row"><Field label="Username"><input className="input" value={f.username} onChange={(e) => set("username", e.target.value)} autoComplete="off" /></Field>
        <Field label="Password"><input className="input" type="password" value={f.password} onChange={(e) => set("password", e.target.value)} autoComplete="new-password" /></Field></div>
      <Field label="Send as"><input className="input" value={f.from_addr} onChange={(e) => set("from_addr", e.target.value)} placeholder="signage@example.com" /></Field>
      <button className="btn" onClick={() => run(() => put("/notifications/smtp", { ...f, port: Number(f.port) }), "Email server saved").then(reload)}>Save email server</button>
      <h3 style={{ margin: "22px 0 4px" }}>Links in messages</h3>
      <Field label="This server's address" hint="Messages include a link back here. Use the address people open the dashboard with."><input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://signage.example.com" /></Field>
      <button className="btn" onClick={() => run(() => put("/settings", { values: { public_url: url.trim() } }), "Saved").then(rs)}>Save address</button>
    </section>
  );
}
