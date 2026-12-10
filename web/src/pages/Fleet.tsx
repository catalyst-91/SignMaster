import { useEffect, useState } from "react";
import { del, patch, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Field, useAction } from "../ui";

export const ORIENTATION_LABELS: [string, string][] = [
  ["landscape", "Landscape (normal)"],
  ["portrait", "Portrait (turned right, 90°)"],
  ["landscape_flipped", "Landscape, upside down (180°)"],
  ["portrait_flipped", "Portrait (turned left, 270°)"],
];
const FITS: [string, string][] = [["fit", "Fit: whole picture, bars if needed"], ["fill", "Fill: no bars, edges cropped"], ["stretch", "Stretch to the screen"], ["custom", "Custom: scale and move"]];
const ENVS: [string, string][] = [["local", "On site"], ["cloud", "Cloud"], ["staging", "Testing"]];

const EMPTY = { name: "", primary_url: "", secondary_url: "", environment: "local", site_id: null as number | null, is_default: false, notes: "" };

/** Settings > Server profiles: the addresses players use, with a standby to fail over to. */
export function ServerProfiles({ canEdit }: { canEdit: boolean }) {
  const { data: list, reload } = useApi<any[]>("/system/server-profiles");
  const { data: sites } = useApi<any[]>("/sites");
  const run = useAction();
  const [edit, setEdit] = useState<any>(null);
  const [gone, setGone] = useState<any>(null);
  const save = () => run(() => {
    const body = { ...edit, secondary_url: edit.secondary_url || null, notes: edit.notes || null };
    delete body.id;
    return edit.id ? put(`/system/server-profiles/${edit.id}`, body) : post("/system/server-profiles", body);
  }, "Server profile saved").then((r) => { if (r) { setEdit(null); reload(); } });
  return (
    <section className="panel">
      <div className="panel-head"><h2>Server profiles</h2>{canEdit && !edit && <button className="btn" onClick={() => setEdit({ ...EMPTY })}>Add profile</button>}</div>
      <p className="muted" style={{ marginTop: 0 }}>Players use the primary address and switch to the secondary by themselves when the primary can't be reached, then return when it's back. Both addresses must reach the same SIGNMASTER data: a standby restored from backup, a replica, or this server under another name. Moving players to new hosting, including a cloud server, is a change here; nothing is reinstalled.</p>
      {!list?.length && !edit && <p className="muted">No profiles yet. Players keep the address they were set up with.</p>}
      {!!list?.length && (
        <table className="table"><thead><tr><th>Name</th><th>Primary</th><th>Secondary</th><th>Used by</th><th /></tr></thead><tbody>
          {list.map((p) => (
            <tr key={p.id}>
              <td>{p.name} <span className="muted small">{ENVS.find((e) => e[0] === p.environment)?.[1]}</span></td>
              <td className="mono small">{p.primary_url}</td>
              <td className="mono small">{p.secondary_url || <span className="muted">None</span>}</td>
              <td>{p.is_default ? "All players by default" : p.site_id ? sites?.find((s) => s.id === p.site_id)?.name || "A site" : "Players that choose it"}</td>
              <td>{canEdit && <span className="row" style={{ gap: 6 }}><button className="btn small" onClick={() => setEdit({ ...p, secondary_url: p.secondary_url || "", notes: p.notes || "" })}>Edit</button><button className="btn small" onClick={() => setGone(p)}>Delete</button></span>}</td>
            </tr>
          ))}
        </tbody></table>
      )}
      {edit && (
        <div className="subpanel">
          <Field label="Name"><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="Head office pair" /></Field>
          <div className="row">
            <Field label="Primary address"><input className="input" value={edit.primary_url} onChange={(e) => setEdit({ ...edit, primary_url: e.target.value })} placeholder="http://10.0.0.5:8080" /></Field>
            <Field label="Secondary address" hint="Optional standby."><input className="input" value={edit.secondary_url} onChange={(e) => setEdit({ ...edit, secondary_url: e.target.value })} placeholder="http://10.0.0.6:8080" /></Field>
          </div>
          <div className="row">
            <Field label="Where it runs"><select className="input" value={edit.environment} onChange={(e) => setEdit({ ...edit, environment: e.target.value })}>{ENVS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
            <Field label="For players at" hint="Players at this site use it unless they choose another."><select className="input" value={edit.site_id ?? ""} onChange={(e) => setEdit({ ...edit, site_id: e.target.value ? Number(e.target.value) : null })}><option value="">No particular site</option>{sites?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          </div>
          <label className="check"><input type="checkbox" checked={edit.is_default} onChange={(e) => setEdit({ ...edit, is_default: e.target.checked })} />Use for every player that has no other profile</label>
          <Field label="Notes"><textarea className="input" value={edit.notes} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} /></Field>
          <div className="row"><button className="btn primary" disabled={!edit.name || !edit.primary_url} onClick={save}>Save profile</button><button className="btn" onClick={() => setEdit(null)}>Cancel</button></div>
        </div>
      )}
      {gone && <Confirm text={`Delete the profile "${gone.name}"? Players using it move to their site's profile or the default.`} onClose={() => setGone(null)}
        onYes={() => run(() => del(`/system/server-profiles/${gone.id}`), "Profile deleted").then(() => { setGone(null); reload(); })} />}
    </section>
  );
}

/** Player drawer > Screen setup: what's set on the screen itself, lock, PIN, push, server, startup. */
export function ScreenSetupTab({ p, onSaved }: { p: any; onSaved: () => void }) {
  const { can } = useAuth();
  const run = useAction();
  const { data: loc, reload } = useApi<any>(`/players/${p.id}/local`);
  const { data: profiles } = useApi<any[]>("/system/server-profiles");
  const [push, setPush] = useState<any>({});
  const [pin, setPin] = useState("");
  useEffect(() => { if (loc?.reported) setPush({ ...loc.reported }); }, [loc?.reported ? JSON.stringify(loc.reported) : ""]);
  const manage = can("players.manage");
  if (!loc) return null;
  const rep = loc.reported || {};
  const opt = p.options || {};
  const setOpt = (k: string, v: any) => run(() => patch(`/players/${p.id}`, { options: { ...opt, [k]: v } }), "Player saved").then(onSaved);
  const putLocal = (body: any, msg: string) => run(() => put(`/players/${p.id}/local`, body), msg).then(() => { reload(); setPin(""); });
  const describe = (v: any) => {
    if (!v || !Object.keys(v).length) return "Nothing set on the screen; it follows the dashboard.";
    const parts = [];
    if (v.orientation) parts.push(ORIENTATION_LABELS.find((o) => o[0] === v.orientation)?.[1]);
    if (v.fit) parts.push(FITS.find((f) => f[0] === v.fit)?.[1].split(":")[0] + (v.fit === "custom" && v.custom ? ` ×${v.custom.scale}, ${v.custom.x}% right, ${v.custom.y}% down` : ""));
    if (v.safe && Object.values(v.safe).some(Boolean)) parts.push(`safe area ${["top", "right", "bottom", "left"].map((k) => `${v.safe[k] || 0}%`).join(" / ")}`);
    if (v.text_scale && v.text_scale !== 1) parts.push(`text ×${v.text_scale}`);
    if (v.resolution) parts.push(v.resolution);
    return parts.join(", ");
  };
  const differs = rep.orientation && rep.orientation !== p.orientation;
  return (
    <fieldset disabled={!manage} style={{ border: 0, padding: 0, margin: 0 }}>
      <p className="muted" style={{ marginTop: 0 }}>Installers can turn, size and inset the picture on the screen itself: Ctrl+Alt+S on a keyboard, or five quick taps in a corner, then the PIN. Emergency messages always show, whatever is set here.</p>
      <table className="table"><tbody>
        <tr><td className="muted" style={{ width: 200 }}>Set on the screen</td><td>{describe(rep)}{differs && <span className="badge warn" style={{ marginLeft: 8 }}>Differs from the dashboard's orientation</span>}</td></tr>
        <tr><td className="muted">Server in use</td><td className="mono small">{loc.server_url || "Not reported yet"}</td></tr>
        <tr><td className="muted">Starts with the computer</td><td>{loc.autostart ? (loc.autostart.applied === true ? "Yes" : loc.autostart.applied === false ? "No" : `Unknown${loc.autostart.error ? `: ${loc.autostart.error}` : ""}`) : "This player can't report it (browser and TV players start with the device's own settings)"}</td></tr>
      </tbody></table>

      <h3>Lock and PIN</h3>
      <label className="check"><input type="checkbox" role="switch" checked={loc.locked} onChange={(e) => putLocal({ locked: e.target.checked }, e.target.checked ? "On-screen changes locked" : "On-screen changes allowed")} />Lock on-screen changes</label>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <Field label="Setup PIN" hint={loc.custom_pin ? "A custom PIN is set." : `Now: the ${loc.default_pin_hint} (${p.id.slice(-4).toUpperCase()}).`}><input className="input" inputMode="numeric" pattern="\d{4,8}" placeholder="4 to 8 digits" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 8))} /></Field>
        <button className="btn" disabled={pin.length < 4} onClick={() => putLocal({ pin }, "PIN changed")}>Set PIN</button>
        {loc.custom_pin && <button className="btn" onClick={() => putLocal({ reset_pin: true }, "PIN reset")}>Use the default PIN</button>}
      </div>

      <h3>Change it from here</h3>
      <p className="muted small" style={{ marginTop: 0 }}>Sent to the screen within seconds and applied once, locked or not. The installer can still adjust it afterwards unless the screen is locked.</p>
      <div className="row">
        <Field label="Orientation"><select className="input" value={push.orientation || ""} onChange={(e) => setPush({ ...push, orientation: e.target.value || undefined })}><option value="">Leave as it is</option>{ORIENTATION_LABELS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Sizing"><select className="input" value={push.fit || ""} onChange={(e) => setPush({ ...push, fit: e.target.value || undefined })}><option value="">Leave as it is</option>{FITS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
      </div>
      {push.fit === "custom" && <div className="row">
        {(["scale", "x", "y"] as const).map((k) => <Field key={k} label={{ scale: "Scale", x: "Move right %", y: "Move down %" }[k]}><input className="input" type="number" step={k === "scale" ? 0.01 : 0.5} value={push.custom?.[k] ?? (k === "scale" ? 1 : 0)} onChange={(e) => setPush({ ...push, custom: { x: 0, y: 0, scale: 1, ...push.custom, [k]: Number(e.target.value) } })} /></Field>)}
      </div>}
      <div className="row">
        {(["top", "right", "bottom", "left"] as const).map((k) => <Field key={k} label={`Safe area ${k} %`}><input className="input" type="number" min={0} max={25} step={0.5} value={push.safe?.[k] ?? 0} onChange={(e) => setPush({ ...push, safe: { top: 0, right: 0, bottom: 0, left: 0, ...push.safe, [k]: Number(e.target.value) } })} /></Field>)}
      </div>
      <div className="row">
        <Field label="Text size"><input className="input" type="number" min={0.5} max={3} step={0.05} value={push.text_scale ?? 1} onChange={(e) => setPush({ ...push, text_scale: Number(e.target.value) })} /></Field>
        <Field label="Resolution" hint="Empty: the screen's own."><input className="input" placeholder="1920x1080" value={push.resolution ?? ""} onChange={(e) => setPush({ ...push, resolution: e.target.value })} /></Field>
      </div>
      <button className="btn primary" onClick={() => { const { server_profile, autostart, ...s } = push; return putLocal({ push: s }, "Sent to the screen"); }}>Send to the screen</button>

      <h3>Server and startup</h3>
      <div className="row">
        <Field label="Server profile" hint="Default: the site's profile, else the default profile."><select className="input" value={opt.server_profile_id ?? ""} onChange={(e) => setOpt("server_profile_id", e.target.value ? Number(e.target.value) : null)}>
          <option value="">Default</option>{profiles?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
      </div>
      <label className="check"><input type="checkbox" checked={opt.autostart !== false} onChange={(e) => setOpt("autostart", e.target.checked)} />Start the player when the computer starts (Windows, macOS and Linux players)</label>
    </fieldset>
  );
}
