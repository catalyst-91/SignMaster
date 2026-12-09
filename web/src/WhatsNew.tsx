import { Fragment, useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { get, post } from "./api";
import { Modal, useAction } from "./ui";

type Section = { version: string; date: string; body: string };
type Update = { available: boolean; latest: string | null; notes: string; html_url: string | null; auto: boolean;
  window: [number, number]; can_self_install: boolean; manual_command: string; failed: string | null };
type Data = { current: string; sections: Section[]; update: Update | null };

/** **bold** and `code` inside one line of changelog text. */
function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) =>
    part.startsWith("**") ? <b key={i}>{part.slice(2, -2)}</b> : part.startsWith("`") ? <code key={i}>{part.slice(1, -1)}</code> : <Fragment key={i}>{part}</Fragment>);
}

/** The changelog's bullet lists (with wrapped lines) as a list; anything else as paragraphs. */
export function Notes({ md }: { md: string }) {
  const items: string[] = [];
  const paras: string[] = [];
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    if (/^\s*[-*] /.test(line)) items.push(line.replace(/^\s*[-*] /, ""));
    else if (line.trim() && items.length && /^\s+/.test(raw)) items[items.length - 1] += " " + line.trim();
    else if (line.trim() && !line.startsWith("#")) paras.push(line.trim());
  }
  return <>{paras.map((p, i) => <p key={i}>{inline(p)}</p>)}{items.length > 0 && <ul className="wn-list">{items.map((t, i) => <li key={i}>{inline(t)}</li>)}</ul>}</>;
}

const hour = (h: number) => new Date(2000, 0, 1, h).toLocaleTimeString(undefined, { hour: "numeric" });

/** Shown once after signing in: what changed since your last visit, and (for admins) an update waiting. */
export default function WhatsNew({ userId }: { userId: number | string }) {
  const run = useAction();
  const [d, setD] = useState<Data | null>(null);
  const [installing, setInstalling] = useState(false);
  useEffect(() => {
    const key = `sm-whatsnew-${userId}`;
    get<Data>("/auth/whats-new").then((r) => {
      const updateShown = sessionStorage.getItem(key) === (r.update?.latest || "x");
      if (r.sections.length || (r.update && !updateShown)) setD(r);
    }).catch(() => undefined);
  }, [userId]);
  if (!d) return null;
  const close = () => {
    if (d.sections.length) post("/auth/whats-new/seen").catch(() => undefined);
    if (d.update) sessionStorage.setItem(`sm-whatsnew-${userId}`, d.update.latest || "x");
    setD(null);
  };
  const u = d.update;
  const title = d.sections.length ? `What's new in Signmaster ${d.sections[0].version}` : `Signmaster ${u?.latest} is available`;
  const install = () => { setInstalling(true); run(() => post("/system/updates/install"), "The update has started. Signmaster restarts by itself in a minute or two.").finally(() => { setInstalling(false); close(); }); };
  return (
    <Modal title={title} onClose={close} footer={<>
      {u?.available && u.can_self_install && <button className="btn" disabled={installing} onClick={install}>{installing ? "Starting…" : "Install now"}</button>}
      <button className="btn primary" onClick={close}>{d.sections.length ? "Got it" : "OK"}</button>
    </>}>
      <div className="wn">
        {d.sections.length > 0 && <>
          <p className="muted wn-lead">Signmaster was updated{d.sections.length > 1 ? ` (${d.sections.length} releases since your last visit)` : ""}. Here's what changed.</p>
          {d.sections.map((s) => <section key={s.version}>
            {d.sections.length > 1 && <h3>{s.version}{s.date ? <span className="muted"> {s.date}</span> : null}</h3>}
            <Notes md={s.body} />
          </section>)}
        </>}
        {u && <section className={`wn-update ${d.sections.length ? "boxed" : ""}`}>
          {d.sections.length > 0 && <h3>{u.available ? `Version ${u.latest} is available` : "The last update didn't finish"}</h3>}
          {u.failed && <p className="banner fault">The last update didn't install: {u.failed}. Signmaster is still running the version before it.</p>}
          {u.available && <p>{u.auto ? `It installs by itself tonight between ${hour(u.window[0])} and ${hour(u.window[1])}, or you can install it now.` : u.can_self_install ? "Automatic installs are off, so install it when it suits you." : <>This server can't install updates itself. To update, run: <code>{u.manual_command}</code></>}</p>}
          {u.available && u.notes && <details open={!d.sections.length}><summary>What's in {u.latest}</summary><Notes md={u.notes} /></details>}
          <p className="small muted"><NavLink to="/system" onClick={close}>Update settings</NavLink>{u.html_url ? <a href={u.html_url} target="_blank" rel="noreferrer" style={{ marginLeft: 16 }}>Release page</a> : null}</p>
        </section>}
      </div>
    </Modal>
  );
}
