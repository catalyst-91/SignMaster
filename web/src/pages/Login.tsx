import { FormEvent, useEffect, useState } from "react";
import { api, get } from "../api";
import { Field } from "../ui";
import { ssoInfo } from "./TwoFactor";

export default function Login({ onLogin }: { onLogin: () => void }) {
  const [setup, setSetup] = useState<boolean | null>(null);
  const [f, setF] = useState({ username: "", password: "", confirm: "", server_name: "SIGNMASTER", site_name: "Main site", timezone: "Australia/Brisbane" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mfa, setMfa] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [sso, setSso] = useState<{ enabled: boolean; button_label: string }>({ enabled: false, button_label: "" });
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
        const r = await api("/auth/login", { body: { username: f.username, password: f.password } });
        if (r.mfa_required) { setMfa(r.mfa_token); setCode(""); return; }
      }
      onLogin();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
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
          {!setup && sso.enabled && <>
            <div className="or"><span>or</span></div>
            <a className="btn" style={{ width: "100%", justifyContent: "center" }} href="/api/v1/auth/sso/start">{sso.button_label || "Sign in with your work account"}</a>
          </>}
        </form>}
      </div>
    </div>
  );
}
