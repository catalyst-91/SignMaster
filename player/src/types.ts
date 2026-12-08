// Player Protocol v1 manifest types (see docs/PLAYER_PROTOCOL.md)
import type { RuleInput } from "./schedule";

export interface MediaEntry {
  id: number; name: string; kind: string; mime: string; sha256: string; size: number;
  width?: number | null; height?: number | null; duration_ms?: number | null; url: string;
}
export interface PlaylistItem { id: number; type: "media" | "layout"; ref: number; duration_ms: number; transition: string; fit?: string; }
export interface Playlist { id: number; name: string; shuffle: boolean; items: PlaylistItem[]; }
export interface LayoutElement {
  id: string; type: string; name?: string; x: number; y: number; w: number; h: number; rotation?: number; opacity?: number;
  hidden?: boolean; style?: Record<string, any>; props?: Record<string, any>;
  animation?: { in?: string; out?: string; duration_ms?: number; delay_ms?: number };
  timeline?: { start_ms?: number; end_ms?: number | null };
}
export interface LayoutDoc { version?: number; background?: { color?: string; gradient?: string; media_id?: number | null; fit?: string }; elements: LayoutElement[]; }
export interface Layout { id: number; name: string; width: number; height: number; duration_ms: number; document: LayoutDoc; }
export interface DataSourceDef { id: number; name: string; kind: string; refresh_seconds: number; config: Record<string, any>; }
export interface Manifest {
  protocol: number; version: string; generated_at: string; total_bytes: number;
  player: {
    id: string; name: string; timezone: string; orientation: string; resolution_override: string | null; volume: number;
    default_playlist_id: number | null; sync: { group_id: number; epoch_ms: number } | null;
    manual_display: { state: string; until_ms: number | null } | null; heartbeat_interval: number;
    maintenance: Record<string, any>; wall: Record<string, any>; idle_message?: string;
  };
  schedules: RuleInput[]; holidays: string[];
  playlists: Record<string, Playlist>; layouts: Record<string, Layout>; media: Record<string, MediaEntry>;
  datasources: Record<string, DataSourceDef>; warnings: string[];
}
