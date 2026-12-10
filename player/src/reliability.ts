// Reliability helpers for the player. Everything here is pure so it can be unit tested and so it keeps
// working with no server: the player decides from its own clock and its own error counts.
import type { LocalTime } from "./schedule";

export interface BlockedWindow { hours?: [string, string] | null; days?: string | null; reason?: string }
export interface ReliabilityBlock {
  stagger_s?: number; stagger_delay_s?: number;
  pixel_shift?: { enabled?: boolean; px?: number; minutes?: number };
  deadman_hours?: number;
  quarantine?: { enabled?: boolean; errors?: number; window_s?: number };
}

const mins = (hhmm: string) => { const [h, m] = hhmm.split(":").map(Number); return h * 60 + (m || 0); };

/** ISO weekday (Mon=1 .. Sun=7) for a YYYY-MM-DD date. */
export function isoWeekday(date: string): number {
  const [y, m, d] = date.split("-").map(Number);
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return wd === 0 ? 7 : wd;
}

/** The reason this item may not play at local time t (place-and-time content rules), or null. */
export function blockedReason(windows: BlockedWindow[] | undefined, t: LocalTime): string | null {
  for (const w of windows || []) {
    if (w.days && !w.days.includes(String(isoWeekday(t.date)))) continue;
    if (w.hours) {
      const a = mins(w.hours[0]), b = mins(w.hours[1]);
      const inside = a <= b ? t.minutes >= a && t.minutes < b : t.minutes >= a || t.minutes < b;
      if (!inside) continue;
    }
    return w.reason || "not allowed here at this time";
  }
  return null;
}

/** Burn-in protection: a slow walk around a small square, one step every `minutes`. The whole
 * picture moves by at most `px` pixels, so nobody notices, but static logos stop burning in. */
export function pixelShift(nowMs: number, cfg: ReliabilityBlock["pixel_shift"]): [number, number] {
  if (!cfg?.enabled) return [0, 0];
  const px = Math.max(1, Math.min(20, Math.round(cfg.px ?? 4)));
  const stepMs = Math.max(1, cfg.minutes ?? 10) * 60000;
  const side = 2 * px; // steps along each edge of the square, one pixel at a time
  const i = Math.floor(nowMs / stepMs) % (4 * side);
  const e = Math.floor(i / side), k = i % side;
  const pts: Array<[number, number]> = [[-px + k, -px], [px, -px + k], [px - k, px], [-px, px - k]];
  return pts[e];
}

/** Milliseconds to wait before the first download after starting. Cached content plays meanwhile. */
export function staggerMs(rel: ReliabilityBlock | undefined, hadCachedContent: boolean): number {
  if (!rel || !hadCachedContent) return 0; // a screen with nothing to show downloads straight away
  const s = Number(rel.stagger_delay_s ?? 0);
  return Math.max(0, Math.min(Number(rel.stagger_s ?? 600), s)) * 1000;
}

/** True when the player has had no contact with any server for longer than the dead-man limit. */
export function deadmanTripped(lastContactMs: number, nowMs: number, rel: ReliabilityBlock | undefined): boolean {
  const h = Number(rel?.deadman_hours || 0);
  return h > 0 && lastContactMs > 0 && nowMs - lastContactMs > h * 3600000;
}

/** Watches a newly activated content version. If it causes `errors` playback errors within
 * `window_s` of activation, the version is quarantined: the caller rolls back to the previous one. */
export class Quarantine {
  version: string | null = null;
  since = 0;
  errors: number[] = [];
  constructor(public cfg: ReliabilityBlock["quarantine"] = {}) {}
  watch(version: string, nowMs: number) {
    this.version = version;
    this.since = nowMs;
    this.errors = [];
  }
  /** Record a playback error; returns true when the watched version should be rolled back. */
  error(nowMs: number): boolean {
    const c = this.cfg || {};
    if (c.enabled === false || !this.version) return false;
    const win = (c.window_s ?? 120) * 1000;
    if (nowMs - this.since > win) { this.version = null; return false; } // survived its trial period
    this.errors.push(nowMs);
    if (this.errors.length >= (c.errors ?? 3)) { this.version = null; return true; }
    return false;
  }
}
