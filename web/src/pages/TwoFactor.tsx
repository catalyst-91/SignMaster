import { useState } from "react";
import { ago, api, del, get, post, put, useApi } from "../api";
import { addPasskey, deviceName, passkeysSupported } from "../passkeys";
import { Field, Modal, useAction } from "../ui";

/** The steps for turning on two-factor sign-in: scan, confirm a code, save recovery codes. */
export function Enrol({ onDone }: { onDone: () => void }) {
  const run = useAction();
  const [setup, setSetup] = useState<any>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const start = () => run(() => post("/auth/mfa/setup")).then((r) => r && setSetup(r));
  const confirm = () => run(() => post("/auth/mfa/enable", { code }), "Two-factor sign-in is on").then((r: any) => r && setCodes(r.recovery_codes));
  if (codes) return <RecoveryCodes codes={codes} onDone={onDone} />;
  if (!setup) return (
    <div>
      <p style={{ marginTop: 0 }}>After your password, you'll type a six-digit code from an app on your phone, such as Microsoft Authenticator, Google Authenticator or 1Password.</p>
      <button className="btn primary" onClick={start}>Set up two-factor sign-in</button>
    </div>
  );
  return (
    <div className="mfa-enrol">
      <ol className="steps">
        <li>Open your authenticator app and scan this code.
          <div className="qr" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} role="img" aria-label="QR code for your authenticator app" />
          <details><summary>Can't scan it?</summary><p className="muted small">Type this key into the app instead:</p><div className="code-box mono">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</div></details>
        </li>
        <li>Type the six-digit code the app shows.
          <div className="row" style={{ alignItems: "flex-end", marginTop: 8 }}>
            <input className="input otp" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} aria-label="Six-digit code" autoFocus />
            <button className="btn primary" disabled={code.length !== 6} onClick={confirm}>Turn on</button>
          </div>
        </li>
      </ol>
    </div>
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const text = codes.join("\n");
  return (
    <div>
      <p style={{ marginTop: 0 }}>Keep these recovery codes somewhere safe, such as a password manager. Each one gets you in once if you lose your phone. You won't see them again.</p>
      <div className="code-box mono recovery">{codes.map((c) => <span key={c}>{c}</span>)}</div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn" onClick={() => navigator.clipboard?.writeText(text)}>Copy codes</button>
        <a className="btn" download="signmaster-recovery-codes.txt" href={`data:text/plain;charset=utf-8,${encodeURIComponent(text + "\n")}`}>Download</a>
        <span className="spacer" />
        <button className="btn primary" onClick={onDone}>I've saved them</button>
      </div>
    </div>
  );
}

/** Account panel section: status, set up, new recovery codes, turn off. */
export function TwoFactorPanel() {
  const run = useAction();
  const { data, reload } = useApi<any>("/auth/mfa");
  const [mode, setMode] = useState<null | "enrol" | "off" | "codes">(null);
  const [f, setF] = useState({ password: "", code: "" });
  const [codes, setCodes] = useState<string[] | null>(null);
  if (!data) return null;
  const close = () => { setMode(null); setCodes(null); setF({ password: "", code: "" }); reload(); };
  return (
    <>
      <h3 style={{ margin: "22px 0 4px" }}>Two-factor sign-in</h3>
      {data.sso ? <p className="muted">You sign in with your work account, so your organisation's sign-in handles the second step.</p>
        : data.enabled ? <>
          <p className="muted" style={{ marginTop: 0 }}><span className="badge live">On</span> {data.recovery_codes_left} recovery codes left.</p>
          <div className="row"><button className="btn" onClick={() => setMode("codes")}>New recovery codes</button><button className="btn ghost" onClick={() => setMode("off")}>Turn off</button></div>
        </> : <>
          <p className="muted" style={{ marginTop: 0 }}>Adds a code from your phone after your password, so a stolen password isn't enough to get in.</p>
          <button className="btn" onClick={() => setMode("enrol")}>Set up two-factor sign-in</button>
        </>}
      {mode === "enrol" && <Modal title="Set up two-factor sign-in" onClose={close}><Enrol onDone={close} /></Modal>}
      {mode === "codes" && <Modal title="New recovery codes" onClose={close}>
        {codes ? <RecoveryCodes codes={codes} onDone={close} /> : <>
          <p style={{ marginTop: 0 }}>Your old recovery codes stop working.</p>
          <Field label="Code from your authenticator app"><input className="input otp" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.replace(/\D/g, "") })} autoFocus /></Field>
          <button className="btn primary" disabled={f.code.length !== 6} onClick={() => run(() => post("/auth/mfa/recovery-codes", { code: f.code })).then((r: any) => r && setCodes(r.recovery_codes))}>Make new codes</button>
        </>}
      </Modal>}
      {mode === "off" && <Modal title="Turn off two-factor sign-in" onClose={close} footer={<><button className="btn" onClick={close}>Keep it on</button><button className="btn danger" disabled={!f.password || !f.code} onClick={() => run(() => post("/auth/mfa/disable", f), "Two-factor sign-in is off").then((r) => r && close())}>Turn off</button></>}>
        <Field label="Your password"><input className="input" type="password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoFocus /></Field>
        <Field label="Code from your app, or a recovery code"><input className="input" autoComplete="one-time-code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
      </Modal>}
    </>
  );
}

/** Full-screen step shown when the security policy requires two-factor sign-in and it's not set up. */
export function MfaGate({ onDone, onLogout }: { onDone: () => void; onLogout: () => void }) {
  return (
    <div className="gate">
      <div className="gate-card">
        <h2 style={{ marginTop: 0 }}>One more step to keep your account safe</h2>
        <p className="muted">Your administrator asks everyone to use two-factor sign-in. It takes about a minute.</p>
        <Enrol onDone={onDone} />
        <button className="btn ghost small" style={{ marginTop: 18 }} onClick={onLogout}>Sign out</button>
      </div>
    </div>
  );
}

/** Your passkeys: add one on this device, rename, remove. */
export function PasskeysPanel() {
  const run = useAction();
  const { data, reload } = useApi<any[]>("/auth/passkeys");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [edit, setEdit] = useState<{ id: number; name: string } | null>(null);
  const supported = passkeysSupported();
  const add = async () => {
    setBusy(true); setErr("");
    try { await addPasskey(deviceName()); reload(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <>
      <h3 style={{ margin: "22px 0 4px" }}>Passkeys</h3>
      <p className="muted" style={{ marginTop: 0 }}>Sign in with Face ID, Touch ID, Windows Hello, your phone or a security key instead of your password. A passkey counts as two-factor sign-in, so you won't be asked for a code.</p>
      {data && data.length > 0 && <ul className="passkey-list">{data.map((p) => <li key={p.id}>
        <KeyGlyph />
        <div><b>{p.name}</b><span className="muted small">Added {new Date(p.created_at).toLocaleDateString()}{p.last_used_at ? `, last used ${ago(p.last_used_at)}` : ", not used yet"}</span></div>
        <button className="btn small ghost" onClick={() => setEdit({ id: p.id, name: p.name })}>Rename</button>
        <button className="btn small ghost" onClick={() => run(() => del(`/auth/passkeys/${p.id}`), `${p.name} removed`).then(reload)}>Remove</button>
      </li>)}</ul>}
      {supported ? <button className="btn" onClick={add} disabled={busy}>{busy ? "Waiting for your device…" : "Add a passkey on this device"}</button>
        : <p className="muted small">Passkeys need a secure (https) address and a browser that supports them.</p>}
      {err && <p className="err" role="alert">{err}</p>}
      {edit && <Modal title="Rename passkey" onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button>
        <button className="btn primary" disabled={!edit.name.trim()} onClick={() => run(() => api(`/auth/passkeys/${edit.id}`, { method: "PATCH", body: { name: edit.name.trim() } }), "Renamed").then(() => { setEdit(null); reload(); })}>Save</button></>}>
        <Field label="Name"><input className="input" value={edit.name} maxLength={80} onChange={(e) => setEdit({ ...edit, name: e.target.value })} autoFocus /></Field>
      </Modal>}
    </>
  );
}

const KeyGlyph = () => <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="8" cy="15" r="4" /><path d="M10.8 12.2 20 3M16 7l3 3M14 9l2 2" /></svg>;

type Provider = { id: string; kind: "oidc" | "apple"; enabled: boolean; button_label: string; issuer: string; client_id: string; client_secret: string;
  team_id: string; key_id: string; private_key: string; allowed_domains: string[] | string; auto_create: boolean; default_role: string };

const PRESETS: { key: string; label: string; kind: "oidc" | "apple"; button: string; issuer: string; help: string }[] = [
  { key: "microsoft", label: "Microsoft 365 / Entra ID", kind: "oidc", button: "Sign in with Microsoft", issuer: "https://login.microsoftonline.com/<tenant ID>/v2.0",
    help: "In the Entra admin centre: App registrations → New registration, Web platform, with the redirect address below. Make a client secret under Certificates & secrets. Replace <tenant ID> with your Directory (tenant) ID." },
  { key: "google", label: "Google", kind: "oidc", button: "Sign in with Google", issuer: "https://accounts.google.com",
    help: "In Google Cloud console: APIs & Services → Credentials → Create credentials → OAuth client ID, type Web application, with the redirect address below. Limit it to your domain with Allowed email domains." },
  { key: "okta", label: "Okta", kind: "oidc", button: "Sign in with Okta", issuer: "https://<your org>.okta.com",
    help: "In Okta: Applications → Create App Integration → OIDC, Web Application, with the redirect address below as the sign-in redirect." },
  { key: "apple", label: "Apple", kind: "apple", button: "Sign in with Apple", issuer: "https://appleid.apple.com",
    help: "Needs an Apple Developer Program membership. In Certificates, Identifiers & Profiles: make a Services ID with Sign in with Apple turned on, add this server's domain and the redirect address below (https only), then make a key with Sign in with Apple and download the .p8 file. Your Team ID is shown at the top right." },
  { key: "other", label: "Other (OpenID Connect)", kind: "oidc", button: "Sign in with your work account", issuer: "",
    help: "Any provider that supports OpenID Connect, such as Authentik, Keycloak or Auth0. Use its issuer URL (the address before /.well-known/openid-configuration)." },
];

function ProviderForm({ start, redirect, onClose, onSaved }: { start: Partial<Provider> & { preset?: string }; redirect: string; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ enabled: true, auto_create: false, default_role: "viewer", allowed_domains: [], ...start });
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const preset = PRESETS.find((p) => p.key === start.preset) || PRESETS.find((p) => p.kind === f.kind && (p.kind === "apple" || p.issuer === f.issuer)) || PRESETS[4];
  const apple = f.kind === "apple";
  const save = () => {
    const body = { ...f, allowed_domains: typeof f.allowed_domains === "string" ? f.allowed_domains.split(",") : f.allowed_domains };
    delete body.id; delete body.preset;
    return run(() => (f.id ? put(`/auth/sso/providers/${f.id}`, body) : post("/auth/sso/providers", body)), `${f.button_label || preset.button} saved`).then((r) => { if (r) onSaved(); });
  };
  return (
    <Modal title={f.id ? `Edit ${f.button_label}` : `Add ${preset.label}`} onClose={onClose} wide
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Save</button></>}>
      <p className="muted small" style={{ marginTop: 0 }}>{preset.help}</p>
      <Field label="Redirect address for the provider"><div className="code-box mono">{redirect}</div></Field>
      <label className="check"><input type="checkbox" checked={!!f.enabled} onChange={(e) => set("enabled", e.target.checked)} />Show this button on the sign-in page</label>
      <Field label="Button text"><input className="input" value={f.button_label} maxLength={80} onChange={(e) => set("button_label", e.target.value)} /></Field>
      {apple ? <>
        <div className="row">
          <Field label="Services ID"><input className="input" value={f.client_id} placeholder="com.example.signage" onChange={(e) => set("client_id", e.target.value)} /></Field>
          <Field label="Team ID"><input className="input" value={f.team_id} onChange={(e) => set("team_id", e.target.value)} /></Field>
          <Field label="Key ID"><input className="input" value={f.key_id} onChange={(e) => set("key_id", e.target.value)} /></Field>
        </div>
        <Field label="Private key (.p8 file)" hint={f.private_key === "********" ? "Saved. Choose a file only to replace it." : "Choose the file, or paste its contents."}>
          <input type="file" accept=".p8,.pem,.txt" aria-label="Private key file" onChange={async (e) => { const file = e.target.files?.[0]; if (file) set("private_key", await file.text()); }} />
          <textarea className="input mono" rows={3} value={f.private_key === "********" ? "" : f.private_key} placeholder={f.private_key === "********" ? "Saved" : "-----BEGIN PRIVATE KEY-----"} onChange={(e) => set("private_key", e.target.value)} aria-label="Private key" />
        </Field>
        <p className="muted small">Apple only works with an https address, not with localhost or an IP address. People can choose to hide their email from you; Apple then gives a private relay address, so matching existing accounts by email may not work for them.</p>
      </> : <>
        <Field label="Issuer URL"><input className="input" value={f.issuer} onChange={(e) => set("issuer", e.target.value)} placeholder={preset.issuer || "https://"} /></Field>
        <div className="row">
          <Field label="Client ID"><input className="input" value={f.client_id} onChange={(e) => set("client_id", e.target.value)} /></Field>
          <Field label="Client secret"><input className="input" type="password" value={f.client_secret} onChange={(e) => set("client_secret", e.target.value)} autoComplete="off" /></Field>
        </div>
      </>}
      <Field label="Allowed email domains" hint="Comma separated, for example example.com. Empty allows anyone the provider signs in."><input className="input" value={Array.isArray(f.allowed_domains) ? f.allowed_domains.join(", ") : f.allowed_domains} onChange={(e) => set("allowed_domains", e.target.value)} /></Field>
      <label className="check"><input type="checkbox" checked={!!f.auto_create} onChange={(e) => set("auto_create", e.target.checked)} />Create an account the first time someone signs in</label>
      {f.auto_create && <Field label="Role for new accounts"><select className="input" value={f.default_role} onChange={(e) => set("default_role", e.target.value)}>
        <option value="viewer">Viewer</option><option value="editor">Editor</option></select></Field>}
      {f.auto_create && !f.allowed_domains?.length && !apple && preset.key === "google" && <p className="cast-warn">With no allowed domains, anyone with a Google account could make an account here.</p>}
      {f.auto_create && apple && <p className="cast-warn">Anyone with an Apple ID could make an account here. Leave this off unless that's what you want.</p>}
    </Modal>
  );
}

/** Admin settings: who must use two-factor sign-in, and the single sign-on providers. */
export function SecuritySettings({ security, onSaved }: { security: any; onSaved: () => void }) {
  const run = useAction();
  const { data, reload } = useApi<{ public_url: string; redirect_uri: string; providers: Provider[] }>("/auth/sso/providers");
  const [req, setReq] = useState(security?.require_mfa || "none");
  const [form, setForm] = useState<null | (Partial<Provider> & { preset?: string })>(null);
  const [pick, setPick] = useState(false);
  const [url, setUrl] = useState<string | null>(null);
  return (
    <section className="panel">
      <div className="panel-head"><h2>Sign-in security</h2></div>
      <Field label="Two-factor sign-in" hint="People who must use it are asked to set it up the next time they sign in. A passkey counts.">
        <select className="input" value={req} onChange={(e) => setReq(e.target.value)}>
          <option value="none">Optional for everyone</option><option value="admins">Required for administrators</option><option value="all">Required for everyone</option>
        </select></Field>
      <button className="btn" onClick={() => run(() => put("/settings", { values: { security: { ...(security || {}), require_mfa: req } } }), "Saved").then(onSaved)}>Save</button>
      <h3 style={{ margin: "22px 0 4px" }}>Sign in with another account</h3>
      <p className="muted small" style={{ marginTop: 0 }}>Add a button to the sign-in page for Microsoft 365, Google, Apple, Okta or another OpenID Connect provider. You can add several. Existing people are matched by the email address on their SIGNMASTER account.</p>
      {data && <>
        {data.providers.length > 0 && <ul className="provider-list">{data.providers.map((p) => <li key={p.id}>
          <span className={`prov-badge ${p.kind}`}>{p.kind === "apple" ? "Apple" : "OIDC"}</span>
          <div><b>{p.button_label}</b><span className="muted small">{p.enabled ? "On the sign-in page" : "Hidden"}{p.kind === "apple" ? `, Services ID ${p.client_id || "not set"}` : `, ${p.issuer || "no issuer yet"}`}</span></div>
          <button className="btn small" onClick={() => setForm(p)}>Edit</button>
          <button className="btn small ghost" onClick={() => run(() => del(`/auth/sso/providers/${p.id}`), `${p.button_label} removed`).then(reload)}>Remove</button>
        </li>)}</ul>}
        <button className="btn" style={{ marginBottom: 16 }} onClick={() => setPick(true)}>Add a sign-in provider</button>
        <Field label="Public address of this server" hint="Used in the redirect address. Leave empty to use the address you're using now.">
          <div className="row">
            <input className="input" value={url ?? data.public_url} onChange={(e) => setUrl(e.target.value)} placeholder="https://signage.example.com" />
            {url !== null && url !== data.public_url && data.providers[0] && <button className="btn" onClick={() => run(() => put(`/auth/sso/providers/${data.providers[0].id}`, { public_url: url }), "Saved").then(() => { setUrl(null); reload(); })}>Save</button>}
          </div>
        </Field>
        <Field label="Redirect address for every provider"><div className="code-box mono">{data.redirect_uri}</div></Field>
      </>}
      {pick && <Modal title="Add a sign-in provider" onClose={() => setPick(false)}>
        <div className="preset-grid">{PRESETS.map((p) => <button key={p.key} className="preset-card" onClick={() => { setPick(false); setForm({ preset: p.key, kind: p.kind, button_label: p.button, issuer: p.kind === "apple" || p.issuer.includes("<") ? "" : p.issuer }); }}>
          <b>{p.label}</b></button>)}</div>
      </Modal>}
      {form && data && <ProviderForm start={form} redirect={data.redirect_uri} onClose={() => setForm(null)} onSaved={() => { setForm(null); reload(); }} />}
    </section>
  );
}

export type SsoInfo = { enabled: boolean; button_label: string; providers: { id: string; kind: string; label: string }[] };
export const ssoInfo = () => get<SsoInfo>("/auth/sso").catch(() => ({ enabled: false, button_label: "", providers: [] }));
