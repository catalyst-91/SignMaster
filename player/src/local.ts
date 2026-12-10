// On-screen display settings an installer can change at the screen itself: orientation (a screen
// hung upside down), sizing (fit / fill / stretch / custom offsets for overscan), safe area, text
// scale and output resolution, plus the server profile to use. Kept in localStorage so they survive
// reboots; reported in the heartbeat so the dashboard sees them and a replacement device adopts them.
//
// Precedence, highest first:
//   1. emergency messages and the kill switch (drawn inside the content area; never hidden by this)
//   2. a push from the dashboard (applied once per revision, lock or not)
//   3. on-screen settings, unless the dashboard has locked the screen
//   4. the player's settings in the dashboard (orientation, resolution override)

import { settings } from "./store";
import { sha256Hex } from "./sha256";

export type Orientation = "landscape" | "portrait" | "landscape_flipped" | "portrait_flipped";
export type Fit = "fit" | "fill" | "stretch" | "custom";
export interface Insets { top: number; right: number; bottom: number; left: number }
export interface LocalDisplay {
  orientation?: Orientation;
  fit?: Fit;
  /** custom: offsets in % of the output, scale on top of "fit" */
  custom?: { x: number; y: number; scale: number };
  /** safe area: % of the output kept clear on each edge (overscan, bezels, a sign bracket) */
  safe?: Insets;
  text_scale?: number;
  /** content resolution, e.g. 1920x1080 ("" = the output's own) */
  resolution?: string;
  /** server profile id chosen on the screen (null = the one the dashboard assigned) */
  server_profile?: number | null;
  autostart?: boolean;
}
export interface LocalServerBlock {
  locked: boolean; pin_hash: string;
  push: { rev: number; settings: LocalDisplay } | null;
  backup: LocalDisplay | null;
}

export const ORIENTATION_LABELS: Record<Orientation, string> = {
  landscape: "Landscape (normal)",
  portrait: "Portrait (turned right, 90°)",
  landscape_flipped: "Landscape, upside down (180°)",
  portrait_flipped: "Portrait (turned left, 270°)",
};
export const ROTATION: Record<Orientation, number> = { landscape: 0, portrait: 90, landscape_flipped: 180, portrait_flipped: 270 };
const ZERO: Insets = { top: 0, right: 0, bottom: 0, left: 0 };

const KEY = "local_display";

export function loadLocal(): LocalDisplay {
  try { return JSON.parse(settings.get(KEY) || "{}") || {}; } catch { return {}; }
}
export function saveLocal(v: LocalDisplay) { settings.set(KEY, JSON.stringify(v)); }
export function hasLocal(): boolean { return !!settings.get(KEY); }

/** Apply a dashboard push or the backup from a replaced device. Returns true when settings changed. */
export function adoptServer(block: LocalServerBlock | undefined | null): boolean {
  if (!block) return false;
  const rev = Number(settings.get("local_rev") || 0);
  if (block.push && block.push.rev > rev) {
    saveLocal({ ...loadLocal(), ...block.push.settings });
    settings.set("local_rev", String(block.push.rev));
    return true;
  }
  if (!hasLocal() && block.backup && Object.keys(block.backup).length) {
    saveLocal(block.backup);  // a replacement device: come up looking like the one it replaced
    return true;
  }
  return false;
}

export interface Effective { orientation: Orientation; fit: Fit; custom: { x: number; y: number; scale: number }; safe: Insets; textScale: number; resolution: string | null; }

/** What the screen should use, from the dashboard's player settings and the on-screen ones. */
export function effective(server: { orientation?: string; resolution_override?: string | null } | undefined, local: LocalDisplay, locked: boolean): Effective {
  const l = locked ? {} as LocalDisplay : local;
  const so = (server?.orientation || "landscape") as Orientation;
  const res = l.resolution !== undefined && l.resolution !== "" ? l.resolution : server?.resolution_override || null;
  return {
    orientation: l.orientation && ROTATION[l.orientation] !== undefined ? l.orientation : ROTATION[so] !== undefined ? so : "landscape",
    fit: l.fit || "fit",
    custom: { x: l.custom?.x || 0, y: l.custom?.y || 0, scale: l.custom?.scale || 1 },
    safe: { ...ZERO, ...(l.safe || {}) },
    textScale: l.text_scale || 1,
    resolution: res && /^\d+x\d+$/.test(res) ? res : null,
  };
}

export interface Geometry { width: number; height: number; transform: string; rot: number; sx: number; sy: number; box: { x: number; y: number; w: number; h: number } }

/**
 * Where the content canvas goes on a W x H output.
 * The canvas is the chosen resolution, or the output itself turned to the orientation. It is sized
 * into the output minus the safe area (fit: whole canvas visible; fill: no bars, edges cropped;
 * stretch: both axes to the area; custom: fit, then the installer's scale and offsets), then turned.
 * `box` is where the canvas lands in content coordinates (before turning), for the test pattern.
 */
export function geometry(W: number, H: number, e: Effective): Geometry {
  const rot = ROTATION[e.orientation] || 0;
  const swap = rot === 90 || rot === 270;
  const aw = swap ? H : W, ah = swap ? W : H;  // output size seen the way the content is turned
  let lw = aw, lh = ah;
  if (e.resolution) [lw, lh] = e.resolution.split("x").map(Number);
  const s = e.safe;
  const ax = aw * s.left / 100, ay = ah * s.top / 100;
  const avw = Math.max(1, aw * (1 - (s.left + s.right) / 100)), avh = Math.max(1, ah * (1 - (s.top + s.bottom) / 100));
  let sx: number, sy: number;
  if (e.fit === "stretch") { sx = avw / lw; sy = avh / lh; }
  else {
    const k = e.fit === "fill" ? Math.max(avw / lw, avh / lh) : Math.min(avw / lw, avh / lh);
    sx = sy = e.fit === "custom" ? k * e.custom.scale : k;
  }
  let ox = ax + (avw - lw * sx) / 2, oy = ay + (avh - lh * sy) / 2;
  if (e.fit === "custom") { ox += aw * e.custom.x / 100; oy += ah * e.custom.y / 100; }
  // move the origin to the output corner that becomes the content's top-left once turned
  const tx = rot === 90 ? W : rot === 180 ? W : 0;
  const ty = rot === 180 ? H : rot === 270 ? H : 0;
  const r = (n: number) => Math.round(n * 1000) / 1000;
  return {
    width: lw, height: lh, rot, sx, sy, box: { x: ox, y: oy, w: lw * sx, h: lh * sy },
    transform: `translate(${r(tx)}px, ${r(ty)}px) rotate(${rot}deg) translate(${r(ox)}px, ${r(oy)}px) scale(${r(sx)}, ${r(sy)})`,
  };
}

/** Turn a full-screen fixed element (setup and pairing screens) to the orientation, unscaled. */
export function orientFixed(el: HTMLElement, W: number, H: number, rot: number) {
  const swap = rot === 90 || rot === 270;
  el.style.right = el.style.bottom = "auto";
  el.style.width = `${swap ? H : W}px`;
  el.style.height = `${swap ? W : H}px`;
  el.style.transformOrigin = "0 0";
  const tx = rot === 90 || rot === 180 ? W : 0, ty = rot === 180 || rot === 270 ? H : 0;
  el.style.transform = rot ? `translate(${tx}px, ${ty}px) rotate(${rot}deg)` : "";
}

// ------------------------------------------------------------------ server failover

/** Server addresses to try, in order: the chosen (or assigned) profile's primary and secondary,
 *  then the address the player was set up with. */
export function serverList(base: string, servers: { profile_id: number | null; urls: string[]; profiles: { id: number; urls: string[] }[] } | null | undefined, chosen?: number | null): string[] {
  const out: string[] = [];
  const add = (u?: string) => { if (u) { const v = u.replace(/\/+$/, ""); if (out.indexOf(v) < 0) out.push(v); } };
  const pick = chosen != null && servers ? servers.profiles.find((p) => p.id === chosen) : null;
  (pick ? pick.urls : servers?.urls || []).forEach(add);
  add(base);
  return out;
}

// ------------------------------------------------------------------ PIN

/** Must match fleet.pin_hash on the server. The manifest carries only the hash. */
export function pinHash(pin: string): string {
  return sha256Hex(new TextEncoder().encode("signmaster-local:" + pin));
}
