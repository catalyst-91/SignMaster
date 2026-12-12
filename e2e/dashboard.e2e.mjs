// End-to-end: real server process + Chromium driving the dashboard the way a person would, with a
// browser player alongside to confirm what the dashboard does reaches a screen.
// Run: node e2e/dashboard.e2e.mjs   (needs the Python venv at .venv and built web + player)
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { createHmac } from "node:crypto";

const require = createRequire(import.meta.url);
const { chromium, devices } = require("playwright");
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8766;
const BASE = `http://localhost:${PORT}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-dash-e2e-"));
const ADMIN = { user: "admin", pass: "DashE2ePassw0rd" };
const results = [];
let server;

function startServer() {
  server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
    cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
      SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_HEARTBEAT_INTERVAL: "3",
      // no contact with the real release feed, so a published release never pops up mid-test
      SIGNMASTER_UPDATE_CHECK: "false" }, stdio: "inherit" });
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
function pngFile(name, rgb) {
  const p = join(dataDir, name);
  execFileSync(join(root, ".venv/bin/python"), ["-c",
    `from PIL import Image;Image.new('RGB',(320,180),(${rgb})).save(${JSON.stringify(p)})`]);
  return p;
}

function totp(secret, at = Date.now() / 1000) {
  const alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/\s|=/g, "").toUpperCase()) bits += alpha.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const msg = Buffer.alloc(8);
  msg.writeBigUInt64BE(BigInt(Math.floor(at / 30)));
  const mac = createHmac("sha1", key).update(msg).digest();
  const off = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(off) & 0x7fffffff) % 1e6).padStart(6, "0");
}

const NAV = ["/", "/monitoring", "/players", "/displays", "/sites", "/media", "/studio", "/playlists", "/schedule",
  "/campaigns", "/qr", "/emergency", "/deployments", "/reports", "/users", "/notifications", "/walls", "/conditions", "/integrations", "/settings", "/system"];

try {
  await startServer();
  const browser = await chromium.launch();
  const dash = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  const screen = await (await browser.newContext({ viewport: { width: 1080, height: 1920 } })).newPage();
  const problems = [];
  dash.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  dash.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) problems.push(`console: ${m.text()}`); });
  dash.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });

  await check("first-run setup creates the administrator and opens the dashboard", async () => {
    await dash.goto(BASE + "/");
    await dash.getByLabel("Server name").fill("E2E signage");
    await dash.getByLabel("Username").fill(ADMIN.user);
    await dash.locator("input[type=password]").first().fill(ADMIN.pass);
    await dash.getByLabel("Confirm password").fill(ADMIN.pass);
    await dash.getByRole("button", { name: "Create administrator" }).click();
    await dash.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 15000 });
  });

  await check("every page opens without errors", async () => {
    for (const path of NAV) {
      problems.length = 0;
      await dash.goto(BASE + path);
      await dash.waitForLoadState("networkidle");
      await dash.locator("main, .content, #root").first().waitFor();
      assert.deepEqual(problems, [], `${path}: ${problems.join("; ")}`);
      assert.ok(!(await dash.getByText("Something went wrong").count()), `${path} shows an error screen`);
    }
  });

  await check("sign out, a wrong password is refused, the right one signs in", async () => {
    await dash.getByRole("button", { name: "Sign out" }).click();
    await dash.getByRole("button", { name: "Sign in", exact: true }).waitFor();
    await dash.getByLabel("Username").fill(ADMIN.user);
    await dash.locator("input[type=password]").first().fill("WrongPassw0rd!");
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.locator(".banner, .error, [role=alert]").first().waitFor({ timeout: 5000 });
    assert.ok(await dash.getByRole("button", { name: "Sign in", exact: true }).isVisible());
    await dash.locator("input[type=password]").first().fill(ADMIN.pass);
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 10000 });
  });

  await check("a screen pairs from the Players page", async () => {
    await screen.goto(BASE + "/player/");
    const code = (await screen.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
    assert.equal(code.length, 8);
    await dash.goto(BASE + "/players");
    await dash.getByRole("button", { name: "Pair a player" }).first().click();
    await dash.getByLabel("Pairing code").fill(code);
    await dash.getByLabel("Player name").fill("Lobby screen");
    await dash.getByRole("button", { name: "Pair player" }).click();
    await dash.getByText("Lobby screen").first().waitFor({ timeout: 10000 });
    await screen.locator(".sm-code").waitFor({ state: "detached", timeout: 20000 });
  });

  await check("media uploads from the Media library", async () => {
    await dash.goto(BASE + "/media");
    await dash.locator("input[type=file]").first().setInputFiles(pngFile("e2e-teal.png", "47,197,170"));
    await dash.getByText("e2e-teal.png").first().waitFor({ timeout: 20000 });
  });

  await check("several files at once: a WebP and a PDF that becomes pages and a playlist", async () => {
    const webp = join(dataDir, "e2e-sunrise.webp"), pdf = join(dataDir, "E2E lunch menu.pdf");
    execFileSync(join(root, ".venv/bin/python"), ["-c", [
      "from PIL import Image",
      `Image.new('RGB',(320,180),(240,150,40)).save(${JSON.stringify(webp)},'WEBP')`,
      "p=[Image.new('RGB',(800,450),c) for c in ('red','blue')]",
      `p[0].save(${JSON.stringify(pdf)},'PDF',save_all=True,append_images=p[1:])`].join("\n")]);
    await dash.goto(BASE + "/media");
    await dash.locator("input[type=file]").first().setInputFiles([webp, pdf]);
    await dash.locator(".media-card", { hasText: "e2e-sunrise" }).first().waitFor({ timeout: 20000 });
    await dash.locator(".media-card", { hasText: "E2E lunch menu page 2" }).first().waitFor({ timeout: 30000 });
    await dash.locator(".media-card").filter({ has: dash.locator(".name", { hasText: /^E2E lunch menu$/ }) }).first().click();
    await dash.getByRole("link", { name: "E2E lunch menu" }).click();
    await dash.waitForURL(/\/playlists\?open=\d+/);
  });

  let layoutName, cafeUrl;
  await check("a layout is created from a template and opens in the Studio", async () => {
    await dash.goto(BASE + "/studio");
    await dash.getByRole("tab", { name: "Templates" }).click();
    await dash.getByLabel("Search templates").fill("Classic menu board, Chalkboard");
    const card = dash.locator(".tpl-card", { hasText: "Classic menu board, Chalkboard" }).first();
    await card.waitFor();
    await card.click();
    layoutName = "E2E cafe menu";
    await dash.getByLabel("Name").fill(layoutName);
    await dash.getByRole("button", { name: "Create and open" }).click();
    await dash.waitForURL(/\/studio\/\d+/, { timeout: 10000 });
    await dash.getByText("Today's menu").first().waitFor({ timeout: 10000 });
    cafeUrl = dash.url();
    await dash.waitForTimeout(800);
    await dash.screenshot({ path: join(root, "e2e", "last-studio.png") });
  });

  await check("scheduling the layout puts it on the screen", async () => {
    await dash.goto(BASE + "/schedule");
    await dash.getByRole("button", { name: "New schedule" }).first().click();
    await dash.getByLabel("Name").fill("Menu all day");
    const field = (label) => dash.locator(".modal label.field").filter({ has: dash.locator(":scope > span", { hasText: new RegExp(`^${label}$`) }) });
    await field("What to show").locator("select").selectOption("layout");
    await field("Layout").locator("select").selectOption({ label: layoutName });
    await dash.locator("label.check", { hasText: "Lobby screen" }).locator("input").check();
    await dash.getByRole("button", { name: "Create schedule" }).click();
    await screen.getByText("Today's menu").first().waitFor({ timeout: 45000 });
  });

  await check("an emergency message reaches the screen and clears", async () => {
    await dash.goto(BASE + "/emergency");
    await dash.locator(".preset").first().click();
    await dash.locator(".modal").getByLabel("Headline", { exact: true }).fill("E2E EVACUATE NOW");
    await dash.getByRole("button", { name: "Show on screens now" }).click();
    await screen.getByText("E2E EVACUATE NOW").waitFor({ timeout: 20000 });
    await dash.getByRole("button", { name: "Clear from screens" }).first().click();
    await screen.getByText("E2E EVACUATE NOW").waitFor({ state: "detached", timeout: 20000 });
    await screen.getByText("Today's menu").first().waitFor({ timeout: 20000 });
  });

  await check("show something now takes over a screen, then goes back to the schedule", async () => {
    await dash.goto(BASE + "/displays");
    await dash.locator(".display-card", { hasText: "Lobby screen" }).click();
    await dash.getByRole("button", { name: "Show something now" }).click();
    const modal = dash.locator(".modal");
    await modal.getByLabel("Content type").selectOption("media");
    await modal.getByLabel("Content", { exact: true }).selectOption({ label: "e2e-teal" });
    await modal.getByRole("button", { name: "15 minutes" }).click();
    await modal.getByRole("button", { name: "Show it now" }).click();
    await screen.getByText("Today's menu").first().waitFor({ state: "detached", timeout: 20000 });
    const panel = dash.locator(".showing-now");
    await panel.getByText("e2e-teal").waitFor();
    await panel.getByRole("button", { name: "Stop now" }).click();
    await screen.getByText("Today's menu").first().waitFor({ timeout: 20000 });
    await panel.waitFor({ state: "detached" });
  });

  await check("guest screen sharing is turned on from the Players page, shows its code on the screen and turns off", async () => {
    await dash.goto(BASE + "/players");
    await dash.getByText("Lobby screen").first().click();
    await dash.getByRole("tab", { name: "Remote control" }).click();
    await dash.getByRole("button", { name: "1 hour" }).click();
    await dash.getByRole("button", { name: "Turn on screen sharing" }).click();
    const code = (await dash.locator(".cast-code").textContent({ timeout: 10000 })).replace(/\s/g, "");
    assert.match(code, /^\d{6}$/);
    await dash.getByText("Ready for a guest").waitFor();
    await screen.locator(".sm-cast-badge .sm-cast-code").waitFor({ timeout: 20000 });
    assert.equal((await screen.locator(".sm-cast-code").textContent()).replace(/\s/g, ""), code);
    // the guest page opens signed out, with the code filled in from the link
    const guest = await browser.newContext();
    const gp = await guest.newPage();
    await gp.goto(`${BASE}/cast?code=${code}`);
    assert.equal(await gp.getByLabel("Code").inputValue(), code);
    await gp.getByRole("button", { name: "Share my screen" }).waitFor();
    await guest.close();
    await dash.getByRole("button", { name: "Turn off sharing" }).click();
    await dash.getByRole("button", { name: "Turn on screen sharing" }).waitFor();
    await screen.locator(".sm-cast-badge").waitFor({ state: "detached", timeout: 20000 });
    await dash.keyboard.press("Escape");
  });

  await check("a deleted playlist goes to Recently deleted and is restored", async () => {
    const r = await dash.request.post(BASE + "/api/v1/playlists", { data: { name: "E2E restore me", items: [] } });
    assert.equal(r.status(), 201);
    await dash.goto(BASE + "/playlists");
    await dash.getByText("E2E restore me").first().click();
    await dash.getByRole("button", { name: "Delete", exact: true }).click();
    await dash.locator(".modal").getByText("Recently deleted for 30 days").waitFor();
    await dash.locator(".modal").getByRole("button", { name: "Delete", exact: true }).click();
    await dash.getByRole("link", { name: "Recently deleted" }).click();
    const row = dash.locator(".trash-list li", { hasText: "E2E restore me" });
    await row.getByText(/Removed in 30 days/).waitFor();
    await row.getByRole("button", { name: "Restore" }).click();
    await row.waitFor({ state: "detached" });
    await dash.goto(BASE + "/playlists");
    await dash.getByText("E2E restore me").first().waitFor();
  });

  await check("quick search (Ctrl+K) finds a screen and a page and opens them", async () => {
    await dash.goto(BASE + "/");
    await dash.getByRole("button", { name: /Search/ }).waitFor();
    await dash.keyboard.press("Control+k");
    const box = dash.getByRole("dialog", { name: "Quick search" });
    await box.getByLabel("Search").fill("lobby scr");
    await box.getByRole("option", { name: /Lobby screen.*Player/ }).waitFor();
    await dash.keyboard.press("Enter");
    await dash.waitForURL(/\/players\?open=/);
    await dash.locator(".drawer").getByText("Lobby screen").first().waitFor();
    await dash.keyboard.press("Escape");
    await dash.getByRole("button", { name: /Search/ }).click();
    await box.getByLabel("Search").fill("recently");
    await box.getByRole("option", { name: /Recently deleted/ }).click();
    await dash.waitForURL(/\/trash$/);
  });

  await check("a preview link plays the layout signed out and feedback comes back to the Studio", async () => {
    await dash.goto(cafeUrl);
    await dash.getByRole("button", { name: "Share preview" }).click();
    const modal = dash.locator(".modal");
    await modal.getByPlaceholder(/Sam at head office/).fill("E2E reviewer");
    await modal.getByRole("button", { name: "Make a link" }).click();
    const url = await modal.getByLabel("Preview link").inputValue();
    assert.match(url, /\/preview\/pv_/);
    const guest = await browser.newContext();
    const gp = await guest.newPage();
    const errors = [];
    gp.on("pageerror", (e) => errors.push(String(e)));
    await gp.goto(url);
    await gp.locator(".pv-stage .sm-layout").first().waitFor({ timeout: 15000 });
    await gp.getByLabel("Your name").fill("Robin");
    await gp.getByLabel(/Comments/).fill("Make the prices bigger");
    await gp.getByRole("button", { name: "Needs changes" }).click();
    await gp.getByText("Your comments have been sent").waitFor();
    await gp.evaluate(() => window.scrollTo(0, 0));
    await gp.screenshot({ path: join(root, "e2e", "last-preview.png"), fullPage: true });
    assert.deepEqual(errors, []);
    await guest.close();
    await modal.getByRole("button", { name: "Done" }).click();
    await dash.getByRole("button", { name: "Share preview" }).click();
    await modal.locator(".share-fb", { hasText: "Make the prices bigger" }).waitFor();
    await modal.getByText(/Opened 1 time/).waitFor();
    await modal.getByRole("button", { name: "Stop link" }).click();
    await modal.getByText("Stopped").waitFor();
    await modal.getByRole("button", { name: "Done" }).click();
  });

  await check("the phone view signs in, sends an emergency message to the screen and clears it", async () => {
    const phoneCtx = await browser.newContext(devices["iPhone 13"]);
    const phone = await phoneCtx.newPage();
    await phone.goto(BASE + "/m");
    await phone.getByLabel("Username").fill(ADMIN.user);
    await phone.locator("input[type=password]").first().fill(ADMIN.pass);
    await phone.getByRole("button", { name: "Sign in", exact: true }).click();
    await phone.getByText(/screens? (is|are) playing|screens? need a look/).waitFor();
    assert.equal(await phone.locator("link[rel=manifest]").getAttribute("href"), "/phone.webmanifest");
    const mf = await (await fetch(BASE + "/phone.webmanifest")).json();
    assert.equal(mf.start_url, "/m");
    await phone.getByRole("button", { name: "Send an emergency message" }).click();
    await phone.locator(".ph-preset", { hasText: "Shelter in place" }).click();
    await phone.getByLabel("Heading").fill("E2E PHONE SHELTER");
    await phone.getByRole("button", { name: "Send to every screen" }).click();
    await phone.getByRole("button", { name: "Yes, send it now" }).click();
    await screen.getByText("E2E PHONE SHELTER").waitFor({ timeout: 20000 });
    await phone.locator(".ph-live", { hasText: "E2E PHONE SHELTER" }).waitFor();
    await phone.screenshot({ path: join(root, "e2e", "last-phone.png") });
    await phone.getByRole("button", { name: "Clear from screens" }).click();
    await phone.getByRole("button", { name: "Yes, clear it" }).click();
    await screen.getByText("E2E PHONE SHELTER").waitFor({ state: "detached", timeout: 20000 });
    await phoneCtx.close();
  });

  await check("on a phone, two photos upload, become a playlist and show now on the chosen screen, then stop", async () => {
    const phoneCtx = await browser.newContext(devices["iPhone 13"]);
    const phone = await phoneCtx.newPage();
    await phone.goto(BASE + "/m");
    await phone.getByLabel("Username").fill(ADMIN.user);
    await phone.locator("input[type=password]").first().fill(ADMIN.pass);
    await phone.getByRole("button", { name: "Sign in", exact: true }).click();
    await phone.getByRole("button", { name: "Put photos or files on screens" }).click();
    const sheet = phone.getByRole("dialog", { name: "Put photos or files on screens" });
    await sheet.locator("input[type=file][multiple]").setInputFiles([pngFile("phone-1.jpg", "200,60,90"), pngFile("phone-2.jpg", "60,90,200")]);
    await sheet.getByText("Ready", { exact: true }).nth(1).waitFor({ timeout: 30000 });
    await sheet.getByRole("checkbox", { name: "Lobby screen" }).check();
    await sheet.getByLabel("Name").fill("E2E phone photos");
    await phone.screenshot({ path: join(root, "e2e", "last-phone-upload.png") });
    await sheet.getByRole("button", { name: "Show it on 1 screen" }).click();
    await phone.locator(".ph-showing", { hasText: "E2E phone photos" }).waitFor({ timeout: 15000 });
    await screen.getByText("Today's menu").first().waitFor({ state: "detached", timeout: 20000 });
    await phone.locator(".ph-showing", { hasText: "E2E phone photos" }).getByRole("button", { name: "Stop and go back to the schedule" }).click();
    await screen.getByText("Today's menu").first().waitFor({ timeout: 20000 });
    await phoneCtx.close();
  });

  await check("an invited person signs in with the temporary password, must choose their own, and can't upload when that's turned off", async () => {
    await dash.goto(BASE + "/users");
    await dash.getByRole("button", { name: "Invite by email" }).click();
    const modal = dash.getByRole("dialog", { name: "Invite someone by email" });
    await modal.getByLabel("Email address").fill("casey@example.com");
    await modal.getByLabel("Name (optional)").fill("Casey");
    await modal.getByRole("checkbox", { name: "Upload and change media" }).uncheck();
    await modal.getByRole("button", { name: "Send invite" }).click();
    // No email server in this test, so the temporary password is shown to pass on.
    const shown = dash.getByRole("dialog", { name: /Casey has been added/ });
    const temp = (await shown.locator(".code-box").innerText()).trim();
    assert.equal(temp.length, 12);
    await shown.getByRole("button", { name: "Done" }).click();
    await dash.locator("tr", { hasText: "casey@example.com" }).locator(".badge", { hasText: /^invited$/ }).waitFor();

    const ctx = await browser.newContext();
    const p = await ctx.newPage();
    await p.goto(BASE + "/");
    await p.getByLabel("Username").fill("casey@example.com");
    await p.locator("input[type=password]").first().fill(temp);
    await p.getByRole("button", { name: "Sign in", exact: true }).click();
    await p.getByText("Welcome, Casey. Choose your password").waitFor();
    await p.getByLabel("New password", { exact: true }).fill("CaseysOwnPass1");
    await p.getByLabel("New password again").fill("CaseysOwnPass1");
    await p.getByRole("button", { name: "Save and continue" }).click();
    await p.getByText("Welcome, Casey. Choose your password").waitFor({ state: "detached" });
    await p.goto(BASE + "/media");
    await p.getByRole("heading", { name: "Media library" }).waitFor();
    assert.equal(await p.getByRole("button", { name: "Upload files" }).count(), 0);
    await ctx.close();
    await dash.reload();
    await dash.locator("tr", { hasText: "casey@example.com" }).locator(".badge", { hasText: /^active$/ }).waitFor();
  });

  const roleSelect = (scope) => scope.locator("label.field", { has: scope.page().locator("span", { hasText: /^Role$/ }) }).locator("select");
  await check("a super admin invites an admin for a site, who can then add people but not admins", async () => {
    await dash.goto(BASE + "/users");
    await dash.getByRole("button", { name: "Invite by email" }).click();
    const modal = dash.getByRole("dialog", { name: "Invite someone by email" });
    await modal.getByLabel("Email address").waitFor();
    const roles = await roleSelect(modal).locator("option").evaluateAll((os) => os.map((o) => o.value));
    assert.deepEqual(roles.slice(0, 2), ["super_admin", "admin"]);
    await modal.getByLabel("Email address").fill("ari@example.com");
    await modal.getByLabel("Name (optional)").fill("Ari");
    await roleSelect(modal).selectOption("admin");
    await modal.getByRole("button", { name: "Send invite" }).click();
    const shown = dash.getByRole("dialog", { name: /Ari has been added/ });
    const temp = (await shown.locator(".code-box").innerText()).trim();
    await shown.getByRole("button", { name: "Done" }).click();
    await dash.locator("tr", { hasText: "ari@example.com" }).getByText("Admin", { exact: true }).waitFor();

    const ctx = await browser.newContext();
    const p = await ctx.newPage();
    await p.goto(BASE + "/");
    await p.getByLabel("Username").fill("ari@example.com");
    await p.locator("input[type=password]").first().fill(temp);
    await p.getByRole("button", { name: "Sign in", exact: true }).click();
    await p.getByLabel("New password", { exact: true }).fill("AriOwnPass123");
    await p.getByLabel("New password again").fill("AriOwnPass123");
    await p.getByRole("button", { name: "Save and continue" }).click();
    await p.getByText("Welcome, Ari. Choose your password").waitFor({ state: "detached" });
    await p.goto(BASE + "/users");
    await p.getByRole("button", { name: "Invite by email" }).click();
    await p.getByRole("dialog", { name: "Invite someone by email" }).getByLabel("Email address").waitFor();
    const theirs = await roleSelect(p.getByRole("dialog", { name: "Invite someone by email" }))
      .locator("option").evaluateAll((os) => os.map((o) => o.value));
    assert.deepEqual(theirs, ["site_admin", "editor", "viewer"]);
    await ctx.close();
  });

  await check("the QR tool previews a code for a link", async () => {
    await dash.goto(BASE + "/qr");
    await dash.getByLabel("Web address").fill("https://example.com/menu");
    await dash.locator(".qr-preview svg").waitFor({ timeout: 10000 });
  });

  await check("a QR code that counts scans makes a short link, counts a scan and shows it", async () => {
    await dash.goto(BASE + "/qr");
    await dash.getByRole("button", { name: "Add a link" }).click();
    const modal = dash.locator(".modal");
    await modal.getByLabel("Name, for you").fill("E2E poster");
    await modal.getByLabel("Where it sends people").fill("https://example.com/poster");
    await modal.getByRole("button", { name: "Make the link" }).click();
    await modal.waitFor({ state: "detached" });
    let value = "";
    for (let i = 0; i < 50 && !/\/q\//.test(value); i++) { value = await dash.getByLabel("Web address").inputValue(); await dash.waitForTimeout(100); }
    assert.match(value, /\/q\/[a-z2-9]{7}$/);
    await dash.locator(".qr-preview svg").waitFor({ timeout: 10000 });
    const r = await fetch(value, { redirect: "manual" });
    assert.equal(r.status, 302);
    assert.equal(r.headers.get("location"), "https://example.com/poster");
    await dash.reload();
    const row = dash.locator(".qr-link-list li", { hasText: "E2E poster" });
    await row.locator(".qr-link-counts", { hasText: "1 today" }).waitFor();
    await row.locator(".qr-bar").last().hover();
    await row.getByText(/: 1 scan$/).waitFor();
    await dash.screenshot({ path: join(root, "e2e", "last-qr.png"), fullPage: true });
  });

  await check("after an update, the sign-in pop-up shows what's new and an update waiting", async () => {
    let seen = 0;
    await dash.route("**/api/v1/auth/whats-new", (r) => r.fulfill({ json: {
      current: "9.1.0", sections: [{ version: "9.1.0", date: "1 March", body: "- **Brighter screens.** Everything glows.\n  Even more.\n- Faster `menus`." }],
      update: { available: true, latest: "9.2.0", notes: "- Next thing", html_url: null, auto: true, window: [2, 5],
        can_self_install: true, manual_command: "", failed: null } } }));
    await dash.route("**/api/v1/auth/whats-new/seen", (r) => { seen++; return r.fulfill({ json: { ok: true } }); });
    await dash.goto(BASE + "/");
    const modal = dash.locator(".modal", { hasText: "What's new in Signmaster 9.1.0" });
    await modal.getByText("Brighter screens.").waitFor();
    await modal.getByText(/Everything glows\. Even more\./).waitFor();
    await modal.getByText("Version 9.2.0 is available").waitFor();
    await modal.getByText(/installs by itself tonight/).waitFor();
    await modal.getByRole("button", { name: "Install now" }).waitFor();
    await dash.screenshot({ path: join(root, "e2e", "last-whats-new.png") });
    await modal.getByRole("button", { name: "Got it" }).click();
    await modal.waitFor({ state: "detached" });
    assert.equal(seen, 1);
    await dash.unroute("**/api/v1/auth/whats-new");
    await dash.unroute("**/api/v1/auth/whats-new/seen");
    await dash.reload();
    await dash.getByRole("button", { name: /Search/ }).waitFor();
    assert.equal(await dash.locator(".modal").count(), 0);
  });

  await check("the Updates tab shows the version and update settings", async () => {
    await dash.goto(BASE + "/system");
    await dash.getByRole("tab", { name: "Updates" }).or(dash.getByRole("button", { name: "Updates", exact: true })).first().click();
    await dash.getByRole("heading", { name: "Automatic updates" }).waitFor({ timeout: 10000 });
    await dash.getByText(/Running|is available/).first().waitFor({ timeout: 10000 });
    await dash.screenshot({ path: join(root, "e2e", "last-updates-tab.png"), fullPage: true });
  });

  await check("a saved integration secret is never shown again", async () => {
    const r = await dash.request.post(BASE + "/api/v1/datasources", { data: { name: "E2E X feed", kind: "x",
      config: { username: "acme", bearer_token: "E2E-SECRET-TOKEN-123" } } });
    assert.equal(r.status(), 201, await r.text());
    await dash.goto(BASE + "/integrations");
    const row = dash.locator("tr", { hasText: "E2E X feed" });
    await row.getByRole("button", { name: "Edit" }).click();
    const values = await dash.locator(".modal input").evaluateAll((els) => els.map((e) => e.value));
    assert.ok(values.includes("acme"), "non-secret field shown");
    assert.ok(!values.some((v) => v.includes("E2E-SECRET")), "secret must not reach the browser");
    const html = await dash.content();
    assert.ok(!html.includes("E2E-SECRET-TOKEN-123"));
  });

  await check("an email alert channel is added from Notifications", async () => {
    await dash.goto(BASE + "/notifications");
    await dash.getByRole("button", { name: "Add a channel" }).first().click();
    await dash.locator(".kind-pick button", { hasText: "Email" }).click();
    await dash.locator(".modal").getByLabel("Name", { exact: true }).fill("Facilities team");
    await dash.getByLabel("Email addresses").fill("facilities@example.com");
    await dash.getByRole("button", { name: "Save channel" }).click();
    const card = dash.locator(".notify-card", { hasText: "Facilities team" });
    await card.waitFor();
    assert.ok(await card.getByText("Offline after 10 min").isVisible());
    // no email server set up yet: the test reports why instead of failing silently
    await card.getByRole("button", { name: "Send a test" }).click();
    await dash.getByText(/Set up the email server first/).first().waitFor({ timeout: 10000 });
  });

  await check("a screen wall is set up and a wall-sized layout opens in the Studio with screen guides", async () => {
    await dash.goto(BASE + "/walls");
    await dash.getByRole("button", { name: "Set up a wall" }).first().click();
    const modal = dash.locator(".modal");
    await modal.getByLabel("Name", { exact: true }).fill("Counter menu");
    await modal.getByLabel("Arrangement").selectOption({ label: "3 portrait screens in a row" });
    await modal.getByRole("button", { name: /^Screen 2:/ }).click();
    await modal.getByLabel("Player for screen 2").selectOption({ label: "Lobby screen" });
    await modal.getByText("Layouts for this wall will be 3240 × 1920 pixels").waitFor();
    await modal.getByRole("button", { name: "Save wall" }).click();
    const card = dash.locator(".wall-card", { hasText: "Counter menu" });
    await card.waitFor();
    assert.ok(await card.locator(".wall-tile.set", { hasText: "Lobby screen" }).isVisible());
    await card.getByRole("button", { name: "Design a layout for this wall" }).click();
    await dash.waitForURL(/\/studio\/\d+/);
    await dash.locator(".wall-guide").first().waitFor();
    assert.equal(await dash.locator(".wall-guide").count(), 3);
  });

  await check("a layout gets an end date in the Studio and shows under Coming down soon", async () => {
    // continues in the wall layout opened by the previous check
    const d = new Date(Date.now() + 5 * 86400000);
    const pad = (n) => String(n).padStart(2, "0");
    await dash.getByLabel("Stop showing after").fill(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T10:00`);
    await dash.getByText("Screens stop showing it at this time").waitFor();
    await dash.getByText("All changes saved").waitFor({ timeout: 15000 });
    await dash.goto(BASE + "/");
    const panel = dash.locator(".panel", { hasText: "Coming down soon" });
    await panel.getByText("Counter menu layout").waitFor();
    assert.ok(await panel.getByText(/in [456] days/).isVisible()); // rounding depends on the time of day
  });

  await check("writing help is off until a key is saved, then suggests text in the Studio", async () => {
    await dash.goto(BASE + "/settings");
    const card = dash.locator(".panel", { hasText: "Writing help" });
    await card.getByText("Anthropic API key").waitFor();
    assert.ok(await card.getByRole("button", { name: "Save key" }).isDisabled());
    await dash.goto(cafeUrl);
    const pickText = async () => {
      await dash.getByRole("tab", { name: "Layers" }).click();
      const layers = dash.locator(".layer");
      await layers.first().waitFor();
      for (let i = 0; i < await layers.count(); i++) {
        await layers.nth(i).click();
        if (await dash.locator("#insp-text").count()) return;
      }
      throw new Error("no text element in the layout");
    };
    await pickText();
    assert.equal(await dash.getByRole("button", { name: "Help me write" }).count(), 0);
    // Anthropic isn't reachable from the test, so the two writing-help calls are answered here.
    const sent = [];
    await dash.route("**/api/v1/ai/status", (r) => r.fulfill({ json: { enabled: true } }));
    await dash.route("**/api/v1/ai/write", (r) => { sent.push(r.request().postDataJSON()); r.fulfill({ json: { options: ["Fresh today", "Made this morning", "Baked fresh daily"] } }); });
    await dash.goto(cafeUrl);
    await pickText();
    const before = await dash.locator("#insp-text").inputValue();
    await dash.getByRole("button", { name: "Help me write" }).click();
    await dash.getByRole("button", { name: "Shorter" }).click();
    await dash.getByRole("button", { name: "Get ideas" }).click();
    const opt = dash.locator(".write-help-options li", { hasText: "Made this morning" });
    await opt.waitFor();
    assert.equal(sent[0].mode, "shorter");
    assert.equal(sent[0].text, before);
    assert.equal(sent[0].layout_name, layoutName);
    assert.ok(sent[0].box.w > 0 && sent[0].box.font_size > 0);
    await dash.screenshot({ path: join(root, "e2e", "last-write-help.png") });
    await opt.getByRole("button", { name: "Use this" }).click();
    assert.equal(await dash.locator("#insp-text").inputValue(), "Made this morning");
    await dash.unroute("**/api/v1/ai/status");
    await dash.unroute("**/api/v1/ai/write");
  });

  await check("a switch condition is added, its private link shown once, and it turns on", async () => {
    await dash.goto(BASE + "/conditions");
    await dash.getByRole("button", { name: "Add a condition" }).first().click();
    await dash.locator(".kind-pick button", { hasText: "A switch" }).click();
    await dash.locator(".modal").getByRole("textbox", { name: /^Name/ }).fill("Happy hour");
    await dash.getByRole("button", { name: "Save condition" }).click();
    const linkModal = dash.locator(".modal", { hasText: "Private link for Happy hour" });
    await linkModal.waitFor();
    const url = (await linkModal.locator(".code-box").first().textContent()).trim();
    assert.match(url, /\/api\/v1\/condition-hooks\/smc_/);
    await linkModal.getByRole("button", { name: "Done" }).click();
    const card = dash.locator(".cond-card", { hasText: "Happy hour" });
    await card.locator(".cond-state", { hasText: "Off" }).waitFor();
    await card.getByRole("button", { name: "Turn on" }).click();
    await card.locator(".cond-state", { hasText: "On" }).waitFor();
    // the private link works without signing in
    const r = await fetch(url + "?state=off", { method: "POST" });
    assert.equal((await r.json()).state, false);
  });

  await check("two-factor sign-in is set up from Settings and asked for at the next sign-in", async () => {
    await dash.goto(BASE + "/settings");
    await dash.getByRole("button", { name: "Set up two-factor sign-in" }).click();
    await dash.locator(".modal").getByRole("button", { name: "Set up two-factor sign-in" }).click();
    await dash.locator(".mfa-enrol .qr svg").waitFor();
    await dash.getByText("Can't scan it?").click();
    const secret = (await dash.locator(".mfa-enrol .code-box").textContent()).replace(/\s/g, "");
    await dash.getByLabel("Six-digit code").fill(totp(secret));
    await dash.getByRole("button", { name: "Turn on" }).click();
    await dash.locator(".code-box.recovery span").first().waitFor();
    assert.equal(await dash.locator(".code-box.recovery span").count(), 10);
    await dash.getByRole("button", { name: "I've saved them" }).click();
    await dash.getByText("recovery codes left").waitFor();
    await dash.getByRole("button", { name: "Sign out" }).click();
    await dash.getByLabel("Username").fill(ADMIN.user);
    await dash.locator("input[type=password]").first().fill(ADMIN.pass);
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("heading", { name: "Enter your code" }).waitFor();
    // the code used to turn it on can't be replayed, so use the next one (accepted for clock drift)
    await dash.getByLabel("Code").fill(totp(secret, Date.now() / 1000 + 30));
    await dash.getByRole("button", { name: "Sign in", exact: true }).click();
    await dash.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 10000 });
  });

  await check("a passkey is added in Settings and signs in without a password or code", async () => {
    // Chromium's virtual authenticator stands in for Touch ID or Windows Hello.
    const cdp = await dash.context().newCDPSession(dash);
    await cdp.send("WebAuthn.enable");
    await cdp.send("WebAuthn.addVirtualAuthenticator", { options: { protocol: "ctap2", transport: "internal",
      hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } });
    await dash.goto(BASE + "/settings");
    await dash.getByRole("button", { name: "Add a passkey on this device" }).click();
    await dash.locator(".passkey-list li").first().waitFor({ timeout: 10000 });
    assert.match(await dash.locator(".passkey-list li").first().textContent(), /not used yet/);
    await dash.getByRole("button", { name: "Sign out" }).click();
    await dash.getByRole("button", { name: "Sign in with a passkey" }).click();
    // two-factor sign-in is on for this account, but the passkey counts, so no code is asked for
    await dash.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 10000 });
    await dash.goto(BASE + "/settings");
    assert.match(await dash.locator(".passkey-list li").first().textContent(), /last used/);
  });

  await check("sign-in providers are added from Settings and appear on the sign-in page", async () => {
    await dash.goto(BASE + "/settings");
    await dash.getByRole("button", { name: "Add a sign-in provider" }).click();
    await dash.locator(".preset-card", { hasText: "Google" }).click();
    let modal = dash.locator(".modal");
    await modal.getByLabel("Client ID").fill("e2e-client.apps.googleusercontent.com");
    await modal.getByLabel("Client secret").fill("e2e-secret");
    await modal.getByRole("button", { name: "Save" }).click();
    await dash.locator(".provider-list li", { hasText: "Sign in with Google" }).waitFor();
    // Apple: the key file is read in the browser and checked by the server
    const keyPem = require("node:child_process").execFileSync(join(root, ".venv/bin/python"), ["-c",
      "from cryptography.hazmat.primitives.asymmetric import ec;from cryptography.hazmat.primitives import serialization as s;" +
      "print(ec.generate_private_key(ec.SECP256R1()).private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption()).decode())"]).toString();
    await dash.getByRole("button", { name: "Add a sign-in provider" }).click();
    await dash.locator(".preset-card", { hasText: "Apple" }).click();
    modal = dash.locator(".modal");
    await modal.getByLabel("Services ID").fill("com.example.signage");
    await modal.getByLabel("Team ID").fill("TEAM123456");
    await modal.getByLabel("Key ID").fill("KEY1234567");
    await modal.getByLabel("Private key file").setInputFiles({ name: "AuthKey.p8", mimeType: "text/plain", buffer: Buffer.from(keyPem) });
    await modal.getByRole("button", { name: "Save" }).click();
    await dash.locator(".provider-list li", { hasText: "Sign in with Apple" }).waitFor();
    const guest = await browser.newContext();
    const gp = await guest.newPage();
    await gp.goto(BASE + "/");
    await gp.getByRole("link", { name: "Sign in with Google" }).waitFor();
    const apple = gp.getByRole("link", { name: "Sign in with Apple" });
    assert.match(await apple.getAttribute("href"), /\/api\/v1\/auth\/sso\/start\?provider=sign-in-with-apple/);
    await guest.close();
  });

  await browser.close();
} finally {
  try { await stopServer(); } catch {}
  const passed = results.filter((r) => r.ok).length;
  console.log(`\n${passed}/${results.length} dashboard e2e checks passed`);
  writeFileSync(join(root, "e2e", "last-dashboard-run.json"), JSON.stringify({ at: new Date().toISOString(), results }, null, 2));
  process.exitCode = passed === results.length && results.length > 0 ? 0 : 1;
}
