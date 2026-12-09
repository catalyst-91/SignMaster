// Element catalogue for the Studio: defaults, labels and which inspector sections apply.
import type { LayoutElement } from "../../../player/src/types";

export type El = LayoutElement & { locked?: boolean; group?: string | null };
export interface WallGuides { rows: number; cols: number; screen_w: number; screen_h: number; bezel_h_px: number; bezel_v_px: number }
export interface Doc { version: number; background: { color?: string; gradient?: string; media_id?: number | null; fit?: string }; elements: El[]; wall_guides?: WallGuides }

export const FONTS: [string, string][] = [
  ["Inter, 'Segoe UI', Roboto, Arial, sans-serif", "Sans (system)"],
  ["'Barlow', 'Segoe UI', Arial, sans-serif", "Barlow"],
  ["'Barlow Semi Condensed', 'Arial Narrow', sans-serif", "Condensed"],
  ["Georgia, 'Times New Roman', serif", "Serif"],
  ["'Courier New', monospace", "Monospace"],
  ["Impact, 'Arial Black', sans-serif", "Impact"],
];
export const ANIMS = ["none", "fade", "zoom", "slide-left", "slide-up"];
export const TEXTISH = new Set(["text", "clock", "date", "countdown", "countup", "datavalue", "ticker", "rss", "weather", "datatable",
  "quote", "menu", "wayfinding", "calendar", "social"]);
export const BOXISH = new Set([...TEXTISH, "shape", "image", "video", "qr", "webpage", "html", "youtube", "powerbi", "playlist", "radar", "slides", "office"]);
export const NEEDS_NETWORK = new Set(["webpage", "youtube", "powerbi", "radar", "slides", "office"]);

const base = (type: string, name: string, w: number, h: number, extra: Partial<El> = {}): Omit<El, "id" | "x" | "y"> => ({
  type, name, w, h, rotation: 0, opacity: 1, locked: false, hidden: false, style: {}, props: {},
  animation: { in: "none", out: "none", duration_ms: 600, delay_ms: 0 }, timeline: { start_ms: 0, end_ms: null }, ...extra,
});
const text = { color: "#ffffff", fontFamily: FONTS[0][0], fontWeight: 600, align: "left", valign: "middle", lineHeight: 1.15 };

export const CATALOG: { group: string; items: { key: string; label: string; make: () => Omit<El, "id" | "x" | "y"> }[] }[] = [
  { group: "Text", items: [
    { key: "heading", label: "Heading", make: () => base("text", "Heading", 1000, 140, { style: { ...text, fontSize: 96, fontWeight: 800 }, props: { text: "Add a heading" } }) },
    { key: "body", label: "Body text", make: () => base("text", "Text", 800, 200, { style: { ...text, fontSize: 44, fontWeight: 400, valign: "top" }, props: { text: "Add some text" } }) },
    { key: "quote", label: "Quote", make: () => base("quote", "Quote", 1400, 360, { style: { ...text, fontSize: 64, fontWeight: 600, align: "center", lineHeight: 1.25 }, props: { rotate_s: 20, show_author: true } }) },
    { key: "ticker", label: "Scrolling ticker", make: () => base("ticker", "Ticker", 1920, 90, { style: { ...text, fontSize: 44, fill: "rgba(0,0,0,.6)" }, props: { text: "Your message scrolls here", speed: 120 } }) },
  ] },
  { group: "Shapes", items: [
    { key: "rect", label: "Rectangle", make: () => base("shape", "Rectangle", 500, 300, { style: { fill: "#f2b134", radius: 0 }, props: { shape: "rect" } }) },
    { key: "rounded", label: "Rounded box", make: () => base("shape", "Panel", 600, 360, { style: { fill: "rgba(255,255,255,.12)", radius: 28 }, props: { shape: "rect" } }) },
    { key: "ellipse", label: "Circle", make: () => base("shape", "Circle", 300, 300, { style: { fill: "#3ecf8e" }, props: { shape: "ellipse" } }) },
    { key: "line", label: "Line", make: () => base("shape", "Line", 600, 6, { style: { stroke: "#ffffff", strokeWidth: 6 }, props: { shape: "line" } }) },
  ] },
  { group: "Media", items: [
    { key: "image", label: "Image", make: () => base("image", "Image", 800, 450, { props: { media_id: null, fit: "cover" } }) },
    { key: "video", label: "Video", make: () => base("video", "Video", 960, 540, { props: { media_id: null, fit: "cover", muted: true, loop: true } }) },
    { key: "audio", label: "Background music", make: () => base("audio", "Music", 240, 120, { props: { media_id: null, loop: true } }) },
    { key: "playlist", label: "Playlist zone", make: () => base("playlist", "Playlist zone", 960, 540, { props: { playlist_id: null } }) },
  ] },
  { group: "Widgets", items: [
    { key: "clock", label: "Clock", make: () => base("clock", "Clock", 420, 120, { style: { ...text, fontSize: 88, fontWeight: 700, align: "right" }, props: { format: "24h", seconds: false } }) },
    { key: "analog", label: "Analogue clock", make: () => base("clock", "Analogue clock", 360, 360, { style: { color: "#ffffff" }, props: { style: "analog", seconds: true, accent: "#2ec4a9" } }) },
    { key: "date", label: "Date", make: () => base("date", "Date", 800, 80, { style: { ...text, fontSize: 44, fontWeight: 400 }, props: { style: "long" } }) },
    { key: "countdown", label: "Countdown", make: () => base("countdown", "Countdown", 900, 140, { style: { ...text, fontSize: 96, fontWeight: 700, align: "center" }, props: { target: "", label: "", done_text: "It's here" } }) },
    { key: "countup", label: "Count-up", make: () => base("countup", "Count-up", 900, 200, { style: { ...text, fontSize: 120, fontWeight: 800, align: "center" }, props: { start: "", format: "days", label: "", suffix: "days without an incident" } }) },
    { key: "weather", label: "Weather", make: () => base("weather", "Weather", 1200, 420, { style: { ...text, fontSize: 40 }, props: { datasource_id: null, mode: "forecast" } }) },
    { key: "rss", label: "News headlines", make: () => base("rss", "Headlines", 1200, 300, { style: { ...text, fontSize: 48 }, props: { datasource_id: null, rotate_s: 10, show_summary: false } }) },
    { key: "radar", label: "Weather radar", make: () => base("radar", "Radar", 1000, 800, { props: { latitude: -27.47, longitude: 153.03, zoom: 7, refresh_s: 600 } }) },
    { key: "qr", label: "QR code", make: () => base("qr", "QR code", 320, 320, { props: { data: "https://example.com" } }) },
  ] },
  { group: "Boards", items: [
    { key: "menu", label: "Menu board", make: () => base("menu", "Menu", 1200, 860, { style: { ...text, fontSize: 38, fontWeight: 500 }, props: { currency: "$", columns: 1, accent: "#e8a33d", sections: [
      { title: "Coffee", items: [{ name: "Flat white", description: "Double shot, silky milk", price: "4.8" }, { name: "Long black", price: "4.2" }, { name: "Chai latte", description: "House-spiced", price: "5.2", tags: "GF" }] },
      { title: "Food", items: [{ name: "Banana bread", description: "Toasted, with butter", price: "6.5", tags: "V" }, { name: "Ham & cheese toastie", price: "9.5" }] }] } }) },
    { key: "wayfinding", label: "Directions", make: () => base("wayfinding", "Directions", 1100, 800, { style: { ...text, fontSize: 48, fontWeight: 500 }, props: { max: 6, show_distance: true, arrow_color: "#2ec4a9" } }) },
    { key: "arrow", label: "Single direction", make: () => base("wayfinding", "Direction", 600, 600, { style: { ...text, fontSize: 64, fontWeight: 700, align: "center" }, props: { mode: "single", destination: "", arrow_color: "#2ec4a9" } }) },
    { key: "calendar", label: "Agenda", make: () => base("calendar", "Agenda", 1100, 700, { style: { ...text, fontSize: 40, fontWeight: 500 }, props: { datasource_id: null, max: 6 } }) },
    { key: "room", label: "Room status", make: () => base("calendar", "Room status", 1000, 500, { style: { ...text, fontSize: 44, fontWeight: 600 }, props: { datasource_id: null, mode: "now_next", free_text: "Available", busy_text: "In use" } }) },
    { key: "social", label: "Social feed", make: () => base("social", "Social feed", 1400, 600, { style: { ...text, fontSize: 36, fontWeight: 400 }, props: { datasource_id: null, rotate_s: 12, layout: "card" } }) },
  ] },
  { group: "Interactive", items: [
    { key: "button", label: "Touch button", make: () => base("text", "Button", 520, 140, { style: { ...text, fontSize: 48, fontWeight: 700, align: "center", fill: "#2ec4a9", color: "#04201b", radius: 70 }, props: { text: "Tap to explore" }, actions: [{ do: "show", target: "" }] }) },
    { key: "popup", label: "Pop-up panel", make: () => base("shape", "Pop-up", 1200, 700, { style: { fill: "rgba(12,14,18,.92)", radius: 28 }, props: { shape: "rect", start_hidden: true } }) },
  ] },
  { group: "Data", items: [
    { key: "datatable", label: "Data table", make: () => base("datatable", "Table", 1200, 600, { style: { ...text, fontSize: 32, fontWeight: 400 }, props: { datasource_id: null, columns: [], max_rows: 10 } }) },
    { key: "datavalue", label: "Live value", make: () => base("datavalue", "Value", 500, 160, { style: { ...text, fontSize: 120, fontWeight: 800, align: "center" }, props: { datasource_id: null, path: "", prefix: "", suffix: "", fallback: "--" } }) },
    { key: "slides", label: "Google Slides", make: () => base("slides", "Google Slides", 1280, 720, { props: { url: "", slide_s: 10, loop: true } }) },
    { key: "office", label: "Microsoft 365 file", make: () => base("office", "PowerPoint", 1280, 720, { props: { url: "", app: "powerpoint" } }) },
    { key: "powerbi", label: "Power BI", make: () => base("powerbi", "Power BI", 1280, 720, { props: { embed_url: "", datasource_id: null, refresh_s: 0 } }) },
  ] },
  { group: "Web", items: [
    { key: "webpage", label: "Web page", make: () => base("webpage", "Web page", 1280, 720, { props: { url: "https://", refresh_s: 0 } }) },
    { key: "youtube", label: "YouTube", make: () => base("youtube", "YouTube", 1280, 720, { props: { video_id: "" } }) },
    { key: "html", label: "HTML", make: () => base("html", "HTML", 800, 400, { props: { html: "<div style='color:white;font:48px sans-serif'>Hello</div>" } }) },
  ] },
];

export const uid = () => Math.random().toString(36).slice(2, 10);

/** Platform guidance used by the compatibility preview. These are documented capabilities, not hardware test results. */
export function compatibility(doc: Doc, w: number, h: number, media: any[]) {
  const vids = doc.elements.filter((e) => !e.hidden && (e.type === "video" || (e.type === "playlist"))).length + (doc.background.media_id && media.find((m) => m.id === doc.background.media_id)?.kind === "video" ? 1 : 0);
  const net = doc.elements.filter((e) => !e.hidden && NEEDS_NETWORK.has(e.type));
  const html = doc.elements.filter((e) => !e.hidden && e.type === "html");
  const big = Math.max(w, h) > 1920;
  const rows: { platform: string; level: "ok" | "warn" | "bad"; notes: string[] }[] = [];
  const add = (platform: string, notes: [boolean, "warn" | "bad", string][]) => {
    const hits = notes.filter((n) => n[0]);
    rows.push({ platform, level: hits.some((n) => n[1] === "bad") ? "bad" : hits.length ? "warn" : "ok", notes: hits.map((n) => n[2]) });
  };
  add("BrightSign LS425", [[vids > 1, "bad", `${vids} video areas; the LS425 decodes one video at a time`], [big, "warn", "Layout is larger than 1920×1080; LS425 outputs up to 1080p and scales down"], [net.length > 0, "warn", "Web, YouTube and Power BI need a network connection and are not cached"], [html.length > 0, "warn", "Custom HTML runs in the BrightSign browser, which is older than desktop Chrome"]]);
  add("Samsung Tizen / LG webOS", [[vids > 2, "warn", `${vids} video areas; most models decode one or two`], [net.length > 0, "warn", "Web content needs a network connection"]]);
  add("Android", [[vids > 2, "warn", "Multiple videos depend on the device's decoder"], [net.length > 0, "warn", "Web content needs a network connection"]]);
  add("Windows, Linux and browsers", [[vids > 4, "warn", "Many simultaneous videos need a capable GPU"], [net.length > 0, "warn", "Web content needs a network connection"]]);
  return rows;
}
