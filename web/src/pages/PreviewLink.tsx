import { useEffect, useMemo, useRef, useState } from "react";
import { renderLayout } from "../../../player/src/renderer";
import "../../../player/src/renderer.css";

type Data = { layout: any; layouts: Record<string, any>; playlists: Record<string, any>; media: Record<string, any>;
  datasources: Record<string, any>; data: Record<string, any>; timezone: string; expires_at: string; feedback: any[] };

/** Public page for a preview link: plays one layout and takes a thumbs up or a request for changes. No sign-in. */
export default function PreviewLink({ token }: { token: string }) {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [n, setN] = useState(0);
  const stage = useRef<HTMLDivElement>(null);
  const [name, setName] = useState(() => localStorage.getItem("sm-preview-name") || "");
  const [comment, setComment] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    document.title = "Preview";
    fetch(`/api/v1/preview/${encodeURIComponent(token)}`).then(async (r) => {
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || "This preview couldn't be opened.");
      setD(j); document.title = `Preview: ${j.layout.name}`;
    }).catch((e) => setErr(e.message));
  }, [token]);

  const ctx = useMemo(() => d && ({
    manifest: () => ({ protocol: 1, version: "preview", generated_at: "", total_bytes: 0, player: {} as any, schedules: [], holidays: [],
      playlists: d.playlists, layouts: d.layouts, media: d.media, datasources: d.datasources, warnings: [] }) as any,
    blobUrl: (id: number) => d.media[String(id)]?.url ?? null,
    datasource: (id: number) => d.data[String(id)] ?? null,
    now: () => Date.now(), timezone: () => d.timezone, volume: () => 0, log: () => undefined,
  }), [d]);

  useEffect(() => {
    if (!d || !ctx || !stage.current) return;
    const slide = renderLayout(ctx as any, d.layout);
    stage.current.innerHTML = ""; stage.current.appendChild(slide.el);
    const t = setInterval(() => slide.tick?.(Date.now()), 250);
    const loop = setTimeout(() => setN((x) => x + 1), Math.max(d.layout.duration_ms || 10000, 3000));
    return () => { clearInterval(t); clearTimeout(loop); slide.dispose(); };
  }, [d, ctx, n]);

  const send = async (verdict: "approve" | "changes") => {
    if (!name.trim()) { setSent("Add your name first, so they know who it's from."); return; }
    setBusy(true);
    try {
      const r = await fetch(`/api/v1/preview/${encodeURIComponent(token)}/feedback`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ verdict, name: name.trim(), comment }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That didn't send. Try again.");
      localStorage.setItem("sm-preview-name", name.trim());
      setD((x) => x && { ...x, feedback: j.feedback }); setComment("");
      setSent(verdict === "approve" ? "Thanks. They've been told it looks good." : "Thanks. Your comments have been sent.");
    } catch (e: any) { setSent(e.message); } finally { setBusy(false); }
  };

  if (err) return <div className="pv-page"><div className="pv-msg"><h1>Preview unavailable</h1><p>{err}</p></div></div>;
  if (!d) return <div className="pv-page"><div className="pv-msg"><p>Loading preview…</p></div></div>;
  const ratio = `${d.layout.width} / ${d.layout.height}`;
  return (
    <div className="pv-page">
      <header className="pv-head">
        <div><h1>{d.layout.name}</h1><p>A preview of a screen design. It plays as it would on the screen. This link works until {new Date(d.expires_at).toLocaleDateString(undefined, { day: "numeric", month: "long" })}.</p></div>
        <button className="pv-btn" onClick={() => setN((x) => x + 1)}>Play again</button>
      </header>
      <div className="pv-frame" style={{ aspectRatio: ratio, maxWidth: `calc((100vh - 280px) * ${d.layout.width} / ${d.layout.height})` }}>
        <div ref={stage} className="pv-stage preview-stage" />
      </div>
      <section className="pv-feedback" aria-label="Your feedback">
        <h2>What do you think?</h2>
        <label><span>Your name</span><input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>
        <label><span>Comments (optional)</span><textarea value={comment} maxLength={1000} rows={3} onChange={(e) => setComment(e.target.value)} placeholder="For example, make the prices bigger" /></label>
        <div className="pv-actions">
          <button className="pv-btn good" disabled={busy} onClick={() => send("approve")}>Looks good</button>
          <button className="pv-btn" disabled={busy} onClick={() => send("changes")}>Needs changes</button>
        </div>
        {sent && <p role="status" className="pv-sent">{sent}</p>}
        {d.feedback.length > 0 && <ul className="pv-history">
          {d.feedback.slice().reverse().map((f, i) => <li key={i}><b>{f.name}</b> {f.verdict === "approve" ? "said it looks good" : "asked for changes"}{f.comment ? `: ${f.comment}` : ""}</li>)}
        </ul>}
      </section>
    </div>
  );
}
