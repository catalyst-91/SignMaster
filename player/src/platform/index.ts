// Platform adapter. Native wrappers inject `window.signmasterNative` (see docs/PLAYER_PROTOCOL.md
// "Native bridge"). In a plain browser only web-standard capabilities are available and
// unsupported operations are reported honestly as "unsupported".

export interface DeviceInfo { uid?: string; serial?: string; model?: string; os_version?: string; platform?: string; }
export type PowerResult = "confirmed" | "requested" | "unsupported";

export interface NativeBridge {
  platform: string;
  deviceInfo?(): Promise<DeviceInfo> | DeviceInfo;
  capabilities?(): Record<string, any>;
  setDisplayPower?(on: boolean): Promise<PowerResult>;
  getDisplayPower?(): Promise<"on" | "standby" | "unknown">;
  reboot?(): Promise<void>;
  screenshot?(): Promise<Blob | string | null>; // Blob or data URL
  storage?(): Promise<{ total?: number; free?: number }>;
  discover?(timeoutMs: number): Promise<{ host: string; port: number; scheme: string }[]>;
  displayResolution?(): Promise<{ width: number; height: number } | null>;
  setVolume?(v: number): Promise<void>;
  updateApp?(url?: string): Promise<void>;
  serverUrl?(): string | null; // pre-provisioned server URL
  enrollmentKey?(): string | null; // pre-provisioned bulk enrolment key
}

declare global {
  interface Window { signmasterNative?: NativeBridge; }
}

export class Platform {
  readonly native: NativeBridge | null;
  readonly name: string;

  constructor() {
    this.native = window.signmasterNative || null;
    this.name = this.native?.platform || "browser";
  }

  async deviceInfo(): Promise<DeviceInfo> {
    const base: DeviceInfo = { platform: this.name, os_version: navigator.userAgent.slice(0, 190) };
    if (this.native?.deviceInfo) return { ...base, ...(await this.native.deviceInfo()) };
    return base;
  }

  capabilities(): Record<string, any> {
    const v = document.createElement("video");
    const codecs: string[] = [];
    if (v.canPlayType('video/mp4; codecs="avc1.640028"')) codecs.push("h264");
    if (v.canPlayType('video/mp4; codecs="hvc1.1.6.L150.B0"') || v.canPlayType('video/mp4; codecs="hev1.1.6.L150.B0"')) codecs.push("hevc");
    if (v.canPlayType('video/webm; codecs="vp9"')) codecs.push("vp9");
    if (v.canPlayType('video/mp4; codecs="av01.0.08M.08"')) codecs.push("av1");
    const base: Record<string, any> = {
      video_codecs: codecs,
      display_power_control: !!this.native?.setDisplayPower,
      display_power_status: !!this.native?.getDisplayPower,
      screenshot: !!this.native?.screenshot,
      reboot: !!this.native?.reboot,
      secure_context: window.isSecureContext,
      service_worker: "serviceWorker" in navigator && window.isSecureContext,
      touch: "ontouchstart" in window || navigator.maxTouchPoints > 0,
      device_pixel_ratio: window.devicePixelRatio || 1,
    };
    return { ...base, ...(this.native?.capabilities?.() || {}) };
  }

  async setDisplayPower(on: boolean): Promise<PowerResult> {
    if (!this.native?.setDisplayPower) return "unsupported";
    try { return await this.native.setDisplayPower(on); } catch { return "unsupported"; }
  }

  async displayPower(): Promise<"on" | "standby" | "unknown"> {
    if (!this.native?.getDisplayPower) return "unknown";
    try { return await this.native.getDisplayPower(); } catch { return "unknown"; }
  }

  async storage(): Promise<{ total?: number; free?: number }> {
    if (this.native?.storage) return this.native.storage();
    const nav: any = navigator;
    if (nav.storage?.estimate) {
      const e = await nav.storage.estimate();
      return { total: e.quota, free: e.quota !== undefined && e.usage !== undefined ? e.quota - e.usage : undefined };
    }
    return {};
  }

  async resolution(): Promise<{ width: number; height: number }> {
    if (this.native?.displayResolution) {
      const r = await this.native.displayResolution();
      if (r) return r;
    }
    const dpr = window.devicePixelRatio || 1;
    return { width: Math.round(screen.width * dpr), height: Math.round(screen.height * dpr) };
  }

  async reboot(): Promise<boolean> {
    if (this.native?.reboot) { await this.native.reboot(); return true; }
    location.reload();
    return false;
  }

  async screenshot(): Promise<Blob | null> {
    if (!this.native?.screenshot) return null;
    const r = await this.native.screenshot();
    if (!r) return null;
    if (typeof r === "string") return (await fetch(r)).blob();
    return r;
  }
}
