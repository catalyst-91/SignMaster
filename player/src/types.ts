// Player Protocol v1 manifest types (see docs/PLAYER_PROTOCOL.md)
import { localTimeIn, type RuleInput } from "./schedule";
import { blockedReason, type BlockedWindow } from "./reliability";

export interface MediaEntry {
  id: number; name: string; kind: string; mime: string; sha256: string; size: number;
  width?: number | null; height?: number | null; duration_ms?: number | null; url: string;
  /** stop showing at this time (epoch ms); players enforce it themselves, offline too */
  expires_ms?: number | null;
}
export interface PlaylistItem { id: number; type: "media" | "layout"; ref: number; duration_ms: number; transition: string; fit?: string;
  /** place-and-time content rules: windows when this item must not play (checked on the player clock) */
  blocked?: BlockedWindow[]; repeat_of?: number; }
export interface Playlist { id: number; name: string; shuffle: boolean; items: PlaylistItem[]; }
export interface LayoutElement {
  id: string; type: string; name?: string; x: number; y: number; w: number; h: number; rotation?: number; opacity?: number;
  hidden?: boolean; style?: Record<string, any>; props?: Record<string, any>;
  animation?: { in?: string; out?: string; duration_ms?: number; delay_ms?: number };
  timeline?: { start_ms?: number; end_ms?: number | null };
  /** touch/click actions (see TouchAction in renderer.ts) */
  actions?: { do: string; target?: string | number; url?: string; duration_s?: number }[];
}
export interface LayoutDoc { version?: number; background?: { color?: string; gradient?: string; media_id?: number | null; fit?: string }; elements: LayoutElement[]; }
export interface Layout { id: number; name: string; width: number; height: number; duration_ms: number; document: LayoutDoc; expires_ms?: number | null; }

/** True once an item's expiry time has passed. */
export const isExpired = (e: { expires_ms?: number | null } | undefined, now: number): boolean => !!e?.expires_ms && now >= e.expires_ms;
export interface DataSourceDef { id: number; name: string; kind: string; refresh_seconds: number; config: Record<string, any>; }
export interface Manifest {
  protocol: number; version: string; generated_at: string; total_bytes: number;
  player: {
    id: string; name: string; timezone: string; orientation: string; resolution_override: string | null; volume: number;
    default_playlist_id: number | null; sync: { group_id: number; epoch_ms: number } | null;
    manual_display: { state: string; until_ms: number | null } | null;
    takeover?: { type: string; id: number; name?: string; until_ms: number } | null; heartbeat_interval: number;
    cast?: { enabled: boolean; show_code: boolean; code: string | null; until_ms: number | null; airplay?: boolean } | null;
    maintenance: Record<string, any>; wall: WallConfig; idle_message?: string;
    fallback?: { type: string; id: number } | null; screensaver?: Screensaver; wayfinding?: any; touch?: Record<string, any>;
    audio?: { output?: string; mute?: boolean };
    /** server profile: addresses to use and fail over between (null = no profiles set up) */
    servers?: { profile_id: number | null; urls: string[]; profiles: { id: number; name: string; environment: string; urls: string[] }[] } | null;
    /** on-screen settings: lock, PIN hash, dashboard push, backup for a replacement device */
    local?: import("./local").LocalServerBlock;
    autostart?: boolean;
    reliability?: import("./reliability").ReliabilityBlock;
    standing_in_for?: string;
    /** voice and swipe control (feature "controls") */
    controls?: import("./controls").ControlsBlock;
    /** a "call staff" touch button or voice command may be used (feature "queues") */
    call_staff?: boolean;
    /** ambient mode: hours, optional condition, the calm content and how much to dim (feature "ambient") */
    ambient?: import("./controls").AmbientBlock | null;
  };
  schedules: RuleInput[]; holidays: string[];
  playlists: Record<string, Playlist>; layouts: Record<string, Layout>; media: Record<string, MediaEntry>;
  datasources: Record<string, DataSourceDef>; warnings: string[];
  venue?: import("./venue").VenueData | null;
}

/** Video wall: this player's tile in a rows x cols wall. multi_player = one tile per player (use a
 * sync group for timing); single_player = one player drives several outputs as one desktop. */
export interface WallConfig {
  enabled?: boolean; mode?: "multi_player" | "single_player"; rows?: number; cols?: number; row?: number; col?: number;
  bezel_h_px?: number; bezel_v_px?: number;
}
export interface Screensaver { mode?: "off" | "clock" | "wallpaper" | "clock_wallpaper" | "quotes"; media_ids?: number[]; rotate_s?: number; show_name?: boolean; }
export interface EmergencyBroadcast {
  id: number; title: string; message: string; level: "info" | "warning" | "critical" | "evacuation" | "blank";
  style: { layout?: "fullscreen" | "banner"; flash?: boolean }; ends_ms: number | null;
}

/** A playlist item whose media or layout has expired (or is missing) can't be shown. */
export function itemLive(man: Manifest, it: PlaylistItem, now: number): boolean {
  const e = it.type === "media" ? man.media[String(it.ref)] : man.layouts[String(it.ref)];
  if (!e || isExpired(e, now)) return false;
  return !it.blocked?.length || !blockedReason(it.blocked, localTimeIn(now, man.player.timezone || "Australia/Brisbane"));
}
