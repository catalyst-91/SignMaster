// End-to-end checks for the 1.2.1 additions, with a real server, a real player in a browser, a phone
// and the dashboard: call staff from a touch button, swipe to the next slide, ambient mode dimming,
// a simulated beacon taking over the screen, a phone taking a queue number that a screen shows, a
// phone handoff page, and each new dashboard page loading without errors.
// Run: node e2e/extras.e2e.mjs   (screenshots go to e2e/screens/extras-*.png)
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8771;
const base = `http://localhost:${PORT}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-extras-e2e-"));
const shots = join(root, "e2e", "screens");
mkdirSync(shots, { recursive: true });
const results = [];
let cookie = "";
let server;
let browser;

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
async function api(method, path, body) {
  const r = await fetch(base + path, { method, headers: { Cookie: cookie, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get("set-cookie");
  if (sc) cookie = sc.split(";")[0];
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${path} ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
}
const text = (id, t, extra = {}) => ({ id, type: "text", x: 80, y: 80, w: 1600, h: 300, props: { text: t }, style: { fontSize: 120, color: "#ffffff" }, ...extra });
const layout = (name, elements, bg = "#123456") => api("POST", "/api/v1/layouts", { name, document: { background: { color: bg }, elements } });

try {
  server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
    cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
      SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_HEARTBEAT_INTERVAL: "2", SIGNMASTER_UPDATE_CHECK: "false" }, stdio: "inherit" });
  await waitFor(async () => (await fetch(base + "/healthz")).ok, 20000);
  await api("POST", "/api/v1/auth/setup", { username: "admin", password: "ExtrasE2ePassw0rd", site_name: "Harbour" });
  for (const f of ["queues", "controls", "twin", "alert_routing", "history", "ambient", "beacons", "interactive"]) {
    await api("PUT", `/api/v1/system/features/${f}`, { enabled: true });
  }
  await api("PUT", "/api/v1/settings", { values: { public_url: base } });

  browser = await chromium.launch();
  const screen = await (await browser.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
  await screen.goto(base + "/player/");
  const code = (await screen.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
  const player = await api("POST", "/api/v1/pairing/claim", { code, name: "Help desk screen" });
  await screen.locator("#screen").waitFor({ state: "hidden", timeout: 20000 });

  const a = await layout("Slide A", [text("t", "Welcome to slide A"),
    { id: "help", type: "text", x: 80, y: 600, w: 600, h: 200, props: { text: "Press for help" }, style: { fontSize: 60, color: "#ffffff", background: "#b3261e" }, actions: [{ do: "call_staff" }] }]);
  const b = await layout("Slide B", [text("t", "This is slide B")]);
  const pl = await api("POST", "/api/v1/playlists", { name: "Desk loop", items: [
    { item_type: "layout", layout_id: a.id, duration_ms: 600000 }, { item_type: "layout", layout_id: b.id, duration_ms: 600000 }] });
  await api("POST", "/api/v1/schedules", { name: "Desk", content_type: "playlist", playlist_id: pl.id, start_date: "2026-01-01", player_ids: [player.id] });
  await screen.getByText("Welcome to slide A").last().waitFor({ timeout: 30000 });

  await check("someone at the screen presses a call-staff button and staff see it straight away", async () => {
    await screen.getByText("Press for help").click();
    await screen.getByRole("status").filter({ hasText: "Staff have been called" }).waitFor({ timeout: 10000 });
    const calls = await waitFor(async () => { const c = await api("GET", "/api/v1/staff-calls"); return c.length && c; });
    assert.equal(calls[0].player, "Help desk screen");
    assert.equal(calls[0].source, "touch");
    await screen.screenshot({ path: join(shots, "extras-call-staff.png") });
  });

  await check("a swipe left moves the playlist on, and a swipe right goes back", async () => {
    await waitFor(async () => screen.evaluate(() => !!window.signmasterPlayer?.manifest?.player?.controls?.gestures), 20000);
    const swipe = async (x0, x1) => {
      await screen.mouse.move(x0, 360); await screen.mouse.down(); await screen.mouse.move((x0 + x1) / 2, 362); await screen.mouse.move(x1, 365); await screen.mouse.up();
    };
    await swipe(1000, 300);
    await screen.getByText("This is slide B").last().waitFor({ timeout: 10000 });
    await swipe(300, 1000);
    await screen.getByText("Welcome to slide A").last().waitFor({ timeout: 10000 });
  });

  await check("ambient mode shows calm content, dimmed, and the schedule returns when it's turned off", async () => {
    const calm = await layout("Calm", [text("t", "Quiet hours")], "#0b3d2e");
    await api("PUT", "/api/v1/ambient", { enabled: true, content: { type: "layout", id: calm.id }, dim: 0.5 });
    await screen.getByText("Quiet hours").last().waitFor({ timeout: 30000 });
    assert.match(await screen.locator("#stage, .sm-stage").first().evaluate((e) => e.style.filter), /brightness\(0\.5\)/);
    await screen.screenshot({ path: join(shots, "extras-ambient.png") });
    await api("PUT", "/api/v1/ambient", { enabled: false });
    await screen.getByText("Welcome to slide A").last().waitFor({ timeout: 30000 });
  });

  await check("a simulated beacon near the screen shows its content for a few minutes", async () => {
    const vip = await layout("VIP welcome", [text("t", "Welcome back, member")], "#4a2b6b");
    await api("PUT", "/api/v1/beacons/rules", { rules: [{ name: "Members", beacon_id: "member-card-7", min_rssi: -70, content: { type: "layout", id: vip.id }, minutes: 2, cooldown_min: 10 }] });
    const r = await api("POST", "/api/v1/beacons/simulate", { player_id: player.id, beacons: [{ id: "member-card-7", rssi: -50 }] });
    assert.equal(r.shown[0].content, "VIP welcome");
    await screen.getByText("Welcome back, member").last().waitFor({ timeout: 30000 });
    await screen.screenshot({ path: join(shots, "extras-beacon.png") });
    await api("POST", "/api/v1/players/show-now/stop", { player_ids: [player.id] });
    await screen.getByText("Welcome to slide A").last().waitFor({ timeout: 30000 });
  });

  await check("a phone takes a queue number; staff call it and the phone and a screen both show it", async () => {
    const q = await api("POST", "/api/v1/queues", { name: "Pharmacy", prefix: "P" });
    const board = await layout("Now serving", [text("t", "", { type: "datavalue", props: { datasource_id: q.datasource_id, path: "serving", prefix: "Now serving ", fallback: "Now serving --" } })]);
    await api("POST", "/api/v1/players/show-now", { player_ids: [player.id], content_type: "layout", content_id: board.id, minutes: 5 });
    await screen.getByText("Now serving --").last().waitFor({ timeout: 30000 });
    const phone = await (await browser.newContext({ ...require("playwright").devices["Pixel 7"] })).newPage();
    await phone.goto(base + q.link);
    await phone.getByRole("button", { name: "Take a number" }).click();
    await phone.getByText("P1").waitFor();
    await phone.getByText("0 ahead of you").waitFor();
    await phone.screenshot({ path: join(shots, "extras-queue-phone.png") });
    const r = await api("POST", `/api/v1/queues/${q.id}/next`);
    assert.equal(r.called, "P1");
    await phone.reload();
    await phone.getByText("It's your turn").waitFor();
    const ds = await api("GET", `/api/v1/datasources/${q.datasource_id}`);
    assert.equal(ds.data.serving, "P1");
    await screen.getByText("Now serving P1").last().waitFor({ timeout: 30000 }); // pushed to the screen, no reload
    await screen.screenshot({ path: join(shots, "extras-queue-screen.png") });
  });

  await check("scanning the screen's handoff code opens what it is showing on a phone", async () => {
    const qr = await layout("Deal with code", [text("t", "Two coffees for $8"), { id: "q", type: "qr", x: 1500, y: 700, w: 300, h: 300, props: { data: "{handoff}" } }]);
    await api("PUT", `/api/v1/handoff/content/layout:${qr.id}`, { title: "Two coffees for $8", text: "Show this at the counter.", url: "https://example.com/coffee" });
    await api("POST", "/api/v1/players/show-now", { player_ids: [player.id], content_type: "layout", content_id: qr.id, minutes: 5 });
    await screen.getByText("Two coffees for $8").last().waitFor({ timeout: 30000 });
    await screen.locator(".sm-qr svg, [data-type=qr] svg, svg.segno").first().waitFor({ timeout: 10000 });
    const info = await waitFor(async () => { const i = await api("GET", `/api/v1/handoff/players/${player.id}`); return i.now?.title === "Two coffees for $8" && i; }, 20000, 500);
    const phone = await (await browser.newContext({ ...require("playwright").devices["Pixel 7"] })).newPage();
    await phone.goto(info.link);
    await phone.getByRole("heading", { name: "Two coffees for $8" }).waitFor();
    await phone.getByRole("link", { name: "Open" }).waitFor();
    await phone.screenshot({ path: join(shots, "extras-handoff-phone.png") });
  });

  await check("every new dashboard page opens without errors, and history shows a change with its diff", async () => {
    const dash = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage();
    const errors = [];
    dash.on("pageerror", (e) => errors.push(String(e)));
    await dash.goto(base + "/");
    await dash.getByLabel("Username").fill("admin");
    await dash.getByLabel("Password").fill("ExtrasE2ePassw0rd");
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("link", { name: "Dashboard" }).waitFor();
    await api("PUT", `/api/v1/playlists/${pl.id}`, { name: "Desk loop (evening)", items: [{ item_type: "layout", layout_id: a.id, duration_ms: 600000 }] });
    const site = (await api("GET", "/api/v1/sites"))[0];
    await api("PATCH", `/api/v1/players/${player.id}`, { site_id: site.id });
    await api("PUT", `/api/v1/twin/players/${player.id}`, { x: 10, y: 12, facing_deg: 180, floor: "G" });
    const pages = [["/queues", "Queues and staff calls", "Queues and staff calls"], ["/twin", "Floor plan", "Floor plan"],
      ["/handoff", "Phone handoff", "Phone handoff"], ["/beacons", "Beacons", "Beacon-triggered content"],
      ["/theme", "Theme and ambient", "Theme and ambient mode"], ["/history", "Change history", "Change history"], ["/alert-routes", "Alert routing", "Alert routing"]];
    for (const [path, link, title] of pages) {
      await dash.getByRole("link", { name: link, exact: true }).click();
      await dash.getByRole("heading", { name: title, level: 1 }).waitFor();
      if (path === "/twin") await dash.locator(".twin-plan .scr").first().waitFor(); // the placed screen is drawn
      await dash.waitForTimeout(300);
      await dash.screenshot({ path: join(shots, `extras-page${path.replace("/", "-")}.png`) });
    }
    await dash.getByRole("link", { name: "Queues and staff calls" }).click();
    await dash.getByText("Help desk screen").first().waitFor();
    await dash.getByRole("link", { name: "Change history" }).click();
    await dash.getByRole("button", { name: /Desk loop \(evening\)/ }).click();
    await dash.getByRole("button", { name: "What changed" }).first().click();
    await dash.getByRole("heading", { name: "From version 1 to version 2" }).waitFor();
    await dash.getByText("Desk loop (evening)", { exact: true }).last().waitFor();
    await dash.screenshot({ path: join(shots, "extras-history-diff.png") });
    assert.deepEqual(errors, []);
  });
} finally {
  await browser?.close().catch(() => undefined);  // an open browser keeps Node running
  server?.kill("SIGTERM");
  const ok = results.filter((r) => r.ok).length;
  console.log(`\n${ok}/${results.length} extras checks passed`);
  if (ok !== results.length || !results.length) process.exitCode = 1;
}
