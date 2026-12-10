// Brand theme colours. Layouts can use "theme:primary" (and the other names) in place of a colour;
// players get the real colour in their manifest, and the Studio resolves it here for its canvas.
import { get } from "./api";

export const THEME_NAMES = ["primary", "secondary", "accent", "background", "text", "muted"] as const;
export const THEME_DEFAULT: Record<string, string> = {
  primary: "#1f4fd1", secondary: "#0f2a6b", accent: "#f5b301", background: "#ffffff", text: "#111827", muted: "#6b7280",
};

let current: Record<string, string> = { ...THEME_DEFAULT };
let loading: Promise<Record<string, string>> | null = null;

/** Fetch the server's theme once (falls back to the defaults while the feature is off). */
export function loadTheme(force = false): Promise<Record<string, string>> {
  if (!loading || force) {
    loading = get<any>("/theme").then((r) => (current = { ...THEME_DEFAULT, ...(r.theme || {}) })).catch(() => current);
  }
  return loading;
}

export const themeColour = (v: string | undefined | null): string | undefined =>
  typeof v === "string" && v.startsWith("theme:") ? current[v.slice(6)] || v : v ?? undefined;

/** A copy of a layout document (or element) with every "theme:name" value replaced by its colour. */
export function themed<T>(x: T): T {
  if (Array.isArray(x)) return x.map(themed) as any;
  if (x && typeof x === "object") return Object.fromEntries(Object.entries(x as any).map(([k, v]) => [k, themed(v)])) as any;
  if (typeof x === "string" && x.startsWith("theme:")) return (current[x.slice(6)] || x) as any;
  return x;
}
