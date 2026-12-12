import { FormEvent, useEffect, useState } from "react";
import { rememberSignInPassword } from "./PasswordGate";
import { api, get } from "../api";
import { Field } from "../ui";
import { ssoInfo, type SsoInfo } from "./TwoFactor";
import { passkeysSupported, signInWithPasskey } from "../passkeys";

export default function Login({ onLogin }: { onLogin: () => void }) {
  const [setup, setSetup] = useState<boolean | null>(null);
  const [f, setF] = useState({ username: "", password: "", confirm: "", server_name: "SIGNMASTER", site_name: "Main site", timezone: "Australia/Brisbane" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [sso, setSso] = useState<SsoInfo>({ enabled: false, button_label: "", providers: [] });
  const canPasskey = passkeysSupported();
  useEffect(() => {
    get("/auth/setup").then((s) => setSetup(s.needs_setup)).catch(() => setSetup(false));
    ssoInfo().then(setSso);
    const q = new URLSearchParams(location.search);
    if (q.get("sso_error")) { setErr(q.get("sso_error")); history.replaceState(null, "", location.pathname); }
  }, []);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (setup && f.password !== f.confirm) return setErr("The passwords don't match.");
    setBusy(true);
    try {
      if (mfa) await api("/auth/mfa/verify", { body: { mfa_token: mfa, code } });
      else if (setup) await api("/auth/setup", { body: { username: f.username, password: f.password, server_name: f.server_name, site_name: f.site_name, timezone: f.timezone } });
      else {
        rememberSignInPassword(f.password);
        const r = await api("/auth/login", { body: { username: f.username, password: f.password } });
        if (r.mfa_required) { setMfa(r.mfa_token); setCode(""); return; }
      }
      onLogin();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const passkey = async () => {
    setErr(null); setBusy(true);
    try { await signInWithPasskey(); onLogin(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (setup === null) return null;
  return (
    <div className="login">
      <div className="login-art" aria-hidden>
        <div className="wall">{Array.from({ length: 12 }, (_, i) => <div key={i} />)}</div>
        <h1>Every screen, on your own server.</h1>
        <p>SIGNMASTER runs entirely on your network. Players keep playing when the connection drops and catch up when it returns.</p>
      </div>
      <div className="login-form">
        {mfa ? <form onSubmit={submit}>
          <h2 style={{ marginBottom: 6 }}>Enter your code</h2>
          <p className="muted" style={{ marginTop: 0 }}>Open your authenticator app and type the six-digit code for SIGNMASTER. Lost your phone? Use one of your recovery codes.</p>
          <Field label="Code"><input className="input otp" autoComplete="one-time-code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required autoFocus maxLength={12} /></Field>
          {err && <div className="err" role="alert">{err}</div>}
          <button className="btn primary" style={{ width: "100%", justifyContent: "center", marginTop: 8 }} disabled={busy || code.trim().length < 6}>Sign in</button>
          <button type="button" className="btn ghost small" style={{ marginTop: 10 }} onClick={() => { setMfa(null); setErr(null); }}>Start again</button>
        </form> : <form onSubmit={submit}>
          <h2 style={{ marginBottom: 6 }}>{setup ? "Set up this server" : "Sign in"}</h2>
          <p className="muted" style={{ marginTop: 0 }}>{setup ? "Create the first administrator account. You can add other people later." : "Use your SIGNMASTER account."}</p>
          {setup && <Field label="Server name"><input className="input" value={f.server_name} onChange={set("server_name")} required /></Field>}
          <Field label="Username"><input className="input" autoComplete="username" value={f.username} onChange={set("username")} required autoFocus /></Field>
          <Field label="Password" hint={setup ? "At least 10 characters with upper case, lower case and a number." : undefined}>
            <input className="input" type="password" autoComplete={setup ? "new-password" : "current-password"} value={f.password} onChange={set("password")} required />
          </Field>
          {setup && <>
            <Field label="Confirm password"><input className="input" type="password" autoComplete="new-password" value={f.confirm} onChange={set("confirm")} required /></Field>
            <div className="row">
              <Field label="First site"><input className="input" value={f.site_name} onChange={set("site_name")} /></Field>
              <Field label="Timezone"><input className="input" value={f.timezone} onChange={set("timezone")} /></Field>
            </div>
          </>}
          {err && <div className="err" role="alert">{err}</div>}
          <button className="btn primary" style={{ width: "100%", justifyContent: "center", marginTop: 8 }} disabled={busy}>{setup ? "Create administrator" : "Sign in"}</button>
          {!setup && (sso.providers.length > 0 || canPasskey) && <>
            <div className="or"><span>or</span></div>
            <div className="login-alt">
              {canPasskey && <button type="button" className="btn" onClick={passkey} disabled={busy}><KeyIcon />Sign in with a passkey</button>}
              {sso.providers.map((p) => <a key={p.id} className={`btn ${p.kind === "apple" ? "apple" : ""}`} href={`/api/v1/auth/sso/start?provider=${encodeURIComponent(p.id)}`}>
                {p.kind === "apple" && <AppleIcon />}{p.label}</a>)}
            </div>
          </>}
        </form>}
      </div>
    </div>
  );
}

const KeyIcon = () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="8" cy="15" r="4" /><path d="M10.8 12.2 20 3M16 7l3 3M14 9l2 2" /></svg>;

// Apple's logo, as Apple's guidelines ask for on a Sign in with Apple button.
const AppleIcon = () => <svg width="15" height="18" viewBox="0 0 170 200" fill="currentColor" aria-hidden="true"><path d="M150.4 155.8c-2.8 6.4-6 12.2-9.8 17.6-5.2 7.4-9.4 12.5-12.7 15.3-5.1 4.7-10.6 7.1-16.4 7.2-4.2 0-9.3-1.2-15.2-3.6-5.9-2.4-11.4-3.6-16.4-3.6-5.2 0-10.8 1.2-16.8 3.6-6 2.4-10.8 3.7-14.5 3.8-5.6.2-11.2-2.2-16.8-7.4-3.6-3.1-8-8.4-13.4-16-5.7-8.1-10.4-17.4-14.1-28.1C2 133.1 0 121.9 0 111.1 0 98.7 2.7 88 8 79.1c4.2-7.2 9.8-12.8 16.8-17 7-4.1 14.6-6.3 22.7-6.4 4.5 0 10.3 1.4 17.6 4.1 7.2 2.7 11.9 4.1 13.9 4.1 1.5 0 6.7-1.6 15.4-4.8 8.2-3 15.2-4.2 20.9-3.7 15.4 1.2 27 7.3 34.7 18.3-13.8 8.4-20.6 20.1-20.5 35.1.1 11.7 4.4 21.4 12.7 29.1 3.8 3.6 8 6.3 12.7 8.3-1 3-2.1 5.8-3.3 8.6zM119.1 3.7c0 9.1-3.3 17.6-10 25.5-8.1 9.4-17.8 14.8-28.4 14-.1-1.1-.2-2.3-.2-3.5 0-8.8 3.8-18.1 10.6-25.8 3.4-3.9 7.7-7.1 12.9-9.7 5.2-2.5 10.1-3.9 14.8-4.2.1 1.2.2 2.5.2 3.7z"/></svg>;
