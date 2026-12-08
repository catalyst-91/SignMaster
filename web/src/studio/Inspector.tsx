import { useState } from "react";
import { ANIMS, BOXISH, FONTS, TEXTISH, type Doc, type El } from "./catalog";

interface Props {
  doc: Doc; meta: any; sel: El[]; write: boolean; media: any[]; playlists: any[]; datasources: any[]; presets: [string, number, number][];
  onMeta: (m: any) => void; onDoc: (fn: (d: Doc) => void) => void; onEls: (fn: (e: El) => void) => void;
  actions: { remove: () => void; duplicate: () => void; group: () => void; ungroup: () => void; reorder: (d: "up" | "down" | "top" | "bottom") => void; align: (how: string) => void };
}

const num = (v: string, d = 0) => (v === "" || isNaN(Number(v)) ? d : Number(v));

export function Inspector(p: Props) {
  const { sel, write } = p;
  if (!sel.length) return <LayoutPanel {...p} />;
  const e = sel[0];
  const multi = sel.length > 1;
  const same = (k: (x: El) => any) => sel.every((x) => JSON.stringify(k(x)) === JSON.stringify(k(e)));
  const setStyle = (k: string, v: any) => p.onEls((x) => { x.style = { ...(x.style || {}), [k]: v }; if (v === "" || v === undefined) delete x.style![k]; });
  const setProp = (k: string, v: any) => p.onEls((x) => { x.props = { ...(x.props || {}), [k]: v }; });
  const st = e.style || {};
  const pr = e.props || {};
  const textish = sel.every((x) => TEXTISH.has(x.type));
  const boxish = sel.every((x) => BOXISH.has(x.type));
  const types = new Set(sel.map((x) => x.type));
  const dsFor = (kinds: string[]) => p.datasources.filter((d) => kinds.includes(d.kind));

  return (
    <fieldset disabled={!write} className="insp">
      <div className="insp-head">
        {multi ? <b>{sel.length} elements</b> : <input className="input" value={e.name || ""} onChange={(ev) => p.onEls((x) => { x.name = ev.target.value; })} aria-label="Element name" />}
        <span className="muted">{multi ? [...types].join(", ") : e.type}</span>
      </div>
      <div className="insp-actions">
        <button className="btn small ghost" onClick={p.actions.duplicate} title="Ctrl+D">Duplicate</button>
        {multi ? <button className="btn small ghost" onClick={p.actions.group} title="Ctrl+G">Group</button> : null}
        {sel.some((x) => x.group) && <button className="btn small ghost" onClick={p.actions.ungroup} title="Ctrl+Shift+G">Ungroup</button>}
        <button className="btn small ghost" onClick={() => p.actions.reorder("top")} title="Ctrl+]">To front</button>
        <button className="btn small ghost" onClick={() => p.actions.reorder("bottom")} title="Ctrl+[">To back</button>
        <button className="btn small ghost danger-text" onClick={p.actions.remove} title="Delete">Delete</button>
      </div>
      <Section title="Align" open={false}>
        <div className="align-row">{[["left", "Left"], ["hcenter", "Centre"], ["right", "Right"], ["top", "Top"], ["vcenter", "Middle"], ["bottom", "Bottom"]].map(([k, l]) => <button key={k} className="btn small ghost" onClick={() => p.actions.align(k)}>{l}</button>)}</div>
        <p className="muted small">{multi ? "Aligns the selection to each other." : "Aligns to the layout."}</p>
      </Section>

      {!multi && <Section title="Position and size">
        <div className="grid4">
          <Num label="X" v={e.x} on={(v) => p.onEls((x) => { x.x = v; })} />
          <Num label="Y" v={e.y} on={(v) => p.onEls((x) => { x.y = v; })} />
          <Num label="W" v={e.w} on={(v) => p.onEls((x) => { x.w = Math.max(4, v); })} />
          <Num label="H" v={e.h} on={(v) => p.onEls((x) => { x.h = Math.max(4, v); })} />
          <Num label="Rotate" v={e.rotation || 0} on={(v) => p.onEls((x) => { x.rotation = ((v % 360) + 360) % 360; })} />
        </div>
      </Section>}
      <Section title="Appearance">
        <label className="insp-row">Opacity<input type="range" min={0} max={1} step={0.05} value={same((x) => x.opacity) ? e.opacity ?? 1 : 1} onChange={(ev) => p.onEls((x) => { x.opacity = Number(ev.target.value); })} /><span className="mono small">{Math.round((e.opacity ?? 1) * 100)}%</span></label>
        <div className="row" style={{ gap: 12 }}>
          <label className="check"><input type="checkbox" checked={sel.every((x) => x.locked)} onChange={(ev) => p.onEls((x) => { x.locked = ev.target.checked; })} />Locked</label>
          <label className="check"><input type="checkbox" checked={sel.every((x) => x.hidden)} onChange={(ev) => p.onEls((x) => { x.hidden = ev.target.checked; })} />Hidden</label>
        </div>
        {boxish && <>
          <Fill label="Fill" value={st.fill} gradient={st.gradient} onFill={(v) => setStyle("fill", v)} onGradient={(v) => setStyle("gradient", v)} />
          <div className="grid2">
            <Num label="Corner radius" v={st.radius || 0} on={(v) => setStyle("radius", v || undefined)} />
            <Num label="Border width" v={st.strokeWidth || 0} on={(v) => setStyle("strokeWidth", v || undefined)} />
          </div>
          {(st.strokeWidth || 0) > 0 && <Color label="Border colour" v={st.stroke || "#ffffff"} on={(v) => setStyle("stroke", v)} />}
          <Shadow v={st.shadow} on={(v) => setStyle("shadow", v)} />
        </>}
        {types.size === 1 && e.type === "shape" && e.props?.shape === "line" && <><Color label="Line colour" v={st.stroke || "#ffffff"} on={(v) => setStyle("stroke", v)} /><Num label="Thickness" v={st.strokeWidth || 4} on={(v) => setStyle("strokeWidth", v)} /></>}
      </Section>

      {textish && <Section title="Text">
        {!multi && e.type === "text" && <textarea id="insp-text" className="input" rows={3} value={pr.text || ""} onChange={(ev) => setProp("text", ev.target.value)} aria-label="Text" />}
        <label className="insp-row">Font<select className="input" value={st.fontFamily || FONTS[0][0]} onChange={(ev) => setStyle("fontFamily", ev.target.value)}>{FONTS.map(([v, l]) => <option key={l} value={v}>{l}</option>)}</select></label>
        <div className="grid2">
          <Num label="Size" v={st.fontSize || 40} on={(v) => setStyle("fontSize", Math.max(6, v))} />
          <label className="insp-row">Weight<select className="input" value={st.fontWeight || 400} onChange={(ev) => setStyle("fontWeight", Number(ev.target.value))}>{[300, 400, 500, 600, 700, 800, 900].map((w) => <option key={w} value={w}>{w}</option>)}</select></label>
        </div>
        <Color label="Colour" v={st.color || "#ffffff"} on={(v) => setStyle("color", v)} />
        <div className="seg-ctl full" role="group" aria-label="Horizontal alignment">{["left", "center", "right"].map((a) => <button key={a} className={(st.align || "left") === a ? "on" : ""} onClick={() => setStyle("align", a)}>{{ left: "Left", center: "Centre", right: "Right" }[a]}</button>)}</div>
        <div className="seg-ctl full" role="group" aria-label="Vertical alignment">{["top", "middle", "bottom"].map((a) => <button key={a} className={(st.valign || "middle") === a ? "on" : ""} onClick={() => setStyle("valign", a)}>{{ top: "Top", middle: "Middle", bottom: "Bottom" }[a]}</button>)}</div>
        <div className="grid2">
          <Num label="Line height" step={0.05} v={st.lineHeight || 1.2} on={(v) => setStyle("lineHeight", v)} />
          <Num label="Letter spacing" v={st.letterSpacing || 0} on={(v) => setStyle("letterSpacing", v || undefined)} />
          <Num label="Padding" v={st.padding || 0} on={(v) => setStyle("padding", v || undefined)} />
        </div>
        <div className="row" style={{ gap: 12 }}>
          <label className="check"><input type="checkbox" checked={!!st.italic} onChange={(ev) => setStyle("italic", ev.target.checked || undefined)} />Italic</label>
          <label className="check"><input type="checkbox" checked={!!st.underline} onChange={(ev) => setStyle("underline", ev.target.checked || undefined)} />Underline</label>
          <label className="check"><input type="checkbox" checked={!!st.uppercase} onChange={(ev) => setStyle("uppercase", ev.target.checked || undefined)} />Capitals</label>
          <label className="check"><input type="checkbox" checked={!!st.textShadow} onChange={(ev) => setStyle("textShadow", ev.target.checked ? "0 4px 18px rgba(0,0,0,.55)" : undefined)} />Text shadow</label>
        </div>
      </Section>}

      {!multi && <Content e={e} pr={pr} setProp={setProp} media={p.media} playlists={p.playlists} dsFor={dsFor} />}

      <Section title="Animation" open={false}>
        <div className="grid2">
          <label className="insp-row">Enter<select className="input" value={e.animation?.in || "none"} onChange={(ev) => p.onEls((x) => { x.animation = { ...(x.animation || {}), in: ev.target.value }; })}>{ANIMS.map((a) => <option key={a}>{a}</option>)}</select></label>
          <label className="insp-row">Exit<select className="input" value={e.animation?.out || "none"} onChange={(ev) => p.onEls((x) => { x.animation = { ...(x.animation || {}), out: ev.target.value }; })}>{ANIMS.map((a) => <option key={a}>{a}</option>)}</select></label>
          <Num label="Duration ms" v={e.animation?.duration_ms || 600} on={(v) => p.onEls((x) => { x.animation = { ...(x.animation || {}), duration_ms: Math.max(0, v) }; })} />
          <Num label="Delay ms" v={e.animation?.delay_ms || 0} on={(v) => p.onEls((x) => { x.animation = { ...(x.animation || {}), delay_ms: Math.max(0, v) }; })} />
        </div>
        <p className="muted small">Exit animations play when the element's timeline ends. Use Preview to see them.</p>
      </Section>
    </fieldset>
  );
}

function Content({ e, pr, setProp, media, playlists, dsFor }: { e: El; pr: any; setProp: (k: string, v: any) => void; media: any[]; playlists: any[]; dsFor: (k: string[]) => any[] }) {
  const DS = ({ kinds, hint }: { kinds: string[]; hint?: string }) => {
    const list = dsFor(kinds);
    return <label className="insp-row">Data source<select className="input" value={pr.datasource_id ?? ""} onChange={(ev) => setProp("datasource_id", Number(ev.target.value) || null)}><option value="">None</option>{list.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
      {!list.length && <span className="muted small">{hint || "Add one under Integrations."}</span>}</label>;
  };
  const fit = <label className="insp-row">Fit<select className="input" value={pr.fit || "cover"} onChange={(ev) => setProp("fit", ev.target.value)}><option value="cover">Fill and crop</option><option value="contain">Fit inside</option><option value="fill">Stretch</option></select></label>;
  const body = (() => {
    switch (e.type) {
      case "image": case "video": return <>
        <label className="insp-row">{e.type === "video" ? "Video" : "Image"}<select className="input" value={pr.media_id ?? ""} onChange={(ev) => setProp("media_id", Number(ev.target.value) || null)}><option value="">Choose…</option>{media.filter((m) => m.kind === e.type).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
        {fit}
        {e.type === "video" && <div className="row" style={{ gap: 12 }}><label className="check"><input type="checkbox" checked={pr.loop !== false} onChange={(ev) => setProp("loop", ev.target.checked)} />Loop</label><label className="check"><input type="checkbox" checked={pr.muted !== false} onChange={(ev) => setProp("muted", ev.target.checked)} />Muted</label></div>}
      </>;
      case "playlist": return <label className="insp-row">Playlist<select className="input" value={pr.playlist_id ?? ""} onChange={(ev) => setProp("playlist_id", Number(ev.target.value) || null)}><option value="">Choose…</option>{playlists.map((pl) => <option key={pl.id} value={pl.id}>{pl.name}</option>)}</select></label>;
      case "clock": return <><div className="seg-ctl full">{["24h", "12h"].map((f) => <button key={f} className={(pr.format || "24h") === f ? "on" : ""} onClick={() => setProp("format", f)}>{f === "24h" ? "24-hour" : "12-hour"}</button>)}</div>
        <label className="check"><input type="checkbox" checked={!!pr.seconds} onChange={(ev) => setProp("seconds", ev.target.checked)} />Show seconds</label>
        <label className="insp-row">Timezone<input className="input" placeholder="Player's timezone" value={pr.timezone || ""} onChange={(ev) => setProp("timezone", ev.target.value || undefined)} /></label></>;
      case "date": return <div className="seg-ctl full">{["long", "short"].map((f) => <button key={f} className={(pr.style || "long") === f ? "on" : ""} onClick={() => setProp("style", f)}>{f === "long" ? "Tuesday 8 December 2026" : "8 Dec 2026"}</button>)}</div>;
      case "countdown": return <><label className="insp-row">Count down to<input className="input" type="datetime-local" value={pr.target || ""} onChange={(ev) => setProp("target", ev.target.value)} /></label>
        <label className="insp-row">Label before the time<input className="input" value={pr.label || ""} onChange={(ev) => setProp("label", ev.target.value)} /></label>
        <label className="insp-row">Text when finished<input className="input" value={pr.done_text || ""} onChange={(ev) => setProp("done_text", ev.target.value)} /></label>
        <p className="muted small">Uses the player's local time.</p></>;
      case "qr": return <label className="insp-row">Link or text<input className="input" value={pr.data || ""} onChange={(ev) => setProp("data", ev.target.value)} /></label>;
      case "ticker": return <><textarea className="input" rows={2} value={pr.text || ""} onChange={(ev) => setProp("text", ev.target.value)} aria-label="Ticker text" />
        <DS kinds={["rss", "google_sheet", "json_url", "push"]} hint="Optional: use headlines from a feed instead of fixed text." />
        <div className="grid2"><Num label="Speed (px/s)" v={pr.speed || 120} on={(v) => setProp("speed", v)} /><label className="insp-row">Separator<input className="input" value={pr.separator ?? "  •  "} onChange={(ev) => setProp("separator", ev.target.value)} /></label></div></>;
      case "rss": return <><DS kinds={["rss"]} /><Num label="Seconds per headline" v={pr.rotate_s || 10} on={(v) => setProp("rotate_s", v)} />
        <div className="row" style={{ gap: 12 }}><label className="check"><input type="checkbox" checked={!!pr.show_summary} onChange={(ev) => setProp("show_summary", ev.target.checked)} />Summary</label><label className="check"><input type="checkbox" checked={!!pr.show_image} onChange={(ev) => setProp("show_image", ev.target.checked)} />Image</label></div>
        <label className="insp-row">When unavailable<input className="input" value={pr.fallback || ""} onChange={(ev) => setProp("fallback", ev.target.value)} placeholder="No news available" /></label></>;
      case "weather": return <><DS kinds={["weather"]} /><div className="seg-ctl full">{["forecast", "current"].map((m) => <button key={m} className={(pr.mode || "forecast") === m ? "on" : ""} onClick={() => setProp("mode", m)}>{m === "forecast" ? "With forecast" : "Current only"}</button>)}</div></>;
      case "datatable": return <><DS kinds={["google_sheet", "json_url", "push"]} /><label className="insp-row">Columns (comma separated, empty for all)<input className="input" value={(pr.columns || []).join(", ")} onChange={(ev) => setProp("columns", ev.target.value.split(",").map((s) => s.trim()).filter(Boolean))} /></label><Num label="Maximum rows" v={pr.max_rows || 10} on={(v) => setProp("max_rows", v)} /></>;
      case "datavalue": return <><DS kinds={["push", "json_url", "google_sheet", "weather"]} /><label className="insp-row">Field path<input className="input mono" placeholder="spaces_free or rows.0.Total" value={pr.path || ""} onChange={(ev) => setProp("path", ev.target.value)} /></label>
        <div className="grid2"><label className="insp-row">Before<input className="input" value={pr.prefix || ""} onChange={(ev) => setProp("prefix", ev.target.value)} /></label><label className="insp-row">After<input className="input" value={pr.suffix || ""} onChange={(ev) => setProp("suffix", ev.target.value)} /></label></div>
        <label className="insp-row">When unavailable<input className="input" value={pr.fallback ?? "--"} onChange={(ev) => setProp("fallback", ev.target.value)} /></label></>;
      case "powerbi": return <><label className="insp-row">Embed URL<input className="input" value={pr.embed_url || ""} onChange={(ev) => setProp("embed_url", ev.target.value)} /></label><DS kinds={["powerbi"]} /><Num label="Reload every (seconds, 0 = never)" v={pr.refresh_s || 0} on={(v) => setProp("refresh_s", v || undefined)} />
        <p className="muted small">Needs network access on the player. Secure embeds require a Power BI licence.</p></>;
      case "webpage": return <><label className="insp-row">Address<input className="input" value={pr.url || ""} onChange={(ev) => setProp("url", ev.target.value)} /></label><Num label="Reload every (seconds, 0 = never)" v={pr.refresh_s || 0} on={(v) => setProp("refresh_s", v || undefined)} /><p className="muted small">Some sites refuse to be shown inside other pages.</p></>;
      case "youtube": return <><label className="insp-row">Video ID or link<input className="input" value={pr.video_id || ""} onChange={(ev) => setProp("video_id", (ev.target.value.match(/(?:v=|youtu\.be\/|embed\/)([\w-]{6,})/)?.[1]) || ev.target.value)} /></label><p className="muted small">Streams from YouTube, so it needs internet access and is not cached for offline playback.</p></>;
      case "html": return <><textarea className="input mono" rows={8} value={pr.html || ""} onChange={(ev) => setProp("html", ev.target.value)} aria-label="HTML" /><p className="muted small">Runs in a sandbox without access to the player.</p></>;
      default: return null;
    }
  })();
  return body ? <Section title="Content">{body}</Section> : null;
}

function LayoutPanel(p: Props) {
  const { meta, doc, write } = p;
  const bg = doc.background;
  return (
    <fieldset disabled={!write} className="insp">
      <div className="insp-head"><b>Layout</b><span className="muted">Select an element to edit it</span></div>
      <Section title="Size">
        <label className="insp-row">Preset<select className="input" value={p.presets.findIndex(([, w, h]) => w === meta.width && h === meta.height)} onChange={(ev) => { const pr = p.presets[Number(ev.target.value)]; if (pr) p.onMeta({ width: pr[1], height: pr[2] }); }}>
          <option value={-1}>Custom</option>{p.presets.map(([n, w, h], i) => <option key={n} value={i}>{n} ({w}×{h})</option>)}</select></label>
        <div className="grid2"><Num label="Width" v={meta.width} on={(v) => p.onMeta({ width: Math.min(16384, Math.max(64, v)) })} /><Num label="Height" v={meta.height} on={(v) => p.onMeta({ height: Math.min(16384, Math.max(64, v)) })} /></div>
        <p className="muted small">Players scale the layout to their screen, keeping its shape. Match the screen's resolution and orientation for the sharpest result.</p>
      </Section>
      <Section title="Background">
        <Fill label="Colour" value={bg.color} gradient={bg.gradient} onFill={(v) => p.onDoc((d) => { d.background.color = v; })} onGradient={(v) => p.onDoc((d) => { if (v) d.background.gradient = v; else delete d.background.gradient; })} />
        <label className="insp-row">Image or video<select className="input" value={bg.media_id ?? ""} onChange={(ev) => p.onDoc((d) => { d.background.media_id = Number(ev.target.value) || null; })}><option value="">None</option>{p.media.filter((m) => m.kind === "image" || m.kind === "video").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
        {bg.media_id ? <label className="insp-row">Fit<select className="input" value={bg.fit || "cover"} onChange={(ev) => p.onDoc((d) => { d.background.fit = ev.target.value; })}><option value="cover">Fill and crop</option><option value="contain">Fit inside</option></select></label> : null}
      </Section>
      <Section title="Template">
        <label className="check"><input type="checkbox" checked={!!meta.is_template} onChange={(ev) => p.onMeta({ is_template: ev.target.checked })} />Offer this layout as a template</label>
        {meta.is_template && <label className="insp-row">Category<input className="input" value={meta.template_category || ""} onChange={(ev) => p.onMeta({ template_category: ev.target.value })} placeholder="Menus" /></label>}
      </Section>
      <Section title="Shortcuts" open={false}>
        <ul className="shortcuts muted small">
          <li>Shift-click or drag a box to select several</li><li>Arrow keys nudge, Shift for 10 px</li><li>Hold Alt while dragging to turn off snapping</li>
          <li>Shift while resizing keeps proportions</li><li>Ctrl+D duplicate, Ctrl+G group, Ctrl+Shift+G ungroup</li><li>Ctrl+Z undo, Ctrl+Shift+Z redo</li><li>[ and ] change stacking order</li>
        </ul>
      </Section>
    </fieldset>
  );
}

function Section({ title, children, open = true }: { title: string; children: React.ReactNode; open?: boolean }) {
  return <details className="insp-sec" open={open}><summary>{title}</summary><div className="insp-body">{children}</div></details>;
}
function Num({ label, v, on, step = 1 }: { label: string; v: number; on: (v: number) => void; step?: number }) {
  return <label className="insp-row">{label}<input className="input" type="number" step={step} value={Math.round(v * 100) / 100} onChange={(ev) => on(num(ev.target.value, v))} /></label>;
}
function Color({ label, v, on }: { label: string; v: string; on: (v: string) => void }) {
  const hex = /^#[0-9a-f]{6}$/i.test(v) ? v : "#ffffff";
  return <label className="insp-row color">{label}<span className="row" style={{ gap: 6 }}><input type="color" value={hex} onChange={(ev) => on(ev.target.value)} /><input className="input mono" value={v} onChange={(ev) => on(ev.target.value)} /></span></label>;
}
function Fill({ label, value, gradient, onFill, onGradient }: { label: string; value?: string; gradient?: string; onFill: (v: string | undefined) => void; onGradient: (v: string | undefined) => void }) {
  const m = gradient?.match(/linear-gradient\((\d+)deg,\s*([^,]+?)(?:\s+\d+%)?,\s*([^,)]+?)(?:\s+\d+%)?\)/);
  const [mode, setMode] = useState<"none" | "solid" | "gradient">(gradient ? "gradient" : value ? "solid" : "none");
  const [a, setA] = useState(m?.[2] || value || "#1f6feb");
  const [b, setB] = useState(m?.[3] || "#0b1f3a");
  const [deg, setDeg] = useState(Number(m?.[1] || 135));
  const apply = (na = a, nb = b, nd = deg) => onGradient(`linear-gradient(${nd}deg, ${na}, ${nb})`);
  return <div className="fill">
    <div className="seg-ctl full" role="group" aria-label={label}>{(["none", "solid", "gradient"] as const).map((k) => <button key={k} className={mode === k ? "on" : ""} onClick={() => {
      setMode(k);
      if (k === "none") { onFill(undefined); onGradient(undefined); }
      if (k === "solid") { onGradient(undefined); onFill(value || a); }
      if (k === "gradient") apply();
    }}>{{ none: "No fill", solid: "Solid", gradient: "Gradient" }[k]}</button>)}</div>
    {mode === "solid" && <Color label={label} v={value || "#ffffff"} on={(v) => onFill(v)} />}
    {mode === "gradient" && <>
      <div className="grad-preview" style={{ background: `linear-gradient(${deg}deg, ${a}, ${b})` }} />
      <div className="grid2"><Color label="From" v={a} on={(v) => { setA(v); apply(v); }} /><Color label="To" v={b} on={(v) => { setB(v); apply(a, v); }} /></div>
      <label className="insp-row">Angle<input type="range" min={0} max={360} value={deg} onChange={(ev) => { const d = Number(ev.target.value); setDeg(d); apply(a, b, d); }} /><span className="mono small">{deg}°</span></label>
    </>}
  </div>;
}
function Shadow({ v, on }: { v: any; on: (v: any) => void }) {
  const s = typeof v === "object" && v ? v : null;
  return <div>
    <label className="check"><input type="checkbox" checked={!!v} onChange={(ev) => on(ev.target.checked ? { x: 0, y: 12, blur: 40, color: "rgba(0,0,0,0.45)" } : undefined)} />Drop shadow</label>
    {s && <div className="grid4"><Num label="X" v={s.x} on={(x) => on({ ...s, x })} /><Num label="Y" v={s.y} on={(y) => on({ ...s, y })} /><Num label="Blur" v={s.blur} on={(blur) => on({ ...s, blur })} /><label className="insp-row">Colour<input className="input mono" value={s.color} onChange={(ev) => on({ ...s, color: ev.target.value })} /></label></div>}
  </div>;
}
