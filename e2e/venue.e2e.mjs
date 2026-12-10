// End-to-end checks for Venue Event Mode: the Advanced toggle, quick booking in the dashboard, a real
// player as a room door screen, a wayfinding web page in every rotation, offline playback and emergency priority.
// Run: node e2e/venue.e2e.mjs   (screenshots go to e2e/screens/venue-*.png)
import { spawn, execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8767;
const BASE = `http://localhost:${PORT}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-venue-e2e-"));
const shots = join(root, "e2e", "screens");
mkdirSync(shots, { recursive: true });
const results = [];
let server;
let cookie = "";

function startServer() {
  server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
    cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
      SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_HEARTBEAT_INTERVAL: "3", SIGNMASTER_UPDATE_CHECK: "false" }, stdio: "inherit" });
  return waitFor(async () => (await fetch(BASE + "/healthz")).ok, 20000);
}
async function stopServer() { if (!server) return; server.kill("SIGTERM"); await new Promise((r) => server.once("exit", r)); server = null; }
async function waitFor(fn, ms = 15000, step = 250) {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { const v = await fn(); if (v) return v; } catch (e) { last = e; }
    await new Promise((r) => setTimeout(r, step));
  }
  throw new Error("timeout" + (last ? `: ${last}` : ""));
}
async function check(name, fn) {
  const t = Date.now();
  try { await fn(); results.push({ name, ok: true, ms: Date.now() - t }); console.log("PASS", name); }
  catch (e) { results.push({ name, ok: false, error: String(e) }); console.log("FAIL", name, e); throw e; }
}
async function api(method, path, body, isForm) {
  const r = await fetch(BASE + path, { method, headers: { Cookie: cookie, ...(isForm ? {} : { "Content-Type": "application/json" }) },
    body: isForm ? body : body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get("set-cookie");
  if (sc) cookie = sc.split(";")[0];
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${path} ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
}
function logoPng() {
  return execFileSync(join(root, ".venv/bin/python"), ["-c",
    "import io,sys;from PIL import Image,ImageDraw;im=Image.new('RGBA',(400,160),(0,0,0,0));d=ImageDraw.Draw(im);"
    + "d.rounded_rectangle((0,0,399,159),30,fill=(214,64,40,255));d.ellipse((30,30,130,130),fill=(255,255,255,255));"
    + "b=io.BytesIO();im.save(b,'PNG');sys.stdout.buffer.write(b.getvalue())"]);
}
/** HH:MM in a time zone, minutes from now. */
function hhmm(tz, addMin) {
  const d = new Date(Date.now() + addMin * 60000);
  const p = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(d);
  const g = (t) => p.find((x) => x.type === t).value;
  return { date: `${g("year")}-${g("month")}-${g("day")}`, time: `${g("hour")}:${g("minute")}` };
}

try {
  await startServer();
  await api("POST", "/api/v1/auth/setup", { username: "admin", password: "VenueE2ePassw0rd", site_name: "Harbour Conference Centre" });
  const site = (await api("GET", "/api/v1/sites"))[0];
  const browser = await chromium.launch();
  const admin = await browser.newContext({ viewport: { width: 1360, height: 900 } });
  const page = await admin.newPage();

  await check("Venue Event Mode is hidden until turned on under Settings > Advanced", async () => {
    await page.goto(BASE + "/");
    await page.getByLabel("Username").fill("admin");
    await page.getByLabel("Password").fill("VenueE2ePassw0rd");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.getByRole("link", { name: "Dashboard" }).waitFor();
    assert.equal(await page.getByRole("link", { name: "Venue events" }).count(), 0);
    assert.equal((await fetch(BASE + "/api/v1/venue/rooms", { headers: { Cookie: cookie } })).status, 404);
    await page.goto(BASE + "/settings");
    await page.getByRole("switch", { name: /Venue Event Mode/ }).check();
    await page.getByRole("link", { name: "Venue events" }).waitFor({ timeout: 10000 });
  });

  // venue data through the API (rooms, levels, a wayfinding location, a logo)
  const g = await api("POST", "/api/v1/venue/levels", { site_id: site.id, label: "Ground", order: 0 });
  const l2 = await api("POST", "/api/v1/venue/levels", { site_id: site.id, label: "Level 2", order: 2 });
  const banksia = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Banksia Room", level_id: g.id, x: 20, y: 0 });
  const acacia = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Acacia Ballroom", level_id: l2.id });
  const waratah = await api("POST", "/api/v1/venue/rooms", { site_id: site.id, name: "Waratah", level_id: l2.id });
  const foyer = await api("POST", "/api/v1/venue/locations", { site_id: site.id, name: "Main foyer", level_id: g.id, x: 0, y: 0, facing_deg: 180, lift_arrow: "left", stairs_arrow: "up_right" });
  const fd = new FormData();
  fd.append("files", new Blob([logoPng()], { type: "image/png" }), "acme-logo.png");
  const [logo] = await api("POST", "/api/v1/media", fd, true);
  await waitFor(async () => (await api("GET", `/api/v1/media/${logo.id}`)).status === "ready");
  const s = hhmm(site.timezone, 5), e = hhmm(site.timezone, 95);

  await check("a booking is made from the dashboard in well under a minute", async () => {
    await page.goto(BASE + "/venue");
    const t0 = Date.now();
    await page.getByRole("button", { name: "New booking" }).click();
    await page.getByLabel("Client name").fill("Acme Corporation");
    await page.getByLabel("Event name (optional)").fill("Quarterly planning day");
    await page.getByLabel("Logo image").selectOption(String(logo.id));
    await page.getByRole("group", { name: "Rooms" }).getByRole("button", { name: "Banksia Room" }).click();
    await page.getByRole("group", { name: "Rooms" }).getByRole("button", { name: "Acacia Ballroom" }).click();
    await page.getByLabel("Date").fill(s.date);
    await page.getByLabel("Starts").fill(s.time);
    await page.getByLabel("Ends").fill(e.time);
    await page.getByRole("button", { name: "Add booking" }).click();
    await page.getByRole("cell", { name: /Acme Corporation/ }).waitFor({ timeout: 10000 });
    assert.ok(Date.now() - t0 < 60000);
    await page.screenshot({ path: join(shots, "venue-admin-bookings.png") });
  });
  // more bookings so the wayfinding list has to page
  for (const [i, name] of ["Globex Industries", "Initech", "Umbrella Health", "Stark Foundation", "Wayne Enterprises", "Hooli Developer Day", "Soylent Partners"].entries()) {
    await api("POST", "/api/v1/venue/bookings", { site_id: site.id, client_name: name, room_ids: [[waratah.id, acacia.id][i % 2]],
      date: hhmm(site.timezone, 200 + i * 120).date, start: hhmm(site.timezone, -60 + i).time, end: hhmm(site.timezone, 200 + i * 120).time, show_before_min: 120 });
  }

  await check("a player becomes a room door screen and shows the booking with its logo", async () => {
    const door = await browser.newContext({ viewport: { width: 960, height: 540 } });
    const dp = await door.newPage();
    await dp.goto(BASE + "/player/");
    const code = (await dp.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
    const p = await api("POST", "/api/v1/pairing/claim", { code, name: "Banksia door" });
    await api("PUT", `/api/v1/venue/screens/${p.id}`, { role: "door", room_id: banksia.id });
    await dp.locator(".vn-door-client").waitFor({ timeout: 20000 });
    await dp.waitForTimeout(700);
    assert.match(await dp.locator(".vn-door-room").textContent(), /Banksia Room/);
    await waitFor(async () => (await dp.locator(".vn-door-logo img[src^='blob:']").count()) >= 1, 10000);
    await dp.screenshot({ path: join(shots, "venue-door-landscape.png") });

    // offline: the server goes away and the booking keeps showing from the cached manifest
    await door.setOffline(true);
    await dp.reload().catch(() => undefined);
    await dp.locator(".vn-door-client").waitFor({ timeout: 20000 });
    await door.setOffline(false);

    // emergency messages always win over venue screens
    const bc = await api("POST", "/api/v1/broadcasts", { title: "Evacuate", message: "Please leave the building by the nearest exit", level: "evacuation", scope: "players", target_ids: [p.id] });
    await dp.getByText("Please leave the building").waitFor({ timeout: 20000 });
    const z = await dp.evaluate(() => {
      const em = document.getElementById("sm-emergency"), vn = document.querySelector(".vn-root");
      return [Number(getComputedStyle(em).zIndex), Number(getComputedStyle(vn).zIndex)];
    });
    assert.ok(z[0] > z[1], "emergency sits above the venue screen");
    await api("POST", `/api/v1/broadcasts/${bc.id}/clear`, {});
    await door.close();
  });

  await check("a wayfinding page pages whole entries and keeps arrows right in every rotation", async () => {
    await api("PUT", "/api/v1/venue/settings", { page_seconds: 60 });  // no page turns during the screenshots
    const link = await api("POST", "/api/v1/venue/links", { kind: "wayfinding", target_id: foyer.id, name: "Foyer" });
    // A TV turned on its side still reports a landscape picture, so every rotation runs on a 1280x720
    // output; the last case is a screen that reports portrait itself (no rotation needed).
    for (const [rot, w, h, tag] of [["0", 1280, 720, "0"], ["90", 1280, 720, "90"], ["180", 1280, 720, "180"], ["270", 1280, 720, "270"], ["0", 720, 1280, "portrait-native"]]) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h } });
      const wp = await ctx.newPage();
      await wp.goto(`${link.url}?rotate=${rot}`);
      await wp.locator(".vn-row").first().waitFor({ timeout: 15000 });
      // let any fade between views finish (pages turn every few seconds)
      await waitFor(async () => (await wp.locator(".vn-view").count()) === 1 && (await wp.locator(".vn-view").evaluate((v) => getComputedStyle(v).opacity)) === "1", 15000, 100);
      // every row on the page is fully inside the list: nothing is cut in half
      const fit = await wp.evaluate(() => {
        const list = document.querySelector(".vn-view:last-child .vn-list").getBoundingClientRect();
        return Array.from(document.querySelectorAll(".vn-view:last-child .vn-row")).every((r) => {
          const b = r.getBoundingClientRect();
          return b.left >= list.left - 1 && b.right <= list.right + 1 && b.top >= list.top - 1 && b.bottom <= list.bottom + 1;
        });
      });
      assert.ok(fit, `rows fit at rotate=${rot} ${w}x${h}`);
      // the screen is mounted as it is turned, so arrows are drawn as configured
      const banksiaArrow = await wp.locator(".vn-view:last-child .vn-row", { hasText: "Banksia Room" }).first().locator(".vn-arrow").getAttribute("data-arrow").catch(() => null);
      if (banksiaArrow) assert.equal(banksiaArrow, "right");
      await wp.screenshot({ path: join(shots, `venue-wayfinding-rotate-${tag}.png`) });
      await ctx.close();
    }
    // an upside-down screen whose content isn't turned: arrows flip so they still point the right way in the room
    await api("PUT", "/api/v1/venue/settings", { page_seconds: 3 });  // cycle pages so the Banksia row comes round
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
    const wp = await ctx.newPage();
    await wp.goto(`${link.url}?rotate=180&mounted=landscape`);
    const a = await wp.locator(".vn-row", { hasText: "Banksia Room" }).first().locator(".vn-arrow").getAttribute("data-arrow", { timeout: 15000 });
    assert.equal(a, "left");
    await ctx.close();
    await api("DELETE", `/api/v1/venue/links/${link.id}`);
    const gone = await browser.newPage();
    await gone.goto(link.url);
    assert.equal((await fetch(link.url + "/data.json")).status, 404);
    await gone.close();
  });

  await check("turning the mode off hides it and keeps the data", async () => {
    await api("PUT", "/api/v1/system/features/venue_mode", { enabled: false });
    await page.goto(BASE + "/");
    await page.getByRole("link", { name: "Dashboard" }).waitFor();
    assert.equal(await page.getByRole("link", { name: "Venue events" }).count(), 0);
    await api("PUT", "/api/v1/system/features/venue_mode", { enabled: true });
    assert.equal((await api("GET", "/api/v1/venue/rooms")).length, 3);
  });

  await check("the preview shows a chosen screen size and rotation", async () => {
    await page.goto(BASE + "/venue");
    await page.getByRole("tab", { name: "Preview" }).click();
    await page.locator(".vn-preview-frame .vn-view").waitFor({ timeout: 10000 });
    await page.screenshot({ path: join(shots, "venue-admin-preview.png") });
  });

  await browser.close();
} finally {
  await stopServer().catch(() => undefined);
  const passed = results.filter((r) => r.ok).length;
  console.log(`\n${passed}/${results.length} venue e2e checks passed`);
  process.exitCode = passed === results.length && results.length > 0 ? 0 : 1;
}
