// On-screen setup for installers: opened with Ctrl+Alt+S, or five quick taps in any corner. Asks for
// the PIN (set in the dashboard; by default the last 4 characters of the player ID), then lets the
// installer turn, size and inset the picture while a test pattern shows the result live.
// Nothing is kept until Save; Close puts back what was there.

import { type Effective, type Fit, type LocalDisplay, type Orientation, ORIENTATION_LABELS, pinHash } from "./local";

export interface PanelHost {
  /** current saved on-screen settings */
  local(): LocalDisplay;
  locked(): boolean;
  pinHash(): string;
  /** apply settings for preview (not saved) */
  preview(v: LocalDisplay, pattern: boolean): void;
  save(v: LocalDisplay): void;
  /** for the server dropdown */
  servers(): { id: number; name: string; urls: string[] }[];
  serverInUse(): string;
  canAutostart(): boolean;
  info(): string;
  /** turn the panel the same way as the content */
  orient(el: HTMLElement): void;
}

function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Record<string, string> = {}, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  for (const k of Object.keys(attrs)) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  return e;
}

export const PANEL_CSS = `
.sm-setup { position: fixed; left: 0; top: 0; z-index: 400; display: flex; align-items: center; justify-content: flex-start; padding-left: 2%; box-sizing: border-box; font: 16px/1.4 Inter, system-ui, sans-serif; color: #102030; }
.sm-setup-card { background: #f5f7f9; border-radius: 10px; padding: 20px 24px; width: min(500px, 92%); max-height: 94%; box-sizing: border-box; overflow: auto; box-shadow: 0 10px 40px rgba(0,0,0,.5); }
.sm-setup h2 { margin: 0 0 4px; font-size: 22px; }
.sm-setup p { margin: 4px 0 12px; color: #4a5866; }
.sm-setup fieldset { border: 0; padding: 0; margin: 0 0 14px; }
.sm-setup legend, .sm-setup label > span { font-weight: 600; display: block; margin-bottom: 4px; }
.sm-setup .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.sm-setup button, .sm-setup select, .sm-setup input { font: inherit; padding: 8px 12px; border-radius: 6px; border: 1px solid #9aa8b5; background: #fff; color: inherit; }
.sm-setup input[type=number] { width: 84px; }
.sm-setup button[aria-pressed=true] { background: #1d4f7a; color: #fff; border-color: #1d4f7a; }
.sm-setup button.primary { background: #1d4f7a; color: #fff; border-color: #1d4f7a; }
.sm-setup :focus-visible { outline: 3px solid #f0a020; outline-offset: 2px; }
.sm-setup .pin { font-size: 28px; letter-spacing: .3em; width: 8ch; text-align: center; }
.sm-setup .keys { display: grid; grid-template-columns: repeat(3, 64px); gap: 8px; margin: 12px 0; }
.sm-setup .keys button { font-size: 22px; padding: 10px 0; }
.sm-setup .err { color: #a32020; min-height: 1.4em; }
.sm-setup .muted { color: #5b6875; font-size: 14px; }
.sm-pattern { position: absolute; left: 0; top: 0; width: 100%; height: 100%; z-index: 260; pointer-events: none; }
`;

export class SetupPanel {
  private wrap: HTMLElement | null = null;
  private taps: { t: number; corner: string }[] = [];

  constructor(private host: PanelHost) {
    window.addEventListener("keydown", (e) => {
      if (e.ctrlKey && e.altKey && (e.key === "s" || e.key === "S")) { e.preventDefault(); this.open(); }
      else if (e.key === "Escape" && this.wrap) this.close();
    });
    const onTap = (x: number, y: number) => {
      const W = window.innerWidth, H = window.innerHeight, m = 0.15;
      const cx = x < W * m ? "l" : x > W * (1 - m) ? "r" : "", cy = y < H * m ? "t" : y > H * (1 - m) ? "b" : "";
      if (!cx || !cy) { this.taps = []; return; }
      const now = Date.now(), corner = cy + cx;
      this.taps = this.taps.filter((t) => now - t.t < 3000 && t.corner === corner);
      this.taps.push({ t: now, corner });
      if (this.taps.length >= 5) { this.taps = []; this.open(); }
    };
    window.addEventListener("pointerdown", (e) => { if (!this.wrap) onTap(e.clientX, e.clientY); });
  }

  get isOpen() { return !!this.wrap; }

  open() {
    if (this.wrap) return;
    const wrap = h("div", { class: "sm-setup", role: "dialog", "aria-modal": "true", "aria-label": "Screen setup" });
    this.wrap = wrap;
    document.body.appendChild(wrap);
    this.host.orient(wrap);
    if (this.host.locked()) return this.lockedCard();
    // An unpaired screen has no PIN yet: let the installer turn the pairing screen the right way up.
    if (!this.host.pinHash()) return this.form();
    this.pinCard();
  }

  close() {
    if (!this.wrap) return;
    this.wrap.remove();
    this.wrap = null;
    this.host.preview(this.host.local(), false);
  }

  private card(title: string, intro: string): HTMLElement {
    this.wrap!.innerHTML = "";
    const c = h("div", { class: "sm-setup-card" });
    c.appendChild(h("h2", {}, title));
    c.appendChild(h("p", {}, intro));
    this.wrap!.appendChild(c);
    return c;
  }

  private lockedCard() {
    const c = this.card("Screen setup is locked", "An administrator has locked this screen's settings in the dashboard (Players → this player → Screen setup).");
    c.appendChild(h("p", { class: "muted" }, this.host.info()));
    const close = h("button", { class: "primary" }, "Close");
    close.onclick = () => this.close();
    c.appendChild(close);
    close.focus();
  }

  private pinCard() {
    const c = this.card("Screen setup", "Enter the setup PIN. Unless it was changed in the dashboard, it's the last 4 characters of this player's ID.");
    const input = h("input", { class: "pin", inputmode: "numeric", autocomplete: "off", "aria-label": "PIN", maxlength: "8", type: "password" });
    const err = h("div", { class: "err", role: "alert" });
    const keys = h("div", { class: "keys" });
    const go = () => {
      if (pinHash(input.value.toUpperCase()) === this.host.pinHash()) this.form();
      else { err.textContent = "That PIN isn't right."; input.value = ""; input.focus(); }
    };
    for (const k of ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"]) {
      const b = h("button", { type: "button", "aria-label": k === "⌫" ? "Delete" : k }, k);
      b.onclick = () => { if (k === "OK") go(); else if (k === "⌫") input.value = input.value.slice(0, -1); else input.value += k; };
      keys.appendChild(b);
    }
    input.onkeydown = (e) => { if (e.key === "Enter") go(); };
    c.appendChild(input); c.appendChild(err); c.appendChild(keys);
    const cancel = h("button", { type: "button" }, "Cancel");
    cancel.onclick = () => this.close();
    c.appendChild(cancel);
    input.focus();
  }

  private form() {
    const v: LocalDisplay = JSON.parse(JSON.stringify(this.host.local()));
    let pattern = true;
    const c = this.card("Screen setup", "Changes show straight away on the test pattern. Save keeps them on this screen, through restarts.");
    const upd = () => this.host.preview(v, pattern);

    // orientation
    const of = h("fieldset"); of.appendChild(h("legend", {}, "Orientation"));
    const orow = h("div", { class: "row" });
    const obtns: HTMLButtonElement[] = [];
    (Object.keys(ORIENTATION_LABELS) as Orientation[]).forEach((o) => {
      const b = h("button", { type: "button", "aria-pressed": String((v.orientation || "") === o) }, ORIENTATION_LABELS[o]);
      b.onclick = () => { v.orientation = o; obtns.forEach((x) => x.setAttribute("aria-pressed", String(x === b))); upd(); this.host.orient(this.wrap!); };
      obtns.push(b); orow.appendChild(b);
    });
    const odef = h("button", { type: "button" }, "Use the dashboard's");
    odef.onclick = () => { delete v.orientation; obtns.forEach((x) => x.setAttribute("aria-pressed", "false")); upd(); this.host.orient(this.wrap!); };
    orow.appendChild(odef);
    of.appendChild(orow); c.appendChild(of);

    // sizing
    const sf = h("fieldset"); sf.appendChild(h("legend", {}, "Sizing"));
    const fit = h("select", { "aria-label": "Sizing" });
    for (const [val, label] of [["fit", "Fit: whole picture, bars if needed"], ["fill", "Fill: no bars, edges cropped"], ["stretch", "Stretch to the screen"], ["custom", "Custom: scale and move"]]) {
      const o = h("option", { value: val }, label); fit.appendChild(o);
    }
    fit.value = v.fit || "fit";
    const custom = h("div", { class: "row" });
    const num = (label: string, get: () => number, set: (n: number) => void, step: number) => {
      const l = h("label"); l.appendChild(h("span", {}, label));
      const i = h("input", { type: "number", step: String(step) }); i.value = String(get());
      i.oninput = () => { const n = Number(i.value); if (isFinite(n)) { set(n); upd(); } };
      l.appendChild(i); return l;
    };
    const cu = () => (v.custom = v.custom || { x: 0, y: 0, scale: 1 });
    custom.appendChild(num("Scale", () => v.custom?.scale ?? 1, (n) => { cu().scale = Math.max(0.25, Math.min(4, n)); }, 0.01));
    custom.appendChild(num("Move right %", () => v.custom?.x ?? 0, (n) => { cu().x = Math.max(-50, Math.min(50, n)); }, 0.5));
    custom.appendChild(num("Move down %", () => v.custom?.y ?? 0, (n) => { cu().y = Math.max(-50, Math.min(50, n)); }, 0.5));
    const showCustom = () => { custom.style.display = fit.value === "custom" ? "flex" : "none"; };
    fit.onchange = () => { v.fit = fit.value as Fit; showCustom(); upd(); };
    showCustom();
    sf.appendChild(fit); sf.appendChild(custom); c.appendChild(sf);

    // safe area
    const af = h("fieldset"); af.appendChild(h("legend", {}, "Safe area (% kept clear at each edge)"));
    const arow = h("div", { class: "row" });
    const sa = () => (v.safe = v.safe || { top: 0, right: 0, bottom: 0, left: 0 });
    for (const [k, label] of [["top", "Top"], ["right", "Right"], ["bottom", "Bottom"], ["left", "Left"]] as const) {
      arow.appendChild(num(label, () => v.safe?.[k] ?? 0, (n) => { sa()[k] = Math.max(0, Math.min(25, n)); }, 0.5));
    }
    af.appendChild(arow); c.appendChild(af);

    // text + resolution
    const tf = h("fieldset"); const trow = h("div", { class: "row" });
    trow.appendChild(num("Text size", () => v.text_scale ?? 1, (n) => { v.text_scale = Math.max(0.5, Math.min(3, n)); }, 0.05));
    const rl = h("label"); rl.appendChild(h("span", {}, "Resolution"));
    const res = h("select", { "aria-label": "Resolution" });
    for (const r of ["", "1280x720", "1920x1080", "3840x2160", "1080x1920", "2160x3840", "1024x768"]) res.appendChild(h("option", { value: r }, r || "The screen's own"));
    res.value = v.resolution || "";
    res.onchange = () => { v.resolution = res.value; upd(); };
    rl.appendChild(res); trow.appendChild(rl);
    tf.appendChild(trow); c.appendChild(tf);

    // server
    const servers = this.host.servers();
    if (servers.length) {
      const svf = h("fieldset"); svf.appendChild(h("legend", {}, "Server"));
      const sel = h("select", { "aria-label": "Server" });
      sel.appendChild(h("option", { value: "" }, "The one the dashboard assigned"));
      for (const s of servers) sel.appendChild(h("option", { value: String(s.id) }, `${s.name} (${s.urls.join(", then ")})`));
      sel.value = v.server_profile != null ? String(v.server_profile) : "";
      sel.onchange = () => { v.server_profile = sel.value ? Number(sel.value) : null; };
      svf.appendChild(sel);
      svf.appendChild(h("p", { class: "muted" }, `In use now: ${this.host.serverInUse()}`));
      c.appendChild(svf);
    }

    if (this.host.canAutostart()) {
      const al = h("label", { class: "row" });
      const cb = h("input", { type: "checkbox" }); cb.checked = v.autostart !== false;
      cb.onchange = () => { v.autostart = cb.checked; };
      al.appendChild(cb); al.appendChild(document.createTextNode("Start the player when the computer starts"));
      c.appendChild(al);
    }

    const pl = h("label", { class: "row" });
    const pcb = h("input", { type: "checkbox" }); pcb.checked = pattern;
    pcb.onchange = () => { pattern = pcb.checked; upd(); };
    pl.appendChild(pcb); pl.appendChild(document.createTextNode("Show the test pattern"));
    c.appendChild(pl);
    c.appendChild(h("p", { class: "muted" }, this.host.info()));

    const actions = h("div", { class: "row" });
    const save = h("button", { type: "button", class: "primary" }, "Save");
    save.onclick = () => { this.host.save(v); this.wrap?.remove(); this.wrap = null; this.host.preview(this.host.local(), false); };
    const reset = h("button", { type: "button" }, "Clear on-screen settings");
    reset.onclick = () => { const keep: LocalDisplay = {}; if (v.server_profile != null) keep.server_profile = v.server_profile; this.host.save(keep); this.close(); };
    const close = h("button", { type: "button" }, "Close without saving");
    close.onclick = () => this.close();
    actions.appendChild(save); actions.appendChild(reset); actions.appendChild(close);
    c.appendChild(actions);
    upd();
    obtns[0]?.focus();
  }
}

/** Grid, corner marks, edge rulers, safe-area outline and a "this way up" arrow, drawn in content
 *  coordinates so it shows exactly what the content will get. */
export function testPattern(e: Effective, w: number, h2: number, label: string): SVGSVGElement {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "sm-pattern");
  svg.setAttribute("viewBox", `0 0 ${w} ${h2}`);
  svg.setAttribute("preserveAspectRatio", "none");
  const add = (tag: string, a: Record<string, string | number>, text?: string) => {
    const el = document.createElementNS(ns, tag);
    for (const k of Object.keys(a)) el.setAttribute(k, String(a[k]));
    if (text) el.textContent = text;
    svg.appendChild(el);
    return el;
  };
  const u = Math.min(w, h2) / 100;
  add("rect", { x: 0, y: 0, width: w, height: h2, fill: "#1b2733" });
  for (let i = 1; i < 10; i++) {
    add("line", { x1: (w * i) / 10, y1: 0, x2: (w * i) / 10, y2: h2, stroke: i === 5 ? "#9fb3c8" : "#41566b", "stroke-width": u * (i === 5 ? 0.3 : 0.15) });
    add("line", { x1: 0, y1: (h2 * i) / 10, x2: w, y2: (h2 * i) / 10, stroke: i === 5 ? "#9fb3c8" : "#41566b", "stroke-width": u * (i === 5 ? 0.3 : 0.15) });
  }
  // rulers: a tick every 1%, longer every 5% and 10%
  for (let i = 0; i <= 100; i++) {
    const len = u * (i % 10 === 0 ? 3 : i % 5 === 0 ? 2 : 1);
    for (const [x1, y1, x2, y2] of [[(w * i) / 100, 0, (w * i) / 100, len], [(w * i) / 100, h2, (w * i) / 100, h2 - len], [0, (h2 * i) / 100, len, (h2 * i) / 100], [w, (h2 * i) / 100, w - len, (h2 * i) / 100]]) {
      add("line", { x1, y1, x2, y2, stroke: "#e8eef4", "stroke-width": u * 0.15 });
    }
  }
  add("rect", { x: u * 0.3, y: u * 0.3, width: w - u * 0.6, height: h2 - u * 0.6, fill: "none", stroke: "#f0a020", "stroke-width": u * 0.6 });
  const corners: [number, number, string, string][] = [[u * 6, u * 8, "start", "Top left"], [w - u * 6, u * 8, "end", "Top right"], [u * 6, h2 - u * 5, "start", "Bottom left"], [w - u * 6, h2 - u * 5, "end", "Bottom right"]];
  for (const [x, y, anchor, t] of corners) add("text", { x, y, "text-anchor": anchor, fill: "#fff", "font-size": u * 3.2, "font-family": "Inter, sans-serif" }, t);
  add("circle", { cx: w / 2, cy: h2 / 2, r: Math.min(w, h2) * 0.3, fill: "none", stroke: "#9fb3c8", "stroke-width": u * 0.3 });
  add("path", { d: `M ${w / 2} ${h2 * 0.2} l ${u * 5} ${u * 7} h ${-u * 10} z`, fill: "#f0a020" });
  add("text", { x: w / 2, y: h2 * 0.2 + u * 12, "text-anchor": "middle", fill: "#fff", "font-size": u * 4, "font-weight": 700, "font-family": "Inter, sans-serif" }, "This way up");
  add("text", { x: w / 2, y: h2 / 2 + u * 2, "text-anchor": "middle", fill: "#fff", "font-size": u * 5 * e.textScale, "font-family": "Inter, sans-serif" }, `${w} × ${h2}`);
  add("text", { x: w / 2, y: h2 / 2 + u * 9, "text-anchor": "middle", fill: "#c9d6e2", "font-size": u * 2.8, "font-family": "Inter, sans-serif" }, label);
  return svg;
}
