import { useState } from "react";
import { api } from "../api";
import { Field } from "../ui";

// The password typed on the sign-in page, kept in memory only, so someone signing in with a
// temporary password isn't asked to type it twice.
let lastSignInPassword = "";
export const rememberSignInPassword = (p: string) => { lastSignInPassword = p; };

/** First sign-in with a temporary password: choose your own before anything else. */
export function PasswordGate({ name, onDone, onLogout }: { name: string; onDone: () => void; onLogout: () => void }) {
  const [current, setCurrent] = useState(lastSignInPassword);
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const knowCurrent = !!lastSignInPassword;
  const problem = pw && pw.length < 10 ? "Use at least 10 characters." : pw && !(/[a-z]/.test(pw) && /[A-Z]/.test(pw) && /\d/.test(pw))
    ? "Use upper and lower case letters and a number." : again && pw !== again ? "The two passwords don't match." : "";
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      await api("/auth/password", { body: { current_password: current, new_password: pw } });
      lastSignInPassword = "";
      onDone();
    } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <div className="gate">
      <form className="gate-card" onSubmit={save}>
        <h2 style={{ marginTop: 0 }}>Welcome, {name}. Choose your password</h2>
        <p className="muted">You signed in with a temporary password. Choose one only you know before you carry on.</p>
        {!knowCurrent && <Field label="Temporary password">
          <input className="input" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>}
        <Field label="New password">
          <input className="input" type="password" autoComplete="new-password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
        <Field label="New password again">
          <input className="input" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></Field>
        <p className={problem ? "err" : "muted small"} role={problem ? "alert" : undefined}>{problem || "At least 10 characters, with upper and lower case letters and a number."}</p>
        {err && <p className="err" role="alert">{err}</p>}
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn primary" disabled={busy || !current || !pw || pw !== again || !!problem}>{busy ? "Saving…" : "Save and continue"}</button>
          <button type="button" className="btn ghost" onClick={onLogout}>Sign out</button>
        </div>
      </form>
    </div>
  );
}
