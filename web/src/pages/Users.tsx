import { useState } from "react";
import { ago, del, patch, post, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Field, Modal, PageHead, useAction } from "../ui";

const ROLES = [["admin", "Admin: everything, including users and system"], ["editor", "Editor: content, schedules, publishing and display control"], ["viewer", "Viewer: read-only"]];

export default function Users() {
  const { me } = useAuth();
  const run = useAction();
  const { data: users, reload } = useApi<any[]>("/users");
  const { data: sites } = useApi<any[]>("/sites");
  const [edit, setEdit] = useState<any>(null);
  const [token, setToken] = useState<string | null>(null);
  const [delq, setDelq] = useState<any>(null);
  return (
    <>
      <PageHead title="Users" sub="People who can sign in. Roles decide what they can change; site access limits which players they see." actions={<button className="btn primary" onClick={() => setEdit({ username: "", password: "", role: "editor", all_sites: true, site_ids: [], must_change_password: true })}>Add user</button>} />
      <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>User</th><th>Role</th><th>Sites</th><th>Last sign-in</th><th>Status</th><th /></tr></thead><tbody>
        {users?.map((u) => <tr key={u.id}><td><b>{u.display_name || u.username}</b><div className="muted">{u.username}{u.email ? `, ${u.email}` : ""}</div></td><td>{u.role}</td>
          <td className="muted">{u.all_sites ? "All sites" : u.site_ids.map((i: number) => sites?.find((s) => s.id === i)?.name).join(", ") || "None"}</td>
          <td className="muted">{u.last_login_at ? ago(u.last_login_at) : "Never"}</td>
          <td>{!u.is_active ? <span className="badge">disabled</span> : u.locked ? <span className="badge fault">locked</span> : <span className="badge live">active</span>}
            {u.sso ? <span className="badge" title="Signs in with single sign-on">SSO</span> : u.mfa_enabled ? <span className="badge" title="Uses two-factor sign-in">2FA</span> : null}</td>
          <td className="row" style={{ gap: 4 }}><button className="btn small ghost" onClick={() => setEdit(u)}>Edit</button>
            <button className="btn small ghost" onClick={() => run(() => post(`/users/${u.id}/reset-token`)).then((r: any) => r && setToken(r.token))}>Reset password</button>
            {u.mfa_enabled && <button className="btn small ghost" onClick={() => run(() => post(`/users/${u.id}/mfa/reset`), "Two-factor sign-in turned off").then(reload)}>Reset two-factor</button>}
            {u.locked && <button className="btn small ghost" onClick={() => run(() => patch(`/users/${u.id}`, { unlock: true }), "Unlocked").then(reload)}>Unlock</button>}
            {u.id !== me?.user.id && <button className="btn small ghost" onClick={() => setDelq(u)}>Delete</button>}</td></tr>)}
      </tbody></table></div>
      {edit && <UserModal u={edit} sites={sites || []} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); }} />}
      {token && <Modal title="One-time reset code" onClose={() => setToken(null)} footer={<button className="btn primary" onClick={() => setToken(null)}>Done</button>}>
        <p style={{ marginTop: 0 }}>Give this code to the user. They enter it on the sign-in page under "Forgot password" within 24 hours. It is shown only once.</p>
        <div className="code-box mono">{token}</div></Modal>}
      {delq && <Confirm text={`Delete ${delq.username}? Their audit history is kept.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/users/${delq.id}`), "User deleted").then(reload)} />}
    </>
  );
}

function UserModal({ u, sites, onClose, onSaved }: { u: any; sites: any[]; onClose: () => void; onSaved: () => void }) {
  const run = useAction();
  const [f, setF] = useState<any>({ ...u, password: "" });
  const save = () => run(() => u.id
    ? patch(`/users/${u.id}`, { display_name: f.display_name, email: f.email || null, role: f.role, is_active: f.is_active, all_sites: f.all_sites, site_ids: f.site_ids, ...(f.password ? { password: f.password } : {}) })
    : post("/users", { username: f.username, password: f.password, display_name: f.display_name || "", email: f.email || null, role: f.role, all_sites: f.all_sites, site_ids: f.site_ids, must_change_password: f.must_change_password }), "User saved").then((r) => r && onSaved());
  return (
    <Modal title={u.id ? `Edit ${u.username}` : "Add user"} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save} disabled={!u.id && (!f.username || f.password.length < 10)}>Save user</button></>}>
      {!u.id && <Field label="Username"><input className="input" autoFocus value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} autoComplete="off" /></Field>}
      <div className="row"><Field label="Display name"><input className="input" value={f.display_name || ""} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label="Email (optional)"><input className="input" type="email" value={f.email || ""} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field></div>
      <Field label={u.id ? "New password (leave empty to keep)" : "Password"} hint="At least 10 characters with upper and lower case letters and a number."><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
      <Field label="Role"><select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      <label className="check"><input type="checkbox" checked={f.all_sites} onChange={(e) => setF({ ...f, all_sites: e.target.checked })} />Access to all sites</label>
      {!f.all_sites && <Field label="Sites"><div className="check-list">{sites.map((s) => <label key={s.id} className="check"><input type="checkbox" checked={f.site_ids.includes(s.id)} onChange={(e) => setF({ ...f, site_ids: e.target.checked ? [...f.site_ids, s.id] : f.site_ids.filter((x: number) => x !== s.id) })} />{s.name}</label>)}</div></Field>}
      {u.id ? <label className="check"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />Can sign in</label>
        : <label className="check"><input type="checkbox" checked={f.must_change_password} onChange={(e) => setF({ ...f, must_change_password: e.target.checked })} />Ask for a new password at first sign-in</label>}
    </Modal>
  );
}
