// Venue Event Mode on screen: room door screens and wayfinding screens.
//
// Used by the player (data from the cached manifest, so it keeps working offline for the week of
// bookings it holds) and by the standalone web page (data from /venue/display/<token>/data.json).
// The selection rules mirror server/signmaster/venue.py and are tested in test/venue.test.ts.

export const ARROWS = ["up", "up_right", "right", "down_right", "down", "down_left", "left", "up_left"];
export const ORIENT_DEG: Record<string, number> = { landscape: 0, portrait: 90, landscape_flipped: 180, portrait_flipped: 270 };

export interface VenueEntry {
  id: number; client_name: string; title?: string | null; logo_media_id?: number | null; background_id?: number | null;
  room_ids: number[]; show_ms: number; start_ms: number; end_ms: number; hide_ms: number; start_label: string; end_label: string;
}
export interface VenueRoute { arrow: string; via: "same" | "lift" | "stairs"; target_level?: string | null }
export interface VenueRoom { id: number; name: string; level?: string | null; background_id?: number | null; closed?: boolean; route?: VenueRoute | null }
export interface VenueBackground { id: number; kind: "media" | "color" | "gradient"; media_id?: number | null; value?: string | null }
export interface VenueData {
  role?: string; kind?: string; error?: string; timezone?: string; mounted?: string | null;
  room?: { id: number; name: string; background_id?: number | null } | null;
  location?: { id: number; name: string; level?: string | null; accessible_only?: boolean } | null;
  rooms: Record<string, VenueRoom>; entries: VenueEntry[]; backgrounds: Record<string, VenueBackground>;
  settings: { idle: string; page_seconds: number; time_format: string; available_text: string; default_background_id?: number | null; language?: string };
}
export interface VenueOptions { orientation: string; textScale: number; safe: { top: number; right: number; bottom: number; left: number } }

// ------------------------------------------------------------------ pure logic
export function rotateArrow(arrow: string, degrees: number): string {
  const i = ARROWS.indexOf(arrow);
  if (i < 0) return arrow;
  const steps = Math.round((((degrees % 360) + 360) % 360) / 45);
  return ARROWS[(i + steps) % 8];
}

/** The arrow to draw so it points the stated way in the room (see venue.py content_arrow). */
export function contentArrow(arrow: string, current: string, mounted?: string | null): string {
  const m = ORIENT_DEG[mounted || current] || 0;
  const c = ORIENT_DEG[current] || 0;
  return rotateArrow(arrow, m - c);
}

export function doorBooking(entries: VenueEntry[], roomId: number, now: number): VenueEntry | null {
  const mine = entries.filter((e) => e.room_ids.indexOf(roomId) >= 0 && e.show_ms <= now && now < e.hide_ms);
  if (!mine.length) return null;
  const running = mine.filter((e) => e.start_ms <= now && now < e.end_ms);
  if (running.length) return running.reduce((a, b) => (b.start_ms > a.start_ms ? b : a));
  const upcoming = mine.filter((e) => e.start_ms > now);
  if (upcoming.length) return upcoming.reduce((a, b) => (b.start_ms < a.start_ms ? b : a));
  return mine.reduce((a, b) => (b.end_ms > a.end_ms ? b : a));
}

export interface WayRow extends VenueEntry { room_id: number; room_name: string }
export function wayfindingRows(entries: VenueEntry[], now: number, rooms: Record<string, VenueRoom>): WayRow[] {
  const rows: WayRow[] = [];
  for (const e of entries) {
    if (!(e.show_ms <= now && now < e.hide_ms)) continue;
    for (const rid of e.room_ids) {
      const room = rooms[String(rid)];
      if (room) rows.push({ ...e, room_id: rid, room_name: room.name });
    }
  }
  rows.sort((a, b) => a.start_ms - b.start_ms || a.room_name.toLowerCase().localeCompare(b.room_name.toLowerCase())
    || a.client_name.toLowerCase().localeCompare(b.client_name.toLowerCase()));
  return rows;
}

export function paginate(n: number, perPage: number): Array<[number, number]> {
  const per = Math.max(1, Math.floor(perPage));
  const out: Array<[number, number]> = [];
  for (let i = 0; i < n; i += per) out.push([i, Math.min(i + per, n)]);
  return out.length ? out : [[0, 0]];
}

export function perPage(availablePx: number, rowPx: number): number {
  return Math.max(1, Math.floor(availablePx / Math.max(1, rowPx)));
}

/** Text colour that reads on a background colour (#rgb / #rrggbb), by WCAG relative luminance. */
export function inkFor(bg: string): string {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec((bg || "").trim());
  if (!m) return "#fff";
  let hex = m[1];
  if (hex.length === 3) hex = hex.split("").map((c) => c + c).join("");
  const ch = [0, 2, 4].map((i) => parseInt(hex.substr(i, 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)));
  const L = 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  return (1.05) / (L + 0.05) >= (L + 0.05) / 0.05 ? "#fff" : "#111";
}

// ------------------------------------------------------------------- drawing
const SVG = "http://www.w3.org/2000/svg";
function el(tag: string, cls?: string, text?: string): HTMLElement {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function svg(paths: string, viewBox = "0 0 100 100", cls = ""): SVGElement {
  const s = document.createElementNS(SVG, "svg");
  s.setAttribute("viewBox", viewBox);
  s.setAttribute("aria-hidden", "true");
  if (cls) s.setAttribute("class", cls);
  s.innerHTML = paths;
  return s;
}
export function arrowIcon(arrow: string): SVGElement {
  const s = svg('<path d="M50 6 L92 50 L66 50 L66 94 L34 94 L34 50 L8 50 Z" fill="currentColor"/>', "0 0 100 100", "vn-arrow");
  (s as any).style.transform = `rotate(${Math.max(0, ARROWS.indexOf(arrow)) * 45}deg)`;
  s.setAttribute("data-arrow", arrow);
  return s;
}
function liftIcon(): SVGElement {
  return svg('<rect x="14" y="8" width="72" height="84" rx="6" fill="none" stroke="currentColor" stroke-width="7"/>'
    + '<path d="M32 40 L42 26 L52 40 Z M48 60 L58 74 L68 60 Z" fill="currentColor"/>', "0 0 100 100", "vn-via");
}
function stairsIcon(): SVGElement {
  return svg('<path d="M8 88 H30 V68 H50 V48 H70 V28 H92" fill="none" stroke="currentColor" stroke-width="9" stroke-linejoin="round"/>', "0 0 100 100", "vn-via");
}

/** Shrinks an element's font until its text fits its box (never below minPx). */
export function fitText(e: HTMLElement, maxPx: number, minPx: number) {
  let lo = minPx, hi = maxPx;
  e.style.fontSize = `${hi}px`;
  if (e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1) return;
  for (let i = 0; i < 12 && hi - lo > 0.5; i++) {
    const mid = (lo + hi) / 2;
    e.style.fontSize = `${mid}px`;
    if (e.scrollWidth <= e.clientWidth + 1 && e.scrollHeight <= e.clientHeight + 1) lo = mid; else hi = mid;
  }
  e.style.fontSize = `${lo}px`;
}

export class VenueView {
  root: HTMLElement;
  private current: HTMLElement | null = null;
  private key = "";
  private dataSig = "";
  private version = 0;
  private page = 0;
  private pageAt = 0;
  private pages: Array<[number, number]> = [[0, 0]];
  private rows: WayRow[] = [];
  data: VenueData | null = null;
  opts: VenueOptions = { orientation: "landscape", textScale: 1, safe: { top: 0, right: 0, bottom: 0, left: 0 } };

  constructor(private host: HTMLElement, private mediaUrl: (id: number) => { url: string; video?: boolean } | null) {
    this.root = el("div", "vn-root");
    this.root.style.display = "none";
    host.appendChild(this.root);
  }

  /** Same data again (a routine refresh) changes nothing on screen: no rebuild, no crossfade. */
  set(data: VenueData | null) {
    const sig = data ? JSON.stringify(data) : "";
    this.data = data;
    if (sig !== this.dataSig) { this.dataSig = sig; this.version++; }
  }

  setOptions(o: Partial<VenueOptions>) {
    const next = { ...this.opts, ...o, safe: { ...this.opts.safe, ...(o.safe || {}) } };
    if (JSON.stringify(next) !== JSON.stringify(this.opts)) this.version++;
    this.opts = next;
  }

  get active(): boolean { return !!this.data && !this.data.error; }

  hide() { this.root.style.display = "none"; }

  /** False when a room door has no booking and the venue chose to show its usual content instead. */
  wantsScreen(now: number): boolean {
    const d = this.data;
    if (!d) return false;
    if (d.error) return true;
    if (d.settings.idle !== "fallback") return true;
    if ((d.role || d.kind) === "door" && d.room) return !!doorBooking(d.entries, d.room.id, now);
    return wayfindingRows(d.entries, now, d.rooms).length > 0;
  }

  /** Called every half second. Rebuilds only when what's on screen should change. */
  tick(now: number) {
    const d = this.data;
    if (!d) { this.hide(); return; }
    this.root.style.display = "block";
    const w = this.host.clientWidth || window.innerWidth, h = this.host.clientHeight || window.innerHeight;
    const role = d.role || d.kind;
    let key: string;
    let build: () => HTMLElement;
    if (d.error) {
      key = "err|" + d.error;
      build = () => this.message(d.error!);
    } else if (role === "door" && d.room) {
      const b = doorBooking(d.entries, d.room.id, now);
      key = `door|${w}x${h}|${b ? b.id + ":" + b.start_label + b.end_label + b.client_name + (b.logo_media_id || "") + (b.title || "") : "idle"}|${this.optKey()}`;
      build = () => this.door(d, b, w, h);
    } else {
      const rows = wayfindingRows(d.entries, now, d.rooms);
      const sig = rows.map((r) => `${r.id}:${r.room_id}:${r.client_name}:${r.start_label}:${JSON.stringify(d.rooms[String(r.room_id)]?.route || null)}`).join(",");
      if (sig !== this.rows.map((r) => `${r.id}:${r.room_id}:${r.client_name}:${r.start_label}:${JSON.stringify(d.rooms[String(r.room_id)]?.route || null)}`).join(",")) {
        this.rows = rows;
        this.page = 0;
        this.pageAt = now;
      }
      const sec = Math.max(3, d.settings.page_seconds || 10) * 1000;
      if (this.pages.length > 1 && now - this.pageAt >= sec) { this.page = (this.page + 1) % this.pages.length; this.pageAt = now; }
      key = `way|${w}x${h}|${sig}|${this.page}|${this.optKey()}`;
      build = () => this.wayfinding(d, w, h);
    }
    key += "|v" + this.version;
    if (key === this.key) return;
    this.key = key;
    this.swap(build());
  }

  private optKey() { return `${this.opts.orientation}|${this.opts.textScale}|${JSON.stringify(this.opts.safe)}`; }

  /** New view fades in over the old one, then the old one is removed: no blank frame between bookings. */
  private swap(next: HTMLElement) {
    const prev = this.current;
    // A fade still in progress: drop anything older than the view being replaced.
    for (const old of Array.from(this.root.children)) if (old !== prev) this.root.removeChild(old);
    next.style.opacity = prev ? "0" : "1";
    this.root.appendChild(next);
    this.current = next;
    this.afterLayout(next);
    if (prev) {
      requestAnimationFrame(() => { next.style.opacity = "1"; });
      setTimeout(() => { if (prev.parentNode) prev.parentNode.removeChild(prev); }, 450);
    }
  }

  private afterLayout(view: HTMLElement) {
    const fits = view.querySelectorAll<HTMLElement>("[data-fit]");
    for (let i = 0; i < fits.length; i++) {
      const [max, min] = (fits[i].getAttribute("data-fit") || "40,10").split(",").map(Number);
      fitText(fits[i], max, min);
    }
  }

  private unit(w: number, h: number) { return (Math.min(w, h) / 100) * (this.opts.textScale || 1); }

  private frame(d: VenueData, bgId: number | null | undefined, w: number, h: number, cls: string): { view: HTMLElement; safe: HTMLElement; ink: string } {
    const view = el("div", `vn-view ${cls} ${w >= h ? "vn-land" : "vn-port"}`);
    const u = this.unit(w, h);
    view.style.setProperty("--u", `${u}px`);
    const bgEl = el("div", "vn-bg");
    const bg = (bgId && d.backgrounds[String(bgId)]) || (d.settings.default_background_id ? d.backgrounds[String(d.settings.default_background_id)] : null);
    let ink = "#fff";
    if (bg && bg.kind === "media" && bg.media_id) {
      const src = this.mediaUrl(bg.media_id);
      if (src) {
        const isVideo = !!src.video;
        const m = el(isVideo ? "video" : "img") as HTMLImageElement & HTMLVideoElement;
        m.src = src.url;
        if (isVideo) { m.muted = true; m.loop = true; m.autoplay = true; m.setAttribute("playsinline", ""); }
        bgEl.appendChild(m);
        bgEl.appendChild(el("div", "vn-scrim"));  // keeps text readable over busy pictures
      }
    } else if (bg && bg.value) {
      bgEl.style.background = bg.value;
      ink = bg.kind === "color" ? inkFor(bg.value) : "#fff";
      if (bg.kind === "gradient") bgEl.appendChild(el("div", "vn-scrim vn-scrim-soft"));
    }
    view.appendChild(bgEl);
    view.style.color = ink;
    const s = this.opts.safe;
    const safe = el("div", "vn-safe");
    safe.style.left = `${s.left}%`; safe.style.right = `${s.right}%`; safe.style.top = `${s.top}%`; safe.style.bottom = `${s.bottom}%`;
    view.appendChild(safe);
    return { view, safe, ink };
  }

  private logo(id: number | null | undefined, name: string, cls: string): HTMLElement {
    const box = el("div", cls);
    const url = id ? this.mediaUrl(id)?.url : null;
    if (url) {
      const img = el("img") as HTMLImageElement;
      img.alt = name;
      img.src = url;
      img.onerror = () => { box.innerHTML = ""; box.appendChild(this.monogram(name)); };
      box.appendChild(img);
    } else {
      box.appendChild(this.monogram(name));  // no logo: the client's initials, never a broken image
    }
    return box;
  }

  private monogram(name: string): HTMLElement {
    const letters = name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
    return el("div", "vn-mono", letters);
  }

  private message(text: string): HTMLElement {
    const v = el("div", "vn-view vn-msg");
    v.appendChild(el("div", "vn-msg-t", text));
    return v;
  }

  private door(d: VenueData, b: VenueEntry | null, w: number, h: number): HTMLElement {
    const room = d.room!;
    if (!b) {
      const { view, safe } = this.frame(d, room.background_id, w, h, "vn-door vn-idle");
      const name = el("div", "vn-idle-room", room.name);
      name.setAttribute("data-fit", `${Math.round(this.unit(w, h) * 14)},${Math.round(this.unit(w, h) * 4)}`);
      safe.appendChild(name);
      safe.appendChild(el("div", "vn-idle-state", d.settings.available_text || "Available"));
      return view;
    }
    const { view, safe } = this.frame(d, b.background_id || room.background_id, w, h, "vn-door");
    const u = this.unit(w, h);
    safe.appendChild(el("div", "vn-door-room", room.name));
    const main = el("div", "vn-door-main");
    main.appendChild(this.logo(b.logo_media_id, b.client_name, "vn-door-logo"));
    const text = el("div", "vn-door-text");
    const client = el("div", "vn-door-client", b.client_name);
    client.setAttribute("data-fit", `${Math.round(u * (w >= h ? 9 : 10))},${Math.round(u * 3)}`);
    text.appendChild(client);
    if (b.title) {
      const t = el("div", "vn-door-title", b.title);
      t.setAttribute("data-fit", `${Math.round(u * 5)},${Math.round(u * 2.4)}`);
      text.appendChild(t);
    }
    main.appendChild(text);
    safe.appendChild(main);
    safe.appendChild(el("div", "vn-door-time", `${b.start_label} – ${b.end_label}`));
    return view;
  }

  private direction(route: VenueRoute | null | undefined): HTMLElement {
    const box = el("div", "vn-dir");
    if (!route) { box.appendChild(el("div", "vn-dir-none", "Ask at reception")); return box; }
    const arrow = contentArrow(route.arrow, this.opts.orientation, this.data?.mounted);
    if (route.via === "same") {
      box.appendChild(arrowIcon(arrow));
      return box;
    }
    box.classList.add("vn-dir-level");
    box.appendChild(route.via === "lift" ? liftIcon() : stairsIcon());
    const t = el("div", "vn-dir-text");
    t.appendChild(el("div", "vn-dir-how", route.via === "lift" ? "Lift" : "Stairs"));
    if (route.target_level) t.appendChild(el("div", "vn-dir-level-name", route.target_level));
    box.appendChild(t);
    box.appendChild(arrowIcon(arrow));
    return box;
  }

  private row(r: WayRow, d: VenueData): HTMLElement {
    const room = d.rooms[String(r.room_id)];
    const row = el("div", "vn-row" + (room?.closed ? " vn-row-closed" : ""));
    row.appendChild(this.logo(r.logo_media_id, r.client_name, "vn-row-logo"));
    const text = el("div", "vn-row-text");
    const c = el("div", "vn-row-client", r.client_name);
    text.appendChild(c);
    const meta = el("div", "vn-row-meta");
    meta.appendChild(el("span", "vn-row-room", room?.name || r.room_name));
    if (room?.level) meta.appendChild(el("span", "vn-row-level", room.level));
    meta.appendChild(el("span", "vn-row-time", `${r.start_label} – ${r.end_label}`));
    text.appendChild(meta);
    row.appendChild(text);
    row.appendChild(room?.closed ? el("div", "vn-dir vn-dir-none", "Closed") : this.direction(room?.route));
    return row;
  }

  private wayfinding(d: VenueData, w: number, h: number): HTMLElement {
    const { view, safe } = this.frame(d, null, w, h, "vn-way");
    const head = el("div", "vn-way-head");
    head.appendChild(el("div", "vn-way-title", d.location?.name || "Today"));
    if (d.location?.level) head.appendChild(el("div", "vn-way-level", `You are on ${d.location.level}`));
    safe.appendChild(head);
    const list = el("div", "vn-list");
    safe.appendChild(list);
    if (!this.rows.length) {
      list.appendChild(el("div", "vn-empty", d.settings.idle === "fallback" ? "" : "No events right now"));
      return view;
    }
    // Measure one row in place, then fit whole rows only: an entry is never cut in half.
    this.root.appendChild(view);
    const probe = this.row(this.rows[0], d);
    list.appendChild(probe);
    const gap = this.unit(w, h) * 1.4;
    const per = perPage(list.clientHeight + gap, probe.offsetHeight + gap);
    list.removeChild(probe);
    this.root.removeChild(view);
    this.pages = paginate(this.rows.length, per);
    if (this.page >= this.pages.length) this.page = 0;
    const [s, e] = this.pages[this.page];
    for (let i = s; i < e; i++) list.appendChild(this.row(this.rows[i], d));
    if (this.pages.length > 1) {
      const dots = el("div", "vn-dots");
      for (let i = 0; i < this.pages.length; i++) dots.appendChild(el("span", i === this.page ? "on" : ""));
      safe.appendChild(dots);
    }
    return view;
  }
}

export const VENUE_CSS = `
.vn-root { position: absolute; inset: 0; left: 0; top: 0; right: 0; bottom: 0; z-index: 220; overflow: hidden; background: #0d1626; font-family: inherit; }
.vn-view { position: absolute; left: 0; top: 0; right: 0; bottom: 0; transition: opacity .4s ease; color: #fff; }
.vn-bg { position: absolute; left: 0; top: 0; right: 0; bottom: 0; background: linear-gradient(160deg, #13284a, #0a1220); }
.vn-bg img, .vn-bg video { position: absolute; width: 100%; height: 100%; object-fit: cover; }
.vn-scrim { position: absolute; left: 0; top: 0; right: 0; bottom: 0; background: linear-gradient(180deg, rgba(0,0,0,.35), rgba(0,0,0,.6)); }
.vn-scrim-soft { background: rgba(0,0,0,.18); }
.vn-safe { position: absolute; display: flex; flex-direction: column; padding: calc(var(--u) * 5); box-sizing: border-box; text-shadow: 0 1px 3px rgba(0,0,0,.35); }
.vn-door .vn-safe { justify-content: space-between; }
.vn-door-room { font-size: calc(var(--u) * 5); font-weight: 600; letter-spacing: .02em; opacity: .9; }
.vn-door-main { flex: 1; display: flex; align-items: center; gap: calc(var(--u) * 5); min-height: 0; }
.vn-port .vn-door-main { flex-direction: column; justify-content: center; text-align: center; }
.vn-door-logo { flex: 0 0 auto; width: calc(var(--u) * 38); height: calc(var(--u) * 30); display: flex; align-items: center; justify-content: center;
  background: rgba(255,255,255,.94); border-radius: calc(var(--u) * 2); padding: calc(var(--u) * 2.5); box-sizing: border-box; }
.vn-port .vn-door-logo { width: calc(var(--u) * 70); height: calc(var(--u) * 45); }
.vn-door-logo img, .vn-row-logo img { max-width: 100%; max-height: 100%; object-fit: contain; display: block; }
.vn-mono { font-size: calc(var(--u) * 10); font-weight: 700; color: #13284a; text-shadow: none; }
.vn-row-logo .vn-mono { font-size: calc(var(--u) * 4); }
.vn-door-text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: calc(var(--u) * 1.5); }
.vn-door-client { font-weight: 700; line-height: 1.08; height: calc(var(--u) * 24); overflow: hidden; word-break: break-word; display: flex; align-items: center; }
.vn-port .vn-door-client { justify-content: center; height: calc(var(--u) * 30); }
.vn-door-title { line-height: 1.2; height: calc(var(--u) * 11); overflow: hidden; opacity: .9; }
.vn-door-time { font-size: calc(var(--u) * 7); font-weight: 600; font-variant-numeric: tabular-nums; }
.vn-port .vn-door-time { text-align: center; }
.vn-idle .vn-safe { justify-content: center; align-items: center; text-align: center; }
.vn-idle-room { font-weight: 700; width: 100%; height: calc(var(--u) * 30); display: flex; align-items: center; justify-content: center; overflow: hidden; line-height: 1.05; }
.vn-idle-state { margin-top: calc(var(--u) * 3); font-size: calc(var(--u) * 6); padding: calc(var(--u) * 1) calc(var(--u) * 4); border: calc(var(--u) * .4) solid currentColor; border-radius: calc(var(--u) * 10); opacity: .9; }
.vn-way-head { display: flex; align-items: baseline; justify-content: space-between; gap: calc(var(--u) * 3); margin-bottom: calc(var(--u) * 3); }
.vn-way-title { font-size: calc(var(--u) * 6.5); font-weight: 700; }
.vn-way-level { font-size: calc(var(--u) * 3.6); opacity: .85; }
.vn-list { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: calc(var(--u) * 1.4); overflow: hidden; }
.vn-row { flex: 0 0 auto; display: flex; align-items: center; gap: calc(var(--u) * 3); background: rgba(255,255,255,.1); border-radius: calc(var(--u) * 1.6);
  padding: calc(var(--u) * 2) calc(var(--u) * 2.6); min-height: calc(var(--u) * 14); box-sizing: border-box; }
.vn-row-closed { opacity: .55; }
.vn-row-logo { flex: 0 0 auto; width: calc(var(--u) * 18); height: calc(var(--u) * 11); background: rgba(255,255,255,.94); border-radius: calc(var(--u) * 1);
  display: flex; align-items: center; justify-content: center; padding: calc(var(--u) * 1); box-sizing: border-box; }
.vn-row-text { flex: 1; min-width: 0; }
.vn-row-client { font-size: calc(var(--u) * 4.6); font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vn-row-meta { display: flex; flex-wrap: wrap; gap: 0 calc(var(--u) * 2.4); font-size: calc(var(--u) * 3.3); opacity: .9; margin-top: calc(var(--u) * .5); }
.vn-row-room { font-weight: 600; }
.vn-dir { flex: 0 0 auto; display: flex; align-items: center; gap: calc(var(--u) * 1.4); }
.vn-arrow { width: calc(var(--u) * 10); height: calc(var(--u) * 10); display: block; }
.vn-dir-level .vn-arrow { width: calc(var(--u) * 6.5); height: calc(var(--u) * 6.5); }
.vn-via { width: calc(var(--u) * 7.5); height: calc(var(--u) * 7.5); display: block; }
.vn-dir-text { text-align: left; line-height: 1.1; }
.vn-dir-how { font-size: calc(var(--u) * 2.8); opacity: .85; }
.vn-dir-level-name { font-size: calc(var(--u) * 3.8); font-weight: 700; white-space: nowrap; }
.vn-dir-none { font-size: calc(var(--u) * 3); opacity: .8; }
.vn-port .vn-row-client { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.15; }
.vn-dots { display: flex; justify-content: center; gap: calc(var(--u) * 1.2); margin-top: calc(var(--u) * 2); }
.vn-dots span { width: calc(var(--u) * 1.4); height: calc(var(--u) * 1.4); border-radius: 50%; background: currentColor; opacity: .35; }
.vn-dots span.on { opacity: 1; }
.vn-empty { font-size: calc(var(--u) * 4.5); opacity: .8; margin: auto; }
.vn-msg { display: flex; align-items: center; justify-content: center; background: #0d1626; }
.vn-msg-t { font-size: 3vmin; max-width: 70%; text-align: center; opacity: .85; }
`;
