import { useCallback, useEffect, useState } from "react";
import { get, post, useEvents } from "./api";

export type CastStatus = {
  player_id: string; name: string; enabled: boolean; code: string | null; until: string | null; show_code: boolean; airplay: boolean;
  join_path: string; online: boolean; guest: { name: string; seconds: number } | null; airplay_available: boolean;
};

const DURATIONS: [number, string][] = [[30, "30 min"], [60, "1 hour"], [120, "2 hours"], [480, "All day"], [0, "Until I turn it off"]];

export const joinUrl = (c: CastStatus) => `${location.origin}${c.join_path}${c.code ? `?code=${c.code}` : ""}`;
export const spaced = (code: string) => `${code.slice(0, 3)} ${code.slice(3)}`;
const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

/** Turn guest screen sharing on or off for one screen. Used in the phone view and the Players page. */
export default function CastPanel({ playerId, canControl, onChange, compact }: { playerId: string; canControl: boolean; onChange?: (s: CastStatus) => void; compact?: boolean }) {
  const [s, setS] = useState<CastStatus | null>(null);
  const [mins, setMins] = useState(60);
  const [showCode, setShowCode] = useState(true);
  const [airplay, setAirplay] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  const load = useCallback(() => get<CastStatus>(`/players/${playerId}/cast`).then((x) => { setS(x); if (x.enabled) { setShowCode(x.show_code); setAirplay(x.airplay); } }).catch((e) => setErr(e.message)), [playerId]);
  useEffect(() => { load(); }, [load]);
  useEvents((e: any) => { if (e?.type === "event" && String(e.event).startsWith("cast") && (!e.data?.player_id || e.data.player_id === playerId)) load(); }, [load, playerId]);

  const set = async (body: any) => {
    setBusy(true); setErr("");
    try { const x = await post<CastStatus>(`/players/${playerId}/cast`, body); setS(x); onChange?.(x); }
    catch (e: any) { setErr(e.message || String(e)); } finally { setBusy(false); }
  };
  const copy = async () => { if (!s) return; try { await navigator.clipboard.writeText(joinUrl(s)); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* ignore */ } };

  if (!s) return <p className="muted">{err || "Loading…"}</p>;
  const airplayRow = s.airplay_available && <label className="cast-check"><input type="checkbox" checked={airplay} disabled={!canControl || busy}
    onChange={(e) => { setAirplay(e.target.checked); if (s.enabled) void set({ enabled: true, minutes: 0, keep_until: true, show_code: showCode, airplay: e.target.checked }); }} />
    Also allow AirPlay from iPhones, iPads and Macs</label>;

  if (!s.enabled) return <div className={`cast-panel ${compact ? "compact" : ""}`}>
    <p className="muted">Lets a visitor on the same Wi-Fi show their laptop on this screen. Their screen covers the content until they stop.</p>
    {canControl ? <>
      <div className="cast-field">For how long<div className="cast-chips" role="group" aria-label="For how long">
        {DURATIONS.map(([m, l]) => <button key={m} type="button" className={mins === m ? "on" : ""} aria-pressed={mins === m} onClick={() => setMins(m)}>{l}</button>)}</div></div>
      <label className="cast-check"><input type="checkbox" checked={showCode} onChange={(e) => setShowCode(e.target.checked)} /> Show the code and a QR code in the corner of the screen</label>
      {airplayRow}
      {!s.online && <p className="cast-warn">This screen is offline. Guests can't share until it's back.</p>}
      <button className="btn primary" disabled={busy} onClick={() => set({ enabled: true, minutes: mins, show_code: showCode, airplay })}>Turn on screen sharing</button>
    </> : <p className="muted">Ask someone who can control screens to turn this on.</p>}
    {err && <p className="cast-warn" role="alert">{err}</p>}
  </div>;

  return <div className={`cast-panel on ${compact ? "compact" : ""}`}>
    <div className="cast-state">
      <span className={`cast-dot ${s.guest ? "live" : ""}`} aria-hidden />
      <b>{s.guest ? `${s.guest.name} is sharing now` : "Ready for a guest"}</b>
      <span className="muted">{s.until ? `until ${time(s.until)}` : "until you turn it off"}</span>
    </div>
    <div className="cast-code-row">
      <img className="cast-qr" src={`/api/v1/tools/qr.svg?data=${encodeURIComponent(joinUrl(s))}`} alt="" onError={(e) => { (e.target as HTMLImageElement).style.display = "none"; }} />
      <div>
        <span className="muted">Code</span>
        <div className="cast-code">{s.code && spaced(s.code)}</div>
        <span className="cast-url">{joinUrl(s).replace(/^https?:\/\//, "")}</span>
        <button className="btn small" type="button" onClick={copy}>{copied ? "Copied" : "Copy link"}</button>
      </div>
    </div>
    {location.protocol !== "https:" && location.hostname !== "localhost" && <p className="cast-warn">Browsers only allow screen sharing from an https address. Open the dashboard over https, or give guests the https link.</p>}
    {canControl && <>
      <label className="cast-check"><input type="checkbox" checked={showCode} disabled={busy}
        onChange={(e) => { setShowCode(e.target.checked); void set({ enabled: true, minutes: 0, keep_until: true, show_code: e.target.checked, airplay }); }} /> Show the code on the screen</label>
      {airplayRow}
      <div className="cast-btns">
        <button className="btn" disabled={busy} onClick={() => set({ enabled: true, minutes: 0, keep_until: true, show_code: showCode, airplay, new_code: true })}>{s.guest ? "Stop this guest and change the code" : "Change the code"}</button>
        <button className="btn danger" disabled={busy} onClick={() => set({ enabled: false })}>Turn off sharing</button>
      </div>
    </>}
    {err && <p className="cast-warn" role="alert">{err}</p>}
  </div>;
}
