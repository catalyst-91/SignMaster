// SIGNMASTER universal player runtime.
import { Api, AuthError } from "./api";
import { cacheBytes, type ChunkSource, downloadManifest, garbageCollect, Progress } from "./downloader";
import { Platform } from "./platform/index";
import { present, renderItem, renderLayout, renderMedia, RenderContext, Slide } from "./renderer";
import { localTimeIn, resolve, Resolution, Rule } from "./schedule";
import { shuffled, syncPosition } from "./sequencer";
import { settings, store } from "./store";
import { type EmergencyBroadcast, isExpired, itemLive, type Manifest, type Playlist, type PlaylistItem } from "./types";
import { HealthMonitor } from "./health";
import { CastReceiver } from "./cast";
import { quoteFor } from "./quotes";
import { VENUE_CSS, VenueView } from "./venue";
import { adoptServer, effective, geometry, loadLocal, type LocalDisplay, type LocalServerBlock, orientFixed, saveLocal, serverList } from "./local";
import { PANEL_CSS, SetupPanel, testPattern } from "./setup-panel";
import { deadmanTripped, pixelShift, Quarantine, type ReliabilityBlock, staggerMs } from "./reliability";
import { ambientActive, ambientMayRun, type Command, detectSwipe, parsePhrase, swipeCommand } from "./controls";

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
  /** move a playlist on or back (voice "next"/"back", swipes); null when what's showing isn't a playlist */
  skip: ((dir: 1 | -1) => void) | null = null;
  currentPlay: { started: number; item?: PlaylistItem; playlist?: number; res: Resolution; name?: string } | null = null;
  deployment: { status: string; failed?: string; reason?: string; progress?: Progress } = { status: "active" };
  displayPower: "on" | "standby" | "unknown" = "unknown";
  ws: WebSocket | null = null;
  syncing = false;
  errors: string[] = [];
  hbTimer: any = null;
  health = new HealthMonitor();
  audioOutput = "";
  audioResult = "";
  emergency: EmergencyBroadcast[] = [];
  /** Venue Event Mode: room door or wayfinding screen, drawn over scheduled content */
  venue: VenueView | null = null;
  /** last condition states from the server, by condition id (kept across restarts for offline use) */
  conditions: Record<string, boolean> = {};
  /** site-local sharing: other players at the site to fetch from, the site key, and what we serve on */
  sharing: { key: string; peers: { name: string; urls: string[] }[] } | null = null;
  peerServing: { port: number; addresses: string[] } | null = null;
  peerBytes = 0;
  deadPeers = new Set<string>();
  emergencyKey = "";
  quarantine = new Quarantine();
  shiftKey = "0,0";
  deadman = false;
  syncNotBefore = 0;
  /** on-screen display settings (see local.ts); preview is what the setup panel is showing unsaved */
  local: LocalDisplay = loadLocal();
  localPreview: { v: LocalDisplay; pattern: boolean } | null = null;
  panel: SetupPanel | null = null;
  autostartResult: any = null;
  cast = new CastReceiver(() => this.api, (l, m) => this.log(l, m), () => $("app"),
    (on, name) => { this.platform.native?.airplay?.(on, name).catch(() => undefined); });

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
    this.initSetupPanel();
    this.applyDisplayGeometry();
    let server = settings.get("server") || this.platform.native?.serverUrl?.() || null;
    if (!server && /^https?:$/.test(location.protocol) && location.pathname.indexOf("/player") === 0) server = location.origin;
    if (!server) return this.setupScreen();
    this.api = new Api(server, settings.get("token"));
    this.api.onSwitch = (base) => {
      this.log("warn", `now using server ${base}`);
      this.ws?.close();  // reconnects to the new address
      setTimeout(() => this.heartbeat(), 500);
    };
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
    this.health.start();
    // any touch extends interactive content
    document.addEventListener("pointerdown", () => {
      if (this.interactiveUntil > this.api.now()) {
        const idle = (Number(this.manifest?.player.touch?.idle_return_s) || 30) * 1000;
        this.interactiveUntil = this.api.now() + idle;
        clearTimeout(this.interactiveTimer);
        this.interactiveTimer = setTimeout(() => this.endInteractive(), idle + 50);
      }
    });
    this.emergency = (await store.get("kv", "emergency").catch(() => undefined)) || [];
    this.conditions = (await store.get("kv", "conditions").catch(() => undefined)) || {};
    const sharing = await store.get("kv", "sharing").catch(() => undefined);
    if (sharing) this.applySharing(sharing);
    setInterval(() => this.tick(), 500);
    this.scheduleHeartbeat(5000);
    setInterval(() => this.flushQueue(), 30000);
    setInterval(() => this.sync(), 5 * 60 * 1000);
    window.addEventListener("online", () => { this.sync(); this.connectWs(); });
    this.connectWs();
    // After a power cut a whole site restarts at once. Screens that already have content keep
    // playing it and wait their turn (a fixed per-player delay) before downloading anything.
    const wait = staggerMs(saved?.player.reliability as ReliabilityBlock | undefined, !!saved);
    if (wait) {
      this.syncNotBefore = Date.now() + wait;
      this.log("info", `startup stagger: first download in ${Math.round(wait / 1000)}s`);
      setTimeout(() => this.sync(), wait + 50);
    } else await this.sync();
  }

  /** Reliability settings from the server (only present when that feature is on). */
  get rel(): ReliabilityBlock | undefined { return this.manifest?.player.reliability as ReliabilityBlock | undefined; }

  noteContact() { settings.set("last_contact", String(Date.now())); }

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
    if (this.syncing || !this.api?.token || Date.now() < this.syncNotBefore) return;
    this.syncing = true;
    try {
      const headers: Record<string, string> = {};
      if (this.manifest) headers["If-None-Match"] = `"${this.manifest.version}"`;
      const r = await this.api.request("/api/v1/device/manifest", { headers });
      if (r.status === 304) return this.noteContact();
      if (!r.ok) throw new Error(`manifest HTTP ${r.status}`);
      this.noteContact();
      const man: Manifest = await r.json();
      if (man.version === settings.get("quarantined")) return; // stays on the last good version until the content changes
      if (this.manifest && man.version === this.manifest.version) return;
      if (this.deployment.failed === man.version && Date.now() - Number(settings.get("failed_at") || 0) < 10 * 60000) return;
      this.deployment = { status: "downloading" };
      await store.put("kv", "manifest:pending", man);
      try {
        this.deadPeers.clear();
        await downloadManifest(this.api, man, (p) => { this.deployment.progress = p; }, this.peerSource());
      } catch (e) {
        this.deployment = { status: "failed", failed: man.version, reason: String(e) };
        this.health.downloadFailures++;
        this.health.lastDownloadError = String(e).slice(0, 200);
        settings.set("failed_at", String(Date.now()));
        this.log("error", `deployment ${man.version.slice(0, 8)} failed: ${e}`);
        this.heartbeat();
        return;
      }
      await this.activate(man, true);
      $("screen").style.display = "none";
      this.deployment = { status: "active" };
      this.health.downloadFailures = 0;
      this.log("info", `activated manifest ${man.version.slice(0, 8)}`);
      this.heartbeat();
    } catch (e) {
      if (e instanceof AuthError) return this.onAuthError();
      // offline or server error: keep playing the last known good deployment
    } finally {
      this.syncing = false;
    }
  }

  async activate(man: Manifest, persist: boolean, watch = persist) {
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
    // A newly downloaded version is on trial: if it keeps failing straight away, roll back.
    if (watch && prev && prev.version !== man.version) {
      this.quarantine.cfg = (man.player.reliability as ReliabilityBlock | undefined)?.quarantine || { enabled: false };
      this.quarantine.watch(man.version, Date.now());
    }
    this.rules = man.schedules.map((s) => new Rule(s));
    this.holidays = new Set(man.holidays);
    if (adoptServer(man.player.local as LocalServerBlock | undefined)) this.local = loadLocal();
    this.applyServers();
    this.applyAutostart();
    this.applyDisplayGeometry();
    const out = (man.player.audio?.output || "auto") as any;
    if (out !== this.audioOutput) {
      this.audioOutput = out;
      this.audioResult = await this.platform.setAudioOutput(out).catch(() => "unsupported");
      if (this.audioResult === "unsupported") this.log("warn", `audio output '${out}' cannot be selected on this device; using its default output`);
    }
    for (const id of Object.keys(man.datasources)) {
      const cached = await store.get("kv", `ds:${id}`).catch(() => undefined);
      if (cached !== undefined) this.ds.set(Number(id), cached);
    }
    this.startDataSources();
    this.cast.configure(man.player.cast, man.player.name, this.api.now());
    this.configureVenue(man);
    this.configureControls(man);
    this.state.key = ""; // force re-render with new content
    this.tick();
    setTimeout(() => oldUrls.forEach((u) => URL.revokeObjectURL(u)), 5000);
    if (persist) garbageCollect([man, prev]).catch(() => undefined);
  }

  configureVenue(man: Manifest) {
    if (!man.venue) {
      if (this.venue) this.venue.set(null), this.venue.hide();
      return;
    }
    if (!this.venue) {
      if (!document.getElementById("sm-venue-css")) {
        const st = document.createElement("style");
        st.id = "sm-venue-css";
        st.textContent = VENUE_CSS;
        document.head.appendChild(st);
      }
      this.venue = new VenueView($("app"), (id) => {
        const url = this.blobUrls.get(id);
        if (!url) return null;
        return { url, video: (this.manifest?.media[String(id)]?.kind || "") === "video" };
      });
    }
    const eff = effective(this.manifest?.player, this.local, !!this.manifest?.player.local?.locked);
    this.venue.setOptions({ orientation: eff.orientation, textScale: eff.textScale });
    this.venue.set(man.venue);
  }

  /** Turn, size and inset the content to the dashboard's player settings and the on-screen ones
   *  (local.ts). The pairing and setup screens turn with it so they're readable on a turned screen. */
  applyDisplayGeometry() {
    const app = $("app");
    const p = this.manifest?.player;
    const locked = !!p?.local?.locked;
    const pv = this.localPreview;
    const eff = effective(p, pv ? pv.v : this.local, locked && !pv);
    const W = window.innerWidth, H = window.innerHeight;
    const g = geometry(W, H, eff);
    app.style.width = `${g.width}px`;
    app.style.height = `${g.height}px`;
    app.style.transformOrigin = "0 0";
    const [dx, dy] = pixelShift(Date.now(), this.rel?.pixel_shift);
    this.shiftKey = `${dx},${dy}`;
    app.style.transform = (dx || dy ? `translate(${dx}px, ${dy}px) ` : "") + g.transform;
    document.documentElement.style.setProperty("--sm-text-scale", String(eff.textScale));
    for (const id of ["screen", "blackout"]) orientFixed($(id), W, H, g.rot);
    this.venue?.setOptions({ orientation: eff.orientation, textScale: eff.textScale });
    const old = document.getElementById("sm-pattern");
    if (old) old.remove();
    if (pv?.pattern) {
      const svg = testPattern(eff, g.width, g.height, `${eff.orientation.replace("_", " ")} · ${eff.fit} · output ${W}×${H}`);
      svg.id = "sm-pattern";
      app.appendChild(svg);
    }
    this.applyWall(g.width, g.height);
  }

  initSetupPanel() {
    if (this.panel) return;
    const st = document.createElement("style");
    st.textContent = PANEL_CSS;
    document.head.appendChild(st);
    this.panel = new SetupPanel({
      local: () => this.local,
      locked: () => !!this.manifest?.player.local?.locked,
      pinHash: () => this.manifest?.player.local?.pin_hash || "",
      preview: (v, pattern) => { this.localPreview = this.panel?.isOpen ? { v, pattern } : null; this.applyDisplayGeometry(); },
      save: (v) => {
        const before = this.local.server_profile;
        this.local = v;
        saveLocal(v);
        this.localPreview = null;
        this.applyDisplayGeometry();
        if (before !== v.server_profile) this.applyServers();
        this.applyAutostart();
        this.log("info", "on-screen display settings saved");
        this.heartbeat();
      },
      servers: () => (this.manifest?.player.servers?.profiles || []) as any,
      serverInUse: () => this.api?.base || "not set up",
      canAutostart: () => !!this.platform.native?.setAutostart,
      info: () => {
        const id = this.manifest?.player.id || settings.get("player_id") || "not paired";
        return `${this.manifest?.player.name || "Unpaired screen"} · player ${id} · ${window.innerWidth}×${window.innerHeight} · ${this.platform.name} ${VERSION}`;
      },
      orient: (el) => {
        const eff = effective(this.manifest?.player, this.localPreview?.v || this.local, false);
        orientFixed(el, window.innerWidth, window.innerHeight, geometry(1, 1, eff).rot);
      },
    });
  }

  /** Server profiles: the addresses to use and fail over between (api.ts). */
  applyServers() {
    if (!this.api) return;
    const sv = this.manifest?.player.servers;
    if (!sv) return;  // no profiles: keep the address the player was set up with
    this.api.setBases(serverList(settings.get("server") || this.api.base, sv, this.local.server_profile));
  }

  /** Launch on startup: the on-screen choice wins, else the dashboard's (on by default). */
  async applyAutostart() {
    const fn = this.platform.native?.setAutostart;
    if (!fn) return;
    const want = typeof this.local.autostart === "boolean" ? this.local.autostart : this.manifest?.player.autostart !== false;
    try { this.autostartResult = await fn(want); } catch (e) { this.autostartResult = { requested: want, applied: null, error: String(e) }; }
  }

  /** Video wall (multi_player): the stage is sized to the whole wall, including bezel gaps, and
   * shifted so this screen shows only its own tile. Content hidden behind bezels is not drawn,
   * which keeps straight lines straight across screens. */
  applyWall(lw: number, lh: number) {
    const w = this.manifest?.player.wall || {};
    const st = this.stage.style;
    const rows = Math.max(1, Number(w.rows) || 1), cols = Math.max(1, Number(w.cols) || 1);
    if (!w.enabled || w.mode === "single_player" || rows * cols === 1) {
      st.width = st.height = st.left = st.top = st.right = st.bottom = "";
      return;
    }
    const bh = Math.max(0, Number(w.bezel_h_px) || 0), bv = Math.max(0, Number(w.bezel_v_px) || 0);
    const row = Math.min(rows - 1, Math.max(0, Number(w.row) || 0)), col = Math.min(cols - 1, Math.max(0, Number(w.col) || 0));
    st.right = st.bottom = "auto";
    st.width = `${cols * lw + (cols - 1) * bh}px`;
    st.height = `${rows * lh + (rows - 1) * bv}px`;
    st.left = `${-col * (lw + bh)}px`;
    st.top = `${-row * (lh + bv)}px`;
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
    volume: () => (this.manifest?.player.audio?.mute || this.manifest?.player.audio?.output === "none") ? 0 : this.manifest?.player.volume ?? 100,
    audioSink: () => this.platform.audioSinkId,
    log: (l, m, c) => this.log(l, m, c),
    action: (a) => this.touchAction(a),
  };

  // ------------------------------------------------------------ touch
  interactiveUntil = 0;
  interactiveTimer: any = null;

  /** Interactive content temporarily replaces the schedule; it returns after the idle time. */
  touchAction(a: { do: string; target?: string | number; url?: string; duration_s?: number }) {
    const man = this.manifest;
    if (!man) return;
    const idle = (a.duration_s || Number(man.player.touch?.idle_return_s) || 30) * 1000;
    const hold = () => {
      this.interactiveUntil = this.api.now() + idle;
      clearTimeout(this.interactiveTimer);
      this.interactiveTimer = setTimeout(() => this.endInteractive(), idle + 50);
    };
    const res = { state: "ACTIVE", source: "touch", content_type: null, content_id: null, schedule_id: null } as any;
    if (a.do === "back") return this.endInteractive();
    if (a.do === "call_staff") return void this.callStaff("touch");
    if (a.do === "go_layout") {
      const lay = man.layouts[String(a.target)];
      if (!lay) return this.log("warn", `touch target layout ${a.target} is not on this player`);
      hold(); this.endPlay(true); clearTimeout(this.seqTimer); this.skip = null;
      this.show(renderLayout(this.ctx, lay), "fade");
      this.beginPlay({ ...res, content_type: "layout", content_id: lay.id }, { name: lay.name });
    } else if (a.do === "go_playlist") {
      const pl = man.playlists[String(a.target)];
      if (!pl) return;
      hold(); this.endPlay(true); clearTimeout(this.seqTimer);
      this.playPlaylist(pl, { ...res, content_type: "playlist", content_id: pl.id });
    } else if (a.do === "play_media") {
      const m = man.media[String(a.target)];
      if (!m) return;
      hold(); this.endPlay(true); clearTimeout(this.seqTimer); this.skip = null;
      this.show(renderMedia(this.ctx, m, "contain", false), "fade");
      this.beginPlay({ ...res, content_type: "media", content_id: m.id }, { name: m.name });
    } else if (a.do === "open_url" && a.url && /^https?:/.test(a.url)) {
      hold(); clearTimeout(this.seqTimer);
      const el = h("div", "sm-fill");
      const f = document.createElement("iframe");
      f.className = "sm-fill sm-iframe";
      f.src = a.url;
      el.appendChild(f);
      this.show({ el, dispose: () => { f.src = "about:blank"; } }, "fade");
    }
  }

  // ------------------------------------------------------------ call staff, voice and swipes
  lastCall = 0;

  async callStaff(source: "touch" | "voice") {
    if (!this.manifest?.player.call_staff) return this.log("warn", "call staff isn't turned on for this screen");
    if (Date.now() - this.lastCall < 5000) return; // a double press is one call
    this.lastCall = Date.now();
    this.notice("Calling staff…");
    try {
      await this.api.post("/api/v1/device/call-staff", { source });
      this.notice("Staff have been called. Someone will be with you shortly.");
    } catch (e) {
      this.log("warn", `call staff failed: ${e}`);
      this.notice("Couldn't reach staff from this screen. Please ask at the counter.");
    }
  }

  noticeEl: HTMLElement | null = null;
  noticeTimer: any = null;

  /** A short message across the bottom of the screen (for people standing at it). */
  notice(text: string) {
    if (!this.noticeEl) {
      this.noticeEl = h("div", "sm-notice");
      this.noticeEl.setAttribute("role", "status");
      document.body.appendChild(this.noticeEl);
    }
    this.noticeEl.textContent = text;
    this.noticeEl.style.display = "block";
    clearTimeout(this.noticeTimer);
    this.noticeTimer = setTimeout(() => { if (this.noticeEl) this.noticeEl.style.display = "none"; }, 6000);
  }

  userCommand(c: Command, source: "voice" | "touch") {
    this.log("info", `${source} command: ${c}`);
    if (c === "help") return void this.callStaff(source === "voice" ? "voice" : "touch");
    if (c === "home") return this.endInteractive();
    if (c === "back" && this.interactiveUntil > this.api.now()) return this.endInteractive();
    if (this.skip) this.skip(c === "back" ? -1 : 1);
  }

  controlsKey = "";
  swipeStart: { x: number; y: number; t: number } | null = null;
  recognizer: any = null;

  configureControls(man: Manifest) {
    const c = man.player.controls;
    const key = JSON.stringify(c || null);
    if (key === this.controlsKey) return;
    this.controlsKey = key;
    this.recognizer?.abort?.();
    this.recognizer = null;
    if (c?.gestures && !(this as any)._swipeBound) {
      (this as any)._swipeBound = true;
      document.addEventListener("pointerdown", (e) => { this.swipeStart = { x: e.clientX, y: e.clientY, t: Date.now() }; }, { passive: true });
      document.addEventListener("pointerup", (e) => {
        const s = this.swipeStart;
        this.swipeStart = null;
        if (!s || !this.manifest?.player.controls?.gestures) return;
        const cmd = swipeCommand(detectSwipe(s.x, s.y, e.clientX, e.clientY, Date.now() - s.t));
        if (cmd && (cmd !== "help" || this.manifest.player.call_staff)) this.userCommand(cmd, "touch");
      }, { passive: true });
    }
    const SR = (globalThis as any).SpeechRecognition || (globalThis as any).webkitSpeechRecognition;
    if (c?.voice) {
      if (!SR) { this.log("warn", "voice control is on but this device's browser has no speech recognition"); return; }
      const rec = new SR();
      rec.lang = c.lang || "en-AU";
      rec.continuous = true;
      rec.interimResults = false;
      rec.onresult = (ev: any) => {
        const r = ev.results[ev.results.length - 1];
        const cmd = r && r.isFinal ? parsePhrase(r[0].transcript) : null;
        if (cmd) this.userCommand(cmd, "voice");
      };
      rec.onend = () => { if (this.recognizer === rec) setTimeout(() => { try { rec.start(); } catch { /* already running */ } }, 1000); };
      rec.onerror = (ev: any) => this.log("warn", `voice control: ${ev.error || "error"}`);
      this.recognizer = rec;
      try { rec.start(); } catch (e) { this.log("warn", `voice control could not start: ${e}`); }
    }
  }

  endInteractive() {
    clearTimeout(this.interactiveTimer);
    this.interactiveUntil = 0;
    this.state.key = "";
    this.tick();
  }

  // ------------------------------------------------------------- schedule
  tick() {
    if (!this.manifest || !this.api) return;
    const now = this.api.now();
    const p = this.manifest.player;
    const local = localTimeIn(now, p.timezone);
    const ps = pixelShift(Date.now(), this.rel?.pixel_shift);
    if (`${ps[0]},${ps[1]}` !== this.shiftKey) this.applyDisplayGeometry();
    // Dead-man's switch: after too long without hearing from any server, stop trusting the cached
    // schedule and show the fallback content (emergency messages still show).
    const dm = deadmanTripped(Number(settings.get("last_contact") || 0), Date.now(), this.rel);
    if (dm !== this.deadman) {
      this.deadman = dm;
      this.log("warn", dm ? `no server contact for over ${this.rel?.deadman_hours}h: showing fallback content` : "server contact restored: back to the schedule");
    }
    const md = dm ? undefined : p.manual_display;
    const manualActive = !!md && (md.until_ms === null || now < md.until_ms);
    // Content past its expiry time drops out here, so it stops on time even while offline.
    const live = (type: string | null | undefined, id: any) => !type || this.contentLive(type, id, now);
    const fb = p.fallback && live(p.fallback.type, p.fallback.id) ? p.fallback : null;
    // "Show this now" ends by itself at until_ms, even while offline.
    const to = !dm && p.takeover && now < p.takeover.until_ms && live(p.takeover.type, p.takeover.id) ? p.takeover : null;
    const res = resolve(dm ? [] : this.rules.filter((r) => live(r.contentType, r.contentId)), local, this.holidays, {
      manualState: md ? md.state : null, manualActive, fallbackPlaylistId: p.default_playlist_id && live("playlist", p.default_playlist_id) ? p.default_playlist_id : null,
      fallback: fb, conditions: this.conditions, takeover: to,
    });
    this.renderEmergency(now);
    this.cast.tick(now, p.name);
    // Venue screens show bookings instead of scheduled content. Emergency messages, "show this
    // now", emergency schedules and display off / blackout still win.
    if (this.venue) {
      const venueOn = !to && !manualActive && res.state === "ACTIVE" && res.source !== "emergency" && this.venue.wantsScreen(now);
      if (venueOn) this.venue.tick(now); else this.venue.hide();
      this.stage.style.visibility = venueOn ? "hidden" : "";
    }
    const interactive = this.interactiveUntil > now && res.state === "ACTIVE" && res.source !== "emergency";
    // Ambient mode: calm content (dimmed) at quiet times. Emergencies, "show this now", manual
    // display states and someone using the screen always win.
    const amb = p.ambient;
    const ambientOn = !!amb && !dm && ambientMayRun(res.source, res.state, interactive) && ambientActive(amb, local, this.conditions)
      && live(amb.content.type, amb.content.id);
    if (ambientOn && amb) {
      res.source = "ambient"; res.content_type = amb.content.type; res.content_id = amb.content.id; res.schedule_id = null;
    }
    const dim = ambientOn ? String(Math.max(0.1, Math.min(1, amb?.dim ?? 0.6))) : "";
    if (this.stage.dataset.dim !== dim) {
      this.stage.dataset.dim = dim;
      this.stage.style.filter = dim ? `brightness(${dim})` : "";
    }
    const key = `${res.state}|${res.content_type}|${res.content_id}|${res.schedule_id}`;
    if (key !== this.state.key && !interactive) {
      this.state = { key, res };
      this.switchTo(res);
    }
    this.slide?.tick?.(now);
  }

  async switchTo(res: Resolution) {
    this.skip = null;
    this.endPlay(false);
    clearTimeout(this.seqTimer);
    if (res.state !== "ACTIVE") {
      this.health.setPlaying(true);
      this.health.watchVideo(null, null);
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
          this.health.setPlaying(true);
          this.health.watchVideo(null, null);
          this.beginPlay(res, { name: lay.name });
          this.seqTimer = setTimeout(() => { this.endPlay(true); loop(); }, Math.max(5000, lay.duration_ms));
        };
        return loop();
      }
    } else if (res.content_type === "media") {
      const m = man.media[String(res.content_id)];
      if (m) {
        const slide = renderMedia(this.ctx, m, "contain", true);
        this.show(slide, "fade");
        this.health.setPlaying(true);
        this.health.watchVideo(slide.video, m.name);
        this.beginPlay(res, { name: m.name });
        return;
      }
    }
    if (res.source === "idle") this.health.setPlaying(true); // nothing scheduled: screensaver is intended
    else {
      this.health.setPlaying(false, `${res.content_type} ${res.content_id} is not available on the player`);
      this.log("warn", `scheduled ${res.content_type} ${res.content_id} unavailable; showing screensaver`);
    }
    this.showIdle(man.player.idle_message || "");
  }

  /** False when content has expired (or, for a playlist, every item in it has). */
  contentLive(type: string, id: any, now: number): boolean {
    const man = this.manifest;
    if (!man) return false;
    if (type === "media") return !isExpired(man.media[String(id)], now);
    if (type === "layout") return !isExpired(man.layouts[String(id)], now);
    if (type === "playlist") {
      const pl = man.playlists[String(id)];
      return !pl || !pl.items.length || pl.items.some((it) => itemLive(man, it, now));
    }
    return true;
  }

  playPlaylist(pl: Playlist, res: Resolution) {
    const sync = this.manifest!.player.sync;
    const liveItems = () => pl.items.filter((it) => itemLive(this.manifest!, it, this.api.now()));
    let order = pl.shuffle && !sync ? shuffled(liveItems()) : liveItems();
    let idx = 0;
    const step = () => {
      this.skip = sync ? null : (dir) => {  // synchronised walls keep their shared timing
        clearTimeout(this.seqTimer);
        if (dir < 0) idx = (idx - 2 + order.length * 2) % Math.max(1, order.length);
        step();
      };
      let it: PlaylistItem;
      let elapsed = 0;
      let remaining: number;
      if (order.some((x) => !itemLive(this.manifest!, x, this.api.now()))) { order = liveItems(); idx = 0; }
      if (!order.length) { this.state.key = ""; setTimeout(() => this.tick(), 0); return; } // everything expired: re-resolve
      if (sync) {
        const pos = syncPosition(order, sync.epoch_ms, this.api.now());
        it = order[pos.index];
        elapsed = pos.elapsed;
        remaining = pos.remaining;
      } else {
        if (idx >= order.length) { idx = 0; order = pl.shuffle ? shuffled(liveItems()) : liveItems(); if (!order.length) { this.state.key = ""; setTimeout(() => this.tick(), 0); return; } }
        it = order[idx++];
        remaining = it.duration_ms;
      }
      const slide = renderItem(this.ctx, it);
      if (!slide) {
        this.health.playbackError(`${it.type} ${it.ref} missing from playlist ${pl.name}`);
        this.health.setPlaying(false, `items in playlist '${pl.name}' cannot be shown`);
        this.seqTimer = setTimeout(step, 1000);
        return;
      }
      this.health.setPlaying(true);
      this.endPlay(true);
      this.show(slide, elapsed > 500 ? "none" : it.transition);
      const name = it.type === "media" ? this.manifest!.media[String(it.ref)]?.name : this.manifest!.layouts[String(it.ref)]?.name;
      this.beginPlay(res, { item: it, playlist: pl.id, name });
      this.health.watchVideo(slide.video, name || null);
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

  /** Screensaver shown when nothing is scheduled and there is no fallback content. */
  showIdle(message: string) {
    const p = this.manifest?.player;
    const ss = p?.screensaver || { mode: "clock" };
    const mode = ss.mode || "clock";
    const el = h("div", `sm-idle sm-fill sm-ss-${mode}`);
    if (mode === "off") { this.show({ el: h("div", "sm-fill"), dispose: () => undefined }, "fade"); return; }
    const timers: any[] = [];
    const walls = (ss.media_ids || []).filter((id) => this.blobUrls.has(Number(id)));
    if ((mode === "wallpaper" || mode === "clock_wallpaper") && walls.length) {
      const bg = h("div", "sm-ss-bg sm-fill");
      el.appendChild(bg);
      let i = 0;
      const next = () => {
        const id = Number(walls[i++ % walls.length]);
        const entry = this.manifest?.media[String(id)];
        const node = entry?.kind === "video" ? document.createElement("video") : document.createElement("img");
        node.className = "sm-fill sm-ss-img sm-anim-in-fade";
        (node as any).src = this.blobUrls.get(id);
        if (node instanceof HTMLVideoElement) { node.muted = true; node.autoplay = true; node.loop = true; node.setAttribute("playsinline", ""); }
        bg.appendChild(node);
        while (bg.children.length > 2) bg.firstElementChild?.remove();
      };
      next();
      if (walls.length > 1) timers.push(setInterval(next, Math.max(5, ss.rotate_s || 30) * 1000));
    }
    const fg = h("div", "sm-ss-fg");
    el.appendChild(fg);
    const clk = h("div", "sm-idle-clock");
    const date = h("div", "sm-ss-date");
    const quote = h("div", "sm-ss-quote");
    if (mode === "quotes") fg.appendChild(quote);
    if (mode !== "wallpaper" || !walls.length) { fg.appendChild(clk); fg.appendChild(date); }
    if (mode === "clock" && message && message !== "SIGNMASTER") fg.appendChild(h("div", "sm-brand", message));
    if (ss.show_name) fg.appendChild(h("div", "sm-muted", p?.name || ""));
    let lastSlot = -1;
    const tz = this.ctx.timezone();
    const tick = (now: number) => {
      clk.textContent = new Intl.DateTimeFormat("en-AU", { timeZone: tz, hour: "2-digit", minute: "2-digit" }).format(new Date(now));
      date.textContent = new Intl.DateTimeFormat("en-AU", { timeZone: tz, weekday: "long", day: "numeric", month: "long" }).format(new Date(now));
      const slot = Math.floor(now / (Math.max(10, ss.rotate_s || 30) * 1000));
      if (mode === "quotes" && slot !== lastSlot) {
        lastSlot = slot;
        const q = quoteFor(slot);
        quote.innerHTML = "";
        quote.appendChild(h("blockquote", "sm-anim-in-fade", `“${q.text}”`));
        quote.appendChild(h("cite", "", q.author));
      }
    };
    tick(this.api ? this.api.now() : Date.now());
    this.show({ el, tick, dispose: () => timers.forEach(clearInterval) }, "fade");
  }

  // ------------------------------------------------------------ site-local sharing
  /** Fetch chunks from other players at the site first. Every file is still checked against its
   *  SHA-256, and anything a peer can't provide comes from the server. */
  peerSource(): ChunkSource | undefined {
    const fetchPeer = this.platform.native?.peerFetch;
    if (!fetchPeer || !this.sharing?.peers.length) return undefined;
    return {
      fetch: async (sha, start, end) => {
        const s = this.sharing;
        if (!s) return null;
        for (const peer of s.peers) {
          for (const base of peer.urls) {
            if (this.deadPeers.has(base)) continue;
            const r = await fetchPeer(`${base}/sm-peer/v1/blob/${sha}`, s.key, start, end).catch(() => ({ status: 0, data: null }));
            if ((r.status === 206 || r.status === 200) && r.data && r.data.byteLength === end - start + 1) {
              this.peerBytes += r.data.byteLength;
              return new Blob([r.data]);
            }
            if (r.status !== 404 && r.status !== 503) this.deadPeers.add(base); // unreachable or wrong key: stop asking
            else if (r.status === 404) break; // this peer doesn't have the file; try the next peer
          }
        }
        return null;
      },
    };
  }

  async applySharing(sh: any) {
    const n = this.platform.native;
    const on = !!(sh && sh.enabled && sh.key);
    store.put("kv", "sharing", on ? sh : { enabled: false }).catch(() => undefined);
    this.sharing = on ? { key: String(sh.key), peers: Array.isArray(sh.peers) ? sh.peers.filter((p: any) => Array.isArray(p?.urls)) : [] } : null;
    if (!n?.peerShare) return;
    if (on && n.onPeerRead && !this.peerServing) {
      n.onPeerRead(async (sha, start, end) => {
        const blob: Blob | undefined = await store.get("blobs", sha);
        if (!blob) return null;
        return { size: blob.size, data: await blob.slice(start, end + 1).arrayBuffer() };
      });
    }
    if (on || this.peerServing) {
      const r = await n.peerShare(on, on ? String(sh.key) : "").catch(() => null);
      const was = !!this.peerServing;
      this.peerServing = r && !r.error && r.addresses?.length ? { port: r.port, addresses: r.addresses } : null;
      if (r?.error) this.log("warn", `can't share files with other players: ${r.error}`);
      else if (!was && this.peerServing) this.log("info", `sharing files with other players on port ${this.peerServing.port}`);
    }
  }

  // ------------------------------------------------------------ conditions
  setConditions(states: Record<string, boolean>) {
    const next: Record<string, boolean> = {};
    for (const [k, v] of Object.entries(states)) next[k] = !!v;
    if (JSON.stringify(next) === JSON.stringify(this.conditions)) return;
    this.conditions = next;
    store.put("kv", "conditions", next).catch(() => undefined);
    this.log("info", `conditions: ${Object.entries(next).map(([k, v]) => `${k}=${v ? "on" : "off"}`).join(", ") || "none"}`);
  }

  // ------------------------------------------------------------ emergency
  setEmergency(list: EmergencyBroadcast[]) {
    this.emergency = list;
    store.put("kv", "emergency", list).catch(() => undefined);
    this.renderEmergency(this.api.now());
  }

  /** Emergency messages sit above everything, including blackout, and wake the display. */
  renderEmergency(now: number) {
    const live = this.emergency.filter((b) => b.ends_ms === null || b.ends_ms > now);
    const key = live.map((b) => b.id).join(",");
    if (key === this.emergencyKey) return;
    this.emergencyKey = key;
    document.getElementById("sm-emergency")?.remove();
    if (!live.length) { this.state.key = ""; return; }
    const order = { blank: 4, evacuation: 3, critical: 2, warning: 1, info: 0 } as Record<string, number>;
    const b = live.slice().sort((x, y) => (order[y.level] || 0) - (order[x.level] || 0))[0];
    if (b.level === "blank") { // kill switch: plain black above everything, no words on screen
      const el = h("div", "sm-emergency sm-em-blank sm-em-fullscreen");
      el.id = "sm-emergency";
      el.setAttribute("aria-label", "Screen blanked");
      $("app").appendChild(el);
      this.log("warn", `screen blanked: ${b.title}`);
      return;
    }
    const layout = b.style?.layout || (b.level === "info" || b.level === "warning" ? "banner" : "fullscreen");
    const el = h("div", `sm-emergency sm-em-${b.level} sm-em-${layout}${b.style?.flash ? " sm-em-flash" : ""}`);
    el.id = "sm-emergency";
    el.setAttribute("role", "alert");
    el.appendChild(h("div", "sm-em-title", b.title));
    if (b.message) el.appendChild(h("div", "sm-em-msg", b.message));
    if (live.length > 1) el.appendChild(h("div", "sm-em-more", `+${live.length - 1} more`));
    $("app").appendChild(el);
    if (layout === "fullscreen") this.platform.setDisplayPower(true).catch(() => undefined);
    this.log("warn", `emergency message shown: ${b.title}`);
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
    if (level === "error") {
      this.errors.push(message);
      this.errors = this.errors.slice(-10);
      if (this.quarantine.error(Date.now())) this.rollback().catch(() => undefined);
    }
    store.put("queue", undefined, { kind: "log", level, message: String(message).slice(0, 3900), context, at: new Date().toISOString() }).catch(() => undefined);
  }

  /** Quarantine: go back to the previous content and tell the server why. */
  async rollback() {
    const bad = this.manifest;
    const prev: Manifest | undefined = await store.get("kv", "manifest:previous").catch(() => undefined);
    if (!bad || !prev || prev.version === bad.version) return;
    const q = this.quarantine.cfg || {};
    const reason = `quarantined: ${q.errors ?? 3} playback errors within ${q.window_s ?? 120}s of activation; rolled back to ${prev.version.slice(0, 8)}`;
    settings.set("quarantined", bad.version);
    await this.activate(prev, true, false);
    this.deployment = { status: "failed", failed: bad.version, reason };
    this.log("warn", reason);
    this.heartbeat();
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
      peer: this.peerServing ? { ...this.peerServing, files: (await store.keys("blobs").catch(() => [])).length } : null,
      download: { ...(this.deployment.progress ? { done: this.deployment.progress.done, total: this.deployment.progress.total } : {}),
        peer_bytes: this.peerBytes,
        failures: this.health.downloadFailures, last_error: this.health.lastDownloadError },
      health: this.health.report(),
      audio: { requested: this.audioOutput || "auto", applied: this.audioResult || "auto", method: this.platform.audioMethod },
      clock_offset_ms: this.api.clockOffsetMs, capabilities: this.platform.capabilities(), errors: this.errors.slice(-5),
      local_display: this.local, server_url: this.api.base, autostart: this.autostartResult,
    };
    try {
      const t0 = Date.now();
      const r = await this.api.post("/api/v1/device/heartbeat", body);
      this.api.learnClock(t0, Date.now(), r.server_time_ms);
      this.noteContact();
      if (r.manifest_version && r.manifest_version !== this.manifest?.version && this.deployment.status !== "downloading") this.sync();
      for (const c of r.commands || []) this.command(c);
      if (Array.isArray(r.emergency)) this.setEmergency(r.emergency);
      if (r.conditions && typeof r.conditions === "object") this.setConditions(r.conditions);
      if (r.sharing) this.applySharing(r.sharing);
      this.maybeReloadForNewPlayer(r.player_version);
      this.flushQueue();
      // The server is answering again: open the push channel now rather than at the next retry
      // (screen sharing and instant changes need it). Does nothing if it's already open.
      this.connectWs();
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
      else if (m.type === "emergency") this.setEmergency(m.broadcasts || []);
      else if (m.type === "cast_signal" && m.session && m.msg) this.cast.signal(String(m.session), m.msg);
      else if (m.type === "cast_end") this.cast.stop(String(m.reason || "ended"), m.session ? String(m.session) : undefined);
      else if (m.type === "conditions" && m.states && typeof m.states === "object") this.setConditions(m.states);
    };
    ws.onclose = (ev) => {
      clearInterval(ping);
      if (ev.code === 4401 && this.api.onPrimary) return this.onAuthError();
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
        case "identify": this.identify(typeof c.payload?.text === "string" ? c.payload.text : undefined); break;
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
          if (this.platform.native?.updateApp) {
            // The URL is on this server (it caches release files); the checksum came with the command.
            const url = c.payload?.url ? new URL(c.payload.url, this.api.base).href : undefined;
            result = (await this.platform.native.updateApp(url, c.payload?.sha256, c.payload?.version)) || { installing: c.payload?.version };
            if (result && result.error) status = "failed";
          } else { status = "failed"; result = { error: "remote update unsupported; browser player updates on reload" }; }
          break;
        default: status = "failed"; result = { error: "unknown command" };
      }
    } catch (e) { status = "failed"; result = { error: String(e) }; }
    ack();
  }

  /** Browser players load the player from the server, so after a server update they reload once to
   *  pick up the new version. Packaged players update through update_app instead. */
  maybeReloadForNewPlayer(serverVersion?: string | null) {
    if (!serverVersion || serverVersion === VERSION || VERSION === "dev" || this.platform.native) return;
    if (!location.href.startsWith(this.api.base)) return;
    const key = "sm-reloaded-for";
    try { if (sessionStorage.getItem(key) === serverVersion) return; sessionStorage.setItem(key, serverVersion); } catch { return; }
    this.log("info", `Reloading for player ${serverVersion} (running ${VERSION})`);
    setTimeout(() => location.reload(), 2000);
  }

  identify(text?: string) {
    const el = h("div", "sm-identify", (text || this.manifest?.player.name || "SIGNMASTER").slice(0, 120));
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 15000);
  }
}

window.addEventListener("resize", () => app.applyDisplayGeometry());
const app = new PlayerApp();
(window as any).signmasterPlayer = app;
app.start().catch((e) => console.error(e));
