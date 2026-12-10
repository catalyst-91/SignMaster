// Voice and swipe control, and ambient mode. The decisions are pure functions (unit tested); main.ts
// wires them to the screen, the microphone and the schedule. Everything works offline: phrases are
// matched on the player, and ambient hours are checked against the player's own clock.
import type { LocalTime } from "./schedule";
import { blockedReason } from "./reliability";

export type Command = "next" | "back" | "help" | "home";

export interface ControlsBlock { gestures?: boolean; voice?: boolean; lang?: string }

export interface AmbientBlock {
  hours?: [string, string] | null; days?: string | null; condition_id?: number | null;
  content: { type: string; id: number }; dim?: number;
}

const PHRASES: [Command, RegExp][] = [
  ["help", /\b(help|call (the )?staff|get (some )?(help|staff)|assistance|ayuda|aide|hilfe)\b/],
  ["back", /\b(back|go back|previous|last one|before|zurück|retour|atrás)\b/],
  ["home", /\b(home|start( again| over)?|main menu|reset)\b/],
  ["next", /\b(next|skip|forward|more|another|weiter|suivant|siguiente)\b/],
];

/** What a spoken phrase asks for (the speech recogniser's text), or null if it isn't a command.
 *  "Help" wins over everything, so "help, go back" calls staff. */
export function parsePhrase(text: string): Command | null {
  const t = (text || "").toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();
  if (!t || t.split(" ").length > 8) return null; // long sentences are conversation, not commands
  for (const [cmd, re] of PHRASES) if (re.test(t)) return cmd;
  return null;
}

export type Swipe = "left" | "right" | "up" | "down";

/** A swipe from (x0,y0) to (x1,y1) taking ms milliseconds: far enough, fast enough and mostly in
 *  one direction. Taps and slow drags are not swipes. */
export function detectSwipe(x0: number, y0: number, x1: number, y1: number, ms: number, minPx = 80): Swipe | null {
  const dx = x1 - x0, dy = y1 - y0;
  const ax = Math.abs(dx), ay = Math.abs(dy);
  if (ms <= 0 || ms > 800 || Math.max(ax, ay) < minPx) return null;
  if (ax >= ay * 1.5) return dx < 0 ? "left" : "right";
  if (ay >= ax * 1.5) return dy < 0 ? "up" : "down";
  return null;
}

/** Swiping left moves on (like turning a page), right goes back, up asks for help. */
export function swipeCommand(s: Swipe | null): Command | null {
  return s === "left" ? "next" : s === "right" ? "back" : s === "up" ? "help" : null;
}

/** Whether ambient mode should be showing now. With no hours or days it is on all the time; a
 *  condition (for example "nobody nearby") must also be true when one is set. */
export function ambientActive(a: AmbientBlock | null | undefined, t: LocalTime, conditions: Record<string, boolean>): boolean {
  if (!a?.content) return false;
  if (a.hours || a.days) {
    if (!blockedReason([{ hours: a.hours || null, days: a.days || null, reason: "ambient" }], t)) return false;
  }
  if (a.condition_id) return conditions[String(a.condition_id)] === true;
  return true;
}

/** Ambient mode replaces only ordinary scheduled, fallback or idle content: emergencies, "show this
 *  now", manual display states and someone using the screen always win. */
export function ambientMayRun(source: string, state: string, interactive: boolean): boolean {
  return !interactive && state === "ACTIVE" && (source === "schedule" || source === "fallback" || source === "idle");
}
