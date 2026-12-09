// Additional widgets: quotes, count-up/countdown boxes, analogue clock, weather radar, Google Slides,
// Microsoft 365 embeds, menu boards, wayfinding, calendars and social feeds.
import type { LayoutElement } from "./types";
import { QUOTES, quoteFor, type Quote } from "./quotes";
import { esc, iframeWidget, zonedToEpoch, type RenderContext, type Widget } from "./renderer";

const pad = (n: number) => String(n).padStart(2, "0");

export function splitDuration(ms: number) {
  ms = Math.max(0, ms);
  const d = Math.floor(ms / 86400000); ms -= d * 86400000;
  const h = Math.floor(ms / 3600000); ms -= h * 3600000;
  const m = Math.floor(ms / 60000); ms -= m * 60000;
  return { d, h, m, s: Math.floor(ms / 1000) };
}

/** Shared display for countdowns and count-ups. format: clock | days | boxes | words */
export function formatDuration(ms: number, format: string, units: string[] = ["days", "hours", "minutes", "seconds"]): string {
  const t = splitDuration(ms);
  if (format === "days") return String(t.d);
  if (format === "words") {
    const parts = [[t.d, "day"], [t.h, "hour"], [t.m, "minute"]].filter(([n]) => (n as number) > 0).map(([n, w]) => `${n} ${w}${n === 1 ? "" : "s"}`);
    return parts.length ? parts.join(", ") : `${t.s} seconds`;
  }
  if (format === "boxes") {
    const vals = [t.d, t.h, t.m, t.s];
    return `<div class="sm-cd-boxes">${vals.map((v, i) => `<div class="sm-cd-box"><b>${i ? pad(v) : v}</b><span>${esc(units[i])}</span></div>`).join("")}</div>`;
  }
  return `${t.d > 0 ? t.d + "d " : ""}${pad(t.h)}:${pad(t.m)}:${pad(t.s)}`;
}

function timer(ctx: RenderContext, e: LayoutElement, dir: "down" | "up"): Widget {
  const el = document.createElement("div");
  const p = e.props || {};
  const at = zonedToEpoch(String((dir === "down" ? p.target : p.start) || ""), ctx.timezone());
  const fmt = p.format || "clock";
  let last = "";
  const tick = (now: number) => {
    let html: string;
    // No date set yet: show a zero value so the design previews at its real size.
    if (dir === "down" && !isNaN(at) && at - now <= 0) html = esc(p.done_text || "00:00:00");
    else {
      const body = formatDuration(isNaN(at) ? 0 : dir === "down" ? at - now : now - at, fmt);
      const isHtml = fmt === "boxes";
      html = `${p.label ? `<span class="sm-cd-label">${esc(p.label)}</span>` : ""}${isHtml ? body : `<span class="sm-cd-value">${esc(body)}</span>`}${p.suffix ? `<span class="sm-cd-suffix">${esc(p.suffix)}</span>` : ""}`;
    }
    if (html !== last) el.innerHTML = last = html;
  };
  return { el, tick };
}
export const countdownWidget = (ctx: RenderContext, e: LayoutElement) => timer(ctx, e, "down");
export const countupWidget = (ctx: RenderContext, e: LayoutElement) => timer(ctx, e, "up");

export function analogClock(ctx: RenderContext, e: LayoutElement): Widget {
  const p = e.props || {};
  const st = e.style || {};
  const el = document.createElement("div");
  el.className = "sm-analog";
  const c = st.color || "#ffffff", acc = p.accent || "#e8a33d";
  const ticks = Array.from({ length: 12 }, (_, i) => `<line x1="50" y1="${i % 3 ? 7 : 5}" x2="50" y2="${i % 3 ? 10 : 13}" transform="rotate(${i * 30} 50 50)" stroke="${esc(c)}" stroke-width="${i % 3 ? 1.2 : 2.4}" stroke-linecap="round"/>`).join("");
  el.innerHTML = `<svg viewBox="0 0 100 100" width="100%" height="100%"><circle cx="50" cy="50" r="48" fill="${esc(p.face || "none")}" stroke="${esc(c)}" stroke-opacity=".35" stroke-width="1.5"/>${ticks}
    <line class="h" x1="50" y1="52" x2="50" y2="27" stroke="${esc(c)}" stroke-width="3.6" stroke-linecap="round"/>
    <line class="m" x1="50" y1="54" x2="50" y2="16" stroke="${esc(c)}" stroke-width="2.4" stroke-linecap="round"/>
    ${p.seconds === false ? "" : `<line class="s" x1="50" y1="58" x2="50" y2="12" stroke="${esc(acc)}" stroke-width="1" stroke-linecap="round"/>`}
    <circle cx="50" cy="50" r="2.4" fill="${esc(acc)}"/></svg>`;
  const [hh, mm, ss] = ["h", "m", "s"].map((k) => el.querySelector(`line.${k}`) as SVGElement | null);
  const fmt = new Intl.DateTimeFormat("en-GB", { timeZone: p.timezone || ctx.timezone(), hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23" } as any);
  const tick = (now: number) => {
    const parts: Record<string, number> = {};
    for (const x of fmt.formatToParts(new Date(now))) parts[x.type] = Number(x.value);
    const s = parts.second, m = parts.minute + s / 60, h = (parts.hour % 12) + m / 60;
    hh?.setAttribute("transform", `rotate(${h * 30} 50 50)`);
    mm?.setAttribute("transform", `rotate(${m * 6} 50 50)`);
    ss?.setAttribute("transform", `rotate(${s * 6} 50 50)`);
  };
  return { el, tick };
}

export function quoteWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-quote";
  const p = e.props || {};
  const every = Math.max(5, Number(p.rotate_s) || 20) * 1000;
  let slot = -1;
  const list = (): Quote[] => {
    const d = p.datasource_id ? ctx.datasource(p.datasource_id) : null;
    const rows: any[] = d ? (Array.isArray(d.rows) ? d.rows : Array.isArray(d.items) ? d.items : Array.isArray(d) ? d : []) : [];
    const own = rows.map((r) => ({ text: String(r.text ?? r.quote ?? r.Quote ?? r.title ?? ""), author: String(r.author ?? r.Author ?? "") })).filter((q) => q.text);
    return own.length ? own : QUOTES;
  };
  const tick = (now: number) => {
    const s = Math.floor(now / every);
    if (s === slot) return;
    slot = s;
    const q = quoteFor(s, list(), p.tag || undefined);
    el.innerHTML = `<blockquote class="sm-anim-in-fade">${p.marks === false ? "" : "“"}${esc(q.text)}${p.marks === false ? "" : "”"}</blockquote>${p.show_author !== false && q.author ? `<cite style="color:${esc(p.author_color || "inherit")}">${esc(q.author)}</cite>` : ""}`;
  };
  return { el, tick };
}

export function radarWidget(_ctx: RenderContext, e: LayoutElement): Widget {
  const p = e.props || {};
  const lat = Number(p.latitude ?? -27.47), lon = Number(p.longitude ?? 153.03), z = Number(p.zoom ?? 7);
  // RainViewer's embeddable map (animated radar, free with attribution). A custom URL can point
  // at another provider or a self-hosted radar page.
  const url = p.provider === "url" && p.url ? String(p.url)
    : `https://www.rainviewer.com/map.html?loc=${lat},${lon},${z}&oFa=0&oC=${p.coverage ? 1 : 0}&oU=0&oCS=1&oF=0&oAP=1&c=${Number(p.color_scheme ?? 3)}&o=83&lm=1&layer=radar&sm=1&sn=1&hu=0`;
  return iframeWidget(url, undefined, p.refresh_s || 600);
}

export function googleSlidesUrl(input: string, seconds = 10, loop = true): string | null {
  const m = /\/presentation\/d\/(?:e\/)?([\w-]+)/.exec(input);
  if (!m) return null;
  const published = input.indexOf("/d/e/") >= 0;
  return `https://docs.google.com/presentation/d/${published ? "e/" : ""}${m[1]}/${published ? "embed" : "embed"}?start=true&loop=${loop}&delayms=${Math.max(1, seconds) * 1000}&rm=minimal`;
}

export function slidesWidget(_ctx: RenderContext, e: LayoutElement): Widget {
  const p = e.props || {};
  return iframeWidget(googleSlidesUrl(String(p.url || ""), Number(p.slide_s) || 10, p.loop !== false), undefined, p.refresh_s || 3600);
}

/** Microsoft 365: PowerPoint, Excel, Word or Forms "Embed" links from OneDrive/SharePoint, and
 * Microsoft Stream/Sway embeds. The file must be shared so the player can open it without signing in. */
export function officeWidget(_ctx: RenderContext, e: LayoutElement): Widget {
  const p = e.props || {};
  let url = String(p.url || "");
  const m = /src="([^"]+)"/.exec(url); // allow pasting the whole <iframe> embed code
  if (m) url = m[1].replace(/&amp;/g, "&");
  if (url && p.app === "powerpoint" && url.indexOf("wdAr=") < 0) url += (url.indexOf("?") >= 0 ? "&" : "?") + "wdAr=1.7777777777777777";
  return iframeWidget(/^https:\/\//.test(url) ? url : null, undefined, p.refresh_s || 0);
}

type MenuItem = { name: string; description?: string; price?: string; tags?: string; available?: boolean; section?: string; pos?: string };
const menuKey = (s: any) => String(s ?? "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
export function menuSections(p: any, data: any): { title: string; items: MenuItem[] }[] {
  const rows: any[] = data ? (Array.isArray(data.rows) ? data.rows : Array.isArray(data) ? data : []) : [];
  if (rows.length && p.price_sync === "match") {
    // Keep the designed menu; take prices and sold-out from the till (matched by SKU or name).
    const bySku = new Map<string, any>(), byName = new Map<string, any>();
    for (const r of rows) {
      if (r.sku) bySku.set(menuKey(r.sku), r);
      byName.set(menuKey(r.item ?? r.name), r);
    }
    return ((p.sections || []) as any[]).map((sec) => ({ ...sec, items: (sec.items || []).map((it: MenuItem) => {
      const k = menuKey(it.pos || it.name);
      const r = bySku.get(k) || byName.get(k);
      if (!r) return it;
      const avail = r.available === undefined ? true : !["no", "false", "0", "sold out", "soldout", "n"].includes(String(r.available).toLowerCase());
      return { ...it, price: r.price ?? it.price, available: avail && it.available !== false };
    }) }));
  }
  if (rows.length) {
    const map = new Map<string, MenuItem[]>();
    for (const r of rows) {
      const get = (...ks: string[]) => { for (const k of ks) for (const rk of Object.keys(r)) if (rk.toLowerCase() === k) return r[rk]; return undefined; };
      const avail = String(get("available", "in stock", "status") ?? "yes").toLowerCase();
      const sec = String(get("section", "category", "group") ?? "");
      if (!map.has(sec)) map.set(sec, []);
      map.get(sec)!.push({ name: String(get("item", "name", "product") ?? ""), description: get("description", "desc", "details"),
        price: get("price", "cost"), tags: get("tags", "dietary"), available: !["no", "false", "0", "sold out", "soldout", "n"].includes(avail) });
    }
    return Array.from(map, ([title, items]) => ({ title, items }));
  }
  return (p.sections || []) as any;
}

export function menuWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-menu";
  const p = e.props || {};
  const st = e.style || {};
  const render = () => {
    const secs = menuSections(p, p.datasource_id ? ctx.datasource(p.datasource_id) : null);
    const cur = p.currency ?? "$";
    const price = (v: any) => { if (v === undefined || v === null || v === "") return ""; const s = String(v); return /^[\d.]+$/.test(s) ? `${cur}${Number(s).toFixed(p.decimals ?? (s.indexOf(".") >= 0 ? 2 : 0))}` : s; };
    el.style.columnCount = String(Math.max(1, Number(p.columns) || 1));
    el.style.columnGap = `${p.column_gap ?? 60}px`;
    el.innerHTML = secs.map((s) => `<section class="sm-menu-sec">${s.title ? `<h3 style="color:${esc(p.heading_color || st.color || "inherit")};font-size:${Number(p.heading_size) || Math.round((st.fontSize || 36) * 1.35)}px">${esc(s.title)}</h3>` : ""}
      ${(s.items || []).filter((i) => i.available !== false || p.show_sold_out !== false).map((i) => `<div class="sm-menu-item${i.available === false ? " sold" : ""}">
        <div class="sm-menu-line"><span class="sm-menu-name">${esc(i.name)}${i.tags ? ` <small class="sm-menu-tags" style="color:${esc(p.accent || "#e8a33d")}">${esc(i.tags)}</small>` : ""}</span>
        ${p.leaders !== false ? `<span class="sm-menu-dots"></span>` : ""}<span class="sm-menu-price" style="color:${esc(p.price_color || p.accent || "inherit")}">${i.available === false ? esc(p.sold_out_text || "Sold out") : esc(price(i.price))}</span></div>
        ${p.show_description !== false && i.description ? `<div class="sm-menu-desc">${esc(i.description)}</div>` : ""}</div>`).join("")}</section>`).join("");
  };
  render();
  const t = p.datasource_id ? setInterval(render, 15000) : null;
  return { el, dispose: () => { if (t) clearInterval(t); } };
}

export function arrowSvg(angle: number, color: string): string {
  return `<svg class="sm-wf-arrow" viewBox="0 0 100 100" style="transform:rotate(${angle}deg)"><path d="M50 8 L86 50 H62 V92 H38 V50 H14 Z" fill="${esc(color)}"/></svg>`;
}

export function wayfindingWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-wf";
  const p = e.props || {};
  const wf = ctx.manifest()?.player?.wayfinding;
  const color = p.arrow_color || "#e8a33d";
  if (!wf || !wf.destinations?.length) {
    el.innerHTML = `<div class="sm-wf-empty">${esc(p.fallback || "Directions are not set up for this screen yet")}</div>`;
    return { el };
  }
  let list: any[] = wf.destinations;
  if (p.category) list = list.filter((d) => d.category === p.category);
  if (p.only && p.only.length) list = list.filter((d) => p.only.indexOf(d.name) >= 0);
  if (p.mode === "single") {
    const d = list.find((x) => x.name === p.destination) || list[0];
    el.className += " sm-wf-single";
    el.innerHTML = d ? `${arrowSvg(d.angle, color)}<div class="sm-wf-name">${esc(d.name)}</div>${d.note ? `<div class="sm-wf-note">${esc(d.note)}</div>` : ""}` : "";
    return { el };
  }
  el.innerHTML = list.slice(0, Number(p.max) || 8).map((d) => `<div class="sm-wf-row">${arrowSvg(d.angle, color)}
    <div class="sm-wf-text"><div class="sm-wf-name">${esc(d.icon ? d.icon + " " : "")}${esc(d.name)}</div>
    ${d.level_change ? `<div class="sm-wf-note">${d.level_change === "up" ? "Go up" : d.level_change === "down" ? "Go down" : "Change"} to level ${esc(d.floor)}</div>` : d.note ? `<div class="sm-wf-note">${esc(d.note)}</div>` : ""}</div>
    ${p.show_distance !== false && d.distance_m ? `<div class="sm-wf-dist">${d.distance_m} m</div>` : ""}</div>`).join("");
  return { el };
}

export function calendarWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = "sm-cal";
  const p = e.props || {};
  const tz = ctx.timezone();
  let last = "";
  const tick = (now: number) => {
    if (Math.floor(now / 15000) === Math.floor((now - 500) / 15000) && last) return;
    const d = p.datasource_id ? ctx.datasource(p.datasource_id) : null;
    const evs: any[] = (d?.events || []).filter((x: any) => Date.parse(x.end) > now);
    const time = (iso: string, allDay?: boolean) => allDay ? "All day" : new Intl.DateTimeFormat("en-AU", { timeZone: tz, hour: "numeric", minute: "2-digit" }).format(new Date(iso));
    const day = (iso: string) => new Intl.DateTimeFormat("en-AU", { timeZone: tz, weekday: "short", day: "numeric", month: "short" }).format(new Date(iso));
    let html: string;
    if (p.mode === "now_next") {
      const cur = evs.find((x) => Date.parse(x.start) <= now);
      const next = evs.find((x) => Date.parse(x.start) > now);
      html = `<div class="sm-cal-state ${cur ? "busy" : "free"}${p.state_colors === false ? " plain" : ""}">${cur ? esc(p.busy_text || "In use") : esc(p.free_text || "Available")}</div>
        ${cur ? `<div class="sm-cal-now"><div class="sm-cal-title">${esc(cur.title)}</div><div class="sm-cal-time">until ${time(cur.end)}</div></div>` : ""}
        ${next ? `<div class="sm-cal-next"><span>Next</span> ${esc(next.title)} · ${day(next.start) === day(new Date(now).toISOString()) ? "" : day(next.start) + " "}${time(next.start, next.all_day)}</div>` : ""}`;
    } else {
      const items = evs.slice(0, Number(p.max) || 6);
      html = items.length ? items.map((x) => { const live = Date.parse(x.start) <= now; return `<div class="sm-cal-row${live ? " live" : ""}">
        <div class="sm-cal-when">${p.show_day !== false ? `<small>${day(x.start)}</small>` : ""}${time(x.start, x.all_day)}</div>
        <div><div class="sm-cal-title">${esc(x.title)}</div>${p.show_location !== false && x.location ? `<div class="sm-cal-loc">${esc(x.location)}</div>` : ""}</div></div>`; }).join("")
        : `<div class="sm-cal-empty">${esc(p.fallback || "Nothing scheduled")}</div>`;
    }
    if (html !== last) el.innerHTML = last = html;
  };
  return { el, tick };
}

const PLATFORM_LABEL: Record<string, string> = { instagram: "Instagram", linkedin: "LinkedIn", x: "X", twitter: "X", youtube: "YouTube", facebook: "Facebook" };
export function socialWidget(ctx: RenderContext, e: LayoutElement): Widget {
  const el = document.createElement("div");
  el.className = `sm-social sm-social-${e.props?.layout || "card"}`;
  const p = e.props || {};
  let i = 0;
  const show = () => {
    const d = p.datasource_id ? ctx.datasource(p.datasource_id) : null;
    const items: any[] = (d?.items || []).filter((x: any) => p.show_text_only !== false || x.image);
    if (!items.length) { el.innerHTML = `<div class="sm-social-empty">${esc(p.fallback || "Follow us on social media")}</div>`; return; }
    const n = p.layout === "grid" ? Math.max(1, Number(p.grid) || 3) : 1;
    const pick = Array.from({ length: Math.min(n, items.length) }, (_, k) => items[(i + k) % items.length]);
    i = (i + n) % items.length;
    el.innerHTML = pick.map((it) => `<article class="sm-social-post sm-anim-in-fade">
      ${p.show_image !== false && it.image ? `<div class="sm-social-img"><img src="${esc(it.image)}" alt="" onerror="this.parentNode.remove()"></div>` : ""}
      <div class="sm-social-body"><div class="sm-social-meta"><b>${esc(it.author || "")}</b><span>${esc(PLATFORM_LABEL[it.platform] || it.platform || "")}${it.posted_at ? " · " + esc(new Date(it.posted_at).toLocaleDateString("en-AU", { day: "numeric", month: "short" })) : ""}</span></div>
      ${it.text ? `<p>${esc(String(it.text).slice(0, Number(p.max_chars) || 280))}</p>` : ""}</div></article>`).join("");
  };
  show();
  const t = setInterval(show, Math.max(5, Number(p.rotate_s) || 12) * 1000);
  return { el, dispose: () => clearInterval(t) };
}

/** YouTube: a fixed video, or the newest video from a channel data source. */
export function youtubeId(ctx: RenderContext, p: any): string {
  if (p.datasource_id) {
    const d = ctx.datasource(p.datasource_id);
    const it = (d?.items || [])[Number(p.index) || 0];
    if (it?.video_id) return String(it.video_id);
  }
  return String(p.video_id || "");
}
