// Captures real SIGNMASTER screens of the 1.1 to 1.2.1 additions for the "what's new" training videos.
//   node training-videos/capture-new.mjs      (from the repository root)
// Writes training-videos/shared/shots/n-*.png and shared/shots/boxes-new.json
// (desktop 1440x900 @2x, phones Pixel 7, screens 1920x1080 @1x), like capture.mjs.
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import zlib from "node:zlib";

const require = createRequire(import.meta.url);
const { chromium, devices } = require("playwright");
const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const out = join(here, "shared", "shots");
mkdirSync(out, { recursive: true });
const PORT = 8772, BASE = `http://localhost:${PORT}`;
const PUBLIC = "https://signage.riverside.example";
const dataDir = mkdtempSync(join(tmpdir(), "sm-train-new-"));
const ADMIN = { user: "admin", pass: "Tra1ningVideoPass" };
const failed = [];

const server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
  cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
    SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_UPDATE_CHECK: "false", SIGNMASTER_HEARTBEAT_INTERVAL: "2" }, stdio: "inherit" });
const stop = () => new Promise((r) => { server.once("exit", r); server.kill("SIGTERM"); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 20000) {
  const end = Date.now() + ms; let last;
  while (Date.now() < end) { try { const v = await fn(); if (v) return v; } catch (e) { last = e; } await wait(250); }
  throw new Error("timeout " + (last || ""));
}

let cookie = "";
async function api(method, path, body, isForm) {
  const r = await fetch(BASE + path, { method, headers: { Cookie: cookie, ...(isForm ? {} : { "Content-Type": "application/json" }) }, body: isForm ? body : body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get("set-cookie"); if (sc) cookie = sc.split(";")[0];
  const t = await r.text();
  if (!r.ok) throw new Error(`${method} ${path} ${r.status} ${t}`);
  return t ? JSON.parse(t) : null;
}

function png(w, h, rgb, rgb2) { // solid or two-tone PNG for uploads
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const c = rgb2 && (x / w + y / h) > 1 ? rgb2 : rgb; const o = y * (w * 3 + 1) + 1 + x * 3; raw[o] = c[0]; raw[o + 1] = c[1]; raw[o + 2] = c[2];
  }
  const crc = (b) => { let c, t = []; for (let n = 0; n < 256; n++) { c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } let x = 0xffffffff; for (const v of b) x = t[(x ^ v) & 0xff] ^ (x >>> 8); return (x ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => { const l = Buffer.alloc(4); l.writeUInt32BE(data.length); const td = Buffer.concat([Buffer.from(type), data]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([l, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}
async function upload(name, buf) {
  const fd = new FormData(); fd.append("files", new Blob([buf], { type: "image/png" }), name);
  const [m] = await api("POST", "/api/v1/media", fd, true);
  await until(async () => (await api("GET", `/api/v1/media/${m.id}`)).status === "ready");
  return m;
}
function hhmm(tz, addMin) {
  const d = new Date(Date.now() + addMin * 60000);
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}
const T = (id, text, x, y, w, h, size, color = "#ffffff", extra = {}) => ({ id, type: "text", x, y, w, h, props: { text }, style: { fontSize: size, color, fontWeight: 700, ...(extra.style || {}) }, ...extra, style: { fontSize: size, color, fontWeight: 700, ...(extra.style || {}) } });
const layout = (name, elements, bg = "#14324f") => api("POST", "/api/v1/layouts", { name, document: { background: { color: bg }, elements } });

const boxes = {};
async function mark(name, key, loc, page) {
  try {
    const b = await loc.first().boundingBox({ timeout: 3000 }); const vp = page.viewportSize();
    (boxes[name] ??= {})[key] = [b.x / vp.width, b.y / vp.height, b.width / vp.width, b.height / vp.height].map((v) => +v.toFixed(4));
  } catch { console.log(`  (no box ${name}.${key})`); }
}
async function shot(name, page) { await wait(900); await page.screenshot({ path: join(out, name + ".png") }); console.log(name); }
async function sec(name, fn) { try { await fn(); } catch (e) { failed.push(name); console.log(`SECTION FAILED ${name}: ${String(e).slice(0, 400)}`); } }

let browser;
try {
  await until(async () => (await fetch(BASE + "/healthz")).ok);
  await api("POST", "/api/v1/auth/setup", { username: ADMIN.user, password: ADMIN.pass, site_name: "Riverside Conference Centre" });
  for (const f of ["venue_mode", "queues", "controls", "twin", "alert_routing", "history", "ambient", "beacons", "interactive", "staff", "ad_rules", "compliance", "insights", "reliability"]) {
    await api("PUT", `/api/v1/system/features/${f}`, { enabled: true }).catch((e) => console.log("feature", f, String(e).slice(0, 120)));
  }
  await api("PUT", "/api/v1/settings", { values: { public_url: PUBLIC } }).catch(() => {});
  const site = (await api("GET", "/api/v1/sites"))[0];

  browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const dash = await ctx.newPage();
  await dash.goto(BASE + "/");
  await dash.getByLabel("Username").fill(ADMIN.user);
  await dash.getByLabel("Password").fill(ADMIN.pass);
  await dash.getByRole("button", { name: "Sign in", exact: true }).click();
  await dash.getByRole("link", { name: "Dashboard" }).waitFor();
  await dash.evaluate(() => { try { localStorage.setItem("sm-whats-new-seen", "99"); } catch {} });

  // Screens: pair a few browser players at 1920x1080.
  const screens = {};
  async function pair(name, w = 1920, h = 1080) {
    const c = await browser.newContext({ viewport: { width: w, height: h } });
    const p = await c.newPage();
    await p.goto(BASE + "/player/");
    const code = (await p.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
    const pl = await api("POST", "/api/v1/pairing/claim", { code, name });
    await api("PATCH", `/api/v1/players/${pl.id}`, { site_id: site.id }).catch(() => {});
    await p.locator("#screen").waitFor({ state: "hidden", timeout: 20000 }).catch(() => {});
    screens[name] = { page: p, id: pl.id };
    return screens[name];
  }
  const desk = await pair("Pharmacy counter");
  const foyerTv = await pair("Foyer TV");
  const door = await pair("Banksia door");
  const cafe = await pair("Café menu board");

  // ---------------------------------------------------------------- venues
  await sec("venue", async () => {
    const g = await api("POST", "/api/v1/venue/levels", { site_id: site.id, label: "Ground", order: 0 });
    const l2 = await api("POST", "/api/v1/venue/levels", { site_id: site.id, label: "Level 2", order: 2 });
    const banksia = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Banksia Room", level_id: g.id, x: 20, y: 0 });
    const acacia = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Acacia Ballroom", level_id: l2.id, x: -10, y: 15 });
    const waratah = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Waratah Suite", level_id: l2.id, x: 10, y: 20 });
    const foyer = await api("POST", "/api/v1/venue/locations", { site_id: site.id, name: "Main foyer", level_id: g.id, x: 0, y: 0, facing_deg: 180, lift_arrow: "left", stairs_arrow: "up_right" });
    const logo = await upload("northwind-logo.png", png(600, 300, [31, 79, 209], [255, 196, 0]));
    const s = hhmm(site.timezone, -30), e = hhmm(site.timezone, 240);
    const rows = [["Northwind Traders", "Annual sales kickoff", [banksia.id]], ["Harbour Health", "Clinical leaders forum", [acacia.id]],
      ["Blue Gum Schools", "Teachers' day", [waratah.id]], ["Riverside Rotary", "Lunch meeting", [acacia.id]]];
    for (const [i, [client, event, rooms]] of rows.entries()) {
      await api("POST", "/api/v1/venue/bookings", { site_id: site.id, client_name: client, event_name: event, room_ids: rooms, logo_media_id: i === 0 ? logo.id : undefined,
        date: s.date, start: hhmm(site.timezone, -30 + i * 20).time, end: e.time, show_before_min: 120 }).catch((x) => console.log(String(x).slice(0, 200)));
    }
    await dash.goto(BASE + "/venue");
    await dash.getByRole("cell", { name: /Northwind/ }).first().waitFor({ timeout: 10000 });
    await mark("n-venue-bookings", "table", dash.locator("table").first(), dash);
    await mark("n-venue-bookings", "new", dash.getByRole("button", { name: "New booking" }), dash);
    await shot("n-venue-bookings", dash);
    await dash.getByRole("button", { name: "New booking" }).click();
    await dash.getByLabel("Client name").fill("Contoso Pharmaceuticals");
    await dash.getByLabel("Event name (optional)").fill("Product launch");
    await dash.getByRole("group", { name: "Rooms" }).getByRole("button", { name: "Waratah Suite" }).click();
    await mark("n-venue-booking-modal", "modal", dash.locator(".modal"), dash);
    await mark("n-venue-booking-modal", "rooms", dash.getByRole("group", { name: "Rooms" }), dash);
    await shot("n-venue-booking-modal", dash);
    await dash.keyboard.press("Escape");
    await api("PUT", `/api/v1/venue/screens/${door.id}`, { role: "door", room_id: banksia.id });
    await door.page.locator(".vn-door-client").waitFor({ timeout: 25000 });
    await wait(2500);
    await shot("n-venue-door", door.page);
    await api("PUT", "/api/v1/venue/settings", { page_seconds: 60 }).catch(() => {});
    const link = await api("POST", "/api/v1/venue/links", { kind: "wayfinding", target_id: foyer.id, name: "Foyer" });
    const wc = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    const wp = await wc.newPage();
    await wp.goto(link.url.startsWith("http") ? BASE + new URL(link.url).pathname : BASE + link.url);
    await wp.locator(".vn-row").first().waitFor({ timeout: 15000 });
    await wait(2000);
    await shot("n-venue-wayfinding", wp);
    await wc.close();
  });

  // ---------------------------------------------------------------- content for the other screens
  const welcome = await layout("Welcome", [T("h", "Welcome to Riverside", 120, 160, 1680, 200, 120), T("s", "Coffee and registration on the ground floor", 120, 390, 1680, 120, 56, "#cfe0ff")]);
  await api("POST", "/api/v1/schedules", { name: "Foyer welcome", content_type: "layout", layout_id: welcome.id, start_date: "2026-01-01", player_ids: [foyerTv.id] }).catch((e) => console.log(String(e).slice(0, 200)));

  // ---------------------------------------------------------------- screen setup (upside down) on the foyer TV
  await sec("setup-panel", async () => {
    const p = foyerTv.page;
    await p.getByText("Welcome to Riverside").last().waitFor({ timeout: 30000 });
    await p.keyboard.press("Control+Alt+s");
    await p.getByRole("dialog", { name: "Screen setup" }).waitFor();
    await p.getByLabel("PIN").fill(foyerTv.id.slice(-4).toUpperCase());
    await p.getByLabel("PIN").press("Enter");
    await p.getByRole("button", { name: "Landscape, upside down (180°)" }).click();
    await p.locator("#sm-pattern").waitFor();
    await shot("n-setup-panel", p);
    await p.getByRole("button", { name: "Save" }).click();
    await p.locator(".sm-setup").waitFor({ state: "detached" });
    await wait(1500);
    await shot("n-upside-down", p);
  });
  await sec("players-setup", async () => {
    await api("POST", "/api/v1/system/server-profiles", { name: "Riverside pair", primary_url: PUBLIC, secondary_url: "https://standby.riverside.example", is_default: true }).catch((e) => console.log(String(e).slice(0, 200)));
    await dash.goto(BASE + "/players");
    await dash.getByText("Foyer TV").first().click();
    await dash.getByRole("tab", { name: "Screen setup" }).click();
    await dash.getByText("Landscape, upside down (180°)").first().waitFor({ timeout: 20000 });
    await shot("n-players-setup", dash);
    await dash.goto(BASE + "/settings");
    const h = dash.getByRole("heading", { name: "Server profiles" });
    await h.waitFor();
    const panel = dash.locator("section.panel", { has: h }).first();
    await panel.scrollIntoViewIfNeeded();
    await wait(800);
    await panel.screenshot({ path: join(out, "n-settings-profiles.png") });
    console.log("n-settings-profiles");
    await dash.evaluate(() => window.scrollTo(0, 0));
  });

  // ---------------------------------------------------------------- walls, show now, kill switch
  await sec("walls", async () => {
    await api("POST", "/api/v1/walls", { name: "Café menu wall", site_id: site.id, rows: 1, cols: 3, orientation: "portrait", tiles: [{ row: 0, col: 0 }, { row: 0, col: 1 }, { row: 0, col: 2 }] }).catch((e) => console.log(String(e).slice(0, 200)));
    await dash.goto(BASE + "/walls");
    await wait(1200);
    await shot("n-walls", dash);
  });
  await sec("show-now", async () => {
    await dash.goto(BASE + "/displays");
    await wait(1500);
    await shot("n-displays", dash);
  });
  await sec("kill-switch", async () => {
    await dash.goto(BASE + "/emergency");
    await dash.getByRole("button", { name: "Blank screens" }).click();
    await dash.getByRole("dialog").getByText("Blank screens now").waitFor();
    await mark("n-blank", "dialog", dash.getByRole("dialog"), dash);
    await shot("n-blank", dash);
    await dash.keyboard.press("Escape");
  });

  // ---------------------------------------------------------------- queues and call staff
  await sec("queues", async () => {
    const q = await api("POST", "/api/v1/queues", { name: "Pharmacy", prefix: "P", site_id: site.id });
    const board = await layout("Now serving", [
      T("k", "Pharmacy", 120, 120, 1680, 120, 64, "#9fc2ff"),
      { id: "n", type: "datavalue", x: 120, y: 260, w: 1680, h: 300, props: { datasource_id: q.datasource_id, path: "serving", prefix: "Now serving ", fallback: "Now serving --" }, style: { fontSize: 180, color: "#ffffff", fontWeight: 700 } },
      T("s", "Scan the code to take a number on your phone", 120, 640, 1100, 200, 54, "#cfe0ff"),
      { id: "help", type: "text", x: 120, y: 860, w: 620, h: 130, props: { text: "Press for help" }, style: { fontSize: 60, color: "#ffffff", background: "#b3261e", fontWeight: 700, textAlign: "center" }, actions: [{ do: "call_staff" }] },
      { id: "qr", type: "qr", x: 1460, y: 620, w: 340, h: 340, props: { data: PUBLIC + q.link } },
    ]);
    await api("POST", "/api/v1/schedules", { name: "Pharmacy board", content_type: "layout", layout_id: board.id, start_date: "2026-01-01", player_ids: [desk.id] });
    await desk.page.getByText("Now serving --").last().waitFor({ timeout: 30000 });
    const phones = [];
    for (let i = 0; i < 4; i++) {
      const ph = await (await browser.newContext({ ...devices["Pixel 7"] })).newPage();
      await ph.goto(BASE + q.link);
      await ph.getByRole("button", { name: "Take a number" }).click();
      await ph.getByText(`P${i + 1}`).first().waitFor();
      phones.push(ph);
    }
    await api("POST", `/api/v1/queues/${q.id}/next`);
    await api("POST", `/api/v1/queues/${q.id}/next`);
    await phones[3].reload();
    await phones[3].getByText("P4").first().waitFor();
    await shot("n-queue-phone", phones[3]);
    await desk.page.getByText("Now serving P2").last().waitFor({ timeout: 30000 });
    await wait(1200);
    await shot("n-queue-screen", desk.page);
    await desk.page.getByText("Press for help").last().click();
    await desk.page.getByRole("status").filter({ hasText: "Staff have been called" }).waitFor({ timeout: 10000 });
    await shot("n-call-staff", desk.page);
    await dash.goto(BASE + "/queues");
    await dash.getByText("Pharmacy counter").first().waitFor({ timeout: 10000 });
    await mark("n-queues", "waiting", dash.locator("section.panel, .panel, .card", { hasText: "Waiting for staff" }), dash);
    await mark("n-queues", "callnext", dash.getByRole("button", { name: "Call next" }), dash);
    await mark("n-queues", "serving", dash.getByText("Now serving").first().locator("xpath=.."), dash);
    await shot("n-queues", dash);
  });

  // ---------------------------------------------------------------- phone handoff
  await sec("handoff", async () => {
    const deal = await layout("Coffee deal", [T("t", "Two coffees for $8", 120, 160, 1300, 220, 130), T("s", "Scan to save the offer on your phone", 120, 420, 1200, 120, 56, "#ffe2a8"),
      { id: "q", type: "qr", x: 1440, y: 600, w: 360, h: 360, props: { data: "{handoff}" } }], "#3b2416");
    await api("PUT", `/api/v1/handoff/content/layout:${deal.id}`, { title: "Two coffees for $8", text: "Show this at the café counter before 11 am.", url: "https://example.com/coffee" });
    await api("POST", "/api/v1/schedules", { name: "Café deal", content_type: "layout", layout_id: deal.id, start_date: "2026-01-01", player_ids: [cafe.id] });
    await cafe.page.getByText("Two coffees for $8").last().waitFor({ timeout: 30000 });
    await wait(2000);
    await shot("n-handoff-screen", cafe.page);
    const info = await until(async () => { const i = await api("GET", `/api/v1/handoff/players/${cafe.id}`); return i.now?.title && i; }, 30000);
    const ph = await (await browser.newContext({ ...devices["Pixel 7"] })).newPage();
    await ph.goto(info.link.replace(PUBLIC, BASE));
    await ph.getByRole("heading", { name: "Two coffees for $8" }).waitFor();
    await shot("n-handoff-phone", ph);
    await dash.goto(BASE + "/handoff");
    await wait(1500);
    await shot("n-handoff", dash);
  });

  // ---------------------------------------------------------------- polls
  await sec("polls", async () => {
    const poll = await api("POST", "/api/v1/polls", { question: "What should we add to the café menu?", options: ["Vegan wraps", "Iced matcha", "Sourdough toasties"] });
    poll.token = poll.url.split("/p/")[1];
    for (const [i, n] of [[0, 7], [1, 12], [2, 5]]) {
      for (let k = 0; k < n; k++) {
        await fetch(`${BASE}/p/${poll.token}`, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: `option=${i}` }).catch(() => {});
      }
    }
    await dash.goto(BASE + "/polls");
    await wait(1500);
    await shot("n-polls", dash);
    if (poll.token) {
      const ph = await (await browser.newContext({ ...devices["Pixel 7"] })).newPage();
      await ph.goto(`${BASE}/p/${poll.token}`);
      await wait(1200);
      await shot("n-poll-phone", ph);
    }
  });

  // ---------------------------------------------------------------- beacons, controls, theme
  await sec("beacons", async () => {
    const vip = await layout("Member welcome", [T("t", "Welcome back, member", 120, 300, 1680, 220, 120)], "#4a2b6b");
    await api("PUT", "/api/v1/beacons/rules", { rules: [{ name: "Members' lounge", beacon_id: "member-card", min_rssi: -70, content: { type: "layout", id: vip.id }, minutes: 2, cooldown_min: 10, player_ids: [foyerTv.id] },
      { name: "Staff badge near the desk", beacon_id: "staff-badge", min_rssi: -60, content: { type: "layout", id: welcome.id }, minutes: 1, cooldown_min: 30 }] });
    await dash.goto(BASE + "/beacons");
    await wait(1500);
    await shot("n-beacons", dash);
  });
  await sec("controls", async () => {
    await dash.goto(BASE + "/players");
    await dash.getByText("Pharmacy counter").first().click();
    await dash.getByRole("tab", { name: "Playback" }).click();
    const sw = dash.getByText("Swipes: left for next").first();
    await sw.waitFor({ timeout: 10000 });
    await sw.scrollIntoViewIfNeeded();
    await mark("n-controls", "swipes", sw, dash);
    await mark("n-controls", "voice", dash.getByText('Voice: "next"').first(), dash);
    await shot("n-controls", dash);
  });
  await sec("theme", async () => {
    await api("PUT", "/api/v1/theme", { colours: { primary: "#1f4fd1", secondary: "#14324f", accent: "#ffc400", background: "#0d1b2a", text: "#ffffff", muted: "#9fb3c8" } });
    const calm = await layout("Quiet hours", [T("t", "Good evening", 120, 400, 1680, 200, 110)], "#0b3d2e");
    await api("PUT", "/api/v1/ambient", { enabled: true, hours: ["21:00", "07:00"], days: "1234567", content: { type: "layout", id: calm.id }, dim: 0.4 });
    await dash.goto(BASE + "/theme");
    await wait(1500);
    await shot("n-theme", dash);
    await api("PUT", "/api/v1/ambient", { enabled: false });
  });

  // ---------------------------------------------------------------- security, alerts, routing
  await sec("security", async () => {
    await dash.goto(BASE + "/settings");
    const h = dash.getByRole("heading", { name: "Sign-in security" });
    await h.waitFor();
    await h.scrollIntoViewIfNeeded();
    await dash.evaluate(() => window.scrollBy(0, -100));
    await shot("n-security", dash);
    const acct = dash.getByRole("heading", { name: "Your account" });
    await acct.scrollIntoViewIfNeeded();
    await dash.evaluate(() => window.scrollBy(0, -100));
    await shot("n-account", dash);
    await dash.evaluate(() => window.scrollTo(0, 0));
  });
  await sec("notifications", async () => {
    const chans = [];
    for (const c of [{ name: "Facilities team (email)", kind: "email", config: { to: "facilities@riverside.example" }, events: ["player_offline", "health", "call_staff"] },
      { name: "Ops channel (Teams)", kind: "teams", config: { webhook_url: "https://example.webhook.office.com/hook" }, events: ["player_offline", "emergency", "deployment_failed"] },
      { name: "After-hours SMS", kind: "sms", config: { account_sid: "AC0000000000000000000000000000demo", auth_token: "demo-token", from_number: "+61400000001", to: ["+61400000000"] }, events: ["player_offline", "emergency"] }]) {
      chans.push(await api("POST", "/api/v1/notifications/channels", c).catch((e) => { console.log(String(e).slice(0, 200)); return null; }));
    }
    await dash.goto(BASE + "/notifications");
    await wait(1500);
    await shot("n-notifications", dash);
    const ids = chans.filter(Boolean).map((c) => c.id);
    await api("PUT", "/api/v1/alert-routes", { routes: [
      { name: "Business hours", events: ["player_offline", "health", "call_staff"], site_ids: [], hours: ["07:00", "18:00"], days: "12345", channel_ids: ids.slice(0, 2) },
      { name: "Nights and weekends", events: ["player_offline", "emergency"], site_ids: [], hours: ["18:00", "07:00"], days: "1234567", channel_ids: ids.slice(2) }] }).catch((e) => console.log(String(e).slice(0, 200)));
    await dash.goto(BASE + "/alert-routes");
    await wait(1500);
    await shot("n-alert-routes", dash);
  });

  // ---------------------------------------------------------------- floor plan
  await sec("twin", async () => {
    const plan = await upload("floor-plan.png", png(1600, 1000, [232, 236, 242], [214, 222, 232]));
    await api("PUT", `/api/v1/twin/sites/${site.id}/plan`, { media_id: plan.id, width_m: 40, height_m: 25 }).catch((e) => console.log(String(e).slice(0, 200)));
    for (const [s, x, y, f] of [[desk, 8, 6, 90], [foyerTv, 20, 4, 180], [door, 30, 15, 270], [cafe, 12, 18, 0]]) {
      await api("PUT", `/api/v1/twin/players/${s.id}`, { x, y, facing_deg: f, floor: "G" });
    }
    await dash.goto(BASE + "/twin");
    await dash.locator(".twin-plan .scr").first().waitFor({ timeout: 10000 });
    await wait(1200);
    await mark("n-twin", "plan", dash.locator(".twin-plan"), dash);
    await shot("n-twin", dash);
  });

  // ---------------------------------------------------------------- history, trash
  await sec("history", async () => {
    const pl = await api("POST", "/api/v1/playlists", { name: "Lobby loop", items: [{ item_type: "layout", layout_id: welcome.id, duration_ms: 15000 }] });
    await api("PUT", `/api/v1/playlists/${pl.id}`, { name: "Lobby loop (weekend)", items: [{ item_type: "layout", layout_id: welcome.id, duration_ms: 20000 }] });
    await dash.goto(BASE + "/history");
    await dash.getByRole("button", { name: /Lobby loop \(weekend\)/ }).click();
    await shot("n-history", dash);
    await dash.getByRole("button", { name: "What changed" }).first().click();
    await dash.getByRole("heading", { name: "From version 1 to version 2" }).waitFor();
    await wait(600);
    await shot("n-history-diff", dash);
  });
  await sec("trash", async () => {
    const old = await layout("Winter specials (old)", [T("t", "Winter specials", 120, 300, 1600, 200, 120)]);
    await api("DELETE", `/api/v1/layouts/${old.id}`);
    const pl = await api("POST", "/api/v1/playlists", { name: "Easter promo", items: [] });
    await api("DELETE", `/api/v1/playlists/${pl.id}`);
    await dash.goto(BASE + "/trash");
    await wait(1500);
    await shot("n-trash", dash);
  });

  // ---------------------------------------------------------------- content rules, ad rules, insights, search
  await sec("compliance", async () => {
    await api("PUT", "/api/v1/compliance/rules", [{ flags: ["alcohol"], site_tags: ["near_school"], hours: ["07:00", "17:00"], days: "12345", reason: "No alcohol ads near schools in school hours" }]).catch((e) => console.log(String(e).slice(0, 200)));
    await dash.goto(BASE + "/content-rules");
    await wait(1500);
    await shot("n-content-rules", dash);
  });
  await sec("ad-rules", async () => {
    await api("POST", "/api/v1/playlists", { name: "Breakfast menu", items: [] });
    await dash.goto(BASE + "/ad-rules");
    await dash.getByRole("tab", { name: "Schedule from a sentence" }).click();
    const box = dash.getByLabel("Describe the schedule");
    await box.fill("Show Breakfast menu on the Café menu board weekdays from 6 to 10:30");
    await dash.getByRole("button", { name: "Read it" }).click();
    await dash.getByRole("button", { name: "Create this schedule" }).waitFor({ timeout: 10000 });
    await wait(600);
    await shot("n-sentence", dash);
  });
  await sec("insights", async () => {
    await api("POST", `/api/v1/audience/simulate?player_id=${foyerTv.id}&hours=24`).catch(() => {});
    await dash.goto(BASE + "/insights");
    await wait(2000);
    await shot("n-insights", dash);
  });
  await sec("search", async () => {
    await dash.goto(BASE + "/");
    await wait(800);
    await dash.keyboard.press("Control+k");
    await dash.keyboard.type("café");
    await wait(1500);
    await shot("n-search", dash);
    await dash.keyboard.press("Escape");
  });
  await sec("dashboard", async () => {
    await dash.goto(BASE + "/");
    await wait(2000);
    await shot("n-dashboard", dash);
  });

  writeFileSync(join(out, "boxes-new.json"), JSON.stringify(boxes, null, 1));
} finally {
  await browser?.close().catch(() => {});
  await stop();
  console.log(failed.length ? `FAILED SECTIONS: ${failed.join(", ")}` : "ALL SECTIONS OK");
}
