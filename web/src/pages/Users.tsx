import { useState } from "react";
import { ago, del, patch, post, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Field, Modal, PageHead, useAction } from "../ui";

const ROLE_INFO: Record<string, [string, string]> = {
  super_admin: ["Super admin", "Everything at every site, and the only one who adds or changes admins."],
  admin: ["Admin", "Everything at their sites, including server settings and integrations, and the people below admin there."],
  site_admin: ["Site admin", "Runs their sites: content, schedules, screens, approvals, and the people at those sites."],
  editor: ["Editor", "Content, schedules, publishing and what screens show."],
  viewer: ["Viewer", "Can look but not change anything."],
};
const roleName = (r: string) => ROLE_INFO[r]?.[0] || r;

type Options = {
  roles: string[]; sites: { id: number; name: string }[]; can_all_sites: boolean;
  switches: { key: string; label: string; permissions: string[] }[]; features: { key: string; label: string }[];
  role_permissions: Record<string, string[]>; email_ready: boolean; invite_days: number;
};

export default function Users() {
  const { me } = useAuth();
  const run = useAction();
  const { data: users, reload } = useApi<any[]>("/users");
  const { data: opts } = useApi<Options>("/users/options");
  const [edit, setEdit] = useState<any>(null);
  const [inviting, setInviting] = useState(false);
  const [shown, setShown] = useState<{ title: string; text: string; code: string } | null>(null);
  const [delq, setDelq] = useState<any>(null);
  const siteName = (i: number) => opts?.sites.find((s) => s.id === i)?.name || "another site";
  const resend = (u: any) => run(() => post(`/users/${u.id}/invite`)).then((r: any) => {
    if (!r) return;
    reload();
    if (r.emailed) setShown({ title: "New invite sent", text: `${u.email} has been emailed a new temporary password. The old one no longer works.`, code: "" });
    else setShown({ title: "The email didn't go", text: `${r.email_error}. Give ${u.email} this temporary password yourself. It's shown only once.`, code: r.password });
  });
  if (!opts) return null;
  return (
    <>
      <PageHead title="People" sub="Everyone who can sign in. Their role decides what they can do, their sites limit which screens they see, and you can turn parts off for one person."
        actions={<><button className="btn" onClick={() => setEdit({ username: "", password: "", role: opts.roles.includes("editor") ? "editor" : opts.roles[0], all_sites: opts.can_all_sites, site_ids: [], must_change_password: true, turned_off: [] })}>Add with a password</button>
          <button className="btn primary" onClick={() => setInviting(true)}>Invite by email</button></>} />
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Person</th><th>Role</th><th>Sites</th><th>Last sign-in</th><th>Status</th><th /></tr></thead><tbody>
        {users?.map((u) => <tr key={u.id}><td><b>{u.display_name || u.username}</b><div className="muted">{u.username}{u.email && u.email !== u.username ? `, ${u.email}` : ""}</div></td>
          <td>{roleName(u.role)}{u.turned_off?.length ? <div className="muted small">{u.turned_off.length} turned off</div> : null}</td>
          <td className="muted">{u.all_sites ? "All sites" : u.site_ids.map(siteName).join(", ") || "None"}</td>
          <td className="muted">{u.last_login_at ? ago(u.last_login_at) : "Never"}</td>
          <td>{!u.is_active ? <span className="badge">disabled</span> : u.locked ? <span className="badge fault">locked</span>
            : u.invite_pending ? <span className="badge tally" title={u.invite_expires_at ? `Temporary password works until ${new Date(u.invite_expires_at).toLocaleString()}` : ""}>invited</span> : <span className="badge live">active</span>}
            {u.sso ? <span className="badge" title="Signs in with single sign-on">SSO</span> : u.mfa_enabled ? <span className="badge" title="Uses two-factor sign-in">2FA</span> : null}</td>
          <td className="row" style={{ gap: 4 }}><button className="btn small ghost" onClick={() => setEdit(u)}>Edit</button>
            {u.email && !u.sso && <button className="btn small ghost" onClick={() => resend(u)}>{u.invite_pending ? "Resend invite" : "Email a new password"}</button>}
            {!u.email && <button className="btn small ghost" onClick={() => run(() => post(`/users/${u.id}/reset-token`)).then((r: any) => r && setShown({ title: "One-time reset code", text: "Give this code to them. They enter it on the sign-in page under \"Forgot password\" within 24 hours. It's shown only once.", code: r.token }))}>Reset password</button>}
            {u.mfa_enabled && <button className="btn small ghost" onClick={() => run(() => post(`/users/${u.id}/mfa/reset`), "Two-factor sign-in turned off").then(reload)}>Reset two-factor</button>}
            {u.locked && <button className="btn small ghost" onClick={() => run(() => patch(`/users/${u.id}`, { unlock: true }), "Unlocked").then(reload)}>Unlock</button>}
            {u.id !== me?.user.id && <button className="btn small ghost" onClick={() => setDelq(u)}>Delete</button>}</td></tr>)}
      </tbody></table></div>
      {inviting && <InviteModal opts={opts} onClose={() => setInviting(false)} onDone={(r) => {
        setInviting(false); reload();
        if (r.emailed) setShown({ title: "Invite sent", text: `${r.user.email} has been emailed their username and a temporary password. They choose their own when they first sign in; the temporary one stops working after ${opts.invite_days} days.`, code: "" });
        else setShown({ title: `${r.user.display_name} has been added, but the email didn't go`, text: `${r.email_error}. Give them their username, ${r.user.username}, and this temporary password yourself. It's shown only once, and they choose their own when they first sign in.`, code: r.password });
      }} />}
      {edit && <UserModal u={edit} opts={opts} self={edit.id === me?.user.id} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); }} />}
      {shown && <Modal title={shown.title} onClose={() => setShown(null)} footer={<button className="btn primary" onClick={() => setShown(null)}>Done</button>}>
        <p style={{ marginTop: 0 }}>{shown.text}</p>{shown.code && <div className="code-box mono">{shown.code}</div>}</Modal>}
      {delq && <Confirm text={`Delete ${delq.username}? Their audit history is kept.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/users/${delq.id}`), "Deleted").then(reload)} />}
    </>
  );
}

/** Role, sites and switches: the same controls when inviting and when editing. */
function Access({ f, setF, opts, locked }: { f: any; setF: (f: any) => void; opts: Options; locked?: boolean }) {
  const perms = new Set(opts.role_permissions[f.role] || []);
  const off: string[] = f.turned_off || [];
  const flip = (k: string, on: boolean) => setF({ ...f, turned_off: on ? off.filter((x) => x !== k) : [...off, k] });
  const switches = opts.switches.filter((s) => s.permissions.some((p) => perms.has(p)));
  return <>
    <Field label="Role"><select className="input" value={f.role} disabled={locked} onChange={(e) => setF({ ...f, role: e.target.value, ...(e.target.value === "super_admin" ? { all_sites: true } : {}) })}>
      {opts.roles.map((r) => <option key={r} value={r}>{roleName(r)}: {ROLE_INFO[r]?.[1]}</option>)}</select></Field>
    {f.role === "super_admin" ? <p className="muted">Super admins always have every site.</p> : opts.can_all_sites && <label className="check"><input type="checkbox" disabled={locked} checked={f.all_sites} onChange={(e) => setF({ ...f, all_sites: e.target.checked })} />Every site, including sites added later</label>}
    {!f.all_sites && <Field label="Sites"><div className="check-list">{opts.sites.map((s) => <label key={s.id} className="check"><input type="checkbox" disabled={locked} checked={f.site_ids.includes(s.id)} onChange={(e) => setF({ ...f, site_ids: e.target.checked ? [...f.site_ids, s.id] : f.site_ids.filter((x: number) => x !== s.id) })} />{s.name}</label>)}</div></Field>}
    {(switches.length > 0 || opts.features.length > 0) && <Field label="What they can use" hint="Untick anything this person shouldn't have, whatever their role allows.">
      <div className="check-list cols">
        {switches.map((s) => <label key={s.key} className="check"><input type="checkbox" disabled={locked} checked={!off.includes(s.key)} onChange={(e) => flip(s.key, e.target.checked)} />{s.label}</label>)}
        {opts.features.map((s) => <label key={s.key} className="check"><input type="checkbox" disabled={locked} checked={!off.includes(s.key)} onChange={(e) => flip(s.key, e.target.checked)} />{s.label}</label>)}
      </div></Field>}
  </>;
}

function InviteModal({ opts, onClose, onDone }: { opts: Options; onClose: () => void; onDone: (r: any) => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ email: "", display_name: "", role: opts.roles.includes("editor") ? "editor" : opts.roles[0], all_sites: false, site_ids: opts.sites.length === 1 ? [opts.sites[0].id] : [], turned_off: [] });
  const [busy, setBusy] = useState(false);
  const ok = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim()) && (f.all_sites || f.site_ids.length > 0);
  const send = async () => {
    setBusy(true);
    const r = await run(() => post("/users/invite", { email: f.email.trim(), display_name: f.display_name.trim(), role: f.role, all_sites: f.all_sites, site_ids: f.site_ids, turned_off: f.turned_off }));
    setBusy(false);
    if (r) onDone(r);
  };
  return <Modal title="Invite someone by email" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!ok || busy} onClick={send}>{busy ? "Sending…" : "Send invite"}</button></>}>
    <p style={{ marginTop: 0 }} className="muted">They get an email with their username (their email address) and a temporary password. They choose their own password when they first sign in. The temporary one stops working after {opts.invite_days} days.</p>
    {!opts.email_ready && <p className="err" role="alert">The email server isn't set up yet, so the invite can't be emailed. You'll be shown the temporary password to pass on instead. An admin can set up email under Notifications.</p>}
    <div className="row"><Field label="Email address"><input className="input" type="email" autoFocus autoComplete="off" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
      <Field label="Name (optional)"><input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field></div>
    <Access f={f} setF={setF} opts={opts} />
  </Modal>;
}

function UserModal({ u, opts, self, onClose, onSaved }: { u: any; opts: Options; self: boolean; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ ...u, password: "", turned_off: u.turned_off || [] });
  const locked = self && u.role !== "super_admin";  // only super admins change their own access
  const save = () => run(() => u.id
    ? patch(`/users/${u.id}`, { display_name: f.display_name, email: f.email || null, is_active: f.is_active, ...(f.password ? { password: f.password } : {}),
      ...(locked ? {} : { role: f.role, all_sites: f.all_sites, site_ids: f.site_ids, turned_off: f.turned_off }) })
    : post("/users", { username: f.username, password: f.password, display_name: f.display_name || "", email: f.email || null, role: f.role, all_sites: f.all_sites, site_ids: f.site_ids, must_change_password: f.must_change_password, turned_off: f.turned_off }), "Saved").then((r) => r && onSaved());
  return (
    <Modal title={u.id ? `Edit ${u.display_name || u.username}` : "Add with a password"} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save} disabled={!u.id && (!f.username || f.password.length < 10)}>Save</button></>}>
      {!u.id && <Field label="Username"><input className="input" autoFocus value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} autoComplete="off" /></Field>}
      <div className="row"><Field label="Name"><input className="input" value={f.display_name || ""} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label="Email (optional)"><input className="input" type="email" value={f.email || ""} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field></div>
      <Field label={u.id ? "New password (leave empty to keep)" : "Password"} hint="At least 10 characters with upper and lower case letters and a number. They'll be asked to choose their own."><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
      {locked && <p className="muted">Ask a super admin to change your own role, sites or features.</p>}
      <Access f={f} setF={setF} opts={opts} locked={locked} />
      {u.id ? <label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />Can sign in</label>
        : <label className="check"><input type="checkbox" checked={f.must_change_password} onChange={(e) => setF({ ...f, must_change_password: e.target.checked })} />Ask for a new password at first sign-in</label>}
    </Modal>
  );
}
