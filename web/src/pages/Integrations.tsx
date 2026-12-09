import { useState } from "react";
import { ago, del, post, put, useApi } from "../api";
import { Confirm, Field, Modal, PageHead, Tabs, useAction } from "../ui";

const EVENTS = ["player.online", "player.offline", "player.paired", "player.revoked", "deployment.published", "deployment.active", "deployment.failed", "media.uploaded", "schedule.changed", "emergency.activated", "emergency.cleared", "alert.raised", "backup.completed", "trigger.received"];
type DsField = [string, string, string?, ("secret" | "number")?];
const DS_KINDS: Record<string, { label: string; group: string; help: string; fields: DsField[] }> = {
  rss: { label: "RSS or Atom feed", group: "Feeds and data", help: "Headlines for news tickers and lists.", fields: [["url", "Feed URL"]] },
  weather: { label: "Weather", group: "Feeds and data", help: "Current conditions and forecast from Open-Meteo (free for non-commercial use).", fields: [["latitude", "Latitude", "-27.47"], ["longitude", "Longitude", "153.03"], ["location_name", "Location name", "Brisbane"]] },
  json_url: { label: "JSON URL", group: "Feeds and data", help: "Any public JSON endpoint. Use a path such as data.items to pick a list.", fields: [["url", "URL"], ["path", "Path (optional)", "data.items"]] },
  push: { label: "Push data (parking, tasks, Zapier)", group: "Feeds and data", help: "External systems send JSON to SIGNMASTER. You get a URL and key to give them.", fields: [] },
  quotes: { label: "Your own quotes", group: "Feeds and data", help: "Quotes for the quote widget, instead of the built-in list. One per line; add the author after a dash, for example: Safety first — Site team.", fields: [] },
  google_sheet: { label: "Google Sheets", group: "Google Workspace", help: "Share the sheet as 'Anyone with the link can view' and paste its link. For a sheet that is not published, add a Google Cloud API key with the Sheets API enabled and a range.", fields: [["url", "Sheet link"], ["range", "Range (with an API key)", "Menu!A1:F100"], ["api_key", "Google API key (optional)", "", "secret"]] },
  ical: { label: "Calendar (Google, Outlook, iCal)", group: "Google Workspace", help: "Paste a calendar's iCal address: in Google Calendar, Settings → the calendar → 'Secret address in iCal format'; in Outlook, Settings → Calendar → Shared calendars → Publish a calendar → ICS link. Use it for agendas and meeting room screens.", fields: [["url", "iCal address", "https://calendar.google.com/calendar/ical/…/basic.ics"], ["days", "Days ahead", "7", "number"]] },
  ms_graph: { label: "Microsoft 365 (Graph)", group: "Microsoft 365", help: "Read calendars, SharePoint lists or Excel ranges through Microsoft Graph. Register an app in Microsoft Entra ID, add application permissions (Calendars.Read, Sites.Read.All or Files.Read.All), grant admin consent and create a client secret.", fields: [["tenant_id", "Directory (tenant) ID"], ["client_id", "Application (client) ID"], ["client_secret", "Client secret", "", "secret"], ["path", "Graph path", "/users/boardroom@contoso.com/calendarView"]] },
  powerbi: { label: "Power BI report", group: "Microsoft 365", help: "Paste a Power BI 'Publish to web' or secure embed URL. Secure embeds need a Power BI licence and a signed-in display account.", fields: [["embed_url", "Embed URL"]] },
  salesforce: { label: "Salesforce", group: "Salesforce", help: "Runs a SOQL query for leaderboards and KPIs. In Salesforce, create a connected app, enable the client credentials flow and choose a run-as user.", fields: [["my_domain", "My Domain URL", "https://yourcompany.my.salesforce.com"], ["client_id", "Consumer key"], ["client_secret", "Consumer secret", "", "secret"], ["soql", "SOQL query", "SELECT Owner.Name, SUM(Amount) total FROM Opportunity WHERE IsWon = true AND CloseDate = THIS_MONTH GROUP BY Owner.Name ORDER BY SUM(Amount) DESC LIMIT 10"]] },
  instagram: { label: "Instagram", group: "Social media", help: "Recent posts from an Instagram professional account (Business or Creator) using a long-lived token from Instagram API with Instagram Login. Signmaster renews the token automatically before it expires. Meta no longer offers API access to personal accounts.", fields: [["access_token", "Access token", "", "secret"], ["username", "Username to show", "yourbrand"]] },
  instagram_business: { label: "Instagram Business (via Facebook)", group: "Social media", help: "Posts from an Instagram Business account connected to a Facebook Page, using the Instagram Graph API with a Page access token.", fields: [["ig_user_id", "Instagram user ID"], ["access_token", "Page access token", "", "secret"]] },
  linkedin: { label: "LinkedIn page", group: "Social media", help: "Posts from a LinkedIn company page. Needs LinkedIn Community Management API access and a token from a page admin with r_organization_social. Add a refresh token with the app's client ID and secret to renew the token automatically.", fields: [["organization_id", "Organisation ID", "12345678"], ["access_token", "Access token", "", "secret"], ["display_name", "Name to show", "Your Company"], ["refresh_token", "Refresh token (optional, renews the access token automatically)", "", "secret"], ["client_id", "App client ID (for renewal)"], ["client_secret", "App client secret (for renewal)", "", "secret"]] },
  x: { label: "X (Twitter)", group: "Social media", help: "Recent posts from one account through the X API v2. Reading posts requires a paid X API plan and a bearer token.", fields: [["username", "Username", "yourbrand"], ["bearer_token", "Bearer token", "", "secret"]] },
  youtube: { label: "YouTube channel", group: "Social media", help: "Newest videos from a channel or playlist. The channel ID (starts with UC) works without a key; a @handle needs a YouTube Data API key.", fields: [["channel_id", "Channel ID", "UC…"], ["playlist_id", "or playlist ID", "PL…"], ["handle", "or @handle (needs API key)", "@yourbrand"], ["api_key", "YouTube API key (optional)", "", "secret"]] },
  square: { label: "Square", group: "Point of sale", help: "Menu prices and sold-out items from your Square catalogue. In the Square Developer Dashboard, create an application and copy its production access token (it needs ITEMS_READ). Add a location ID to use that shop's sold-out settings and items.", fields: [["access_token", "Access token", "EAAA…", "secret"], ["location_id", "Location ID (optional)", "L…"]] },
  shopify: { label: "Shopify", group: "Point of sale", help: "Prices and stock from Shopify products. In Shopify admin, Settings → Apps and sales channels → Develop apps, create an app with the read_products and read_inventory scopes and install it to get an Admin API access token. Items that are tracked, out of stock and not set to keep selling show as sold out.", fields: [["shop", "Store address", "your-store.myshopify.com"], ["access_token", "Admin API access token", "shpat_…", "secret"]] },
  lightspeed: { label: "Lightspeed Retail (X-Series)", group: "Point of sale", help: "Prices and stock from Lightspeed Retail X-Series. Create a personal token under Setup → Personal tokens. The domain prefix is the part before .retail.lightspeed.app in your store's address. Add an outlet ID to use one shop's stock.", fields: [["domain_prefix", "Domain prefix", "yourstore"], ["access_token", "Personal token", "", "secret"], ["outlet_id", "Outlet ID (optional)"]] },
};
const DS_GROUPS = ["Feeds and data", "Point of sale", "Google Workspace", "Microsoft 365", "Salesforce", "Social media"];
const quotesToText = (q: any[] = []) => q.map((x) => (x.author ? `${x.text} — ${x.author}` : x.text)).join("\n");
const textToQuotes = (t: string) => t.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const m = l.split(/\s+[—–-]\s+/); return m.length > 1 ? { text: m.slice(0, -1).join(" - "), author: m[m.length - 1] } : { text: l }; });


export default function Integrations() {
  const [tab, setTab] = useState<"data" | "keys" | "hooks" | "provisioning">("data");
  return (
    <>
      <PageHead title="Integrations" sub="Connect live data, give other systems access to SIGNMASTER, and enrol many players at once." />
      <Tabs value={tab} onChange={setTab} tabs={[["data", "Data sources"], ["hooks", "Webhooks"], ["keys", "API keys"], ["provisioning", "Bulk provisioning"]]} />
      {tab === "data" && <DataSources />}
      {tab === "hooks" && <Webhooks />}
      {tab === "keys" && <ApiKeys />}
      {tab === "provisioning" && <Provisioning />}
    </>
  );
}

function Secret({ title, value, note, onClose }: { title: string; value: Record<string, string>; note: string; onClose: () => void }) {
  return <Modal title={title} onClose={onClose} footer={<button className="btn primary" onClick={onClose}>I've stored it</button>}>
    <p style={{ marginTop: 0 }}>{note}</p>
    {Object.entries(value).map(([k, v]) => <Field key={k} label={k}><div className="code-box mono">{v}</div></Field>)}
  </Modal>;
}

function DataSources() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/datasources");
  const [edit, setEdit] = useState<any>(null);
  const [secret, setSecret] = useState<any>(null);
  const [delq, setDelq] = useState<any>(null);
  const save = async () => {
    const body = { name: edit.name, kind: edit.kind, config: edit.config, refresh_seconds: Number(edit.refresh_seconds) || 900 };
    const r: any = await run(() => (edit.id ? put(`/datasources/${edit.id}`, body) : post("/datasources", body)), "Data source saved");
    if (!r) return;
    setEdit(null); reload();
    if (r.push_key) setSecret({ "Push URL": `${location.origin}${r.push_url}`, "Header X-Push-Key": r.push_key });
  };
  return (
    <>
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10 }}><button className="btn primary" onClick={() => setEdit({ name: "", kind: "rss", config: {}, refresh_seconds: 900 })}>Add data source</button></div>
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Name</th><th>Type</th><th>Last updated</th><th>Status</th><th /></tr></thead><tbody>
        {data?.map((d) => <tr key={d.id}><td><b>{d.name}</b></td><td>{DS_KINDS[d.kind]?.label || d.kind}</td><td className="muted">{d.cached_at ? ago(d.cached_at) : "Never"}</td>
          <td>{d.last_error ? <span className="badge fault" title={d.last_error}>error, showing last good data</span> : d.cached_at ? <span className="badge live">ok</span> : <span className="badge">waiting</span>}
            <TokenStatus cfg={d.config} /></td>
          <td><button className="btn small ghost" onClick={() => setEdit(d)}>Edit</button><button className="btn small ghost" onClick={() => setDelq(d)}>Delete</button></td></tr>)}
        {data && !data.length && <tr><td colSpan={5} className="muted">No data sources yet. Add one, then use it in Studio widgets.</td></tr>}
      </tbody></table></div>
      <section className="panel" style={{ marginTop: 14 }}>
        <h3 style={{ marginTop: 0 }}>Automation triggers</h3>
        <p className="muted">Zapier, Power Automate, Home Assistant and similar tools can call <span className="mono">POST {location.origin}/api/v1/integrations/trigger</span> with an API key (Authorization: Bearer) to start or clear an emergency, change display state, publish, or send a player command.</p>
        <div className="code-box mono">{`{ "action": "display", "state": "BLACKOUT", "group_ids": [1], "duration_minutes": 30 }`}</div>
      </section>
      {edit && <Modal title={edit.id ? `Edit ${edit.name}` : "Add data source"} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button><button className="btn primary" disabled={!edit.name} onClick={save}>Save</button></>}>
        <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Type"><select className="input" disabled={!!edit.id} value={edit.kind} onChange={(e) => setEdit({ ...edit, kind: e.target.value, config: {} })}>{DS_GROUPS.map((g) => <optgroup key={g} label={g}>{Object.entries(DS_KINDS).filter(([, v]) => v.group === g).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</optgroup>)}</select></Field>
        <p className="muted">{DS_KINDS[edit.kind].help}</p>
        {DS_KINDS[edit.kind].fields.map(([k, l, ph, t]) => <Field key={k} label={l} hint={t === "secret" && edit.id ? "Stored securely. Leave as is to keep it." : undefined}><input className="input" type={t === "secret" ? "password" : t === "number" ? "number" : "text"} autoComplete="off" placeholder={ph} value={edit.config[k] ?? ""}
          onChange={(e) => setEdit({ ...edit, config: { ...edit.config, [k]: t === "number" ? (e.target.value === "" ? undefined : Number(e.target.value)) : e.target.value } })} /></Field>)}
        {edit.kind === "quotes" && <Field label="Quotes"><textarea className="input" rows={8} value={edit.quotesText ?? quotesToText(edit.config.quotes)} onChange={(e) => setEdit({ ...edit, quotesText: e.target.value, config: { ...edit.config, quotes: textToQuotes(e.target.value) } })} /></Field>}
        {!["push", "powerbi", "quotes"].includes(edit.kind) && <Field label="Refresh every (seconds)"><input className="input" type="number" min={30} value={edit.refresh_seconds} onChange={(e) => setEdit({ ...edit, refresh_seconds: e.target.value })} /></Field>}
      </Modal>}
      {secret && <Secret title="Push credentials" value={secret} note="Give these to the system that sends data. The key is shown only once. Send JSON with POST; add ?merge=1 to update fields instead of replacing." onClose={() => setSecret(null)} />}
      {delq && <Confirm text={`Delete ${delq.name}? Widgets that use it show their last data until republished.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/datasources/${delq.id}`), "Deleted").then(reload)} />}
    </>
  );
}

function Webhooks() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/webhooks");
  const [edit, setEdit] = useState<any>(null);
  const [secret, setSecret] = useState<any>(null);
  const save = async () => {
    const body = { name: edit.name, url: edit.url, events: edit.events, enabled: edit.enabled };
    const r: any = await run(() => (edit.id ? put(`/webhooks/${edit.id}`, body) : post("/webhooks", body)), "Webhook saved");
    if (!r) return;
    setEdit(null); reload();
    if (r.secret) setSecret({ "Signing secret": r.secret });
  };
  return (
    <>
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10 }}><button className="btn primary" onClick={() => setEdit({ name: "", url: "https://", events: [], enabled: true })}>Add webhook</button></div>
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Name</th><th>Events</th><th>Last delivery</th><th /></tr></thead><tbody>
        {data?.map((h) => <tr key={h.id}><td><b>{h.name}</b><div className="muted mono">{h.url}</div></td><td className="muted">{h.events.length ? h.events.join(", ") : "All events"}</td>
          <td>{h.last_delivery_at ? <><span className={`badge ${h.last_status && h.last_status < 300 ? "live" : "fault"}`}>{h.last_status || "failed"}</span> <span className="muted">{ago(h.last_delivery_at)}</span></> : <span className="muted">Never</span>}{h.last_error && <div className="err">{h.last_error}</div>}</td>
          <td><button className="btn small ghost" onClick={() => run(() => post(`/webhooks/${h.id}/test`), "Test sent").then(reload)}>Send test</button><button className="btn small ghost" onClick={() => setEdit(h)}>Edit</button><button className="btn small ghost" onClick={() => run(() => del(`/webhooks/${h.id}`), "Deleted").then(reload)}>Delete</button></td></tr>)}
        {data && !data.length && <tr><td colSpan={4} className="muted">No webhooks. SIGNMASTER signs each delivery with HMAC-SHA256 in the X-Signmaster-Signature header.</td></tr>}
      </tbody></table></div>
      {edit && <Modal title={edit.id ? "Edit webhook" : "Add webhook"} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button><button className="btn primary" disabled={!edit.name || !/^https?:\/\/.+/.test(edit.url)} onClick={save}>Save</button></>}>
        <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="URL"><input className="input" value={edit.url} onChange={(e) => setEdit({ ...edit, url: e.target.value })} /></Field>
        <Field label="Events" hint="None selected sends every event."><div className="check-list cols">{EVENTS.map((ev) => <label key={ev} className="check"><input type="checkbox" checked={edit.events.includes(ev)} onChange={(e) => setEdit({ ...edit, events: e.target.checked ? [...edit.events, ev] : edit.events.filter((x: string) => x !== ev) })} />{ev}</label>)}</div></Field>
        <label className="check"><input type="checkbox" checked={edit.enabled} onChange={(e) => setEdit({ ...edit, enabled: e.target.checked })} />Enabled</label>
      </Modal>}
      {secret && <Secret title="Webhook signing secret" value={secret} note="Use it to verify the X-Signmaster-Signature header. It is shown only once." onClose={() => setSecret(null)} />}
    </>
  );
}

function ApiKeys() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/api-keys");
  const [edit, setEdit] = useState<any>(null);
  const [secret, setSecret] = useState<any>(null);
  return (
    <>
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10 }}><button className="btn primary" onClick={() => setEdit({ name: "", role: "editor" })}>Create API key</button></div>
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Name</th><th>Key starts with</th><th>Role</th><th>Last used</th><th /></tr></thead><tbody>
        {data?.map((k) => <tr key={k.id}><td><b>{k.name}</b></td><td className="mono">{k.prefix}…</td><td>{k.role}</td><td className="muted">{k.last_used_at ? ago(k.last_used_at) : "Never"}</td>
          <td>{k.revoked ? <span className="badge">revoked</span> : <button className="btn small ghost" onClick={() => run(() => del(`/api-keys/${k.id}`), "Key revoked").then(reload)}>Revoke</button>}</td></tr>)}
        {data && !data.length && <tr><td colSpan={5} className="muted">No API keys. Keys let scripts and other systems use the REST API documented at /api/docs.</td></tr>}
      </tbody></table></div>
      {edit && <Modal title="Create API key" onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button><button className="btn primary" disabled={!edit.name} onClick={() => run(() => post("/api-keys", edit)).then((r: any) => { if (r) { setEdit(null); reload(); setSecret({ "API key": r.key }); } })}>Create key</button></>}>
        <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="Power Automate" /></Field>
        <Field label="Role"><select className="input" value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })}><option value="viewer">Viewer</option><option value="editor">Editor</option><option value="admin">Admin</option></select></Field>
      </Modal>}
      {secret && <Secret title="Your new API key" value={secret} note="Send it as 'Authorization: Bearer <key>'. It is shown only once." onClose={() => setSecret(null)} />}
    </>
  );
}

function Provisioning() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/provisioning");
  const { data: sites } = useApi<any[]>("/sites");
  const { data: groups } = useApi<any[]>("/groups");
  const [edit, setEdit] = useState<any>(null);
  const [secret, setSecret] = useState<any>(null);
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>An enrolment key lets players pair themselves without typing codes. Put the server address and key in each player's configuration (for example a BrightSign setup file or an MDM profile). Optionally upload a CSV of serial numbers so each player gets its name and settings automatically.</p>
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 10 }}><button className="btn primary" onClick={() => setEdit({ name: "", site_id: null, group_ids: [], config: { orientation: "landscape" }, max_uses: 0, expires_in_days: 30, devices_csv: "" })}>Create enrolment key</button></div>
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Name</th><th>Key starts with</th><th>Used</th><th>Devices listed</th><th>Expires</th><th /></tr></thead><tbody>
        {data?.map((p) => <tr key={p.id}><td><b>{p.name}</b></td><td className="mono">{p.key_prefix}…</td><td>{p.uses}{p.max_uses ? ` of ${p.max_uses}` : ""}</td><td>{p.devices?.length || 0}</td><td className="muted">{p.expires_at ? new Date(p.expires_at).toLocaleDateString() : "Never"}</td>
          <td><button className="btn small ghost" onClick={() => run(() => del(`/provisioning/${p.id}`), "Enrolment key deleted").then(reload)}>Delete</button></td></tr>)}
        {data && !data.length && <tr><td colSpan={6} className="muted">No enrolment keys.</td></tr>}
      </tbody></table></div>
      {edit && <Modal wide title="Create enrolment key" onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button>
        <button className="btn primary" disabled={!edit.name} onClick={() => run(() => post("/provisioning", { ...edit, max_uses: Number(edit.max_uses) || 0, expires_in_days: edit.expires_in_days ? Number(edit.expires_in_days) : null, devices_csv: edit.devices_csv || null })).then((r: any) => { if (r) { setEdit(null); reload(); setSecret({ "Server address": location.origin, "Enrolment key": r.enrollment_key }); } })}>Create key</button></>}>
        <div className="form-grid"><div>
          <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="Store rollout, December" /></Field>
          <Field label="Site"><select className="input" value={edit.site_id ?? ""} onChange={(e) => setEdit({ ...edit, site_id: Number(e.target.value) || null })}><option value="">None</option>{sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          <Field label="Add to groups"><div className="check-list">{groups?.map((g) => <label key={g.id} className="check"><input type="checkbox" checked={edit.group_ids.includes(g.id)} onChange={(e) => setEdit({ ...edit, group_ids: e.target.checked ? [...edit.group_ids, g.id] : edit.group_ids.filter((x: number) => x !== g.id) })} />{g.name}</label>)}</div></Field>
          <div className="row"><Field label="Maximum players" hint="0 for no limit."><input className="input" type="number" min={0} value={edit.max_uses} onChange={(e) => setEdit({ ...edit, max_uses: e.target.value })} /></Field>
            <Field label="Expires after days"><input className="input" type="number" min={1} value={edit.expires_in_days ?? ""} onChange={(e) => setEdit({ ...edit, expires_in_days: e.target.value })} /></Field></div>
        </div><div>
          <Field label="Device list CSV (optional)" hint="Columns: serial,name,orientation,timezone. Players whose serial matches get that name and settings."><textarea className="input mono" rows={10} value={edit.devices_csv} onChange={(e) => setEdit({ ...edit, devices_csv: e.target.value })} placeholder={"serial,name,orientation,timezone\nXAD3C12345,Store 12 entry,portrait,Australia/Sydney"} /></Field>
          <input type="file" accept=".csv,text/csv" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setEdit({ ...edit, devices_csv: await f.text() }); }} />
        </div></div>
      </Modal>}
      {secret && <Secret title="Enrolment key" value={secret} note="Configure players with these values. The key is shown only once; delete the profile to stop new enrolments." onClose={() => setSecret(null)} />}
    </>
  );
}

/** Expiry and automatic renewal of social media tokens, shown under the data source status. */
function TokenStatus({ cfg }: { cfg: any }) {
  if (!cfg) return null;
  if (cfg.token_renew_error) return <div className="small" style={{ marginTop: 4 }}><span className="badge tally" title={cfg.token_renew_error}>token renewal failed</span> <span className="muted">paste a new token</span></div>;
  if (!cfg.token_expires_at) return null;
  const left = Math.round((Date.parse(cfg.token_expires_at) - Date.now()) / 86400000);
  return <div className="muted small" style={{ marginTop: 4 }} title={`Token expires ${new Date(cfg.token_expires_at).toLocaleString()}`}>
    Token renews automatically{left >= 0 ? `, ${left} days left` : ", expired"}</div>;
}

