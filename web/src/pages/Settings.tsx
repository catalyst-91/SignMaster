import { useEffect, useState } from "react";
import { post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Field, PageHead, useAction } from "../ui";
import { ContentPicker } from "./PlayerOptions";
import { PasskeysPanel, SecuritySettings, TwoFactorPanel } from "./TwoFactor";
import { WritingHelpSettings } from "./WritingHelpSettings";
import { AdvancedSettings } from "./Advanced";
import { ServerProfiles } from "./Fleet";
import { BuildingPanel, ReliabilityPanel } from "./Tools";
import { useFeatures } from "../features";

export default function Settings() {
  const { can, me } = useAuth();
  const run = useAction();
  const { data, reload } = useApi<any>("/settings");
  const [f, setF] = useState<any>(null);
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  useEffect(() => { if (data) setF({ ...data }); }, [data]);
  const admin = can("system.manage");
  const features = useFeatures();
  const save = () => run(() => put("/settings", { values: { server_name: f.server_name, auto_publish: f.auto_publish, require_approval: f.require_approval, default_timezone: f.default_timezone, holiday_region: f.holiday_region, idle_message: f.idle_message, storage_quota_mb: Number(f.storage_quota_mb) || 0,
    screensaver: f.screensaver, default_fallback: f.default_fallback && f.default_fallback.id ? f.default_fallback : null, health: f.health, touch_idle_return_s: Number(f.touch_idle_return_s) || 30 } }), "Settings saved").then(reload);
  const setIn = (sec: string, k: string, v: any) => setF((x: any) => ({ ...x, [sec]: { ...(x[sec] || {}), [k]: v } }));
  return (
    <>
      <PageHead title="Settings" />
      <div className="grid-2">
        {f && <section className="panel">
          <div className="panel-head"><h2>Server</h2></div>
          <fieldset disabled={!admin} style={{ border: 0, padding: 0, margin: 0 }}>
            <Field label="Server name"><input className="input" value={f.server_name} onChange={(e) => setF({ ...f, server_name: e.target.value })} /></Field>
            <div className="row">
              <Field label="Default timezone" hint="Used by players without a site or player timezone."><input className="input" value={f.default_timezone} onChange={(e) => setF({ ...f, default_timezone: e.target.value })} /></Field>
              <Field label="Public holiday region" hint="For example AU-QLD, AU-NSW, NZ, US-CA."><input className="input" value={f.holiday_region} onChange={(e) => setF({ ...f, holiday_region: e.target.value })} /></Field>
            </div>
            <Field label="Fallback content for all players" hint="Used when nothing is scheduled and neither the player nor its site has fallback content."><ContentPicker value={f.default_fallback} onChange={(v) => setF({ ...f, default_fallback: v })} /></Field>
            <Field label="Default screensaver" hint="Players can override this under Players → Playback."><select className="input" value={f.screensaver?.mode || "clock"} onChange={(e) => setIn("screensaver", "mode", e.target.value)}>
              <option value="clock">Clock</option><option value="clock_wallpaper">Clock on wallpaper</option><option value="wallpaper">Wallpaper</option><option value="quotes">Quotes</option><option value="off">Black screen</option></select></Field>
            <Field label="Screensaver text" hint="Shown under the clock on the clock screensaver."><input className="input" value={f.idle_message} onChange={(e) => setF({ ...f, idle_message: e.target.value })} /></Field>
            <Field label="Media storage limit in MB" hint="0 means no limit beyond free disk space."><input className="input" type="number" min={0} value={f.storage_quota_mb} onChange={(e) => setF({ ...f, storage_quota_mb: e.target.value })} /></Field>
            <label className="check"><input type="checkbox" checked={f.auto_publish} onChange={(e) => setF({ ...f, auto_publish: e.target.checked })} />Publish changes to players automatically</label>
            <p className="muted" style={{ margin: "2px 0 10px 26px" }}>Turn this off to review changes with preflight checks and staged rollouts on the Deployments page.</p>
            <label className="check"><input type="checkbox" checked={f.require_approval} onChange={(e) => setF({ ...f, require_approval: e.target.checked })} />Require approval before new content plays</label>
            <p className="muted" style={{ margin: "2px 0 10px 26px" }}>Media, playlists and layouts created by editors wait for an admin to approve them.</p>
            {admin && <button className="btn primary" onClick={save}>Save settings</button>}
          </fieldset>
          <h3 style={{ margin: "22px 0 4px" }}>Player health alerts</h3>
          <p className="muted small" style={{ marginTop: 0 }}>Players report storage, frame rate, memory and playback problems with every heartbeat. An alert opens when a limit below is crossed and closes itself when the problem clears.</p>
          <fieldset disabled={!admin} style={{ border: 0, padding: 0, margin: 0 }}>
            <div className="row">
              <Field label="Storage low below (% free)"><input className="input" type="number" min={1} max={50} value={f.health?.storage_low_pct ?? 10} onChange={(e) => setIn("health", "storage_low_pct", Number(e.target.value))} /></Field>
              <Field label="Struggling below (frames per second)"><input className="input" type="number" min={5} max={60} value={f.health?.fps_low ?? 20} onChange={(e) => setIn("health", "fps_low", Number(e.target.value))} /></Field>
            </div>
            <div className="row">
              <Field label="Frozen video after (seconds)"><input className="input" type="number" min={5} value={f.health?.stall_seconds ?? 30} onChange={(e) => setIn("health", "stall_seconds", Number(e.target.value))} /></Field>
              <Field label="Not playing after (seconds)"><input className="input" type="number" min={30} value={f.health?.not_playing_seconds ?? 120} onChange={(e) => setIn("health", "not_playing_seconds", Number(e.target.value))} /></Field>
            </div>
            {admin && <button className="btn" onClick={save}>Save alert limits</button>}
          </fieldset>
          <p className="muted" style={{ marginTop: 14 }}>Weather widgets use Open-Meteo. Its free service is for non-commercial use; commercial sites need an Open-Meteo subscription or another provider.</p>
        </section>}
        <section className="panel">
          <div className="panel-head"><h2>Your account</h2></div>
          <p className="muted" style={{ marginTop: 0 }}>Signed in as {me?.user.username} ({me?.user.role}).</p>
          <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password" hint="At least 10 characters with upper and lower case letters and a number."><input className="input" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <button className="btn" disabled={!pw.current_password || pw.new_password.length < 10} onClick={() => run(() => post("/auth/password", pw), "Password changed").then((r) => r && setPw({ current_password: "", new_password: "" }))}>Change password</button>
          <TwoFactorPanel />
          <PasskeysPanel />
        </section>
        {admin && data && <SecuritySettings security={data.security} onSaved={reload} />}
        {admin && <WritingHelpSettings />}
        {can("players.read") && <ServerProfiles canEdit={admin} />}
        {features.on("reliability") && can("players.read") && <ReliabilityPanel canEdit={admin} />}
        {features.on("venue_systems") && can("players.read") && <BuildingPanel canEdit={admin} />}
        {admin && <AdvancedSettings canEdit={admin} />}
      </div>
    </>
  );
}
