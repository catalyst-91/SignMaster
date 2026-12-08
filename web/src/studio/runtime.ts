// Bridges the dashboard's data into the player's RenderContext, so the Studio canvas and preview
// render with exactly the same code as the screens.
import type { RenderContext } from "../../../player/src/renderer";
import type { Manifest } from "../../../player/src/types";
import type { Doc } from "./catalog";

export interface StudioData { media: any[]; playlists: any[]; datasources: Record<number, any>; timezone: string }

export function makeContext(data: () => StudioData): RenderContext {
  const manifest = (): Manifest => {
    const d = data();
    const media: Record<string, any> = {};
    for (const m of d.media) media[String(m.id)] = { id: m.id, name: m.name, kind: m.kind, mime: m.mime, sha256: m.sha256, size: m.size, width: m.width, height: m.height, duration_ms: m.duration_ms, url: m.file_url };
    const playlists: Record<string, any> = {};
    for (const p of d.playlists) playlists[String(p.id)] = { id: p.id, name: p.name, shuffle: p.shuffle, items: p.items.map((i: any) => ({ id: i.id, type: i.item_type, ref: i.media_id ?? i.layout_id, duration_ms: i.duration_ms || 8000, transition: i.transition, fit: i.fit })) };
    return { protocol: 1, version: "studio", generated_at: "", total_bytes: 0, player: { wayfinding: { here_label: "You are here", destinations: [
      { name: "Reception", angle: 0, direction: "ahead", distance_m: 12 }, { name: "Meeting rooms", angle: 90, direction: "right", distance_m: 25 },
      { name: "Café", angle: 270, direction: "left", distance_m: 30 }, { name: "Level 2", angle: 45, direction: "ahead-right", level_change: "up", floor: 2 },
      { name: "Toilets", angle: 135, direction: "behind-right", distance_m: 18 }, { name: "Car park", angle: 180, direction: "behind", distance_m: 60 }] } } as any, schedules: [], holidays: [], playlists, layouts: {}, media, datasources: {}, warnings: [] };
  };
  return {
    manifest,
    blobUrl: (id) => { const m = data().media.find((x) => x.id === id); return m ? (m.variants?.find((v: any) => v.profile === "playback") ? `/api/v1/media/${m.id}/file?variant=playback&v=${m.version}` : m.file_url) : null; },
    datasource: (id) => data().datasources[id] ?? null,
    now: () => Date.now(),
    timezone: () => data().timezone,
    volume: () => 0,
    log: () => undefined,
  };
}

/** Approximate thumbnail drawn on a canvas (backgrounds, shapes, images and text). */
export async function drawThumbnail(doc: Doc, w: number, h: number, media: any[], maxW = 360): Promise<string | null> {
  try {
    const s = Math.min(maxW / w, maxW / h);
    const c = document.createElement("canvas");
    c.width = Math.round(w * s); c.height = Math.round(h * s);
    const g = c.getContext("2d")!;
    g.scale(s, s);
    const firstColor = (css?: string) => css?.match(/#[0-9a-f]{3,8}|rgba?\([^)]+\)/i)?.[0];
    g.fillStyle = firstColor(doc.background.gradient) || doc.background.color || "#000";
    g.fillRect(0, 0, w, h);
    const img = (id: number) => new Promise<HTMLImageElement | null>((res) => {
      const m = media.find((x) => x.id === id);
      if (!m?.thumbnail_url) return res(null);
      const i = new Image(); i.onload = () => res(i); i.onerror = () => res(null); i.src = m.thumbnail_url;
    });
    const cover = (i: HTMLImageElement, x: number, y: number, bw: number, bh: number) => {
      const r = Math.max(bw / i.width, bh / i.height); const iw = i.width * r, ih = i.height * r;
      g.save(); g.beginPath(); g.rect(x, y, bw, bh); g.clip(); g.drawImage(i, x + (bw - iw) / 2, y + (bh - ih) / 2, iw, ih); g.restore();
    };
    if (doc.background.media_id) { const i = await img(doc.background.media_id); if (i) cover(i, 0, 0, w, h); }
    for (const e of doc.elements) {
      if (e.hidden) continue;
      const st = e.style || {}; const p = e.props || {};
      g.save();
      g.globalAlpha = e.opacity ?? 1;
      g.translate(e.x + e.w / 2, e.y + e.h / 2); g.rotate(((e.rotation || 0) * Math.PI) / 180); g.translate(-e.w / 2, -e.h / 2);
      const fill = firstColor(st.gradient) || st.fill;
      if (fill) { g.fillStyle = fill; if (p.shape === "ellipse") { g.beginPath(); g.ellipse(e.w / 2, e.h / 2, e.w / 2, e.h / 2, 0, 0, Math.PI * 2); g.fill(); } else g.fillRect(0, 0, e.w, e.h); }
      if (p.shape === "line") { g.fillStyle = st.stroke || "#fff"; g.fillRect(0, 0, e.w, Math.max(1, st.strokeWidth || 4)); }
      if ((e.type === "image" || e.type === "video") && p.media_id) { const i = await img(p.media_id); if (i) cover(i, 0, 0, e.w, e.h); }
      if (e.type === "text" || e.type === "ticker") {
        g.fillStyle = st.color || "#fff";
        g.font = `${st.fontWeight || 400} ${st.fontSize || 40}px sans-serif`;
        g.textAlign = st.align === "center" ? "center" : st.align === "right" ? "right" : "left";
        g.textBaseline = "middle";
        const x = st.align === "center" ? e.w / 2 : st.align === "right" ? e.w : 0;
        String(p.text || "").split("\n").slice(0, 6).forEach((line, k, arr) => g.fillText(line, x, e.h / 2 + (k - (arr.length - 1) / 2) * (st.fontSize || 40) * (st.lineHeight || 1.2), e.w));
      } else if (!fill && !["image", "video", "shape"].includes(e.type)) {
        g.strokeStyle = "rgba(255,255,255,.35)"; g.lineWidth = 4 / s; g.strokeRect(0, 0, e.w, e.h);
      }
      g.restore();
    }
    return c.toDataURL("image/jpeg", 0.72);
  } catch { return null; }
}
