// End-to-end checks for the fleet foundations: the on-screen setup panel (PIN, orientation, sizing,
// test pattern, lock, dashboard push, survives reload), and failover between two real servers that
// share one database (primary stopped -> player carries on through the secondary, and comes back).
// Run: node e2e/fleet.e2e.mjs   (screenshots go to e2e/screens/fleet-*.png)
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
const A = 8768, B = 8769;
const url = (p) => `http://localhost:${p}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-fleet-e2e-"));
const shots = join(root, "e2e", "screens");
mkdirSync(shots, { recursive: true });
const servers = {};
const results = [];
let cookie = "";

function start(port, background) {
  servers[port] = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(port), "--log-level", "warning"], {
    cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
      SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_HEARTBEAT_INTERVAL: "2", SIGNMASTER_UPDATE_CHECK: "false",
      // one server runs the background jobs; the standby only answers requests
      SIGNMASTER_ENABLE_BACKGROUND: background ? "true" : "false" }, stdio: "inherit" });
  return waitFor(async () => (await fetch(url(port) + "/healthz")).ok, 20000);
}
async function stop(port) { const s = servers[port]; if (!s) return; s.kill("SIGTERM"); await new Promise((r) => s.once("exit", r)); delete servers[port]; }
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
async function api(method, path, body, port = A) {
  const r = await fetch(url(port) + path, { method, headers: { Cookie: cookie, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const sc = r.headers.get("set-cookie");
  if (sc) cookie = sc.split(";")[0];
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${path} ${r.status} ${text}`);
  return text ? JSON.parse(text) : null;
}
const rotation = (page) => page.evaluate(() => (document.getElementById("app").style.transform.match(/rotate\((\d+)deg\)/) || [])[1]);

try {
  await start(A, true);
  await api("POST", "/api/v1/auth/setup", { username: "admin", password: "FleetE2ePassw0rd", site_name: "Harbour" });
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await ctx.newPage();
  await page.goto(url(A) + "/player/");
  const code = (await page.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
  const player = await api("POST", "/api/v1/pairing/claim", { code, name: "Upside-down foyer TV" });
  await page.locator("#screen").waitFor({ state: "hidden", timeout: 20000 });

  await check("an installer turns a screen upside down with the PIN, sees the test pattern, and it survives a restart", async () => {
    await page.keyboard.press("Control+Alt+s");
    await page.getByRole("dialog", { name: "Screen setup" }).waitFor();
    await page.getByLabel("PIN").fill("0000");
    await page.getByLabel("PIN").press("Enter");
    await page.getByRole("alert").filter({ hasText: "isn't right" }).waitFor();
    await page.getByLabel("PIN").fill(player.id.slice(-4).toUpperCase());
    await page.getByLabel("PIN").press("Enter");
    await page.getByRole("button", { name: "Landscape, upside down (180°)" }).click();
    await page.locator("#sm-pattern").waitFor();
    assert.equal(await rotation(page), "180");
    // the panel turns too, so it reads the right way up on the turned screen
    assert.match(await page.locator(".sm-setup").evaluate((e) => e.style.transform), /rotate\(180deg\)/);
    await page.getByLabel("Sizing").selectOption("custom");
    await page.getByLabel("Scale").fill("0.9");
    await page.getByLabel("Top").fill("4");
    await page.screenshot({ path: join(shots, "fleet-setup-panel.png") });
    await page.getByRole("button", { name: "Save" }).click();
    await page.locator(".sm-setup").waitFor({ state: "detached" });
    assert.equal(await page.locator("#sm-pattern").count(), 0);
    assert.match(await page.evaluate(() => document.getElementById("app").style.transform), /scale\(0\.\d+, 0\.\d+\)/);
    // the dashboard sees what was set
    const rep = await waitFor(async () => { const l = await api("GET", `/api/v1/players/${player.id}/local`); return l.reported?.orientation && l; });
    assert.equal(rep.reported.orientation, "landscape_flipped");
    assert.equal(rep.reported.custom.scale, 0.9);
    await page.reload();
    await page.waitForTimeout(1500);
    assert.equal(await rotation(page), "180");
  });

  await check("a screen locked in the dashboard refuses on-screen changes, but a push from the dashboard still applies", async () => {
    await api("PUT", `/api/v1/players/${player.id}/local`, { locked: true, push: { orientation: "landscape", fit: "fit" } });
    await waitFor(async () => (await rotation(page)) === "0", 20000);
    await page.keyboard.press("Control+Alt+s");
    await page.getByRole("heading", { name: "Screen setup is locked" }).waitFor();
    await page.getByRole("button", { name: "Close" }).click();
    await api("PUT", `/api/v1/players/${player.id}/local`, { locked: false });
  });

  await check("with the primary server stopped the player carries on through the secondary, then returns", async () => {
    await start(B, false);
    await api("POST", "/api/v1/system/server-profiles", { name: "Harbour pair", primary_url: url(A), secondary_url: url(B), is_default: true });
    await waitFor(async () => (await page.evaluate(() => localStorage.getItem("sm.servers")) || "").includes(String(B)), 20000);
    await stop(A);
    const st = await waitFor(async () => {
      const p = await api("GET", `/api/v1/players/${player.id}`, null, B);
      return p.status?.server_url === url(B) && p;
    }, 40000, 500);
    assert.equal(st.status.server_url, url(B));
    // content changes made on the secondary still reach the screen
    await api("PUT", `/api/v1/players/${player.id}/local`, { push: { orientation: "landscape_flipped" } }, B);
    await waitFor(async () => (await rotation(page)) === "180", 30000);
    // primary back: the player returns to it at its next primary retry (every 5 minutes; brought
    // forward here so the test doesn't wait)
    await start(A, true);
    await page.evaluate(() => { const app = window.signmasterPlayer; app.api.lastPrimaryTry = 0; });
    const back = await waitFor(async () => {
      const p = await api("GET", `/api/v1/players/${player.id}`);
      return p.status?.server_url === url(A) && p;
    }, 40000, 500);
    assert.equal(back.status.server_url, url(A));
  });

  await check("the dashboard lists the profile and shows what the screen set and which server it uses", async () => {
    const dash = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage();
    await dash.goto(url(A) + "/");
    await dash.getByLabel("Username").fill("admin");
    await dash.getByLabel("Password").fill("FleetE2ePassw0rd");
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("link", { name: "Dashboard" }).waitFor();
    await dash.goto(url(A) + "/settings");
    await dash.getByRole("heading", { name: "Server profiles" }).waitFor();
    await dash.getByRole("cell", { name: /Harbour pair/ }).waitFor();
    await dash.goto(url(A) + "/players");
    await dash.getByText("Upside-down foyer TV").first().click();
    await dash.getByRole("tab", { name: "Screen setup" }).click();
    await dash.getByText("Landscape, upside down (180°)").first().waitFor();
    await dash.getByText(url(A)).waitFor();
    await dash.screenshot({ path: join(shots, "fleet-dashboard-screen-setup.png") });
  });

  await check("the kill switch blanks the screen in seconds with no feature turned on, and clearing it brings content back", async () => {
    const r = await api("POST", "/api/v1/kill-switch", { scope: "players", target_ids: [player.id], reason: "Wrong price on air" });
    const t0 = Date.now();
    await page.locator("#sm-emergency.sm-em-blank").waitFor({ timeout: 15000 });
    const secs = (Date.now() - t0) / 1000;
    assert.ok(secs < 15, `took ${secs}s`);
    assert.equal((await page.locator("#sm-emergency").innerText()).trim(), ""); // no words on screen
    await api("POST", r.clear);
    await page.locator("#sm-emergency").waitFor({ state: "detached", timeout: 15000 });
  });

  await check("optional pages appear only when turned on, and a sentence becomes a schedule only after confirming", async () => {
    const dash = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage();
    await dash.goto(url(A) + "/");
    await dash.getByLabel("Username").fill("admin");
    await dash.getByLabel("Password").fill("FleetE2ePassw0rd");
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("link", { name: "Dashboard" }).waitFor();
    assert.equal(await dash.getByRole("link", { name: "Advertiser rules" }).count(), 0);
    for (const f of ["ad_rules", "compliance", "insights", "interactive", "staff", "reliability"]) await api("PUT", `/api/v1/system/features/${f}`, { enabled: true });
    await dash.reload();
    for (const name of ["Advertiser rules", "Content rules", "Live polls", "Requests", "Insights"]) await dash.getByRole("link", { name }).waitFor();
    await api("POST", "/api/v1/playlists", { name: "Breakfast menu", items: [] });
    await dash.getByRole("link", { name: "Advertiser rules" }).click();
    await dash.getByRole("tab", { name: "Schedule from a sentence" }).click();
    await dash.getByLabel("Describe the schedule").fill("Show Breakfast menu on Upside-down foyer TV weekdays 6am to 10:30am");
    await dash.getByRole("button", { name: "Read it" }).click();
    await dash.getByText("Show Breakfast menu on Upside-down foyer TV").waitFor();
    assert.equal((await api("GET", "/api/v1/schedules")).filter((s) => s.name.startsWith("Show Breakfast")).length, 0); // nothing saved yet
    await dash.getByRole("button", { name: "Create this schedule" }).click();
    await dash.getByText(/^Created/).waitFor();
    const s = (await api("GET", "/api/v1/schedules")).find((x) => x.name.startsWith("Show Breakfast"));
    assert.equal(s.start_time, "06:00");
    assert.equal(s.end_time, "10:30");
    await dash.goto(url(A) + "/insights");
    await dash.getByText(/Chain intact/).waitFor();
    await dash.goto(url(A) + "/settings");
    await dash.getByRole("heading", { name: "Reliability", exact: true, level: 2 }).waitFor();
    await dash.locator("section.panel", { has: dash.getByRole("heading", { name: "Reliability", exact: true, level: 2 }) }).screenshot({ path: join(shots, "roadmap-settings-reliability.png") });
    await dash.goto(url(A) + "/ad-rules");
    await dash.getByRole("tab", { name: "Bookings" }).click();
    await dash.getByRole("heading", { name: "Book airtime" }).waitFor();
    await dash.screenshot({ path: join(shots, "roadmap-ad-rules.png") });
    await dash.goto(url(A) + "/emergency");
    await dash.getByRole("button", { name: "Blank screens" }).click();
    await dash.getByRole("dialog").getByText("Blank screens now").waitFor();
  });

  await browser.close();
} finally {
  for (const p of Object.keys(servers)) await stop(Number(p));
  const ok = results.filter((r) => r.ok).length;
  console.log(`\n${ok}/${results.length} fleet e2e checks passed`);
  if (ok !== results.length) process.exitCode = 1;
}
