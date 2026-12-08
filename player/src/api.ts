import { settings } from "./store";

export class AuthError extends Error {}

export class Api {
  base: string;
  token: string | null;
  clockOffsetMs = Number(settings.get("clock_offset") || 0);

  constructor(base: string, token: string | null) {
    this.base = base.replace(/\/+$/, "");
    this.token = token;
  }

  url(path: string): string { return this.base + path; }

  async request(path: string, init: RequestInit = {}, timeoutMs = 20000): Promise<Response> {
    const headers = new Headers(init.headers || {});
    if (this.token) headers.set("Authorization", `Device ${this.token}`);
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
    try {
      const r = await fetch(this.url(path), { ...init, headers, signal: ctrl?.signal, cache: "no-store" });
      if (r.status === 401) throw new AuthError("device credential rejected");
      return r;
    } finally {
      if (timer) clearTimeout(timer);
    }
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
