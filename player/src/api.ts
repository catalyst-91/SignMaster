import { settings } from "./store";

export class AuthError extends Error {}

/** How long to stay on a secondary server before trying the primary again. */
export const PRIMARY_RETRY_MS = 5 * 60 * 1000;

export class Api {
  base: string;
  token: string | null;
  clockOffsetMs = Number(settings.get("clock_offset") || 0);
  /** primary first, then secondary, then the address the player was set up with */
  bases: string[];
  private lastPrimaryTry = 0;
  /** called when the player moves to another server (failover or back to the primary) */
  onSwitch: ((base: string) => void) | null = null;

  constructor(base: string, token: string | null) {
    this.base = base.replace(/\/+$/, "");
    this.token = token;
    let saved: string[] = [];
    try { saved = JSON.parse(settings.get("servers") || "[]"); } catch { /* ignore */ }
    this.bases = saved.length ? saved : [this.base];
    if (saved.length && saved.indexOf(this.base) < 0) this.bases.push(this.base);
    const last = settings.get("server_in_use");
    if (last && this.bases.indexOf(last) >= 0) this.base = last;
  }

  /** New address list from the manifest (server profiles). Kept for offline restarts. */
  setBases(list: string[]) {
    const clean = list.map((u) => u.replace(/\/+$/, "")).filter((u, i, a) => u && a.indexOf(u) === i);
    if (!clean.length || clean.join(",") === this.bases.join(",")) return;
    this.bases = clean;
    settings.set("servers", JSON.stringify(clean));
    if (clean.indexOf(this.base) < 0) this.use(clean[0]);
  }

  private use(base: string) {
    if (base === this.base) return;
    if (base !== this.bases[0]) this.lastPrimaryTry = Date.now();  // just failed: wait before retrying it
    this.base = base;
    settings.set("server_in_use", base);
    if (this.onSwitch) this.onSwitch(base);
  }

  url(path: string): string { return this.base + path; }

  /** True while on the main server (a revocation from it is real). */
  get onPrimary(): boolean { return this.base === this.bases[0] || this.bases.length === 1; }

  private async once(base: string, path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
    const headers = new Headers(init.headers || {});
    if (this.token) headers.set("Authorization", `Device ${this.token}`);
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const r = await fetch(base + path, { ...init, headers, signal: ctrl?.signal, cache: "no-store" });
      if (r.status === 401) {
        // Only the primary (or the only server) can revoke this player. A secondary that doesn't
        // know us is set up wrongly (it must serve the same data): treat it as unreachable rather
        // than wiping the credential and dropping back to pairing.
        if (base === this.bases[0] || this.bases.length === 1) throw new AuthError("device credential rejected");
        throw new Error(`${base} does not recognise this player`);
      }
      return r;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  /** Try the server in use; if it can't be reached (or answers 502-504), try the others in order and
   *  stay on the first that answers. While on a secondary, the primary is retried every 5 minutes. */
  async request(path: string, init: RequestInit = {}, timeoutMs = 20000): Promise<Response> {
    const order = [this.base, ...this.bases.filter((b) => b !== this.base)];
    if (this.base !== this.bases[0] && Date.now() - this.lastPrimaryTry > PRIMARY_RETRY_MS) {
      this.lastPrimaryTry = Date.now();
      order.splice(order.indexOf(this.bases[0]), 1);
      order.unshift(this.bases[0]);
    }
    const replay = !init.body || typeof init.body === "string";  // a stream/FormData body can't be sent twice safely
    let lastErr: any = null;
    for (let i = 0; i < order.length; i++) {
      try {
        const r = await this.once(order[i], path, init, i === 0 ? timeoutMs : Math.min(timeoutMs, 8000));
        if (r.status >= 502 && r.status <= 504 && i < order.length - 1 && replay) { lastErr = new Error(`HTTP ${r.status}`); continue; }
        this.use(order[i]);
        return r;
      } catch (e) {
        if (e instanceof AuthError) throw e;
        lastErr = e;
        if (!replay) break;
      }
    }
    throw lastErr || new Error("no server reachable");
  }

  async json<T = any>(path: string, init: RequestInit = {}): Promise<T> {
    const r = await this.request(path, init);
    if (!r.ok) throw new Error(`${path} -> HTTP ${r.status}`);
    return r.json();
  }

  post<T = any>(path: string, body: any): Promise<T> {
    return this.json<T>(path, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
  }

  /** Server time estimate (NTP-style offset learned from heartbeats/pings). */
  now(): number { return Date.now() + this.clockOffsetMs; }

  learnClock(t0: number, t1: number, serverMs: number) {
    const rtt = t1 - t0;
    if (rtt < 0 || rtt > 5000) return;
    const sample = serverMs + rtt / 2 - t1;
    // smooth to avoid jumps; large deviations (clock set) applied immediately
    this.clockOffsetMs = Math.abs(sample - this.clockOffsetMs) > 2000 ? sample : Math.round(this.clockOffsetMs * 0.7 + sample * 0.3);
    settings.set("clock_offset", String(this.clockOffsetMs));
  }
}
