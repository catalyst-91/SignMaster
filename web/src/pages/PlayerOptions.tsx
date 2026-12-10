// Per-player playback options stored in player.options: fallback content, screensaver, audio output,
// touch behaviour, wayfinding position and video wall tile. Also the health summary.
import { useEffect, useState } from "react";
import { patch, useApi } from "../api";
import { useAuth } from "../auth";
import { Field, useAction } from "../ui";
import { useFeatures } from "../features";

export type ContentRef = { type: "playlist" | "layout" | "media"; id: number } | null;

/** Pick a playlist, a Studio layout or a single media file. */
export function ContentPicker({ value, onChange, allowNone = "Nothing (show the screensaver)" }: { value: ContentRef; onChange: (v: ContentRef) => void; allowNone?: string }) {
  const { data: playlists } = useApi<any[]>("/playlists");
  const { data: layouts } = useApi<any[]>("/layouts");
  const { data: media } = useApi<any[]>("/media");
  const type = value?.type || "";
  const opts = type === "playlist" ? playlists : type === "layout" ? layouts : type === "media" ? (media || []).filter((m) => m.status === "ready") : [];
  return (
    <div className="row" style={{ flexWrap: "nowrap" }}>
      <select className="input" style={{ width: type ? 170 : 300, flex: "none" }} value={type} aria-label="Content type"
        onChange={(e) => onChange(e.target.value ? { type: e.target.value as any, id: 0 } : null)}>
        <option value="">{allowNone}</option><option value="playlist">Playlist</option><option value="layout">Studio design</option><option value="media">Single file</option>
      </select>
      {type && <select className="input" value={value?.id || ""} aria-label="Content" onChange={(e) => onChange({ type: type as any, id: Number(e.target.value) })}>
        <option value="">Choose…</option>{(opts || []).map((o: any) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>}
    </div>
  );
}

const SCREENSAVERS: [string, string, string][] = [
  ["clock", "Clock", "Large time and date"],
  ["clock_wallpaper", "Clock on wallpaper", "Time over your own images"],
  ["wallpaper", "Wallpaper", "Rotating images or video"],
  ["quotes", "Quotes", "Rotating motivational quotes"],
  ["off", "Black screen", "Nothing at all"],
];
const AUDIO: [string, string][] = [["auto", "Device default"], ["hdmi", "HDMI"], ["analog", "Audio jack (3.5 mm)"], ["spdif", "Optical (S/PDIF)"], ["usb", "USB audio"], ["none", "Muted"]];

function useOptions(p: any, onSaved: () => void) {
  const run = useAction();
  const { can } = useAuth();
  const [o, setO] = useState<any>(p.options || {});
  useEffect(() => setO(p.options || {}), [p]);
  const setIn = (sec: string, k: string, v: any) => setO((x: any) => ({ ...x, [sec]: { ...(x[sec] || {}), [k]: v } }));
  const save = (extra: any = {}) => run(() => patch(`/players/${p.id}`, { options: o, ...extra }), "Player saved").then(onSaved);
  return { o, setO, setIn, save, ro: !can("players.manage") };
}

export function PlaybackTab({ p, onSaved }: { p: any; onSaved: () => void }) {
  const { o, setO, setIn, save, ro } = useOptions(p, onSaved);
  const features = useFeatures();
  const { data: media } = useApi<any[]>("/media");
  const ss = o.screensaver || {};
  const images = (media || []).filter((m) => (m.kind === "image" || m.kind === "video") && m.status === "ready");
  const fallback: ContentRef = o.fallback || (p.default_playlist_id ? { type: "playlist", id: p.default_playlist_id } : null);
  const caps = p.capabilities || {};
  const applied = p.status?.audio;
  return (
    <fieldset disabled={ro} style={{ border: 0, padding: 0, margin: 0 }}>
      <h3 style={{ marginBottom: 6 }}>When nothing is scheduled</h3>
      <p className="muted small" style={{ marginTop: 0 }}>Schedules always win. Fallback content fills every gap; the screensaver shows only when there is no fallback either.</p>
      <Field label="Fallback content"><ContentPicker value={fallback} onChange={(v) => setO((x: any) => ({ ...x, fallback: v }))} /></Field>
      <Field label="Screensaver">
        <div className="preset-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))" }}>
          {SCREENSAVERS.map(([k, l, d]) => <button type="button" key={k} className="preset" aria-pressed={(ss.mode || "clock") === k}
            style={(ss.mode || "clock") === k ? { borderColor: "var(--accent)", boxShadow: "0 0 0 1px var(--accent)" } : undefined}
            onClick={() => setIn("screensaver", "mode", k)}><b>{l}</b><span>{d}</span></button>)}
        </div>
      </Field>
      {(ss.mode === "wallpaper" || ss.mode === "clock_wallpaper") && <Field label="Wallpaper images" hint="Pick one or more; they rotate.">
        <div className="check-list cols">{images.map((m) => <label key={m.id} className="check"><input type="checkbox" checked={(ss.media_ids || []).includes(m.id)}
          onChange={(e) => setIn("screensaver", "media_ids", e.target.checked ? [...(ss.media_ids || []), m.id] : (ss.media_ids || []).filter((x: number) => x !== m.id))} />{m.name}</label>)}
          {!images.length && <span className="muted">Upload images in the media library first.</span>}</div></Field>}
      {ss.mode && ss.mode !== "clock" && ss.mode !== "off" && <Field label="Change every (seconds)"><input className="input" type="number" min={10} style={{ maxWidth: 140 }} value={ss.rotate_s || 30} onChange={(e) => setIn("screensaver", "rotate_s", Number(e.target.value))} /></Field>}
      <label className="check" style={{ marginBottom: 18 }}><input type="checkbox" checked={!!ss.show_name} onChange={(e) => setIn("screensaver", "show_name", e.target.checked)} />Show the player name on the screensaver</label>

      <h3 style={{ margin: "8px 0 6px" }}>Sound</h3>
      <Field label="Audio output" hint={caps.audio_output_control === "native" ? "This player can switch outputs directly." : caps.audio_output_control === "sink" ? "Chosen by device name in the player's browser engine; set the default output in the operating system if it is not found." : "This player cannot switch outputs; set the output on the device itself."}>
        <select className="input" style={{ maxWidth: 260 }} value={o.audio?.output || "auto"} onChange={(e) => setIn("audio", "output", e.target.value)}>{AUDIO.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </Field>
      {applied && <p className="muted small" style={{ marginTop: -6 }}>Last report: requested {applied.requested}, applied {applied.applied}{applied.method !== "none" ? ` (${applied.method})` : ""}.</p>}

      {(features.on("languages") || features.on("reliability") || features.on("controls")) && <h3 style={{ margin: "14px 0 6px" }}>More</h3>}
      {features.on("controls") && <div className="subpanel" style={{ marginBottom: 8 }}>
        <label className="check"><input type="checkbox" checked={o.controls?.gestures !== false} onChange={(e) => setO((x: any) => ({ ...x, controls: { ...x.controls, gestures: e.target.checked } }))} />
          Swipes: left for next, right for back, up to call staff</label>
        <label className="check"><input type="checkbox" checked={!!o.controls?.voice} onChange={(e) => setO((x: any) => ({ ...x, controls: { ...x.controls, voice: e.target.checked } }))} />
          Voice: "next", "back", "start over" and "help" (needs a microphone and a player with speech recognition)</label>
        {o.controls?.voice && <Field label="Spoken language" hint="A code such as en-AU, en-GB or fr-FR."><input className="input" style={{ maxWidth: 140 }} value={o.controls?.lang || ""} placeholder="en-AU"
          onChange={(e) => setO((x: any) => ({ ...x, controls: { ...x.controls, lang: e.target.value.trim() || undefined } }))} /></Field>}
      </div>}
      {features.on("languages") && <Field label="Language" hint="Layout text that has a translation in this language is shown in it; other text stays as written. Use a language code such as en, fr or zh.">
        <input className="input" style={{ maxWidth: 140 }} value={o.language || ""} onChange={(e) => setO((x: any) => ({ ...x, language: e.target.value.trim().toLowerCase() || undefined }))} /></Field>}
      {features.on("reliability") && <label className="check"><input type="checkbox" checked={!!o.spare} onChange={(e) => setO((x: any) => ({ ...x, spare: e.target.checked }))} />
        This is a spare: it takes over from a screen at its site that goes offline</label>}

      <h3 style={{ margin: "14px 0 6px" }}>Touch screen</h3>
      <label className="check"><input type="checkbox" checked={!!o.touch?.enabled} onChange={(e) => setIn("touch", "enabled", e.target.checked)} />This screen is touch enabled</label>
      <Field label="Return to the schedule after (seconds without a touch)"><input className="input" type="number" min={5} style={{ maxWidth: 140 }} value={o.touch?.idle_return_s || 30} onChange={(e) => setIn("touch", "idle_return_s", Number(e.target.value))} /></Field>
      {!ro && <button className="btn primary" onClick={() => save(o.fallback?.type === "playlist" ? { default_playlist_id: o.fallback.id } : o.fallback === null ? { default_playlist_id: null } : {})}>Save playback settings</button>}
    </fieldset>
  );
}

export function WallTab({ p, onSaved }: { p: any; onSaved: () => void }) {
  const run = useAction();
  const { can } = useAuth();
  const [w, setW] = useState<any>({ mode: "multi_player", rows: 2, cols: 2, row: 0, col: 0, bezel_h_px: 0, bezel_v_px: 0, ...(p.wall || {}) });
  const set = (k: string, v: any) => setW((x: any) => ({ ...x, [k]: v }));
  const rows = Math.max(1, Number(w.rows) || 1), cols = Math.max(1, Number(w.cols) || 1);
  return (
    <fieldset disabled={!can("players.manage")} style={{ border: 0, padding: 0, margin: 0 }}>
      <label className="check" style={{ marginBottom: 12 }}><input type="checkbox" checked={!!w.enabled} onChange={(e) => set("enabled", e.target.checked)} />This player is part of a video wall</label>
      {w.enabled && <>
        <Field label="How the wall is driven"><div className="seg-ctl full">
          <button className={w.mode !== "single_player" ? "on" : ""} onClick={() => set("mode", "multi_player")}>One player per screen</button>
          <button className={w.mode === "single_player" ? "on" : ""} onClick={() => set("mode", "single_player")}>One player, several outputs</button></div></Field>
        {w.mode === "single_player"
          ? <p className="muted small">Set the device's outputs to one extended desktop (for example a 3840×1080 canvas across two screens) and enter that size as the resolution override in Settings. The player then spans the content across every output. Bezel compensation is not applied in this mode.</p>
          : <p className="muted small">Each screen shows its own part of the content. Put all players of the wall in the same sync group so they change content together.</p>}
        <div className="row">
          <Field label="Rows"><input className="input" type="number" min={1} max={10} value={w.rows} onChange={(e) => set("rows", Number(e.target.value))} /></Field>
          <Field label="Columns"><input className="input" type="number" min={1} max={10} value={w.cols} onChange={(e) => set("cols", Number(e.target.value))} /></Field>
          {w.mode !== "single_player" && <>
            <Field label="Bezel gap across (px)" hint="Hidden pixels between screens."><input className="input" type="number" min={0} value={w.bezel_h_px} onChange={(e) => set("bezel_h_px", Number(e.target.value))} /></Field>
            <Field label="Bezel gap down (px)"><input className="input" type="number" min={0} value={w.bezel_v_px} onChange={(e) => set("bezel_v_px", Number(e.target.value))} /></Field></>}
        </div>
        {w.mode !== "single_player" && <Field label="Which screen is this? Click its position.">
          <div className="wall-grid" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
            {Array.from({ length: rows * cols }, (_, i) => { const r = Math.floor(i / cols), c = i % cols; const on = r === w.row && c === w.col;
              return <button type="button" key={i} className={on ? "on" : ""} aria-pressed={on} onClick={() => setW((x: any) => ({ ...x, row: r, col: c }))}>{on ? "This screen" : `Row ${r + 1}, col ${c + 1}`}</button>; })}
          </div></Field>}
      </>}
      <button className="btn primary" onClick={() => run(() => patch(`/players/${p.id}`, { wall: w }), "Video wall saved").then(onSaved)}>Save video wall</button>
    </fieldset>
  );
}

const COMPASS: [number, string][] = [[0, "North"], [45, "North-east"], [90, "East"], [135, "South-east"], [180, "South"], [225, "South-west"], [270, "West"], [315, "North-west"]];
export function WayfindingTab({ p, onSaved }: { p: any; onSaved: () => void }) {
  const { o, setIn, save, ro } = useOptions(p, onSaved);
  const { data: sites } = useApi<any[]>("/sites");
  const wf = o.wayfinding || {};
  const site = sites?.find((s) => s.id === p.site_id);
  const dests: any[] = site?.options?.wayfinding?.destinations || [];
  const facing = Number(wf.facing_deg ?? 180);
  return (
    <fieldset disabled={ro} style={{ border: 0, padding: 0, margin: 0 }}>
      <label className="check" style={{ marginBottom: 10 }}><input type="checkbox" checked={!!wf.enabled} onChange={(e) => setIn("wayfinding", "enabled", e.target.checked)} />Show directions on this screen</label>
      {!site && <div className="banner warn">Assign this player to a site first. Destinations are set up once per site under Sites and groups.</div>}
      {site && !dests.length && <div className="banner warn">{site.name} has no destinations yet. Add them under Sites and groups → Wayfinding.</div>}
      {wf.enabled && <>
        <Field label="Which way does the front of the screen face?" hint="Stand in front of the screen and look at it: the screen faces you, so this is the direction behind you.">
          <div className="compass">{COMPASS.map(([d, l]) => <button type="button" key={d} className={facing === d ? "on" : ""} onClick={() => setIn("wayfinding", "facing_deg", d)}>{l}</button>)}</div>
        </Field>
        <div className="row">
          <Field label="Position across the site plan (metres east)"><input className="input" type="number" value={wf.x ?? ""} onChange={(e) => setIn("wayfinding", "x", e.target.value === "" ? null : Number(e.target.value))} /></Field>
          <Field label="Position up the site plan (metres north)"><input className="input" type="number" value={wf.y ?? ""} onChange={(e) => setIn("wayfinding", "y", e.target.value === "" ? null : Number(e.target.value))} /></Field>
          <Field label="Floor / level"><input className="input" value={wf.floor ?? ""} onChange={(e) => setIn("wayfinding", "floor", e.target.value || null)} /></Field>
        </div>
        <Field label="'You are here' label"><input className="input" placeholder="Main entrance" value={wf.label || ""} onChange={(e) => setIn("wayfinding", "label", e.target.value)} /></Field>
        {dests.length > 0 && <Field label="Override an arrow" hint="Use when the walking route turns, for example a corridor that starts to the left.">
          <div className="check-list" style={{ maxHeight: 220 }}>{dests.map((d) => <label key={d.name} className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}><span>{d.name}</span>
            <select className="input" style={{ maxWidth: 170 }} value={wf.overrides?.[d.name] ?? ""} onChange={(e) => setIn("wayfinding", "overrides", { ...(wf.overrides || {}), [d.name]: e.target.value === "" ? undefined : Number(e.target.value) })}>
              <option value="">Automatic</option>{[[0, "Ahead"], [45, "Ahead right"], [90, "Right"], [135, "Behind right"], [180, "Behind"], [225, "Behind left"], [270, "Left"], [315, "Ahead left"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>)}</div></Field>}
      </>}
      {!ro && <button className="btn primary" onClick={() => save()}>Save directions</button>}
    </fieldset>
  );
}

export function HealthBadge({ p }: { p: any }) {
  const st = p.status || {};
  const issues: any[] = st.health_issues || [];
  if (!p.online) return null;
  if (!issues.length) return <span className="health healthy">Healthy</span>;
  return <span className={`health ${st.health_state}`} title={issues.map((i) => i.message).join("\n")}>● {issues.length === 1 ? issues[0].kind.replace(/_/g, " ") : `${issues.length} issues`}</span>;
}

export function HealthIssues({ p }: { p: any }) {
  const issues: any[] = p.status?.health_issues || [];
  if (!issues.length) return null;
  return <div className={`banner ${issues.some((i) => i.severity === "error") ? "fault" : "warn"}`}>{issues.map((i) => <div key={i.kind}>{i.message}</div>)}</div>;
}
