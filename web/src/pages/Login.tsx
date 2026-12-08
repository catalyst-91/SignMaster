import { FormEvent, useEffect, useState } from "react";
import { api, get } from "../api";
import { Field } from "../ui";

export default function Login({ onLogin }: { onLogin: () => void }) {
  const [setup, setSetup] = useState<boolean | null>(null);
  const [f, setF] = useState({ username: "", password: "", confirm: "", server_name: "SIGNMASTER", site_name: "Main site", timezone: "Australia/Brisbane" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { get("/auth/setup").then((s) => setSetup(s.needs_setup)).catch(() => setSetup(false)); }, []);
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (setup && f.password !== f.confirm) return setErr("The passwords don't match.");
    setBusy(true);
    try {
      if (setup) await api("/auth/setup", { body: { username: f.username, password: f.password, server_name: f.server_name, site_name: f.site_name, timezone: f.timezone } });
      else await api("/auth/login", { body: { username: f.username, password: f.password } });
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
        <form onSubmit={submit}>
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
        </form>
      </div>
    </div>
  );
}
