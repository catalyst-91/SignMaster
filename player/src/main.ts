// SIGNMASTER universal player runtime.
import { Api, AuthError } from "./api";
import { cacheBytes, downloadManifest, garbageCollect, Progress } from "./downloader";
import { Platform } from "./platform/index";
import { present, renderItem, renderLayout, renderMedia, RenderContext, Slide } from "./renderer";
import { localTimeIn, resolve, Resolution, Rule } from "./schedule";
import { shuffled, syncPosition } from "./sequencer";
import { settings, store } from "./store";
import type { Manifest, Playlist, PlaylistItem } from "./types";

declare const __PLAYER_VERSION__: string;
const VERSION = typeof __PLAYER_VERSION__ !== "undefined" ? __PLAYER_VERSION__ : "dev";
const BOOT = Date.now();

function $(id: string): HTMLElement { return document.getElementById(id) as HTMLElement; }
function uid(): string {
  const a = new Uint8Array(16);
  (window.crypto || (window as any).msCrypto).getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}
function h(tag: string, cls?: string, text?: string): HTMLElement {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

interface PlayState { key: string; res: Resolution | null; }

class PlayerApp {
  platform = new Platform();
  api!: Api;
  manifest: Manifest | null = null;
  rules: Rule[] = [];
  holidays = new Set<string>();
  blobUrls = new Map<number, string>();
  ds = new Map<number, any>();
  dsTimers: any[] = [];
  stage = $("stage");
  overlay = $("blackout");
  slide: Slide | null = null;
  state: PlayState = { key: "", res: null };
  seqTimer: any = null;
  currentPlay: { started: number; item?: PlaylistItem; playlist?: number; res: Resolution; name?: string } | null = null;
  deployment: { status: string; failed?: string; reason?: string; progress?: Progress } = { status: "active" };
  displayPower: "on" | "standby" | "unknown" = "unknown";
  ws: WebSocket | null = null;
  syncing = false;
  errors: string[] = [];
  hbTimer: any = null;

  // ------------------------------------------------------------------ boot
  async start() {
    window.addEventListener("error", (e) => this.log("error", String(e.message), { src: e.filename, line: e.lineno }));
    window.addEventListener("unhandledrejection", (e: any) => this.log("error", "unhandled: " + String(e.reason)));
    const q = new URLSearchParams(location.search);
    if (q.get("reset") === "1") { settings.set("token", null); settings.set("player_id", null); }
    if (q.get("server")) settings.set("server", q.get("server"));
    if (q.get("debug") === "1") document.body.classList.add("sm-debug");
    if ("serviceWorker" in navigator && window.isSecureContext && location.protocol !== "file:") {
      navigator.serviceWorker.register("sw.js").catch(() => undefined);
    }
    let server = settings.get("server") || this.platform.native?.serverUrl?.() || null;
    if (!server && /^https?:$/.test(location.protocol) && location.pathname.indexOf("/player") === 0) server = location.origin;
    if (!server) return this.setupScreen();
    this.api = new Api(server, settings.get("token"));
    if (!this.api.token) return this.pairing();
    return this.run();
  }

  setupScreen(message?: string) {
    const scr = $("screen");
    scr.innerHTML = "";
    scr.style.display = "flex";
    const box = h("div", "sm-card");
    box.appendChild(h("div", "sm-brand", "SIGNMASTER"));
    box.appendChild(h("p", "", message || "Enter the address of your SIGNMASTER server"));
    const input = document.createElement("input");
    input.className = "sm-input";
    input.placeholder = "http://192.168.1.10:8080";
    input.value = settings.get("server") || "";
    box.appendChild(input);
    const row = h("div", "sm-row");
    const save = h("button", "sm-btn", "Connect");
    save.onclick = async () => {
      const url = input.value.trim().replace(/\/+$/, "");
      try {
        const r = await fetch(url + "/api/v1/system/info", { cache: "no-store" });
        const j = await r.json();
        if (j.product !== "SIGNMASTER") throw new Error("not a SIGNMASTER server");
        settings.set("server", url);
        location.reload();
      } catch (e) { this.setupScreen(`Could not reach ${url}: ${e}`); }
    };
    row.appendChild(save);
    if (this.platform.native?.discover) {
      const disc = h("button", "sm-btn sm-btn-alt", "Find on network");
      disc.onclick = async () => {
        disc.textContent = "Searching…";
        const found = await this.platform.native!.discover!(3000);
        if (found.length) input.value = `${found[0].scheme}://${found[0].host}:${found[0].port}`;
        disc.textContent = found.length ? `Found ${found.length}` : "None found";
      };
      row.appendChild(disc);
    }
    box.appendChild(row);
    scr.appendChild(box);
  }

  // --------------------------------------------------------------- pairing
  async pairing() {
    const scr = $("screen");
    scr.style.display = "flex";
    let deviceUid = settings.get("device_uid");
    if (!deviceUid) { deviceUid = uid(); settings.set("device_uid", deviceUid); }
    const info = await this.platform.deviceInfo();
    const res = await this.platform.resolution();
    const enrollmentKey = settings.get("enrollment_key") || this.platform.native?.enrollmentKey?.() || undefined;
    let req: any;
    try {
      req = await this.api.post("/api/v1/pairing/request", {
        platform: this.platform.name, device_uid: info.uid || deviceUid, serial: info.serial, model: info.model,
        os_version: info.os_version, app_version: VERSION, resolution: `${res.width}x${res.height}`,
        capabilities: this.platform.capabilities(), enrollment_key: enrollmentKey,
      });
    } catch (e) {
      scr.innerHTML = `<div class="sm-card"><div class="sm-brand">SIGNMASTER</div><p>Cannot reach server ${this.api.base}</p><p class="sm-muted">Retrying…</p></div>`;
      setTimeout(() => this.pairing(), 10000);
      return;
    }
    const code: string = req.code;
    scr.innerHTML = "";
    const card = h("div", "sm-card sm-pair");
    card.appendChild(h("div", "sm-brand", "SIGNMASTER"));
    card.appendChild(h("p", "", "To register this display, open the SIGNMASTER dashboard → Players → Pair player and enter:"));
    card.appendChild(h("div", "sm-code", `${code.slice(0, 4)} ${code.slice(4)}`));
    const exp = h("p", "sm-muted");
    card.appendChild(exp);
    card.appendChild(h("p", "sm-muted", `Server: ${this.api.base}  •  ${res.width}×${res.height}  •  ${this.platform.name} ${VERSION}`));
    scr.appendChild(card);
    const expires = new Date(req.expires_at).getTime();
    const poll = async () => {
      const left = Math.max(0, Math.round((expires - Date.now()) / 1000));
      exp.textContent = `Code expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
      try {
        const r = await fetch(this.api.url(`/api/v1/pairing/${req.pairing_id}`), { headers: { "X-Pairing-Secret": req.poll_secret }, cache: "no-store" });
        const j = r.ok ? await r.json() : { status: r.status === 404 ? "expired" : "pending" };
        if (j.status === "approved" && j.device_token) {
          settings.set("token", j.device_token);
          settings.set("player_id", j.player_id);
          this.api.token = j.device_token;
          scr.innerHTML = `<div class="sm-card"><div class="sm-brand">SIGNMASTER</div><p>Paired as <b>${String(j.name || "").replace(/</g, "&lt;")}</b>. Downloading content…</p></div>`;
          return this.run();
        }
        if (j.status === "expired" || j.status === "rejected" || j.status === "consumed" || left <= 0) return this.pairing();
      } catch { /* offline: keep showing the code */ }
      setTimeout(poll, (req.poll_interval || 3) * 1000);
    };
    if (req.auto_approved) setTimeout(poll, 200); else poll();
  }

  // ------------------------------------------------------------------- run
  async run() {
    const saved: Manifest | undefined = await store.get("kv", "manifest:active").catch(() => undefined);
    if (saved) {
      await this.activate(saved, false);
      $("screen").style.display = "none";
    } else {
      this.showIdle("Waiting for content…");
    }
    setInterval(() => this.tick(), 500);
    this.scheduleHeartbeat(5000);
    setInterval(() => this.flushQueue(), 30000);
    setInterval(() => this.sync(), 5 * 60 * 1000);
    window.addEventListener("online", () => { this.sync(); this.connectWs(); });
    this.connectWs();
    await this.sync();
  }

  scheduleHeartbeat(ms: number) {
    clearTimeout(this.hbTimer);
    this.hbTimer = setTimeout(async () => {
      await this.heartbeat();
      this.scheduleHeartbeat((this.manifest?.player.heartbeat_interval || 30) * 1000);
    }, ms);
  }

  onAuthError() {
    this.log("warn", "credential revoked; returning to pairing");
    settings.set("token", null);
    this.api.token = null;
    this.ws?.close();
    store.clear("kv").catch(() => undefined);
    location.reload();
  }

  /** Fetch the latest manifest, download everything, verify, then atomically activate. */
  async sync() {
    if (this.syncing || !this.api?.token) return;
    this.syncing = true;
    try {
      const headers: Record<string, string> = {};
      if (this.manifest) headers["If-None-Match"] = `"${this.manifest.version}"`;
      const r = await this.api.request("/api/v1/device/manifest", { headers });
      if (r.status === 304) return;
      if (!r.ok) throw new Error(`manifest HTTP ${r.status}`);
      const man: Manifest = await r.json();
      if (this.manifest && man.version === this.manifest.version) return;
      if (this.deployment.failed === man.version && Date.now() - Number(settings.get("failed_at") || 0) < 10 * 60000) return;
      this.deployment = { status: "downloading" };
      await store.put("kv", "manifest:pending", man);
      try {
        await downloadManifest(this.api, man, (p) => { this.deployment.progress = p; });
      } catch (e) {
        this.deployment = { status: "failed", failed: man.version, reason: String(e) };
        settings.set("failed_at", String(Date.now()));
        this.log("error", `deployment ${man.version.slice(0, 8)} failed: ${e}`);
        this.heartbeat();
        return;
      }
      await this.activate(man, true);
      $("screen").style.display = "none";
      this.deployment = { status: "active" };
      this.log("info", `activated manifest ${man.version.slice(0, 8)}`);
      this.heartbeat();
    } catch (e) {
      if (e instanceof AuthError) return this.onAuthError();
      // offline or server error: keep playing the last known good deployment
    } finally {
      this.syncing = false;
    }
  }

  async activate(man: Manifest, persist: boolean) {
    const urls = new Map<number, string>();
    for (const m of Object.values(man.media)) {
      const blob: Blob | undefined = await store.get("blobs", m.sha256);
      if (!blob) throw new Error(`missing cached asset ${m.name}`);
      urls.set(m.id, URL.createObjectURL(blob));
    }
    const prev = this.manifest;
    if (persist) {
      if (prev) await store.put("kv", "manifest:previous", prev);
      await store.put("kv", "manifest:active", man);
      await store.del("kv", "manifest:pending");
    }
    const oldUrls = this.blobUrls;
    this.blobUrls = urls;
    this.manifest = man;
    this.rules = man.schedules.map((s) => new Rule(s));
    this.holidays = new Set(man.holidays);
    this.applyDisplayGeometry();
    for (const id of Object.keys(man.datasources)) {
      const cached = await store.get("kv", `ds:${id}`).catch(() => undefined);
      if (cached !== undefined) this.ds.set(Number(id), cached);
    }
    this.startDataSources();
    this.state.key = ""; // force re-render with new content
    this.tick();
    setTimeout(() => oldUrls.forEach((u) => URL.revokeObjectURL(u)), 5000);
    if (persist) garbageCollect([man, prev]).catch(() => undefined);
  }

  applyDisplayGeometry() {
    const app = $("app");
    const p = this.manifest?.player;
    const o = p?.orientation || "landscape";
    const W = window.innerWidth, H = window.innerHeight;
    const rot = o === "portrait" ? 90 : o === "landscape_flipped" ? 180 : o === "portrait_flipped" ? 270 : 0;
    const swap = rot === 90 || rot === 270;
    let lw = swap ? H : W, lh = swap ? W : H;
    let scale = 1;
    if (p?.resolution_override && /^\d+x\d+$/.test(p.resolution_override)) {
      const [rw, rh] = p.resolution_override.split("x").map(Number);
      scale = Math.min(lw / rw, lh / rh);
      lw = rw; lh = rh;
    }
    app.style.width = `${lw}px`;
    app.style.height = `${lh}px`;
    app.style.transformOrigin = "0 0";
    const sw = lw * scale, sh = lh * scale;
    const tx = rot === 90 ? (W + sh) / 2 : rot === 180 ? (W + sw) / 2 : rot === 270 ? (W - sh) / 2 : (W - sw) / 2;
    const ty = rot === 90 ? (H - sw) / 2 : rot === 180 ? (H + sh) / 2 : rot === 270 ? (H + sw) / 2 : (H - sh) / 2;
    app.style.transform = `translate(${tx}px, ${ty}px) rotate(${rot}deg) scale(${scale})`;
  }

  // ---------------------------------------------------------- data sources
  startDataSources() {
    this.dsTimers.forEach(clearInterval);
    this.dsTimers = [];
    if (!this.manifest) return;
    for (const d of Object.values(this.manifest.datasources)) {
      const load = async () => {
        try {
          const j = await this.api.json(`/api/v1/device/datasources/${d.id}`);
          if (j.data !== null && j.data !== undefined) {
            this.ds.set(d.id, j.data);
            store.put("kv", `ds:${d.id}`, j.data).catch(() => undefined);
          }
        } catch { /* offline: cached data stays in use */ }
      };
      load();
      this.dsTimers.push(setInterval(load, Math.max(30, d.refresh_seconds) * 1000));
    }
  }

  ctx: RenderContext = {
    manifest: () => this.manifest as Manifest,
    blobUrl: (id) => this.blobUrls.get(id) || null,
    datasource: (id) => this.ds.get(Number(id)),
    now: () => this.api.now(),
    timezone: () => this.manifest?.player.timezone || "Australia/Brisbane",
    volume: () => this.manifest?.player.volume ?? 100,
    log: (l, m, c) => this.log(l, m, c),
  };

  // ------------------------------------------------------------- schedule
  tick() {
    if (!this.manifest || !this.api) return;
    const now = this.api.now();
    const p = this.manifest.player;
    const local = localTimeIn(now, p.timezone);
    const md = p.manual_display;
    const manualActive = !!md && (md.until_ms === null || now < md.until_ms);
    const res = resolve(this.rules, local, this.holidays, {
      manualState: md ? md.state : null, manualActive, fallbackPlaylistId: p.default_playlist_id,
    });
    const key = `${res.state}|${res.content_type}|${res.content_id}|${res.schedule_id}`;
    if (key !== this.state.key) {
      this.state = { key, res };
      this.switchTo(res);
    }
    this.slide?.tick?.(now);
  }

  async switchTo(res: Resolution) {
    this.endPlay(false);
    clearTimeout(this.seqTimer);
    if (res.state !== "ACTIVE") {
      this.overlay.style.display = "block";
      this.clearSlide();
      if (res.state === "DISPLAY_OFF") {
        const r = await this.platform.setDisplayPower(false);
        this.displayPower = r === "confirmed" ? "standby" : "unknown";
      }
      return;
    }
    if (this.displayPower === "standby" || this.platform.native?.setDisplayPower) {
      const r = await this.platform.setDisplayPower(true);
      if (r === "confirmed") this.displayPower = "on";
    }
    this.overlay.style.display = "none";
    const man = this.manifest!;
    if (res.content_type === "playlist") {
      const pl = man.playlists[String(res.content_id)];
      if (pl && pl.items.length) return this.playPlaylist(pl, res);
    } else if (res.content_type === "layout") {
      const lay = man.layouts[String(res.content_id)];
      if (lay) {
        const loop = () => {
          this.show(renderLayout(this.ctx, lay), "fade");
          this.beginPlay(res, { name: lay.name });
          this.seqTimer = setTimeout(() => { this.endPlay(true); loop(); }, Math.max(5000, lay.duration_ms));
        };
        return loop();
      }
    } else if (res.content_type === "media") {
      const m = man.media[String(res.content_id)];
      if (m) {
        this.show(renderMedia(this.ctx, m, "contain", true), "fade");
        this.beginPlay(res, { name: m.name });
        return;
      }
    }
    this.showIdle(man.player.idle_message || "");
  }

  playPlaylist(pl: Playlist, res: Resolution) {
    const sync = this.manifest!.player.sync;
    let order = pl.shuffle && !sync ? shuffled(pl.items) : pl.items;
    let idx = 0;
    const step = () => {
      let it: PlaylistItem;
      let elapsed = 0;
      let remaining: number;
      if (sync) {
        const pos = syncPosition(order, sync.epoch_ms, this.api.now());
        it = order[pos.index];
        elapsed = pos.elapsed;
        remaining = pos.remaining;
      } else {
        if (idx >= order.length) { idx = 0; if (pl.shuffle) order = shuffled(pl.items); }
        it = order[idx++];
        remaining = it.duration_ms;
      }
      const slide = renderItem(this.ctx, it);
      if (!slide) { this.seqTimer = setTimeout(step, 1000); return; }
      this.endPlay(true);
      this.show(slide, elapsed > 500 ? "none" : it.transition);
      const name = it.type === "media" ? this.manifest!.media[String(it.ref)]?.name : this.manifest!.layouts[String(it.ref)]?.name;
      this.beginPlay(res, { item: it, playlist: pl.id, name });
      if (slide.video) {
        if (elapsed > 0) {
          const v = slide.video;
          const seek = () => { try { v.currentTime = elapsed / 1000; } catch { /* not seekable yet */ } };
          v.readyState >= 1 ? seek() : v.addEventListener("loadedmetadata", seek, { once: true });
        }
        if (!sync && order.length > 1) {
          // advance on natural end; duration timer is a safety net
          slide.video.addEventListener("ended", () => { clearTimeout(this.seqTimer); step(); }, { once: true });
          remaining += 2000;
        } else if (order.length === 1) slide.video.loop = true;
      }
      this.seqTimer = setTimeout(step, Math.max(1000, remaining));
    };
    step();
  }

  show(slide: Slide, transition: string) {
    const prev = this.slide;
    this.slide = slide;
    present(this.stage, slide, prev, transition);
  }

  clearSlide() {
    if (this.slide) { this.slide.dispose(); this.slide.el.remove(); this.slide = null; }
  }

  showIdle(message: string) {
    const el = h("div", "sm-idle sm-fill");
    el.appendChild(h("div", "sm-brand", message || "SIGNMASTER"));
    const clk = h("div", "sm-idle-clock");
    el.appendChild(clk);
    el.appendChild(h("div", "sm-muted", this.manifest?.player.name || ""));
    const tick = (now: number) => {
      clk.textContent = new Intl.DateTimeFormat("en-AU", { timeZone: this.ctx.timezone(), hour: "2-digit", minute: "2-digit" }).format(new Date(now));
    };
    tick(Date.now());
    this.show({ el, tick, dispose: () => undefined }, "fade");
  }

  // ----------------------------------------------------- proof of playback
  beginPlay(res: Resolution, extra: { item?: PlaylistItem; playlist?: number; name?: string }) {
    this.currentPlay = { started: this.api.now(), res, ...extra };
  }

  endPlay(completed: boolean) {
    const c = this.currentPlay;
    this.currentPlay = null;
    if (!c) return;
    const dur = this.api.now() - c.started;
    if (dur < 500) return;
    const it = c.item;
    const type = it ? it.type : c.res.content_type;
    const ref = it ? it.ref : c.res.content_id;
    store.put("queue", undefined, {
      kind: "event", uid: uid(), content_type: type || "unknown",
      media_id: type === "media" ? ref : null, layout_id: type === "layout" ? ref : null,
      playlist_id: c.playlist ?? (c.res.content_type === "playlist" ? c.res.content_id : null),
      schedule_id: typeof c.res.schedule_id === "number" ? c.res.schedule_id : null,
      name: c.name || null, started_at: new Date(c.started).toISOString(), duration_ms: Math.round(dur), completed,
    }).catch(() => undefined);
  }

  log(level: string, message: string, context: any = {}) {
    if (level === "error") { this.errors.push(message); this.errors = this.errors.slice(-10); }
    store.put("queue", undefined, { kind: "log", level, message: String(message).slice(0, 3900), context, at: new Date().toISOString() }).catch(() => undefined);
  }

  async flushQueue() {
    if (!this.api?.token) return;
    try {
      for (let round = 0; round < 10; round++) {
        const { keys, values } = await store.peekQueue(500);
        if (!keys.length) return;
        const events = values.filter((v) => v.kind === "event").map(({ kind, ...e }) => e);
        const logs = values.filter((v) => v.kind === "log").map(({ kind, ...l }) => l);
        if (events.length) await this.api.post("/api/v1/device/events", { events });
        if (logs.length) await this.api.post("/api/v1/device/logs", { logs });
        await store.deleteKeys("queue", keys);
      }
    } catch (e) {
      if (e instanceof AuthError) this.onAuthError();
    }
  }

  // ------------------------------------------------------------- telemetry
  async heartbeat() {
    if (!this.api?.token) return;
    const res = await this.platform.resolution().catch(() => ({ width: 0, height: 0 }));
    const st = await this.platform.storage().catch(() => ({} as any));
    const pw = await this.platform.displayPower();
    if (pw !== "unknown") this.displayPower = pw;
    const cur = this.currentPlay;
    const body = {
      manifest_version: this.manifest?.version || null,
      deployment_status: this.deployment.status === "failed" ? "failed" : this.deployment.status === "downloading" ? "downloading" : this.manifest ? "active" : null,
      failed_version: this.deployment.failed || null, failure_reason: this.deployment.reason || null,
      display_state: this.state.res?.state || null, display_power: this.displayPower,
      current: cur ? { source: cur.res.source, content_type: cur.item ? cur.item.type : cur.res.content_type,
        media_id: cur.item?.type === "media" ? cur.item.ref : cur.res.content_type === "media" ? cur.res.content_id : null,
        layout_id: cur.item?.type === "layout" ? cur.item.ref : cur.res.content_type === "layout" ? cur.res.content_id : null,
        playlist_id: cur.playlist ?? null, schedule_id: cur.res.schedule_id, name: cur.name || null,
        since: new Date(cur.started).toISOString() } : { source: this.state.res?.source || "idle" },
      resolution: `${res.width}x${res.height}`,
      screen: { viewport: `${window.innerWidth}x${window.innerHeight}`, dpr: window.devicePixelRatio || 1 },
      storage_total: st.total ?? null, storage_free: st.free ?? null, cache_bytes: await cacheBytes().catch(() => null),
      uptime_s: Math.round((Date.now() - BOOT) / 1000), app_version: VERSION,
      network: { online: navigator.onLine, ws: this.ws?.readyState === 1 },
      download: this.deployment.progress ? { done: this.deployment.progress.done, total: this.deployment.progress.total } : null,
      clock_offset_ms: this.api.clockOffsetMs, capabilities: this.platform.capabilities(), errors: this.errors.slice(-5),
    };
    try {
      const t0 = Date.now();
      const r = await this.api.post("/api/v1/device/heartbeat", body);
      this.api.learnClock(t0, Date.now(), r.server_time_ms);
      if (r.manifest_version && r.manifest_version !== this.manifest?.version && this.deployment.status !== "downloading") this.sync();
      for (const c of r.commands || []) this.command(c);
      this.flushQueue();
    } catch (e) {
      if (e instanceof AuthError) this.onAuthError();
    }
  }

  connectWs() {
    if (!this.api?.token || (this.ws && this.ws.readyState <= 1)) return;
    const url = this.api.base.replace(/^http/, "ws") + `/api/v1/device/ws?device_token=${encodeURIComponent(this.api.token)}`;
    let ws: WebSocket;
    try { ws = new WebSocket(url); } catch { return; }
    this.ws = ws;
    let ping: any;
    ws.onopen = () => {
      ping = setInterval(() => { if (ws.readyState === 1) ws.send(JSON.stringify({ type: "ping", t0: Date.now() })); }, 30000);
    };
    ws.onmessage = (ev) => {
      let m: any;
      try { m = JSON.parse(ev.data); } catch { return; }
      if (m.type === "manifest_updated") this.sync();
      else if (m.type === "command") this.command(m);
      else if (m.type === "revoked") this.onAuthError();
      else if (m.type === "pong" && m.t0) this.api.learnClock(m.t0, Date.now(), m.server_time_ms);
      else if (m.type === "datasource_updated") this.startDataSources();
    };
    ws.onclose = (ev) => {
      clearInterval(ping);
      if (ev.code === 4401) return this.onAuthError();
      setTimeout(() => this.connectWs(), 5000 + Math.random() * 5000);
    };
    ws.onerror = () => ws.close();
  }

  async command(c: { id: number; command: string; payload?: any }) {
    let status = "acked";
    let result: any = {};
    const ack = () => this.api.post(`/api/v1/device/commands/${c.id}/ack`, { status, result }).catch(() => undefined);
    try {
      switch (c.command) {
        case "reload": await ack(); location.reload(); return;
        case "reboot": await ack(); await this.platform.reboot(); return;
        case "sync_now": this.sync(); break;
        case "identify": this.identify(); break;
        case "set_volume": if (this.manifest) this.manifest.player.volume = Number(c.payload?.volume ?? 100); break;
        case "clear_cache":
          await ack();
          await store.clear("blobs"); await store.clear("chunks"); await store.del("kv", "manifest:active");
          location.reload();
          return;
        case "screenshot": {
          const blob = await this.platform.screenshot();
          if (!blob) { status = "failed"; result = { error: "screenshots unsupported on this platform" }; break; }
          const fd = new FormData();
          fd.append("file", blob, "screenshot.jpg");
          await this.api.request("/api/v1/device/screenshot", { method: "POST", body: fd });
          break;
        }
        case "collect_diagnostics":
          result = { version: VERSION, platform: this.platform.name, ua: navigator.userAgent, manifest: this.manifest?.version,
            cache_bytes: await cacheBytes(), queue: (await store.keys("queue")).length, capabilities: this.platform.capabilities(),
            storage: await this.platform.storage(), clock_offset_ms: this.api.clockOffsetMs, errors: this.errors, info: await this.platform.deviceInfo() };
          break;
        case "update_app":
          if (this.platform.native?.updateApp) await this.platform.native.updateApp(c.payload?.url);
          else { status = "failed"; result = { error: "remote update unsupported; browser player updates on reload" }; }
          break;
        default: status = "failed"; result = { error: "unknown command" };
      }
    } catch (e) { status = "failed"; result = { error: String(e) }; }
    ack();
  }

  identify() {
    const el = h("div", "sm-identify", this.manifest?.player.name || "SIGNMASTER");
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 15000);
  }
}

window.addEventListener("resize", () => app.applyDisplayGeometry());
const app = new PlayerApp();
(window as any).signmasterPlayer = app;
app.start().catch((e) => console.error(e));
