import { useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../api";
import { ANIMS, BOXISH, FONTS, TEXTISH, type Doc, type El } from "./catalog";
import { WriteHelp, WriteHelpCtx } from "./WriteHelp";
import { useFeatures } from "../features";
import { loadTheme, THEME_NAMES, themeColour } from "../theme";

interface Props {
  doc: Doc; meta: any; sel: El[]; write: boolean; media: any[]; playlists: any[]; datasources: any[]; presets: [string, number, number][];
  onMeta: (m: any) => void; onDoc: (fn: (d: Doc) => void) => void; onEls: (fn: (e: El) => void) => void;
  actions: { remove: () => void; duplicate: () => void; group: () => void; ungroup: () => void; reorder: (d: "up" | "down" | "top" | "bottom") => void; align: (how: string) => void };
}

const num = (v: string, d = 0) => (v === "" || isNaN(Number(v)) ? d : Number(v));

export function Inspector(p: Props) {
  const { sel, write } = p;
  const languages = useFeatures().on("languages");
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
    <WriteHelpCtx.Provider value={{ doc: p.doc, layoutName: p.meta?.name || "" }}>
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
        {!multi && e.type === "text" && write && <WriteHelp el={e} text={pr.text || ""} kind="text" onUse={(t) => setProp("text", t)} />}
        {!multi && e.type === "text" && languages && <Translations value={pr.i18n || {}} onChange={(v) => setProp("i18n", v)} />}
        <FontPicker value={st.fontFamily || FONTS[0][0]} onChange={(v) => setStyle("fontFamily", v)} />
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
      {!multi && <TouchSection e={e} doc={p.doc} media={p.media} playlists={p.playlists} onEls={p.onEls} setProp={setProp} />}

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
    </WriteHelpCtx.Provider>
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
      case "clock": return <><div className="seg-ctl full">{["digital", "analog"].map((f) => <button key={f} className={(pr.style || "digital") === f ? "on" : ""} onClick={() => setProp("style", f === "digital" ? undefined : f)}>{f === "digital" ? "Digital" : "Analogue"}</button>)}</div>
        {pr.style === "analog" && <div className="grid2"><Color label="Second hand" v={pr.accent || "#2ec4a9"} on={(v) => setProp("accent", v)} /><Color label="Face" v={pr.face && pr.face !== "none" ? pr.face : "#000000"} on={(v) => setProp("face", v)} /></div>}
        <div className="seg-ctl full">{["24h", "12h"].map((f) => <button key={f} className={(pr.format || "24h") === f ? "on" : ""} onClick={() => setProp("format", f)}>{f === "24h" ? "24-hour" : "12-hour"}</button>)}</div>
        <label className="check"><input type="checkbox" checked={!!pr.seconds} onChange={(ev) => setProp("seconds", ev.target.checked)} />Show seconds</label>
        <label className="insp-row">Timezone<input className="input" placeholder="Player's timezone" value={pr.timezone || ""} onChange={(ev) => setProp("timezone", ev.target.value || undefined)} /></label></>;
      case "date": return <div className="seg-ctl full">{["long", "short"].map((f) => <button key={f} className={(pr.style || "long") === f ? "on" : ""} onClick={() => setProp("style", f)}>{f === "long" ? "Tuesday 8 December 2026" : "8 Dec 2026"}</button>)}</div>;
      case "countdown": return <><label className="insp-row">Count down to<input className="input" type="datetime-local" value={pr.target || ""} onChange={(ev) => setProp("target", ev.target.value)} /></label>
        <label className="insp-row">Label before the time<input className="input" value={pr.label || ""} onChange={(ev) => setProp("label", ev.target.value)} /></label>
        <label className="insp-row">Text when finished<input className="input" value={pr.done_text || ""} onChange={(ev) => setProp("done_text", ev.target.value)} /></label>
        <TimerFormat pr={pr} setProp={setProp} />
        <p className="muted small">Uses the player's local time.</p></>;
      case "countup": return <><label className="insp-row">Count up from<input className="input" type="datetime-local" value={pr.start || ""} onChange={(ev) => setProp("start", ev.target.value)} /></label>
        <TimerFormat pr={pr} setProp={setProp} />
        <label className="insp-row">Text before<input className="input" value={pr.label || ""} onChange={(ev) => setProp("label", ev.target.value)} /></label>
        <label className="insp-row">Text after<input className="input" placeholder="days without an incident" value={pr.suffix || ""} onChange={(ev) => setProp("suffix", ev.target.value)} /></label></>;
      case "quote": return <><DS kinds={["quotes"]} hint="Leave empty to use the built-in quotes." />
        {!pr.datasource_id && <label className="insp-row">Theme<select className="input" value={pr.tag || ""} onChange={(ev) => setProp("tag", ev.target.value || undefined)}><option value="">Any</option>{["work", "team", "mindset", "perseverance", "wellbeing", "safety", "service", "learning", "innovation"].map((t) => <option key={t} value={t}>{t[0].toUpperCase() + t.slice(1)}</option>)}</select></label>}
        <Num label="Seconds per quote" v={pr.rotate_s || 20} on={(v) => setProp("rotate_s", Math.max(5, v))} />
        <label className="check"><input type="checkbox" checked={pr.show_author !== false} onChange={(ev) => setProp("show_author", ev.target.checked)} />Show the author</label>
        <label className="check"><input type="checkbox" checked={pr.marks !== false} onChange={(ev) => setProp("marks", ev.target.checked)} />Quotation marks</label></>;
      case "audio": return <><label className="insp-row">Audio file<select className="input" value={pr.media_id ?? ""} onChange={(ev) => setProp("media_id", Number(ev.target.value) || null)}><option value="">Choose…</option>{media.filter((m) => m.kind === "audio").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
        <label className="check"><input type="checkbox" checked={pr.loop !== false} onChange={(ev) => setProp("loop", ev.target.checked)} />Loop</label>
        <p className="muted small">Not visible on screen. Plays through the output chosen for each player (HDMI or audio jack).</p></>;
      case "radar": return <><div className="grid2"><Num label="Latitude" step={0.01} v={pr.latitude ?? -27.47} on={(v) => setProp("latitude", v)} /><Num label="Longitude" step={0.01} v={pr.longitude ?? 153.03} on={(v) => setProp("longitude", v)} /></div>
        <Num label="Zoom (3 = country, 9 = suburb)" v={pr.zoom ?? 7} on={(v) => setProp("zoom", Math.min(12, Math.max(2, v)))} />
        <p className="muted small">Animated rain radar from RainViewer. Needs internet access on the player.</p></>;
      case "slides": return <><label className="insp-row">Google Slides link<input className="input" placeholder="https://docs.google.com/presentation/d/…" value={pr.url || ""} onChange={(ev) => setProp("url", ev.target.value)} /></label>
        <Num label="Seconds per slide" v={pr.slide_s || 10} on={(v) => setProp("slide_s", Math.max(1, v))} />
        <p className="muted small">Share the presentation as 'Anyone with the link can view' or use File → Share → Publish to web. Edits in Google Slides appear on screens at the next reload.</p></>;
      case "office": return <><label className="insp-row">App<select className="input" value={pr.app || "powerpoint"} onChange={(ev) => setProp("app", ev.target.value)}><option value="powerpoint">PowerPoint</option><option value="excel">Excel</option><option value="word">Word</option><option value="other">Other (Forms, Sway, Stream)</option></select></label>
        <label className="insp-row">Embed link or code<textarea className="input" rows={3} placeholder="Paste the embed code from File → Share → Embed" value={pr.url || ""} onChange={(ev) => setProp("url", ev.target.value)} /></label>
        <p className="muted small">In PowerPoint for the web choose File → Share → Embed and tick 'Start slide show automatically'. The file must be viewable without signing in.</p></>;
      case "menu": return <MenuEditor pr={pr} setProp={setProp} DS={DS} />;
      case "wayfinding": return <>{pr.mode === "single" ? <label className="insp-row">Destination<input className="input" placeholder="First in the list" value={pr.destination || ""} onChange={(ev) => setProp("destination", ev.target.value)} /></label>
        : <><Num label="Destinations shown" v={pr.max || 6} on={(v) => setProp("max", Math.max(1, v))} /><label className="insp-row">Only this category<input className="input" placeholder="All" value={pr.category || ""} onChange={(ev) => setProp("category", ev.target.value || undefined)} /></label>
          <label className="check"><input type="checkbox" checked={pr.show_distance !== false} onChange={(ev) => setProp("show_distance", ev.target.checked)} />Show distances</label></>}
        <Color label="Arrow colour" v={pr.arrow_color || "#2ec4a9"} on={(v) => setProp("arrow_color", v)} />
        <p className="muted small">Arrows are worked out for each screen from the destinations of its site and the direction the screen faces (Players → Directions). The canvas shows a placeholder.</p></>;
      case "calendar": return <><DS kinds={["ical", "ms_graph"]} hint="Add a calendar under Integrations." />
        <div className="seg-ctl full">{[["agenda", "Agenda"], ["now_next", "Room status"]].map(([k, l]) => <button key={k} className={(pr.mode || "agenda") === k ? "on" : ""} onClick={() => setProp("mode", k)}>{l}</button>)}</div>
        {pr.mode === "now_next" ? <><label className="insp-row">Text when free<input className="input" value={pr.free_text || ""} onChange={(ev) => setProp("free_text", ev.target.value)} /></label><label className="insp-row">Text when booked<input className="input" value={pr.busy_text || ""} onChange={(ev) => setProp("busy_text", ev.target.value)} /></label></>
          : <><Num label="Events shown" v={pr.max || 6} on={(v) => setProp("max", Math.max(1, v))} /><label className="check"><input type="checkbox" checked={pr.show_location !== false} onChange={(ev) => setProp("show_location", ev.target.checked)} />Show locations</label></>}</>;
      case "social": return <><DS kinds={["instagram", "instagram_business", "linkedin", "x", "youtube"]} hint="Connect an account under Integrations." />
        <div className="seg-ctl full">{[["card", "One post"], ["grid", "Grid"]].map(([k, l]) => <button key={k} className={(pr.layout || "card") === k ? "on" : ""} onClick={() => setProp("layout", k)}>{l}</button>)}</div>
        {pr.layout === "grid" && <Num label="Posts in the grid" v={pr.grid || 3} on={(v) => setProp("grid", Math.min(6, Math.max(2, v)))} />}
        <Num label="Seconds per post" v={pr.rotate_s || 12} on={(v) => setProp("rotate_s", Math.max(5, v))} />
        <label className="check"><input type="checkbox" checked={pr.show_image !== false} onChange={(ev) => setProp("show_image", ev.target.checked)} />Show images</label>
        <p className="muted small">Post images load from the social network, so they need internet access; text is kept for offline playback.</p></>;
      case "qr": return <><label className="insp-row">Link or text<input className="input" value={pr.data || ""} onChange={(ev) => setProp("data", ev.target.value)} /></label>
        <QrCountPick value={pr.data || ""} onPick={(url) => setProp("data", url)} /></>;
      case "ticker": return <><textarea className="input" rows={2} value={pr.text || ""} onChange={(ev) => setProp("text", ev.target.value)} aria-label="Ticker text" />
        <WriteHelp el={e} text={pr.text || ""} kind="ticker" onUse={(t) => setProp("text", t.replace(/\s*\n\s*/g, " "))} />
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
      case "youtube": return <><DS kinds={["youtube"]} hint="Optional: pick a channel to always play its newest video." /><label className="insp-row">Video ID or link<input className="input" value={pr.video_id || ""} onChange={(ev) => setProp("video_id", (ev.target.value.match(/(?:v=|youtu\.be\/|embed\/)([\w-]{6,})/)?.[1]) || ev.target.value)} /></label><p className="muted small">Streams from YouTube, so it needs internet access and is not cached for offline playback.</p></>;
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
      <Section title="Stop showing">
        <label className="insp-row">Stop showing after<input className="input" type="datetime-local" value={meta.expires_at ? toLocalInput(meta.expires_at) : ""}
          onChange={(ev) => p.onMeta({ expires_at: ev.target.value ? new Date(ev.target.value).toISOString() : null })} /></label>
        <p className="muted small">{meta.expires_at
          ? new Date(meta.expires_at).getTime() <= Date.now() ? "This layout has expired. Screens skip it until you clear or change the date." : "Screens stop showing it at this time, even if they're offline."
          : "Leave empty to keep showing it. Useful for sales and events that end on a set date."}</p>
        {meta.expires_at && <button className="btn small ghost" onClick={() => p.onMeta({ expires_at: null })}>Clear the date</button>}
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
  const themes = useFeatures().on("ambient");
  const [, setLoaded] = useState(0);
  useEffect(() => { if (themes) loadTheme().then(() => setLoaded((n) => n + 1)); }, [themes]);
  const shown = themeColour(v) || "";
  const hex = /^#[0-9a-f]{6}$/i.test(shown) ? shown : "#ffffff";
  return <label className="insp-row color">{label}<span className="row" style={{ gap: 6 }}><input type="color" value={hex} onChange={(ev) => on(ev.target.value)} /><input className="input mono" value={v} onChange={(ev) => on(ev.target.value)} /></span>
    {themes && <span className="row theme-swatches" style={{ gap: 4 }} role="group" aria-label={`${label}: theme colours`}>
      {THEME_NAMES.map((n) => <button key={n} type="button" className={`swatch${v === `theme:${n}` ? " on" : ""}`} title={`Theme ${n}: follows the brand colours`}
        style={{ background: themeColour(`theme:${n}`) }} onClick={(ev) => { ev.preventDefault(); on(`theme:${n}`); }} aria-label={`Theme ${n}`} />)}
    </span>}</label>;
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

function TimerFormat({ pr, setProp }: { pr: any; setProp: (k: string, v: any) => void }) {
  return <label className="insp-row">Show as<select className="input" value={pr.format || "clock"} onChange={(ev) => setProp("format", ev.target.value)}>
    <option value="clock">2d 04:12:09</option><option value="boxes">Boxes (days, hours, minutes, seconds)</option><option value="days">Days only</option><option value="words">2 days, 4 hours</option></select></label>;
}

type FontInfo = { family: string; category: string; stack: string; weights: number[] };
let fontCache: Promise<FontInfo[]> | null = null;
export function useFontLibrary(): FontInfo[] {
  const [fonts, setFonts] = useState<FontInfo[]>([]);
  useEffect(() => {
    fontCache = fontCache || fetch("/player/fonts/fonts.json").then((r) => (r.ok ? r.json() : [])).catch(() => []);
    fontCache.then(setFonts);
  }, []);
  return fonts;
}

const CATEGORY: Record<string, string> = { "sans-serif": "Sans serif", serif: "Serif", display: "Display", handwriting: "Script", monospace: "Monospace" };
/** Searchable font list; every name is drawn in its own typeface. Fonts are bundled with the server
 * and cached by players, so they render the same on screens without internet access. */
function FontPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const lib = useFontLibrary();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const all = useMemo(() => [...FONTS.map(([stack, family]) => ({ family, stack, category: "system", weights: [] as number[] })), ...lib], [lib]);
  const current = all.find((f) => f.stack === value)?.family || value.split(",")[0].replace(/'/g, "");
  const list = all.filter((f) => (!cat || f.category === cat) && f.family.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="insp-row font-picker" ref={ref}>Font
      <button type="button" className="input font-current" style={{ fontFamily: value }} onClick={() => setOpen(!open)} aria-expanded={open}>{current}</button>
      {open && <div className="font-pop" role="listbox">
        <input className="input" placeholder={`Search ${all.length} fonts`} value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        <div className="font-cats">{[["", "All"], ["sans-serif", "Sans"], ["serif", "Serif"], ["display", "Display"], ["handwriting", "Script"], ["monospace", "Mono"]].map(([k, l]) =>
          <button type="button" key={k} className={cat === k ? "on" : ""} onClick={() => setCat(k)}>{l}</button>)}</div>
        <div className="font-list">{list.map((f) => <button type="button" role="option" aria-selected={f.stack === value} key={f.family + f.category} className={f.stack === value ? "on" : ""} style={{ fontFamily: f.stack }}
          onClick={() => { onChange(f.stack); setOpen(false); }}>{f.family}<small>{CATEGORY[f.category] || "System"}</small></button>)}
          {!list.length && <span className="muted small">No fonts match.</span>}</div>
      </div>}
    </div>
  );
}

function MenuEditor({ pr, setProp, DS }: { pr: any; setProp: (k: string, v: any) => void; DS: (p: { kinds: string[]; hint?: string }) => JSX.Element }) {
  const sections: any[] = pr.sections || [];
  const upd = (fn: (s: any[]) => void) => { const c = JSON.parse(JSON.stringify(sections)); fn(c); setProp("sections", c); };
  return <>
    <DS kinds={["square", "shopify", "lightspeed", "google_sheet", "ms_graph", "json_url", "push"]} hint="Optional: take prices from your till (Square, Shopify, Lightspeed) or a spreadsheet with columns Section, Item, Description, Price, Tags, Available." />
    {pr.datasource_id && <label className="insp-row">Use it for<select className="input" value={pr.price_sync || "replace"} onChange={(ev) => setProp("price_sync", ev.target.value)}>
      <option value="replace">The whole menu</option><option value="match">Prices and sold-out only, keep my items</option></select></label>}
    {pr.datasource_id && pr.price_sync === "match" && <p className="muted small">Items are matched to the till by name. Where names differ, type the till's name or SKU in the item's "Till name or SKU" box.</p>}
    {(!pr.datasource_id || pr.price_sync === "match") && <div className="menu-edit">{sections.map((sec, si) => <div key={si} className="menu-edit-sec">
      <div className="row" style={{ flexWrap: "nowrap", gap: 4 }}><input className="input" value={sec.title} onChange={(e) => upd((s) => { s[si].title = e.target.value; })} aria-label="Section name" />
        <button className="icon-btn" onClick={() => upd((s) => { s.splice(si, 1); })} aria-label="Remove section">✕</button></div>
      {(sec.items || []).map((it: any, ii: number) => <div key={ii} className="menu-edit-item">
        <input className="input" value={it.name} placeholder="Item" onChange={(e) => upd((s) => { s[si].items[ii].name = e.target.value; })} />
        <input className="input" value={it.price || ""} placeholder="Price" onChange={(e) => upd((s) => { s[si].items[ii].price = e.target.value; })} />
        <input className="input" value={it.description || ""} placeholder="Description" onChange={(e) => upd((s) => { s[si].items[ii].description = e.target.value; })} />
        {pr.datasource_id && pr.price_sync === "match" && <input className="input" value={it.pos || ""} placeholder="Till name or SKU" onChange={(e) => upd((s) => { s[si].items[ii].pos = e.target.value; })} />}
        <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}><input className="input" value={it.tags || ""} placeholder="V, GF" onChange={(e) => upd((s) => { s[si].items[ii].tags = e.target.value; })} />
          <label className="check small"><input type="checkbox" checked={it.available === false} onChange={(e) => upd((s) => { s[si].items[ii].available = e.target.checked ? false : undefined; })} />Sold out</label>
          <button className="icon-btn" onClick={() => upd((s) => { s[si].items.splice(ii, 1); })} aria-label="Remove item">✕</button></div>
      </div>)}
      <button className="btn small ghost" onClick={() => upd((s) => { s[si].items = [...(s[si].items || []), { name: "", price: "" }]; })}>Add item</button>
    </div>)}
      <button className="btn small" onClick={() => upd((s) => { s.push({ title: "New section", items: [] }); })}>Add section</button></div>}
    <div className="grid2"><Num label="Columns" v={pr.columns || 1} on={(v) => setProp("columns", Math.min(4, Math.max(1, v)))} />
      <label className="insp-row">Currency<input className="input" value={pr.currency ?? "$"} onChange={(ev) => setProp("currency", ev.target.value)} /></label></div>
    <div className="grid2"><Color label="Accent" v={pr.accent || "#e8a33d"} on={(v) => setProp("accent", v)} /><Color label="Headings" v={pr.heading_color || "#ffffff"} on={(v) => setProp("heading_color", v)} /></div>
    <label className="check"><input type="checkbox" checked={pr.leaders !== false} onChange={(ev) => setProp("leaders", ev.target.checked)} />Dotted leaders</label>
    <label className="check"><input type="checkbox" checked={pr.show_description !== false} onChange={(ev) => setProp("show_description", ev.target.checked)} />Descriptions</label>
    <label className="check"><input type="checkbox" checked={pr.show_sold_out !== false} onChange={(ev) => setProp("show_sold_out", ev.target.checked)} />Keep sold-out items visible</label>
  </>;
}

const ACTIONS: [string, string][] = [["show", "Show an element"], ["hide", "Hide an element"], ["toggle", "Show or hide an element"], ["go_layout", "Open another design"], ["go_playlist", "Play a playlist"],
  ["play_media", "Play a video or image"], ["open_url", "Open a web page"], ["back", "Go back to the schedule"],
  ["call_staff", "Call staff (Queues and call staff must be on)"]];
/** What happens when someone taps this element on a touch screen. */
function TouchSection({ e, doc, media, playlists, onEls, setProp }: { e: El; doc: Doc; media: any[]; playlists: any[]; onEls: (fn: (x: El) => void) => void; setProp: (k: string, v: any) => void }) {
  const { data: layouts } = useApi<any[]>("/layouts");
  const acts = e.actions || [];
  const setActs = (a: any[]) => onEls((x) => { x.actions = a.length ? a : undefined; });
  const upd = (i: number, k: string, v: any) => setActs(acts.map((a, j) => (j === i ? { ...a, [k]: v } : a)));
  const others = doc.elements.filter((x) => x.id !== e.id);
  return (
    <Section title="Touch" open={acts.length > 0 || !!e.props?.start_hidden}>
      <label className="check"><input type="checkbox" checked={!!e.props?.start_hidden} onChange={(ev) => setProp("start_hidden", ev.target.checked || undefined)} />Hidden until a touch shows it</label>
      {acts.map((a, i) => <div key={i} className="touch-act">
        <div className="row" style={{ flexWrap: "nowrap", gap: 4 }}><select className="input" value={a.do} onChange={(ev) => upd(i, "do", ev.target.value)}>{ACTIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <button className="icon-btn" onClick={() => setActs(acts.filter((_, j) => j !== i))} aria-label="Remove action">✕</button></div>
        {["show", "hide", "toggle"].includes(a.do) && <select className="input" value={a.target ?? ""} onChange={(ev) => upd(i, "target", ev.target.value)}><option value="">Choose element…</option>{others.map((o) => <option key={o.id} value={o.id}>{o.name || o.type}</option>)}</select>}
        {a.do === "go_layout" && <select className="input" value={a.target ?? ""} onChange={(ev) => upd(i, "target", Number(ev.target.value))}><option value="">Choose design…</option>{(layouts || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>}
        {a.do === "go_playlist" && <select className="input" value={a.target ?? ""} onChange={(ev) => upd(i, "target", Number(ev.target.value))}><option value="">Choose playlist…</option>{playlists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>}
        {a.do === "play_media" && <select className="input" value={a.target ?? ""} onChange={(ev) => upd(i, "target", Number(ev.target.value))}><option value="">Choose file…</option>{media.filter((m) => m.kind !== "audio").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>}
        {a.do === "open_url" && <input className="input" placeholder="https://" value={a.url || ""} onChange={(ev) => upd(i, "url", ev.target.value)} />}
        {["show", "toggle", "go_layout", "go_playlist", "play_media", "open_url"].includes(a.do) && <Num label={["show", "toggle"].includes(a.do) ? "Hide again after (seconds, 0 = never)" : "Return after (seconds idle, 0 = player setting)"} v={a.duration_s || 0} on={(v) => upd(i, "duration_s", v || undefined)} />}
      </div>)}
      <button className="btn small" onClick={() => setActs([...acts, { do: "show", target: "" }])}>Add tap action</button>
      <p className="muted small">Actions run on touch screens and when the element is clicked in Preview. Turn on touch for each player under Players → Playback.</p>
    </Section>
  );
}

/** ISO time to the value a datetime-local input wants, in the browser's time zone. */
function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}


/** Pick a "code that counts scans" (QR codes page) so scans of this screen's code are counted. */
function QrCountPick({ value, onPick }: { value: string; onPick: (url: string) => void }) {
  const { data: links } = useApi<any[]>("/qr-links");
  if (!links?.length) return <p className="muted small">To count scans, make a link under <a href="/qr" target="_blank" rel="noreferrer">QR codes</a> and choose it here.</p>;
  const cur = links.find((l) => l.short_url === value);
  return <label className="insp-row">Count scans with<select className="input" value={cur ? String(cur.id) : ""} onChange={(ev) => { const l = links.find((x) => String(x.id) === ev.target.value); if (l) onPick(l.short_url); }}>
    <option value="">Don't count scans</option>
    {links.filter((l) => l.active || l === cur).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
  </select></label>;
}


/** Translations of a text element, shown on screens set to that language (Several languages feature). */
function Translations({ value, onChange }: { value: Record<string, string>; onChange: (v: Record<string, string>) => void }) {
  const [code, setCode] = useState("");
  const set = (k: string, t: string) => onChange({ ...value, [k]: t });
  const drop = (k: string) => { const v = { ...value }; delete v[k]; onChange(v); };
  return <div className="insp-translations">
    {Object.entries(value).map(([k, t]) => <label key={k} className="insp-row" style={{ alignItems: "flex-start" }}>{k.toUpperCase()}
      <textarea className="input" rows={2} value={t} onChange={(ev) => set(k, ev.target.value)} aria-label={`Text in ${k}`} />
      <button className="btn small ghost" onClick={() => drop(k)} aria-label={`Remove ${k}`}>×</button></label>)}
    <div className="insp-row">Add language
      <input className="input" style={{ width: 70 }} placeholder="fr" value={code} onChange={(ev) => setCode(ev.target.value.toLowerCase().replace(/[^a-z-]/g, "").slice(0, 8))} aria-label="Language code" />
      <button className="btn small" disabled={!code || code in value} onClick={() => { set(code, ""); setCode(""); }}>Add</button></div>
  </div>;
}
