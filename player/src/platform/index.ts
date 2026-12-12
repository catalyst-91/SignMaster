// Platform adapter. Native wrappers inject `window.signmasterNative` (see docs/PLAYER_PROTOCOL.md
// "Native bridge"). In a plain browser only web-standard capabilities are available and
// unsupported operations are reported honestly as "unsupported".

export interface DeviceInfo { uid?: string; serial?: string; model?: string; os_version?: string; platform?: string; }
export type AudioOutput = "auto" | "hdmi" | "analog" | "spdif" | "usb" | "none";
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
  /** Route sound to an output. Returns the output actually selected, or false if unsupported. */
  setAudioOutput?(output: AudioOutput): Promise<AudioOutput | false>;
  audioOutputs?(): Promise<AudioOutput[]>;
  /** Download the installer/APK from url, check its SHA-256, install and restart. Resolves before
   *  the restart (so the command can be acknowledged), or with { error } when it cannot. */
  updateApp?(url?: string, sha256?: string, version?: string): Promise<any>;
  /** Site-local sharing (Windows and Linux players): start or stop serving this player's cache to
   *  other players at the site. Resolves to the port and LAN addresses it listens on, or null. */
  peerShare?(enabled: boolean, key: string): Promise<{ port: number; addresses: string[]; error?: string } | null>;
  /** Fetch a byte range of a file from another player. */
  peerFetch?(url: string, key: string, start: number, end: number): Promise<{ status: number; data: ArrayBuffer | null }>;
  /** Register the function that reads cached file slices for other players. */
  onPeerRead?(handler: (sha: string, start: number, end: number) => Promise<{ size: number; data: ArrayBuffer } | null>): void;
  /** AirPlay receiving through a helper app (Linux players with UxPlay installed): start or stop it. */
  /** Optional AirPlay receiver (Linux players with UxPlay installed). Resolves to whether it is running. */
  airplay?(enabled: boolean, name: string): Promise<boolean>;
  /** Launch on system startup: true/false to change it. Resolves to what the OS reports. */
  setAutostart?(on?: boolean): Promise<{ requested: boolean; applied: boolean | null; method: string; error?: string }>;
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
      audio_output_control: this.native?.setAudioOutput ? "native" : "setSinkId" in HTMLMediaElement.prototype ? "sink" : "none",
      reboot: !!this.native?.reboot,
      secure_context: window.isSecureContext,
      service_worker: "serviceWorker" in navigator && window.isSecureContext,
      touch: "ontouchstart" in window || navigator.maxTouchPoints > 0,
      device_pixel_ratio: window.devicePixelRatio || 1,
      image_formats: imageFormats(),
    };
    return { ...base, ...(this.native?.capabilities?.() || {}) };
  }

  /** Media sink id used by browser-engine players (Chromium/Electron setSinkId) after routing. */
  audioSinkId: string | null = null;
  audioMethod: "native" | "sink" | "none" = "none";

  /** Select HDMI or the analogue/optical output. Native bridges switch the hardware output
   * (BrightSign, Android, Electron); a Chromium-based browser can pick an output device by name
   * via setSinkId when device labels are available. Otherwise the OS default output is used. */
  async setAudioOutput(output: AudioOutput): Promise<string> {
    if (this.native?.setAudioOutput) {
      try {
        const r = await this.native.setAudioOutput(output);
        if (r) { this.audioMethod = "native"; return r; }
      } catch { /* fall through */ }
    }
    this.audioSinkId = null;
    const md: any = (navigator as any).mediaDevices;
    if (output === "auto" || output === "none" || !md?.enumerateDevices || !("setSinkId" in HTMLMediaElement.prototype)) return output === "auto" ? "auto" : "unsupported";
    try {
      const outs = ((await md.enumerateDevices()) as any[]).filter((d) => d.kind === "audiooutput");
      const pattern = { hdmi: /hdmi|display|nvidia high definition|intel.*display|dp|monitor/i, analog: /speaker|headphone|line out|analog|realtek|3\.5/i,
        spdif: /s\/?pdif|optical|digital output|toslink/i, usb: /usb/i }[output as "hdmi" | "analog" | "spdif" | "usb"];
      const hit = outs.find((d) => d.label && pattern.test(d.label));
      if (hit) { this.audioSinkId = hit.deviceId; this.audioMethod = "sink"; return output; }
    } catch { /* no permission to read labels */ }
    return "unsupported";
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

/** Image formats this engine decodes. The server sends WebP only to players that list it, and a
 * PNG, JPEG or GIF copy to the rest. A canvas that can encode WebP can always decode it. */
export function imageFormats(): string[] {
  const out = ["jpeg", "png", "gif", "svg"];
  try {
    const c = document.createElement("canvas");
    c.width = c.height = 1;
    if (c.toDataURL("image/webp").startsWith("data:image/webp")) out.push("webp");
  } catch { /* no canvas: report only the safe formats */ }
  return out;
}
