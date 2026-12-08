// Measures how well the player is coping so the server can raise "struggling", "frozen" and
// "not playing" alerts. Everything here uses standard browser APIs and degrades to null when an
// API is missing (older Tizen/webOS/BrightSign engines).
export class HealthMonitor {
  private frames = 0;
  private fps: number | null = null;
  private lastFpsAt = performance.now();
  private longTasks: number[] = [];
  private errors = 0;
  private lastError: string | null = null;
  private stallSince: number | null = null;
  private stalledItem: string | null = null;
  private idleSince: number | null = null;
  private idleReason: string | null = null;
  private video: HTMLVideoElement | null = null;
  private videoName: string | null = null;
  private lastVideoTime = -1;
  private lastVideoCheck = 0;
  downloadFailures = 0;
  lastDownloadError: string | null = null;

  start() {
    const loop = () => {
      this.frames++;
      const now = performance.now();
      if (now - this.lastFpsAt >= 5000) {
        // Hidden tabs throttle rAF; don't report that as poor performance.
        this.fps = document.hidden ? null : Math.round((this.frames * 1000) / (now - this.lastFpsAt));
        this.frames = 0;
        this.lastFpsAt = now;
      }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
    try {
      const PO = (window as any).PerformanceObserver;
      if (PO && (PO.supportedEntryTypes || []).indexOf("longtask") >= 0) {
        new PO((list: any) => { for (const _ of list.getEntries()) this.longTasks.push(Date.now()); }).observe({ entryTypes: ["longtask"] });
      }
    } catch { /* unsupported */ }
    setInterval(() => this.checkVideo(), 2000);
  }

  /** The video currently on screen (or null). Watches it for freezes. */
  watchVideo(v: HTMLVideoElement | null | undefined, name: string | null) {
    this.video = v || null;
    this.videoName = name;
    this.lastVideoTime = -1;
    this.stallSince = null;
    if (v) v.addEventListener("error", () => this.playbackError(`video failed: ${name || "unknown"}`), { once: true });
  }

  private checkVideo() {
    const v = this.video;
    if (!v || !v.isConnected || v.paused && v.ended) { this.stallSince = null; return; }
    const now = Date.now();
    const t = v.currentTime;
    if (this.lastVideoTime >= 0 && Math.abs(t - this.lastVideoTime) < 0.01 && !v.paused) {
      if (this.stallSince === null) this.stallSince = this.lastVideoCheck || now;
      this.stalledItem = this.videoName;
    } else this.stallSince = null;
    this.lastVideoTime = t;
    this.lastVideoCheck = now;
  }

  playbackError(msg: string) { this.errors++; this.lastError = msg.slice(0, 200); }

  /** Call whenever the screen should be playing something: reason=null means content is showing. */
  setPlaying(playing: boolean, reason: string | null = null) {
    if (playing) { this.idleSince = null; this.idleReason = null; return; }
    if (this.idleSince === null) this.idleSince = Date.now();
    this.idleReason = reason;
  }

  /** Snapshot for the heartbeat; counters reset after each report. */
  report(): Record<string, any> {
    const now = Date.now();
    this.longTasks = this.longTasks.filter((t) => now - t < 60000);
    const mem = (performance as any).memory;
    const out = {
      fps: this.fps, long_tasks: this.longTasks.length,
      memory_used: mem ? mem.usedJSHeapSize : null, memory_limit: mem ? mem.jsHeapSizeLimit : null,
      stall_seconds: this.stallSince ? Math.round((now - this.stallSince) / 1000) : 0, stalled_item: this.stallSince ? this.stalledItem : null,
      not_playing_seconds: this.idleSince ? Math.round((now - this.idleSince) / 1000) : 0, not_playing_reason: this.idleReason,
      playback_errors: this.errors, last_error: this.lastError,
    };
    this.errors = 0;
    return out;
  }
}
