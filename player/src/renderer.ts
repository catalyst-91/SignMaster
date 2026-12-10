// Renders media items and Studio layouts. Everything plays from local blobs; dynamic widgets use
// cached data source payloads and fall back to defined text when no data is available.
import { localTimeIn } from "./schedule";
import { shuffled } from "./sequencer";
import { isExpired, type Layout, type LayoutElement, type Manifest, type MediaEntry, type Playlist, type PlaylistItem } from "./types";
import {
  analogClock, calendarWidget, countdownWidget, countupWidget, menuWidget, officeWidget, quoteWidget, radarWidget,
  slidesWidget, socialWidget, wayfindingWidget, youtubeId,
} from "./widgets-extra";

export interface RenderContext {
  manifest: () => Manifest;
  blobUrl: (mediaId: number) => string | null;
  datasource: (id: number) => any;
  now: () => number; // server-corrected epoch ms
  timezone: () => string;
  volume: () => number;
  /** output device for media elements (setSinkId), when routing is done in the browser engine */
  audioSink?: () => string | null;
  log: (level: string, msg: string, ctx?: any) => void;
  /** Touch/click actions that leave the layout (go to another layout, playlist, back). */
  action?: (a: TouchAction) => void;
}

/** Interactive actions attached to an element. Local ones (show/hide/toggle) run inside the layout. */
export interface TouchAction {
  do: "go_layout" | "go_playlist" | "play_media" | "back" | "show" | "hide" | "toggle" | "open_url" | "call_staff";
  target?: string | number; url?: string; duration_s?: number;
}

export interface Slide { el: HTMLElement; dispose: () => void; tick?: (now: number) => void; video?: HTMLVideoElement; }

const px = (n: number) => `${n}px`;

export function applyBox(node: HTMLElement, e: LayoutElement) {
  const s = node.style;
  s.position = "absolute";
  s.left = px(e.x); s.top = px(e.y); s.width = px(e.w); s.height = px(e.h);
  if (e.rotation) s.transform = `rotate(${e.rotation}deg)`;
  if (e.opacity !== undefined && e.opacity !== 1) s.opacity = String(e.opacity);
}

function applyTextStyle(node: HTMLElement, st: Record<string, any> = {}) {
  const s = node.style;
  if (st.color) s.color = st.color;
  if (st.fontFamily) s.fontFamily = st.fontFamily;
  if (st.fontSize) s.fontSize = px(st.fontSize);
  if (st.fontWeight) s.fontWeight = String(st.fontWeight);
  if (st.italic) s.fontStyle = "italic";
  if (st.underline) s.textDecoration = "underline";
  if (st.lineHeight) s.lineHeight = String(st.lineHeight);
  if (st.letterSpacing) s.letterSpacing = px(st.letterSpacing);
  if (st.textShadow) s.textShadow = st.textShadow;
  if (st.uppercase) s.textTransform = "uppercase";
  s.textAlign = st.align || "left";
  s.display = "flex";
  s.flexDirection = "column";
  s.justifyContent = st.valign === "top" ? "flex-start" : st.valign === "bottom" ? "flex-end" : "center";
  if (st.padding) s.padding = px(st.padding);
}

/** True when the text no longer fits its box at the current font size. Measured in layout
 * pixels (scrollHeight/clientHeight), so the stage's scale transform doesn't matter. */
function overflows(el: HTMLElement): boolean {
  const prev = el.style.display;
  el.style.display = "block";
  const over = el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
  el.style.display = prev;
  return over;
}

/** Shrinks a text element's font until it fits its box, down to 40% of the designed size.
 * Signage text that spills out of its box overlaps whatever is underneath, so a smaller
 * headline is always the better outcome. Turn off with style.autofit = false. */
export function fitText(el: HTMLElement, size: number, tries = 0): void {
  if (!el.isConnected || !el.clientHeight) {
    if (tries < 30) requestAnimationFrame(() => fitText(el, size, tries + 1));
    return;
  }
  el.style.fontSize = px(size);
  if (!overflows(el)) return;
  let lo = Math.max(8, Math.floor(size * 0.4)), hi = size;
  while (hi - lo > 1) {
    const mid = Math.floor((lo + hi) / 2);
    el.style.fontSize = px(mid);
    if (overflows(el)) hi = mid; else lo = mid;
  }
  el.style.fontSize = px(lo);
}

function scheduleFit(el: HTMLElement, size: number) {
  requestAnimationFrame(() => fitText(el, size));
  // Web fonts change text width once they load, so measure again then.
  const fonts = (document as any).fonts;
  if (fonts?.ready) fonts.ready.then(() => fitText(el, size)).catch(() => {});
}

function applyBoxStyle(node: HTMLElement, st: Record<string, any> = {}) {
  const s = node.style;
  if (st.fill) s.background = st.fill;
  if (st.gradient) s.background = st.gradient;
  if (st.radius) s.borderRadius = px(st.radius);
  if (st.stroke && st.strokeWidth) s.border = `${st.strokeWidth}px solid ${st.stroke}`;
  if (st.shadow) {
    const sh = st.shadow;
    s.boxShadow = typeof sh === "string" ? sh : `${sh.x || 0}px ${sh.y || 0}px ${sh.blur || 0}px ${sh.color || "rgba(0,0,0,.5)"}`;
  }
  if (st.blur) s.backdropFilter = `blur(${st.blur}px)`;
  if (st.radius) s.overflow = "hidden";
}

function getPath(obj: any, path: string): any {
  if (!path) return obj;
  return path.split(".").reduce((o, k) => (o === undefined || o === null ? undefined : o[k]), obj);
}

export function esc(s: any): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

/** Epoch ms for a naive local "YYYY-MM-DDTHH:MM" in the given timezone. */
export function zonedToEpoch(local: string, tz: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(local);
  if (!m) return NaN;
  const guess = Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  const lt = localTimeIn(guess, tz);
  const [y, mo, d] = lt.date.split("-").map(Number);
  const asUtc = Date.UTC(y, mo - 1, d, 0, 0, 0) + Math.round(lt.minutes * 60) * 1000;
  return guess - (asUtc - guess);
}

// --------------------------------------------------------------------------------------------
// Widgets
// --------------------------------------------------------------------------------------------
export type Widget = { el: HTMLElement; tick?: (now: number) => void; dispose?: () => void; video?: HTMLVideoElement };

function mediaNode(ctx: RenderContext, mediaId: number | null | undefined, fit: string, kind?: string, opts: any = {}): Widget {
  const wrap = document.createElement("div");
  wrap.className = "sm-fill";
  const url = mediaId ? ctx.blobUrl(mediaId) : null;
  const entry = mediaId ? ctx.manifest().media[String(mediaId)] : undefined;
  if (entry && isExpired(entry, ctx.now())) return { el: wrap }; // expired: leave the space empty
  if (!url || !entry) {
    wrap.className += " sm-missing";
    return { el: wrap };
  }
  const k = kind || entry.kind;
  if (k === "audio" || (entry.kind === "audio" && k !== "image")) {
    // Audio: plays through the selected output; shows an optional cover image or nothing.
    const a = document.createElement("audio");
    a.src = url;
    a.volume = Math.max(0, Math.min(1, ctx.volume() / 100));
    a.muted = ctx.volume() === 0;
    a.loop = !!opts.loop;
    a.autoplay = true;
    routeAudio(ctx, a);
    wrap.appendChild(a);
    if (opts.cover) wrap.appendChild(Object.assign(document.createElement("img"), { src: opts.cover, className: "sm-fill", alt: "" }));
    a.play().catch(() => ctx.log("warn", "audio autoplay blocked; the platform needs autoplay with sound enabled"));
    return { el: wrap, video: a as any, dispose: () => { a.pause(); a.removeAttribute("src"); a.load(); } };
  }
  if (k === "video") {
    const v = document.createElement("video");
    v.src = url;
    v.muted = opts.muted !== false || ctx.volume() === 0;
    v.volume = Math.max(0, Math.min(1, ctx.volume() / 100));
    v.loop = !!opts.loop;
    v.autoplay = true;
    v.setAttribute("playsinline", "");
    v.style.objectFit = fit;
    v.className = "sm-fill";
    routeAudio(ctx, v);
    wrap.appendChild(v);
    const p = v.play();
    if (p && p.catch) p.catch(() => { v.muted = true; v.play().catch(() => undefined); });
    return { el: wrap, video: v, dispose: () => { v.pause(); v.removeAttribute("src"); v.load(); } };
  }
  const img = document.createElement("img");
  img.src = url;
  img.style.objectFit = fit;
  img.className = "sm-fill";
  img.alt = "";
  wrap.appendChild(img);
  return { el: wrap };
}

function routeAudio(ctx: RenderContext, m: HTMLMediaElement) {
  const sink = ctx.audioSink?.();
  if (sink && (m as any).setSinkId) (m as any).setSinkId(sink).catch(() => undefined);
}

function clockWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  const p = e.props || {};
  const tick = (now: number) => {
    const opts: Intl.DateTimeFormatOptions = { timeZone: p.timezone || ctx.timezone(), hour: "2-digit", minute: "2-digit",
      hour12: p.format === "12h" };
    if (p.seconds) opts.second = "2-digit";
    el.textContent = new Intl.DateTimeFormat(p.locale || "en-AU", opts).format(new Date(now));
  };
  return { el, tick };
}

function dateWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  const p = e.props || {};
  let last = "";
  const tick = (now: number) => {
    const style = p.style || "long";
    const opts: Intl.DateTimeFormatOptions = style === "short"
      ? { timeZone: ctx.timezone(), day: "numeric", month: "short", year: "numeric" }
      : { timeZone: ctx.timezone(), weekday: "long", day: "numeric", month: "long", year: "numeric" };
    const s = new Intl.DateTimeFormat(p.locale || "en-AU", opts).format(new Date(now));
    if (s !== last) {
      el.textContent = last = s;
      // Dates change length (May vs September), so shrink to fit like text does.
      const size = Number(e.style?.fontSize);
      if (size && e.style?.autofit !== false) scheduleFit(el, size);
    }
  };
  return { el, tick };
}

function rssItems(data: any): any[] {
  if (!data) return [];
  if (Array.isArray(data.items)) return data.items;
  if (Array.isArray(data.rows)) return data.rows.map((r: any) => ({ title: Object.values(r).join(" — ") }));
  if (Array.isArray(data)) return data.map((x: any) => (typeof x === "string" ? { title: x } : x));
  return [];
}

function tickerWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-ticker";
  const inner = document.createElement("div");
  inner.className = "sm-ticker-inner";
  el.appendChild(inner);
  const p = e.props || {};
  let lastText = "";
  const refresh = () => {
    const items = p.datasource_id ? rssItems(ctx.datasource(p.datasource_id)) : [];
    const text = items.length ? items.map((i) => i.title).join(p.separator || "  •  ") : (p.text || p.fallback || "");
    if (text === lastText) return;
    lastText = text;
    inner.textContent = text + (p.separator || "  •  ");
    const speed = Math.max(20, Number(p.speed) || 100); // px per second
    requestAnimationFrame(() => {
      const width = inner.scrollWidth + el.clientWidth;
      inner.style.animationDuration = `${Math.max(5, width / speed)}s`;
    });
  };
  refresh();
  const t = setInterval(refresh, 15000);
  return { el, dispose: () => clearInterval(t) };
}

function rssWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-rss";
  const p = e.props || {};
  let idx = 0;
  const show = () => {
    const items = rssItems(ctx.datasource(p.datasource_id));
    if (!items.length) { el.innerHTML = `<div class="sm-rss-title">${esc(p.fallback || "No news available")}</div>`; return; }
    const it = items[idx++ % items.length];
    el.innerHTML = `${p.show_image && it.image ? `<img class="sm-rss-img" src="${esc(it.image)}" alt="">` : ""}
      <div class="sm-rss-text"><div class="sm-rss-title">${esc(it.title)}</div>
      ${p.show_summary && it.summary ? `<div class="sm-rss-summary">${esc(String(it.summary).replace(/<[^>]+>/g, ""))}</div>` : ""}</div>`;
    el.firstElementChild?.classList.add("sm-anim-in-fade");
  };
  show();
  const t = setInterval(show, Math.max(3, Number(p.rotate_s) || 10) * 1000);
  return { el, dispose: () => clearInterval(t) };
}

const WMO_ICON: Record<number, string> = { 0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️", 45: "🌫️", 48: "🌫️", 51: "🌦️", 53: "🌦️", 55: "🌧️",
  61: "🌦️", 63: "🌧️", 65: "🌧️", 71: "🌨️", 73: "🌨️", 75: "❄️", 80: "🌦️", 81: "🌧️", 82: "⛈️", 95: "⛈️", 96: "⛈️", 99: "⛈️" };

function weatherWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-weather";
  const p = e.props || {};
  const render = () => {
    const d = ctx.datasource(p.datasource_id);
    if (!d || !d.current) { el.innerHTML = `<div class="sm-weather-empty">${esc(p.fallback || "Weather unavailable")}</div>`; return; }
    const unit = d.units === "imperial" ? "°F" : "°C";
    const days = (d.daily || []).slice(0, p.mode === "current" ? 0 : 7);
    el.innerHTML = `<div class="sm-weather-now"><span class="sm-weather-icon">${WMO_ICON[d.current.code] || ""}</span>
      <span class="sm-weather-temp">${Math.round(d.current.temp)}${unit}</span>
      <span class="sm-weather-sum">${esc(d.current.summary)}<br><small>${esc(d.location || "")}</small></span></div>
      <div class="sm-weather-days">${days.map((x: any) => `<div class="sm-weather-day"><div>${esc(new Date(x.date + "T00:00:00").toLocaleDateString("en-AU", { weekday: "short" }))}</div>
        <div class="sm-weather-di">${WMO_ICON[x.code] || ""}</div><div>${Math.round(x.max)}° / ${Math.round(x.min)}°</div></div>`).join("")}</div>`;
  };
  render();
  const t = setInterval(render, 60000);
  return { el, dispose: () => clearInterval(t) };
}

export function iframeWidget(src: string | null, srcdoc?: string, refreshS?: number): Widget {
  const f = document.createElement("iframe");
  f.className = "sm-fill sm-iframe";
  f.setAttribute("allow", "autoplay; fullscreen");
  if (srcdoc !== undefined) {
    f.setAttribute("sandbox", "allow-scripts");
    f.srcdoc = srcdoc;
  } else if (src) {
    f.setAttribute("sandbox", "allow-scripts allow-same-origin allow-popups allow-forms allow-presentation");
    f.src = src;
  }
  const wrap = document.createElement("div");
  wrap.className = "sm-fill";
  wrap.appendChild(f);
  // Note: remote pages need network; when offline the frame shows the browser error page, so we
  // overlay a neutral fallback.
  const off = document.createElement("div");
  off.className = "sm-offline-overlay";
  off.textContent = "Content unavailable offline";
  wrap.appendChild(off);
  const upd = () => { off.style.display = navigator.onLine || srcdoc !== undefined ? "none" : "flex"; };
  upd();
  window.addEventListener("online", upd);
  window.addEventListener("offline", upd);
  let t: any = null;
  if (refreshS && src) t = setInterval(() => { if (navigator.onLine) f.src = src; }, refreshS * 1000);
  return { el: wrap, dispose: () => { if (t) clearInterval(t); window.removeEventListener("online", upd); window.removeEventListener("offline", upd); f.src = "about:blank"; } };
}

function tableWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-table-wrap";
  const p = e.props || {};
  const st = e.style || {};
  const render = () => {
    const d = ctx.datasource(p.datasource_id);
    let rows: any[] = [];
    if (d && Array.isArray(d.rows)) rows = d.rows;
    else if (Array.isArray(d)) rows = d;
    else if (d && Array.isArray(d.items)) rows = d.items;
    const cols: string[] = p.columns && p.columns.length ? p.columns : rows.length ? Object.keys(rows[0]) : [];
    if (!rows.length) { el.innerHTML = `<div class="sm-table-empty">${esc(p.fallback || "No data")}</div>`; return; }
    el.innerHTML = `<table class="sm-table"><thead><tr style="background:${esc(st.headerFill || "rgba(255,255,255,.15)")}">${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
      <tbody>${rows.slice(0, p.max_rows || 20).map((r, i) => `<tr style="background:${i % 2 ? "transparent" : esc(st.rowFill || "rgba(255,255,255,.05)")}">${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  };
  render();
  const t = setInterval(render, 15000);
  return { el, dispose: () => clearInterval(t) };
}

function valueWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  const p = e.props || {};
  const render = () => {
    const v = getPath(ctx.datasource(p.datasource_id), p.path || "");
    el.textContent = v === undefined || v === null || typeof v === "object" ? (p.fallback ?? "--") : `${p.prefix || ""}${v}${p.suffix || ""}`;
  };
  render();
  const t = setInterval(render, 5000);
  return { el, dispose: () => clearInterval(t) };
}

function playlistZone(ctx: RenderContext, e: LayoutElement, depth: number): Widget {
  const el = document.createElement("div");
  el.className = "sm-fill sm-zone";
  const pl = ctx.manifest().playlists[String((e.props || {}).playlist_id)];
  if (!pl || !pl.items.length) return { el };
  let current: Slide | null = null;
  let timer: any = null;
  let i = 0;
  const items = pl.shuffle ? shuffled(pl.items) : pl.items;
  const next = () => {
    const it = items[i++ % items.length];
    const slide = renderItem(ctx, it, depth + 1);
    if (!slide) { timer = setTimeout(next, 1000); return; }
    present(el, slide, current, it.transition);
    current = slide;
    timer = setTimeout(next, it.duration_ms);
  };
  next();
  return { el, tick: (n) => current?.tick?.(n), dispose: () => { clearTimeout(timer); current?.dispose(); } };
}

export const TEXT_TYPES = ["text", "clock", "date", "countdown", "countup", "datavalue", "ticker", "rss", "weather", "datatable",
  "quote", "menu", "wayfinding", "calendar", "social"];

export function buildElement(ctx: RenderContext, e: LayoutElement, depth: number): Widget | null {
  const p = e.props || {};
  const st = e.style || {};
  let w: Widget;
  switch (e.type) {
    case "text": {
      const el = document.createElement("div");
      el.className = "sm-text";
      el.textContent = String(p.text ?? "");
      w = { el };
      break;
    }
    case "shape": {
      const el = document.createElement("div");
      if (p.shape === "ellipse") el.style.borderRadius = "50%";
      if (p.shape === "line") { el.style.height = px(Math.max(1, st.strokeWidth || 4)); el.style.background = st.stroke || st.fill || "#fff"; }
      w = { el };
      break;
    }
    case "image": w = mediaNode(ctx, p.media_id, p.fit || "cover", "image"); break;
    case "video": w = mediaNode(ctx, p.media_id, p.fit || "cover", "video", { muted: p.muted !== false, loop: p.loop !== false }); break;
    case "audio": w = mediaNode(ctx, p.media_id, "contain", "audio", { loop: p.loop !== false }); w.el.style.pointerEvents = "none"; break;
    case "clock": w = p.style === "analog" ? analogClock(ctx, e) : clockWidget(ctx, e); break;
    case "countup": w = countupWidget(ctx, e); break;
    case "quote": w = quoteWidget(ctx, e); break;
    case "radar": w = radarWidget(ctx, e); break;
    case "slides": w = slidesWidget(ctx, e); break;
    case "office": w = officeWidget(ctx, e); break;
    case "menu": w = menuWidget(ctx, e); break;
    case "wayfinding": w = wayfindingWidget(ctx, e); break;
    case "calendar": w = calendarWidget(ctx, e); break;
    case "social": w = socialWidget(ctx, e); break;
    case "date": w = dateWidget(ctx, e); break;
    case "countdown": w = countdownWidget(ctx, e); break;
    case "qr": {
      const el = document.createElement("div");
      el.className = "sm-qr";
      el.innerHTML = p.svg || "";
      w = { el };
      break;
    }
    case "ticker": w = tickerWidget(ctx, e); break;
    case "rss": w = rssWidget(ctx, e); break;
    case "weather": w = weatherWidget(ctx, e); break;
    case "webpage": w = iframeWidget(p.url || null, undefined, p.refresh_s); break;
    case "youtube": {
      const id = youtubeId(ctx, p).replace(/[^A-Za-z0-9_-]/g, "");
      w = iframeWidget(`https://www.youtube-nocookie.com/embed/${id}?autoplay=1&mute=1&loop=1&playlist=${id}&controls=0&rel=0`);
      break;
    }
    case "html": w = iframeWidget(null, String(p.html || "")); break;
    case "powerbi": {
      const ds = p.datasource_id ? ctx.datasource(p.datasource_id) : null;
      w = iframeWidget(p.embed_url || ds?.embed_url || null, undefined, p.refresh_s);
      break;
    }
    case "datatable": w = tableWidget(ctx, e); break;
    case "datavalue": w = valueWidget(ctx, e); break;
    case "playlist": w = depth < 2 ? playlistZone(ctx, e, depth) : { el: document.createElement("div") }; break;
    default: return null;
  }
  w.el.classList.add("sm-el", `sm-el-${e.type}`);
  applyBox(w.el, e);
  applyBoxStyle(w.el, st);
  if (TEXT_TYPES.indexOf(e.type) >= 0) applyTextStyle(w.el, st);
  if (e.type === "ticker") { w.el.style.display = "block"; w.el.style.whiteSpace = "nowrap"; }
  if (e.type === "menu") w.el.style.display = "block";
  if (e.type === "text" && st.fontSize && st.autofit !== false) scheduleFit(w.el, Number(st.fontSize));
  return w;
}

function animate(el: HTMLElement, kind: string | undefined, dir: "in" | "out", ms = 600, delay = 0) {
  if (!kind || kind === "none") return;
  el.style.animationDuration = `${ms}ms`;
  el.style.animationDelay = `${delay}ms`;
  el.style.animationFillMode = "both";
  el.classList.add(`sm-anim-${dir}-${kind}`);
}

const p0 = (e: LayoutElement) => e.props || {};

export function renderLayout(ctx: RenderContext, layout: Layout, depth = 0): Slide {
  const stage = document.createElement("div");
  stage.className = "sm-layout";
  stage.style.width = px(layout.width);
  stage.style.height = px(layout.height);
  const doc = layout.document || { elements: [] };
  const bg = doc.background || {};
  stage.style.background = bg.gradient || bg.color || "#000";
  const widgets: Widget[] = [];
  const timers: any[] = [];
  const nodes = new Map<string, HTMLElement>();
  if (bg.media_id) {
    const m = mediaNode(ctx, bg.media_id, bg.fit || "cover", undefined, { loop: true });
    stage.appendChild(m.el);
    widgets.push(m);
  }
  for (const e of doc.elements || []) {
    if (e.hidden) continue;
    const w = buildElement(ctx, e, depth);
    if (!w) continue;
    const tl = e.timeline || {};
    const start = Math.max(0, tl.start_ms || 0);
    const anim = e.animation || {};
    // Animations use `transform`, which would replace a rotation; rotated elements get a wrapper
    // that carries the box and rotation while the animation runs on the inner element.
    let node = w.el;
    if (e.rotation) {
      node = document.createElement("div");
      node.className = "sm-rot";
      applyBox(node, e);
      node.style.opacity = "";
      w.el.style.transform = "";
      node.appendChild(w.el);
    }
    nodes.set(e.id, node);
    if (p0(e).start_hidden) node.style.display = "none";
    if (e.actions && e.actions.length) {
      node.classList.add("sm-touch");
      node.addEventListener("click", (ev) => {
        ev.stopPropagation();
        for (const a of e.actions as TouchAction[]) {
          if (a.do === "show" || a.do === "hide" || a.do === "toggle") {
            const t = nodes.get(String(a.target));
            if (!t) continue;
            const visible = t.style.display !== "none";
            t.style.display = a.do === "show" || (a.do === "toggle" && !visible) ? "" : "none";
            if (t.style.display === "" && a.duration_s) timers.push(setTimeout(() => { t.style.display = "none"; }, a.duration_s * 1000));
          } else if (ctx.action) ctx.action(a);
        }
      });
    }
    const show = () => {
      stage.appendChild(node);
      animate(w.el, anim.in, "in", anim.duration_ms, anim.delay_ms);
    };
    if (start > 0) timers.push(setTimeout(show, start)); else show();
    if (tl.end_ms && tl.end_ms > start) {
      timers.push(setTimeout(() => {
        const cls: string[] = [];
        w.el.classList.forEach((c) => { if (c.indexOf("sm-anim-in-") === 0) cls.push(c); });
        cls.forEach((c) => w.el.classList.remove(c));
        if (anim.out && anim.out !== "none") {
          animate(w.el, anim.out, "out", anim.duration_ms);
          setTimeout(() => node.remove(), anim.duration_ms || 600);
        } else node.remove();
      }, tl.end_ms));
    }
    widgets.push(w);
  }
  // Fit the layout into its container (scale preserving aspect ratio).
  const holder = document.createElement("div");
  holder.className = "sm-fill sm-layout-holder";
  holder.appendChild(stage);
  const fit = () => {
    const W = holder.clientWidth || holder.parentElement?.clientWidth || layout.width;
    const H = holder.clientHeight || holder.parentElement?.clientHeight || layout.height;
    const s = Math.min(W / layout.width, H / layout.height);
    stage.style.transform = `translate(${(W - layout.width * s) / 2}px, ${(H - layout.height * s) / 2}px) scale(${s})`;
  };
  requestAnimationFrame(fit);
  const ro = (window as any).ResizeObserver ? new (window as any).ResizeObserver(fit) : null;
  if (ro) ro.observe(holder); else window.addEventListener("resize", fit);
  const tick = (now: number) => { for (const w of widgets) w.tick?.(now); };
  tick(ctx.now());
  return {
    el: holder, tick,
    dispose: () => { timers.forEach(clearTimeout); widgets.forEach((w) => w.dispose?.()); if (ro) ro.disconnect(); else window.removeEventListener("resize", fit); },
  };
}

export function renderMedia(ctx: RenderContext, entry: MediaEntry, fit: string, loop = false): Slide {
  const w = mediaNode(ctx, entry.id, fit, entry.kind, { muted: ctx.volume() === 0, loop });
  w.el.classList.add("sm-media");
  return { el: w.el, video: w.video, dispose: () => w.dispose?.() };
}

export function renderItem(ctx: RenderContext, it: PlaylistItem, depth = 0): Slide | null {
  const man = ctx.manifest();
  if (it.type === "media") {
    const m = man.media[String(it.ref)];
    return m ? renderMedia(ctx, m, it.fit || "contain") : null;
  }
  const lay = man.layouts[String(it.ref)];
  return lay ? renderLayout(ctx, lay, depth) : null;
}

/** Put `next` into `container` with a transition and dispose `prev` afterwards. */
export function present(container: HTMLElement, next: Slide, prev: Slide | null, transition = "fade", ms = 600) {
  next.el.classList.add("sm-slide");
  if (transition && transition !== "none" && prev) {
    next.el.style.animationDuration = `${ms}ms`;
    next.el.classList.add(`sm-anim-in-${transition}`);
  }
  container.appendChild(next.el);
  if (prev) {
    const old = prev;
    setTimeout(() => { old.dispose(); old.el.remove(); }, transition && transition !== "none" ? ms : 0);
  }
}

export type { Playlist };
