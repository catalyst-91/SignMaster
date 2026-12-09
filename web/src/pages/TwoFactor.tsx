import { useState } from "react";
import { get, post, put, useApi } from "../api";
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

/** Admin settings: who must use two-factor sign-in, and single sign-on. */
export function SecuritySettings({ security, onSaved }: { security: any; onSaved: () => void }) {
  const run = useAction();
  const { data: sso, reload } = useApi<any>("/auth/sso/config");
  const [req, setReq] = useState(security?.require_mfa || "none");
  const [f, setF] = useState<any>(null);
  const cfg = f || sso;
  const set = (k: string, v: any) => setF({ ...(cfg || {}), [k]: v });
  const saveSso = () => run(() => put("/auth/sso/config", { ...cfg, allowed_domains: typeof cfg.allowed_domains === "string" ? cfg.allowed_domains.split(",") : cfg.allowed_domains }), "Single sign-on saved").then((r) => { if (r) { setF(null); reload(); } });
  return (
    <section className="panel">
      <div className="panel-head"><h2>Sign-in security</h2></div>
      <Field label="Two-factor sign-in" hint="People who must use it are asked to set it up the next time they sign in.">
        <select className="input" value={req} onChange={(e) => setReq(e.target.value)}>
          <option value="none">Optional for everyone</option><option value="admins">Required for administrators</option><option value="all">Required for everyone</option>
        </select></Field>
      <button className="btn" onClick={() => run(() => put("/settings", { values: { security: { ...(security || {}), require_mfa: req } } }), "Saved").then(onSaved)}>Save</button>
      <h3 style={{ margin: "22px 0 4px" }}>Single sign-on</h3>
      <p className="muted small" style={{ marginTop: 0 }}>Let people sign in with Microsoft 365, Google Workspace or another OpenID Connect provider. Register SIGNMASTER as a web app with your provider and give it the redirect address below.</p>
      {cfg && <>
        <label className="check"><input type="checkbox" checked={!!cfg.enabled} onChange={(e) => set("enabled", e.target.checked)} />Show a single sign-on button on the sign-in page</label>
        <Field label="Issuer URL" hint="Microsoft: https://login.microsoftonline.com/<tenant ID>/v2.0. Google: https://accounts.google.com"><input className="input" value={cfg.issuer} onChange={(e) => set("issuer", e.target.value)} placeholder="https://" /></Field>
        <div className="row">
          <Field label="Client ID"><input className="input" value={cfg.client_id} onChange={(e) => set("client_id", e.target.value)} /></Field>
          <Field label="Client secret"><input className="input" type="password" value={cfg.client_secret} onChange={(e) => set("client_secret", e.target.value)} autoComplete="off" /></Field>
        </div>
        <Field label="Public address of this server" hint="Leave empty to use the address you're using now."><input className="input" value={cfg.public_url} onChange={(e) => set("public_url", e.target.value)} placeholder="https://signage.example.com" /></Field>
        <Field label="Redirect address for your provider"><div className="code-box mono">{sso?.redirect_uri}</div></Field>
        <Field label="Button text"><input className="input" value={cfg.button_label} onChange={(e) => set("button_label", e.target.value)} /></Field>
        <Field label="Allowed email domains" hint="Comma separated, for example example.com. Empty allows any account your provider signs in."><input className="input" value={Array.isArray(cfg.allowed_domains) ? cfg.allowed_domains.join(", ") : cfg.allowed_domains} onChange={(e) => set("allowed_domains", e.target.value)} /></Field>
        <label className="check"><input type="checkbox" checked={!!cfg.auto_create} onChange={(e) => set("auto_create", e.target.checked)} />Create an account the first time someone signs in</label>
        {cfg.auto_create && <Field label="Role for new accounts"><select className="input" value={cfg.default_role} onChange={(e) => set("default_role", e.target.value)}>
          <option value="viewer">Viewer</option><option value="editor">Editor</option></select></Field>}
        <p className="muted small">Existing people are matched by the email address on their SIGNMASTER account.</p>
        <button className="btn primary" onClick={saveSso}>Save single sign-on</button>
      </>}
    </section>
  );
}

export const ssoInfo = () => get<{ enabled: boolean; button_label: string }>("/auth/sso").catch(() => ({ enabled: false, button_label: "" }));
