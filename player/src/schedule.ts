// Offline schedule resolution. MUST stay semantically identical to
// server/signmaster/schedule_engine.py - both are tested against
// protocol/test-vectors/schedule.json.

export type DisplayState = "ACTIVE" | "BLACKOUT" | "DISPLAY_OFF";

export interface RuleInput {
  id: number | string;
  content_type: string;
  content_id?: number | string | null;
  start_date?: string | null;
  end_date?: string | null;
  start_time?: string | null;
  end_time?: string | null;
  days?: string | number[];
  exclude_holidays?: boolean;
  holidays_only?: boolean;
  priority?: number;
  is_emergency?: boolean;
  specificity?: number;
  seq?: number;
  condition?: { id: number | string; negate?: boolean } | null;
}

export interface Resolution {
  state: DisplayState;
  source: "emergency" | "takeover" | "manual" | "schedule" | "fallback" | "idle" | "ambient";
  content_type: string | null;
  content_id: number | string | null;
  schedule_id: number | string | null;
}

/** A local wall-clock instant: date as YYYY-MM-DD and minutes since midnight (with seconds fraction). */
export interface LocalTime {
  date: string; // YYYY-MM-DD
  minutes: number; // 0..1439.999
}

const STATE_FOR_TYPE: Record<string, DisplayState> = { blackout: "BLACKOUT", display_off: "DISPLAY_OFF" };

function parseTime(t?: string | null): number | null {
  if (!t) return null;
  const [h, m] = t.split(":");
  return parseInt(h, 10) * 60 + parseInt(m, 10);
}

/** Day of week with Monday=0 for a YYYY-MM-DD date (calendar arithmetic in UTC, timezone-free). */
export function weekday(date: string): number {
  const [y, m, d] = date.split("-").map((x) => parseInt(x, 10));
  const js = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); // Sun=0
  return (js + 6) % 7;
}

export function addDays(date: string, n: number): string {
  const [y, m, d] = date.split("-").map((x) => parseInt(x, 10));
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return t.toISOString().slice(0, 10);
}

export class Rule {
  id: number | string;
  contentType: string;
  contentId: number | string | null;
  startDate: string | null;
  endDate: string | null;
  startTime: number | null;
  endTime: number | null;
  days: Set<number>;
  excludeHolidays: boolean;
  holidaysOnly: boolean;
  priority: number;
  isEmergency: boolean;
  specificity: number;
  seq: number;
  conditionId: string | null;
  conditionNegate: boolean;

  constructor(d: RuleInput) {
    this.id = d.id;
    this.contentType = d.content_type;
    this.contentId = d.content_id ?? null;
    this.startDate = d.start_date || null;
    this.endDate = d.end_date || null;
    this.startTime = parseTime(d.start_time);
    this.endTime = parseTime(d.end_time);
    const days = d.days ?? "0123456";
    this.days = new Set(typeof days === "string" ? days.split("").filter((c) => /\d/.test(c)).map(Number) : days.map(Number));
    this.excludeHolidays = !!d.exclude_holidays;
    this.holidaysOnly = !!d.holidays_only;
    this.priority = d.priority ?? 10;
    this.isEmergency = !!d.is_emergency;
    this.specificity = d.specificity ?? 2;
    this.seq = d.seq ?? 0;
    this.conditionId = d.condition && d.condition.id !== undefined && d.condition.id !== null ? String(d.condition.id) : null;
    this.conditionNegate = !!d.condition?.negate;
  }

  /** Conditional schedules run only while their condition is known and true (false with negate). */
  conditionMet(conditions?: Record<string, boolean>): boolean {
    if (this.conditionId === null) return true;
    const state = conditions?.[this.conditionId];
    if (state === undefined || state === null) return false;
    return !!state !== this.conditionNegate;
  }

  validOn(date: string, holidays: Set<string>): boolean {
    if (this.startDate && date < this.startDate) return false;
    if (this.endDate && date > this.endDate) return false;
    if (!this.days.has(weekday(date))) return false;
    const isHol = holidays.has(date);
    if (this.excludeHolidays && isHol) return false;
    if (this.holidaysOnly && !isHol) return false;
    return true;
  }

  activeAt(t: LocalTime, holidays: Set<string>): boolean {
    const st0 = this.startTime;
    const et = this.endTime;
    if (st0 === null && et === null) return this.validOn(t.date, holidays);
    const st = st0 === null ? 0 : st0;
    const m = Math.floor(t.minutes); // compare at minute resolution like HH:MM boundaries
    if (et === null) return m >= st && this.validOn(t.date, holidays);
    if (st < et) return st <= m && m < et && this.validOn(t.date, holidays);
    if (m >= st) return this.validOn(t.date, holidays);
    if (m < et) return this.validOn(addDays(t.date, -1), holidays);
    return false;
  }
}

function better(a: Rule, b: Rule): boolean {
  const ka = [a.isEmergency ? 1 : 0, a.priority, a.specificity, a.seq];
  const kb = [b.isEmergency ? 1 : 0, b.priority, b.specificity, b.seq];
  for (let i = 0; i < ka.length; i++) {
    if (ka[i] !== kb[i]) return ka[i] > kb[i];
  }
  return false;
}

export function winningRule(rules: Rule[], t: LocalTime, holidays: Set<string>, conditions?: Record<string, boolean>): Rule | null {
  let win: Rule | null = null;
  for (const r of rules) {
    if (r.activeAt(t, holidays) && r.conditionMet(conditions) && (win === null || better(r, win))) win = r;
  }
  return win;
}

function fromRule(r: Rule, source: Resolution["source"]): Resolution {
  const state = STATE_FOR_TYPE[r.contentType];
  if (state) return { state, source, content_type: null, content_id: null, schedule_id: r.id };
  return { state: "ACTIVE", source, content_type: r.contentType, content_id: r.contentId, schedule_id: r.id };
}

export interface ResolveOptions {
  manualState?: string | null;
  /** manual override active while `manualActive` is true (caller evaluates expiry in its own clock). */
  manualActive?: boolean;
  fallbackPlaylistId?: number | string | null;
  /** fallback content of any type (playlist, layout or media); wins over fallbackPlaylistId */
  fallback?: { type: string; id: number | string } | null;
  /** last known state of each condition, by id */
  conditions?: Record<string, boolean>;
  /** "show this now" content, already checked by the caller to be within its time; beats all but emergency */
  takeover?: { type: string; id: number | string } | null;
}

export function resolve(rules: Rule[], t: LocalTime, holidays: Set<string>, opts: ResolveOptions = {}): Resolution {
  let win = winningRule(rules, t, holidays, opts.conditions);
  if (win && win.isEmergency) return fromRule(win, "emergency");
  if (opts.takeover && ["playlist", "layout", "media"].includes(opts.takeover.type) && opts.takeover.id !== undefined && opts.takeover.id !== null) {
    return { state: "ACTIVE", source: "takeover", content_type: opts.takeover.type, content_id: opts.takeover.id, schedule_id: null };
  }
  if (opts.manualState && opts.manualActive !== false) {
    if (opts.manualState === "BLACKOUT" || opts.manualState === "DISPLAY_OFF") {
      return { state: opts.manualState as DisplayState, source: "manual", content_type: null, content_id: null, schedule_id: null };
    }
    if (opts.manualState === "ACTIVE" && win && STATE_FOR_TYPE[win.contentType]) {
      win = winningRule(rules.filter((r) => !STATE_FOR_TYPE[r.contentType]), t, holidays, opts.conditions);
    }
  }
  if (win) return fromRule(win, "schedule");
  if (opts.fallback && opts.fallback.id !== undefined && opts.fallback.id !== null) {
    return { state: "ACTIVE", source: "fallback", content_type: opts.fallback.type, content_id: opts.fallback.id, schedule_id: null };
  }
  if (opts.fallbackPlaylistId !== undefined && opts.fallbackPlaylistId !== null) {
    return { state: "ACTIVE", source: "fallback", content_type: "playlist", content_id: opts.fallbackPlaylistId, schedule_id: null };
  }
  return { state: "ACTIVE", source: "idle", content_type: null, content_id: null, schedule_id: null };
}

/** Convert an epoch-ms instant to local wall-clock time in an IANA timezone using Intl. */
export function localTimeIn(epochMs: number, timeZone: string): LocalTime & { seconds: number } {
  const fmt = new Intl.DateTimeFormat("en-CA", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
    hourCycle: "h23",
  } as Intl.DateTimeFormatOptions);
  const parts: Record<string, string> = {};
  for (const p of fmt.formatToParts(new Date(epochMs))) parts[p.type] = p.value;
  const hour = parseInt(parts.hour, 10) % 24;
  const minute = parseInt(parts.minute, 10);
  const second = parseInt(parts.second, 10);
  return { date: `${parts.year}-${parts.month}-${parts.day}`, minutes: hour * 60 + minute + second / 60, seconds: second };
}

/** Parse "YYYY-MM-DDTHH:MM[:SS]" into LocalTime (used by tests). */
export function parseLocal(s: string): LocalTime {
  const [d, t] = s.split("T");
  const [h, m, sec] = t.split(":").map((x) => parseInt(x, 10));
  return { date: d, minutes: h * 60 + m + (sec || 0) / 60 };
}

export function localCompare(a: LocalTime, b: LocalTime): number {
  if (a.date !== b.date) return a.date < b.date ? -1 : 1;
  return a.minutes - b.minutes;
}
